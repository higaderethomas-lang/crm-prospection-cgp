"""Le criblage LCB-FT vu de l'écran.

Deux gestes, et un seul est une écriture : LIRE l'état d'une personne, et
STATUER une correspondance. Le rafraîchissement du registre n'est pas ici,
c'est un travail de nuit (`app/rafraichir_gels_avoirs.py`).

**LA LECTURE CRIBLE.** `GET` déclenche le rapprochement et écrit les
correspondances neuves. Ce n'est pas une lecture qui écrit par accident :
entre deux passages du cron, une fiche peut être créée ou son nom corrigé, et
un conseiller qui ouvre le dossier doit voir l'état d'aujourd'hui, pas celui
de cette nuit. Poser les correspondances est d'ailleurs ce qui les rend
levables.

**RIEN DE CE QUI EST ICI NE DESCEND AU PORTAIL CLIENT.** La réglementation
interdit d'informer le client (interdiction de divulgation) : ni le niveau, ni un
motif, ni une correspondance ne sortent par une route publique. Ce routeur
est authentifié et le restera.
"""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter
from sqlalchemy.orm import Session as SessionSql

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import introuvable
from app.models.criblage import CriblageCorrespondance, GelAvoirsRegistre
from app.models.organisation import Utilisateur
from app.schemas.criblage import (
    CorpsStatuer,
    Correspondance,
    EtatCriblage,
)
from app.services import criblage
from app.services.personnes import (
    exiger_le_droit_de_figer_lcbft,
    nom_affichage_py,
    personne_du_perimetre,
)

router = APIRouter()


def _texte_du_detail(detail: dict, type_champ: str, cle: str) -> list[str]:
    """Les valeurs d'un champ du registre publié, à plat. Le détail est stocké
    tel que le Trésor le rend : on ne le remodèle pas à l'import, on le lit
    ici."""
    for bloc in (detail or {}).get("RegistreDetail") or []:
        if bloc.get("TypeChamp") == type_champ:
            return [v[cle] for v in bloc.get("Valeur") or [] if v.get(cle)]
    return []


def _element(
    ligne: CriblageCorrespondance,
    registre: GelAvoirsRegistre | None,
    nom_auteur: str | None,
) -> Correspondance:
    detail = registre.detail if registre else {}
    return Correspondance(
        id=ligne.id,
        id_registre=ligne.id_registre,
        nom_registre=ligne.nom_registre,
        source=ligne.source,
        nature=registre.nature if registre else None,
        date_naissance_registre=registre.date_naissance if registre else None,
        motifs_registre=" ".join(_texte_du_detail(detail, "MOTIFS", "Motifs")),
        fondements=_texte_du_detail(
            detail, "FONDEMENT_JURIDIQUE", "FondementJuridiqueLabel"
        ),
        statut=ligne.statut,
        motif=ligne.motif,
        statue_le=ligne.statue_le,
        statue_par_nom=nom_auteur,
        trouve_le=ligne.trouve_le,
        publication_le=ligne.publication_le,
    )


def _correspondances(
    session: SessionSql, personne_id: uuid.UUID
) -> list[Correspondance]:
    """Les correspondances d'une personne, avec la ligne de registre qui les
    explique quand elle existe encore.

    QUAND ELLE EXISTE ENCORE : le miroir se remplace à chaque publication, et
    une personne sortie de la liste laisse une correspondance orpheline. Elle
    reste servie - c'est la preuve de ce qu'on avait trouvé - simplement sans
    ses motifs. Une jointure INTERNE l'aurait fait disparaître.
    """
    lignes = (
        session.execute(
            sa.select(CriblageCorrespondance, GelAvoirsRegistre, Utilisateur)
            .outerjoin(
                GelAvoirsRegistre,
                GelAvoirsRegistre.id_registre == CriblageCorrespondance.id_registre,
            )
            .outerjoin(
                Utilisateur, Utilisateur.id == CriblageCorrespondance.statue_par
            )
            .where(CriblageCorrespondance.personne_id == personne_id)
            .order_by(
                CriblageCorrespondance.trouve_le.desc(),
                CriblageCorrespondance.id.desc(),
            )
        )
    ).all()
    return [
        _element(
            ligne,
            registre,
            nom_affichage_py(auteur.prenom, auteur.nom) if auteur else None,
        )
        for ligne, registre, auteur in lignes
    ]


