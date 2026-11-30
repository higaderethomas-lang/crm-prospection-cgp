"""Le DRIVE du client, sur son portail.

Le client voit **seulement ce qui le concerne** : ce qu'il a déposé, et les
documents de conformité qui lui sont remis.

LISTE BLANCHE, REFUSÉE PAR DÉFAUT. C'est la règle centrale de ce module, et
elle est écrite dans ce sens-là volontairement : le portail s'ouvre SANS
COMPTE, sur un jeton qui peut être transféré, imprimé, retrouvé dans une
boîte mail. Une liste noire aurait laissé passer le premier type de document
ajouté ensuite - et ce type-là, ce serait un rapport interne.

CE QUI NE DESCEND JAMAIS : le rapport LCB-FT (ils décrivent le
client, ils ne lui sont pas destinés - un rapport de vigilance remis à la
personne surveillée n'a plus d'objet), tout brouillon (un document qu'on
est en train d'écrire n'est pas un document), et tout document REFUSÉ
(le client l'a écarté, le conseiller le retravaille).

LA VERSION SERVIE EST LA PLUS OFFICIELLE : le PDF signé dès qu'il existe,
la finalisation sinon (`stockage_documents.lire_pdf_officiel`). La date
affichée suit : `signe_le` quand il est posé,
`finalise_le` sinon.

RIEN N'EST STOCKÉ ICI : ce module rassemble ce qui existe déjà dans deux
magasins (pièces, documents générés), et n'en crée pas un troisième.

DEUX LIGNES NE SE LISENT JAMAIS PAREIL : les libellés viennent
de tables fermées ou d'un nom de fichier, deux objets du même type rendent
donc la même ligne. Le départage est en bas de ce module.
"""

import uuid
from dataclasses import dataclass, replace

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Cabinet
from app.models.reglementaire import DocumentGenere, PieceDossier
from app.services.horloge import date_paris

# Les documents générés qu'un client a le droit de lire. Chacun lui est
# DESTINÉ : l'entrée en relation et la lettre de mission lui sont remises.
#
# `bilan_patrimonial` y entre aussi (premier pas de l'espace client) : le
# client relit son bilan, en lecture seule, depuis son
# lien. Même liste blanche de statuts que les autres : figé, jamais un
# brouillon ni un bilan refusé. Limite assumée : le document appartient à la
# personne qui l'a généré, le conjoint n'a pas le bilan du foyer sur son
# propre lien tant qu'on n'a pas tranché ce partage.
TYPES_DOCUMENTS_DU_CLIENT = frozenset(
    {"der", "lettre_mission", "convention_rto", "bilan_patrimonial"}
)

# Les STATUTS qui descendent, en liste blanche eux aussi : un
# document finalisé, en signature ou signé est un document remis. Un
# `refuse` ne descend pas (le client l'a écarté, le conseiller le retravaille)
# et un `brouillon` n'existe pas encore.
STATUTS_DOCUMENTS_DU_CLIENT = frozenset({"finalise", "envoye_signature", "signe"})

# Les catégories du drive, vocabulaire FERMÉ : c'est lui qui décide de quel
# magasin on lit, et il vient d'une URL publique.
CATEGORIES = frozenset({"piece", "document"})


@dataclass(frozen=True)
class LigneDrive:
    """Une ligne du drive, telle que le portail l'affiche."""

    categorie: str
    id: uuid.UUID
    libelle: str
    date: str | None


@dataclass(frozen=True)
class _Departageable:
    """Une ligne et de quoi la distinguer de sa jumelle, avant départage.

    `qualifiant` est ce que le portail a le DROIT de dire du voisin dont la
    ligne se distingue, et rien d'autre ; `nom_ordinal` nomme l'objet que le
    repli numérote ; `cle_rang` est la clé FERMÉE qui fixe ce numéro."""

    ligne: LigneDrive
    qualifiant: str | None
    nom_ordinal: str
    cle_rang: tuple[str, str]


def _rang_servi(rang: int) -> tuple[str, str]:
    """La clé d'ordinal d'un objet qui n'en désigne aucun autre : sa place
    dans la liste servie, déjà fermée par l'id au SELECT."""
    return (f"{rang:04d}", "")