@router.get("/personnes/{personne_id}/criblage", response_model=EtatCriblage)
def lire_criblage(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> EtatCriblage:
    """Crible la personne et rend son état.

    L'appel ÉCRIT les correspondances neuves : entre deux passages du cron,
    une fiche peut naître ou son nom être corrigé, et le conseiller doit voir
    l'état d'aujourd'hui.

    UNE SOCIÉTÉ REND L'ÉTAT LE PLUS GRAVE D'ELLE ET DE SES LIÉES :
    bénéficiaires effectifs et dirigeant, criblés ici comme au
    figer, par le même `criblage.criblage_retenu`. L'écran recopie `etat` dans la
    réponse `gel_avoirs` ; sans cela il préremplirait « aucune correspondance »
    sur la société d'un bénéficiaire gelé, et le refus n'arriverait qu'en figeant.
    Registre périmé : la dernière correspondance connue quand elle est plus
    grave qu'« indisponible », sinon « indisponible » - la règle du figer
    (`lcbft_controle.verifier_le_criblage`), jamais un feu vert.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    etat, perime, porteur = criblage.criblage_retenu(session, personne)
    if perime:
        etat = criblage.le_plus_grave(
            [(criblage.ETAT_INDISPONIBLE, personne), (etat or None, porteur)]
        )[0]
    dernier = criblage.dernier_import(session)
    session.commit()
    # La liée qui porte l'état, quand ce n'est pas la fiche lue.
    en_cause = None
    if porteur.id != personne.id and etat in (
        criblage.ETAT_A_LEVER,
        criblage.ETAT_RETENUE,
    ):
        en_cause = porteur
    return EtatCriblage(
        etat=etat,
        registre_disponible=criblage.registre_utilisable(session),
        publication_le=dernier.publication_le if dernier else None,
        importe_le=dernier.importe_le if dernier else None,
        correspondances=_correspondances(session, personne.id),
        en_cause_id=en_cause.id if en_cause else None,
        en_cause_nom=(
            nom_affichage_py(en_cause.prenom, en_cause.nom) if en_cause else None
        ),
    )


@router.post(
    "/criblage/correspondances/{correspondance_id}/statut",
    response_model=Correspondance,
)
def statuer_correspondance(
    correspondance_id: uuid.UUID,
    corps: CorpsStatuer,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Correspondance:
    """Un humain lève ou retient, avec son motif écrit.

    JAMAIS L'OUTIL. Les homonymes sont garantis sur les noms courants et plus
    d'un quart du registre n'a pas de date exploitable pour les départager :
    une correspondance ne se ferme que par une décision, et cette décision
    porte un nom, une date et une raison.

    Une correspondance déjà statuée se corrige : un élément nouveau peut
    renverser une levée, et l'interdire pousserait à contourner l'outil.
    """
    ligne = session.get(CriblageCorrespondance, correspondance_id)
    if ligne is None:
        raise introuvable("Correspondance introuvable.")
    # Le périmètre se vérifie sur la PERSONNE : une correspondance de gel est
    # la donnée la plus sensible du CRM.
    personne = personne_du_perimetre(session, utilisateur, ligne.personne_id)
    # Statuer un gel change le contrôle : même règle que le figer.
    # La lecture seule ne suffit pas.
    exiger_le_droit_de_figer_lcbft(session, utilisateur, personne)

    criblage.statuer(session, ligne, corps.statut, utilisateur.id, corps.motif)
    session.commit()
    # LA LIGNE STATUÉE, pas la première de la liste : l'ordre est
    # `trouve_le desc`, et statuer la plus ancienne de deux correspondances
    # rendait la plus récente - l'écran affichait un statut qui n'avait pas
    # bougé.
    return next(
        c
        for c in _correspondances(session, ligne.personne_id)
        if c.id == ligne.id
    )