def _pieces(session: SessionSql, personne_id: uuid.UUID) -> list[_Departageable]:
    """Ce que le client a lui-même déposé. Il doit pouvoir le relire : c'est
    la première chose qu'on cherche dans un espace de dépôt, et le lui
    refuser ferait redéposer un document déjà reçu.

    SAUF CE QUI A ÉTÉ RETIRÉ : le retrait d'une pièce est un
    SOFT DELETE (la ligne reste pour l'histoire du dossier opposable, l'objet
    part du bucket). Comme tous les lecteurs de `piece_dossier`, celui-ci
    filtre `supprime_le IS NULL` : sinon le portail montrerait au client une
    pièce que son conseiller a retirée, et le clic rendrait 404 puisque
    l'objet n'existe plus."""
    lignes = session.execute(
        sa.select(PieceDossier)
        .where(
            PieceDossier.personne_id == personne_id,
            PieceDossier.supprime_le.is_(None),
        )
        # L'ID FERME LE TRI : deux pièces déposées dans la même
        # transaction portent le même horodatage, et comme le rang peut
        # porter un ordinal affiché, un ordre laissé au moteur renommerait
        # les deux lignes d'un chargement à l'autre.
        .order_by(PieceDossier.televerse_le.desc(), PieceDossier.id)
    ).scalars()
    return [
        _Departageable(
            LigneDrive(
                "piece",
                piece.id,
                piece.nom_fichier,
                date_paris(piece.televerse_le).isoformat()
                if piece.televerse_le
                else None,
            ),
            # Aucun qualifiant : le libellé d'une pièce EST déjà le nom que
            # le client lui a donné. Deux fichiers différents nommés pareil
            # (la dédup du dépôt porte sur le SHA-256, pas sur le nom) n'ont
            # plus rien qui les sépare, et il n'existe rien d'autre à en
            # dire qui vienne de lui.
            None,
            "Pièce",
            _rang_servi(rang),
        )
        for rang, piece in enumerate(lignes)
    ]


def _documents(session: SessionSql, personne_id: uuid.UUID) -> list[_Departageable]:
    personne = session.get(Personne, personne_id)
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne else None
    # Le bilan est celui du FOYER : les deux
    # membres du couple le voient en entier. Les autres documents restent à
    # leur seul titulaire.
    membres_du_foyer = (
        sa.select(Personne.id).where(Personne.foyer_id == personne.foyer_id)
        if personne is not None and personne.foyer_id is not None
        else sa.select(sa.literal(personne_id))
    )
    lignes = session.execute(
        sa.select(DocumentGenere)
        .where(
            sa.or_(
                sa.and_(
                    DocumentGenere.personne_id == personne_id,
                    DocumentGenere.type.in_(TYPES_DOCUMENTS_DU_CLIENT),
                ),
                sa.and_(
                    DocumentGenere.personne_id.in_(membres_du_foyer),
                    DocumentGenere.type == "bilan_patrimonial",
                ),
            ),
            # EN LISTE BLANCHE, comme les types. `!= brouillon`
            # ferait descendre les documents REFUSÉS : un document que le
            # client vient de refuser de signer n'a rien à faire dans son
            # drive, et un statut ajouté demain doit se poser la question
            # avant de descendre.
            DocumentGenere.statut.in_(STATUTS_DOCUMENTS_DU_CLIENT),
        )
        .order_by(DocumentGenere.finalise_le.desc(), DocumentGenere.id)
    ).scalars()
    return [
        _Departageable(
            LigneDrive(
                "document",
                document.id,
                libelle_document(document.type, cabinet),
                # La date de SIGNATURE quand elle existe : c'est la version
                # signée qui est servie alors, la date affichée doit
                # être la sienne.
                document.signe_le.isoformat()
                if document.signe_le
                else (
                    date_paris(document.finalise_le).isoformat()
                    if document.finalise_le
                    else None
                ),
            ),
            # Aucun qualifiant : deux jumelles passent à l'ordinal (règle 3).
            None,
            "Document",
            _rang_servi(rang),
        )
        for rang, document in enumerate(lignes)
    ]


LIBELLES_DOCUMENTS = {
    "der": "Document d'entrée en relation",
    "lettre_mission": "Lettre de mission",
    "convention_rto": "Convention de réception-transmission d'ordres",
    "bilan_patrimonial": "Bilan patrimonial",
}


def libelle_document(type_document: str, cabinet: Cabinet | None) -> str:
    """Le nom que lit le client dans son portail."""
    return LIBELLES_DOCUMENTS.get(type_document, type_document)


# Le séparateur du qualificatif.
_SEPARATEUR_QUALIFICATIF = " · "


def _departager(candidats: list[_Departageable]) -> list[LigneDrive]:
    """DEUX LIGNES DU DRIVE NE DOIVENT JAMAIS SE LIRE PAREIL.

    Les libellés viennent d'une table FERMÉE (`LIBELLES_DOCUMENTS`) ou d'un
    nom de fichier que rien n'oblige à être unique. Trois règles, dans cet
    ordre :

    1. une ligne sans jumelle reste nue : on n'explique rien qui n'a pas
       besoin de l'être ;
    2. des jumelles dont les qualifiants sont tous présents et tous
       différents prennent chacune le sien ;
    3. sinon, TOUT le groupe passe à l'ordinal - tout le groupe et pas
       seulement les fautives, sinon un « Contrat 2 » se lirait à côté d'une
       « Assurance vie » sans qu'aucun « Contrat 1 » n'existe.

    LA JUMELLE SE JUGE SUR CE QUE LA LIGNE MONTRE, catégorie, libellé ET
    date : l'écran affiche les trois. Deux documents de deux jours
    différents se lisent donc déjà différemment.

    LE PRÉFIXE PLUTÔT QUE LE SUFFIXE POUR LES PIÈCES, seule entorse à la
    forme de la jurisprudence, et elle se lit dans le front : le libellé y
    est `truncate` sur une seule ligne (`min-w-0 flex-1 truncate`), et le nom
    d'un fichier déposé par un client n'a aucune longueur bornée. Un suffixe
    serait mangé par les points de suspension exactement dans le cas où il
    sert. Les autres familles ont des libellés courts et fermés."""
    libelles = [candidat.ligne.libelle for candidat in candidats]
    groupes: dict[tuple[str, str, str | None], list[int]] = {}
    for rang, candidat in enumerate(candidats):
        cle = (candidat.ligne.categorie, candidat.ligne.libelle, candidat.ligne.date)
        groupes.setdefault(cle, []).append(rang)
    for rangs in groupes.values():
        if len(rangs) < 2:
            continue
        qualifiants = [candidats[rang].qualifiant for rang in rangs]
        if all(qualifiants) and len(set(qualifiants)) == len(qualifiants):
            for rang, qualifiant in zip(rangs, qualifiants):
                libelles[rang] = _libelle_qualifie(candidats[rang], qualifiant)
            continue
        ordonnes = sorted(rangs, key=lambda rang: candidats[rang].cle_rang)
        for ordinal, rang in enumerate(ordonnes, start=1):
            libelles[rang] = _libelle_qualifie(
                candidats[rang], f"{candidats[rang].nom_ordinal} {ordinal}"
            )
    return [
        replace(candidat.ligne, libelle=libelle)
        for candidat, libelle in zip(candidats, libelles)
    ]


def _libelle_qualifie(candidat: _Departageable, qualifiant: str) -> str:
    """Le libellé départagé. Suffixe partout, PRÉFIXE pour une pièce : voir
    `_departager`, le front tronque la fin de la ligne."""
    if candidat.ligne.categorie == "piece":
        return f"{qualifiant}{_SEPARATEUR_QUALIFICATIF}{candidat.ligne.libelle}"
    return f"{candidat.ligne.libelle}{_SEPARATEUR_QUALIFICATIF}{qualifiant}"


def lignes(session: SessionSql, personne_id: uuid.UUID) -> list[LigneDrive]:
    """Tout ce que ce client a le droit de voir, du plus récent au plus
    ancien à l'intérieur de chaque famille. L'écran range, le service
    autorise.

    LE DÉPARTAGE EST FAIT ICI, en une seule passe sur les deux familles :
    une seule règle pour tout le drive, appliquée au moment où la liste est
    complète."""
    return _departager(_documents(session, personne_id) + _pieces(session, personne_id))


def autorise(
    session: SessionSql, personne_id: uuid.UUID, categorie: str, cible_id: uuid.UUID
) -> bool:
    """Cette personne a-t-elle le droit de télécharger cette ligne-là ?

    RELU DEPUIS LE MAGASIN, jamais depuis la liste servie plus tôt : le jeton
    est public, et un identifiant deviné doit se heurter à la même règle que
    l'affichage. Vérifier « il était dans la liste » aurait supposé que le
    client repasse par elle."""
    if categorie not in CATEGORIES:
        return False
    return any(
        ligne.categorie == categorie and ligne.id == cible_id
        for ligne in lignes(session, personne_id)
    )
