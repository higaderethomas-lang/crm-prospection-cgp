"""Bilan patrimonial : une ligne JSON par personne, forme
fermée spécifiée par le type TS FicheData du front.

Les membres d'un même foyer PARTAGENT le volet commun
de ce bilan (patrimoine, revenus, charges, fiscalité, objectifs) sans que
les lignes fusionnent : la fiche servie est composée, l'écriture est
répartie. Tout le partage vit dans `services/bilan_foyer.py`, ce routeur ne
fait que l'appliquer."""

import json
from typing import Any
import uuid
from datetime import date, datetime

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, field_serializer

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.crm import FichePatrimoniale as FichePatrimonialeModele, Opportunite, Personne
from app.schemas.dates import iso_z
from app.schemas.fiche_patrimoniale import (
    BilanAvantFoyer,
    FichePatrimoniale,
    FichePatrimonialeCorps,
)
from app.schemas.texte import nom_epure
from app.services import bilan_foyer
from app.services.adresses_du_cabinet import MESSAGE_REFUS, est_une_adresse_du_cabinet
from app.services.rapports import bilan, donnees_bilan
from app.services.societes_fiche import epurer_lignes_vides, nettoyer_detentions
from app.services.coordonnees import coordonnee_epuree
from app.services.date_naissance import date_naissance_retenue
from app.services.emails_programmes import reparer_file_apres_email
from app.services.personnes import personne_du_perimetre, personne_ecrivable

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

TAILLE_MAX_OCTETS = 500 * 1024

MESSAGE_MORALE = (
    "Le bilan patrimonial est un document de personne physique : état civil, "
    "foyer, retraite, objectifs de vie. Une société a son bilan d'entreprise "
    "sur sa fiche."
)


def _refuser_la_morale(personne: Personne) -> None:
    """UNE SOCIÉTÉ N'A PAS DE BILAN PATRIMONIAL.

    Le document composé parle de retraite, d'objectifs de vie et de foyer :
    généré sur une morale, il rendait un formulaire vide avec le nom de la
    société sur la couverture - et il était SIGNABLE. Le refus est ici et
    pas seulement à l'écran : une route ouverte finit toujours par être
    appelée, et un document opposable ne se rattrape pas.
    """
    if personne.nature == "morale":
        raise ErreurApi("personne_morale", MESSAGE_MORALE, 409)


def _plus_recent(
    *fiches: FichePatrimonialeModele | None,
) -> datetime | None:
    """L'horodatage de la fiche SERVIE quand elle est composée de deux
    lignes : la plus récente des deux, puisque l'une ou l'autre suffit à
    faire changer ce que le conseiller a sous les yeux."""
    dates = [fiche.updated_at for fiche in fiches if fiche is not None]
    return max(dates) if dates else None


@router.get("/personnes/{personne_id}/bilan-patrimonial/apercu")
def apercu_du_bilan(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Le bilan mis en page tel qu'il SORTIRA, plus ce qui lui manque encore.

    **Une lecture, pas un geste.** Rien n'est créé : regarder son bilan ne
    doit pas verrouiller le type (un second document actif est refusé) ni
    obliger à annuler un document pour le générer vraiment.

    C'est le SEUL endroit où le bloc « ce qui reste à compléter » paraît :
    le document remis au client ne montre pas ses trous, et le conseiller
    a besoin de les voir tant qu'il est
    encore temps de poser les questions.

    Le HTML est rendu tel quel par l'écran, dans une iframe isolée : ce
    n'est pas une imitation de la mise en page, c'est elle.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    _refuser_la_morale(personne)
    donnees = donnees_bilan.rassembler(session, utilisateur, personne)
    return {
        "contenu_html": bilan.construire_html(donnees, travail=True),
        # Les manques SERVIS À PART, en plus du bloc qui les imprime :
        # l'écran ouvre l'éditeur du bloc incomplet, il ne lit pas le HTML
        # pour savoir lequel.
        "manques": [
            {"cle": manque.cle, "libelle": manque.libelle}
            for manque in donnees.manques
        ],
    }


@router.get(
    "/personnes/{personne_id}/fiche-patrimoniale",
    response_model=FichePatrimoniale | BilanAvantFoyer,
)
def lire_fiche_patrimoniale(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    propre: bool = False,
    avant_foyer: bool = False,
) -> dict | BilanAvantFoyer:
    """`propre=true` : la ligne de CETTE personne, sans composition.

    C'est par là qu'on relit le bilan qu'un foyer n'a pas retenu. Il n'est
    jamais supprimé, jamais réécrit, il n'était simplement plus atteignable
    une fois la résolution symétrique en place.

    `avant_foyer=true` : le bilan archivé à la séparation du foyer, celui que
    la ligne de cette personne portait avant. 404 sans archive."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    fiche = session.get(FichePatrimonialeModele, personne_id)
    if avant_foyer:
        if fiche is None or fiche.bilan_avant_foyer is None:
            raise introuvable("Aucun bilan d'avant le foyer pour cette personne.")
        return BilanAvantFoyer(
            donnees=fiche.bilan_avant_foyer, archive_le=fiche.bilan_avant_foyer_le
        )
    reference = bilan_foyer.resoudre(session, utilisateur, personne)
    donnees_propres = fiche.donnees if fiche is not None else {}
    if propre:
        donnees = donnees_propres
        horodatage = _plus_recent(fiche)
    elif reference.personne_id == personne_id:
        # Pas de 404 quand la ligne n'existe pas : la fiche "vide" est l'état
        # par défaut d'une personne existante, pas une ressource absente.
        donnees = bilan_foyer.situation_reprise(session, reference, donnees_propres)
        horodatage = _plus_recent(fiche)
    else:
        fiche_reference = session.get(FichePatrimonialeModele, reference.personne_id)
        donnees = bilan_foyer.composer(
            donnees_propres,
            bilan_foyer.situation_reprise(
                session, reference,
                fiche_reference.donnees if fiche_reference is not None else {},
            ),
        )
        horodatage = _plus_recent(fiche, fiche_reference)
    return {
        # Pas en `propre` : le bilan conservé se relit tel qu'il a été écrit.
        "donnees": donnees if propre else bilan_foyer.societes_rattachees_a_jour(
            session, personne.cabinet_id, donnees
        ),
        "personne": _resume_personne(personne),
        "updated_at": horodatage,
        **_etat_bilan(session, personne_id, reference, donnees_propres),
        "peut_ecrire": personne_ecrivable(session, utilisateur, personne_id),
    }


def _etat_bilan(
    session: SessionDep,
    personne_id: uuid.UUID,
    reference: bilan_foyer.ReferenceBilan,
    donnees_propres: dict,
) -> dict:
    """Ce que l'écran doit savoir du partage, servi avec la fiche : de qui
    est le bilan qu'il affiche, s'il reste un choix à faire, si cette
    personne a un bilan conservé à proposer en lecture, et QUI le document
    nomme."""
    return {
        "bilan_personne_id": reference.personne_id,
        "bilan_partage": reference.personne_id != personne_id,
        "choix_bilan_requis": reference.choix_requis,
        "bilan_propre_rempli": bilan_foyer.bilan_commun_rempli(donnees_propres),
        "membres_bilan": _membres_du_bilan(session, reference),
        # Les mêmes, dans l'ordre d'AFFICHAGE du foyer (titre, onglets).
        "membres_foyer": _membres_du_foyer(session, reference),
    }


def _revenu_annuel(donnees: dict | None) -> str:
    """Le revenu annuel déclaré sur la ligne d'un membre. Il vit dans son
    état civil (`personne1.revenuAnnuel`), qui reste PERSONNEL : la fiche
    ouverte ne le connaît que pour elle-même, et sommer ses deux blocs de
    saisie donnait deux « revenus du foyer » différents selon la porte."""
    personne1 = (donnees or {}).get("personne1")
    valeur = personne1.get("revenuAnnuel") if isinstance(personne1, dict) else None
    return valeur if isinstance(valeur, str) else ""


def _statut_pro(donnees: dict | None) -> str:
    """Le statut professionnel d'un membre, lu sur SA ligne comme son revenu.
    L'écran du conjoint en décide l'étiquette « Patrimoine professionnel »
    (Dirigeant ou TNS)."""
    personne1 = (donnees or {}).get("personne1")
    valeur = personne1.get("statutPro") if isinstance(personne1, dict) else None
    return valeur if isinstance(valeur, str) else ""


def _membres_du_bilan(
    session: SessionDep, reference: bilan_foyer.ReferenceBilan
) -> list[dict]:
    """Les membres que le document nomme, PORTEUR DU BILAN EN TÊTE.

    L'ordre est la spécification, et il ne dépend que du foyer : le document
    vit sur la ligne de la référence, ses clés positionnelles héritées
    (`personne1`, `<champ>Personne1`) se lisent donc contre elle, et les
    deux fiches d'un même foyer rendent la même liste. C'est ce qui fait
    qu'un euro attribué reste attribué à la même personne quelle que soit la
    fiche par laquelle on entre.

    Un seul élément quand il n'y a pas de foyer (ou qu'un seul membre est
    visible) : il n'y a rien à ancrer, l'écran retombe sur les deux
    blocs d'état civil du bilan, qui restent le cas d'usage « marié, conjoint
    pas au CRM »."""
    return _resumer_membres(session, bilan_foyer.membres_porteur_en_tete(reference))


def _membres_du_foyer(
    session: SessionDep, reference: bilan_foyer.ReferenceBilan
) -> list[dict]:
    """Les mêmes membres que `_membres_du_bilan`, dans l'ordre du FOYER
    (`foyer.premier_membre_id`, puis ancienneté) : celui de l'écran, qui ne
    dépend pas du porteur du bilan. `membres_bilan` garde le porteur en tête,
    ordre d'interprétation des clés positionnelles : on ne le change pas."""
    return _resumer_membres(
        session,
        bilan_foyer.ordre_du_foyer(session, reference.foyer_id, reference.membres),
    )


def _resumer_membres(session: SessionDep, ordonnes: list[Personne]) -> list[dict]:
    donnees = {
        ligne.personne_id: ligne.donnees or {}
        for ligne in session.execute(
            sa.select(
                FichePatrimonialeModele.personne_id, FichePatrimonialeModele.donnees
            ).where(
                FichePatrimonialeModele.personne_id.in_(
                    [membre.id for membre in ordonnes]
                )
            )
        ).all()
    }
    return [
        {
            "personne_id": membre.id,
            "prenom": membre.prenom,
            "nom": membre.nom,
            "civilite": membre.civilite,
            "revenu_annuel": _revenu_annuel(donnees.get(membre.id)),
            "statut_pro": _statut_pro(donnees.get(membre.id))
            or _statut_pro_saisi_chez_le_conjoint(membre, ordonnes, donnees),
        }
        for membre in ordonnes
    ]


def _statut_pro_saisi_chez_le_conjoint(membre, membres, donnees: dict) -> str:
    """Repli du bilan imprimé (`donnees_bilan._completer_depuis_le_conjoint`) :
    sa ligne vide, le statut que l'autre membre a saisi À SON NOM dans
    l'onglet du conjoint (`personne2`, même prénom). Sans lui, l'écran
    perdait l'étiquette « Patrimoine professionnel » que le document gardait."""
    prenom = (membre.prenom or "").strip().casefold()
    for autre in membres:
        if autre.id == membre.id:
            continue
        saisi = (donnees.get(autre.id) or {}).get("personne2")
        if not isinstance(saisi, dict) or not prenom:
            continue
        if str(saisi.get("prenom") or "").strip().casefold() != prenom:
            continue
        valeur = saisi.get("statutPro")
        if isinstance(valeur, str) and valeur:
            return valeur
    return ""


def _resume_personne(personne: Personne) -> dict:
    return {
        # La fiche société retrouve son dirigeant et son
        # bloc de qualification par ces trois-là. Elle ne les stocke pas,
        # elle les LIT - une copie divergerait à la première correction.
        "id": personne.id,
        "nature": personne.nature,
        "statut": personne.statut,
        "dirigeant_id": personne.dirigeant_id,
        "societe_origine_id": personne.societe_origine_id,
        # Par lui le sélecteur de signataire sait qui signe déjà
        # après un rechargement, dirigeant compris.
        "signataire_id": personne.signataire_id,
        "nom": personne.nom,
        "prenom": personne.prenom,
        "civilite": personne.civilite,
        "telephone": personne.telephone,
        "email": personne.email,
        "adresse": personne.adresse,
        "ville": personne.ville,
        "code_postal": personne.code_postal,
        "profession": personne.profession,
        "entreprise": personne.entreprise,
        "titre_poste": personne.titre_poste,
        "notes_objectifs": personne.notes_objectifs,
        "date_naissance": personne.date_naissance,
        # Le sélecteur de conseiller de la fiche lit
        # l'affectation courante ici, ajout additif.
        "conseiller_id": personne.conseiller_id,
    }


def _identite_de_la_fiche(donnees: dict, champ: str) -> str | None:
    """`personne1.nom` ou `personne1.prenom` du bilan, epure de ses espaces.

    None si absent ou vide : une fiche muette n'efface jamais l'identite de
    la ligne CRM, meme regle que les autres miroirs.

    None AUSSI si le nom n'est pas rangeable tel quel
    (saut de ligne, plus de 120 caracteres) : `nom_epure` porte la meme regle
    que les alias de schema des portes controlees, et le meme regime que
    `coordonnee_epuree` juste en dessous - refuse la-bas, ignore ici, parce
    qu'un 422 sur l'autosave du bilan emporterait toute la fiche."""
    personne1 = donnees.get("personne1")
    valeur = personne1.get(champ) if isinstance(personne1, dict) else None
    return nom_epure(valeur)


# L'état civil du bilan qui descend sur la ligne CRM : (clé de `personne1`,
# colonne de `personne`). Sans lui, civilité et profession saisies au bilan
# restaient nulles au CRM, et l'employeur ne rejoignait pas l'entreprise que
# le lead portait. La colonne pré-remplit le bilan ; le bilan n'écrit que
# dans une colonne VIDE, jamais une correction (sinon l'aller-retour du
# pré-remplissage écraserait l'import).
_ETAT_CIVIL_VERS_LE_CRM: tuple[tuple[str, str], ...] = (
    ("civilite", "civilite"),
    ("profession", "profession"),
    ("employeur", "entreprise"),
)
_CIVILITES = ("M.", "Mme")


def _etat_civil_de_la_fiche(donnees: dict, champ: str) -> str | None:
    """`personne1.<champ>` du bilan, rangeable sur la colonne : une ligne,
    bornée (`nom_epure`) ; la civilité dans le vocabulaire de la fiche."""
    personne1 = donnees.get("personne1")
    valeur = nom_epure(personne1.get(champ) if isinstance(personne1, dict) else None)
    if champ == "civilite" and valeur not in _CIVILITES:
        return None
    return valeur


def _coordonnee_de_la_fiche(donnees: dict, champ: str) -> str | None:
    """`personne1.email` ou `personne1.telephone` du bilan, épurés par les
    MÊMES gardes que le canal public (`services/coordonnees.py` :
    format, refus des retours à la ligne, bornes). None
    si absent, vide ou inexploitable : la valeur ne se pose pas et ne
    répare pas la file, la fiche s'enregistre quand même sans erreur (le
    bilan garde sa saisie libre), et une fiche muette n'efface jamais la
    colonne (même règle que la date de naissance)."""
    personne1 = donnees.get("personne1")
    valeur = personne1.get(champ) if isinstance(personne1, dict) else None
    return coordonnee_epuree(champ, valeur)


# Les coordonnées du FOYER : (clé du bilan, colonne de `personne`).
#
# À la RACINE du document et pas sous `personne1`, contrairement à l'email
# et au téléphone : elles décrivent le domicile du foyer dans la fiche
# (carte « Coordonnées du foyer »), pas une personne. D'où une lecture à
# part plutôt qu'un paramètre de plus à `_coordonnee_de_la_fiche`, qui
# aurait laissé croire que ces champs vivent au même endroit.
#
# LES TROIS ENSEMBLE. Si seule l'adresse descendait, le portail client rouvrirait
# « Vérifiez vos coordonnées » avec email, téléphone et adresse préremplis
# et les deux cases ville / code postal VIDES, alors que le conseiller
# vient de les saisir au bilan. Le client retaperait ce qui est déjà
# connu, et c'est sa soumission qui finirait par remplir
# `personne.ville`. Une adresse sans sa ville n'est de toute façon pas une
# adresse : elle part telle quelle dans les documents réglementaires.
# Mêmes clés que `_REFLETS_BILAN` (`routers/depot`), qui fait le chemin
# inverse pour ces trois-là.
_COORDONNEES_DU_FOYER: tuple[tuple[str, str], ...] = (
    ("adresse", "adresse"),
    ("ville", "ville"),
    ("codePostal", "code_postal"),
)


def _coordonnee_du_foyer(donnees: dict, cle: str, colonne: str) -> str | None:
    """Une coordonnée du foyer dans le bilan, épurée par les MÊMES gardes
    que le canal public (bornes et refus des retours à la ligne).
    None si absente, vide ou inexploitable.

    La garde se choisit par la COLONNE et non par la clé du bilan : sous
    `codePostal`, `services/coordonnees` ne
    connaissait aucune forme et « ABCDE » descendait au CRM, quand le
    portail le refusait."""
    return coordonnee_epuree(colonne, donnees.get(cle))


# Marque de `_valeur_avant` : le bilan portait une saisie non vide, refusée
# par les gardes de `services/coordonnees`.
SAISIE_REFUSEE = object()


def _valeur_avant(brute: object, epuree: str | None) -> object:
    """Ce que le bilan portait avant l'écriture, pour `_pose_ou_corrige` :
    la valeur épurée, ou `SAISIE_REFUSEE` si une saisie non vide n'a pas
    passé les gardes."""
    if epuree is None and isinstance(brute, str) and brute.strip():
        return SAISIE_REFUSEE
    return epuree


def _pose_ou_corrige(
    colonne: str | None, avant: object, valeur: str
) -> bool:
    """Le miroir d'une coordonnée (téléphone, adresse, ville, code postal)
    descend-il sur la ligne CRM ?

    Oui sur une colonne VIDE (la règle d'origine). Oui aussi
    quand le conseiller CORRIGE une valeur que le bilan avait lui-même posée
    (sinon le bilan imprimé et la liste CRM donnent deux numéros et
    deux adresses au même client) : la colonne porte encore ce que le bilan
    portait avant, et la valeur change. Jamais quand la colonne porte autre
    chose : un autre canal (portail, import, OCR) a écrit entre-temps, et
    c'est lui qui est le plus frais.

    Oui enfin quand le bilan portait une saisie REFUSÉE (« 07 99 88 77 6x »
    puis « 07 12 12 12 12 » : sans ce cas, la correction ne redescendait
    jamais) : épurée, la valeur précédente valait None et
    plus rien ne se reconnaissait. Une saisie refusée, c'est le conseiller
    en train de taper CE champ dans CE bilan : la première valeur valide
    qui la suit est sa correction, pas une resoumission. `avant` vaut alors
    `SAISIE_REFUSEE`."""
    if not colonne:
        return True
    if avant is SAISIE_REFUSEE:
        return True
    return avant is not None and colonne == avant and valeur != avant


def _date_naissance_de_la_fiche(donnees: dict) -> date | None:
    """`personne1.dateNaissance` du bilan (texte libre, JJ/MM/AAAA côté
    front) parsée en date. None si absente, vide, illisible ou FUTURE
    (une naissance future est une faute de saisie,
    traitée comme illisible et jamais un 422 qui bloquerait toute la
    fiche) : on n'écrit que du sûr, et une fiche muette n'efface jamais la
    colonne.

    Le critère est celui de `services/date_naissance`, partagé avec les deux
    autres chemins qui écrivent cette colonne et avec la mention affichée
    sous le champ."""
    personne1 = donnees.get("personne1")
    valeur = personne1.get("dateNaissance") if isinstance(personne1, dict) else None
    return date_naissance_retenue(valeur)


def _refuser_si_perimee(
    corps: FichePatrimonialeCorps,
    porteur: uuid.UUID,
    horodatage: datetime | None,
) -> None:
    """Verrou optimiste du bilan.

    Le `PUT` remplace le document entier : un écran qui écrit sur une
    version qu'il n'a pas lue n'écrase pas des champs, il écrase un
    document. Sur un foyer c'est celui de quelqu'un d'autre, et le bilan
    du couple disparaissait sans une erreur (trois portes reproduites :
    `tests/test_bilan_foyer_perte.py`).

    DEUX choses composent la version, et il faut les deux :

    - l'horodatage : la ligne a été réécrite depuis la lecture (l'autre
      membre a saisi, une analyse de rendez-vous a écrit) ;
    - le porteur : la ligne de référence a CHANGÉ sans qu'aucune ligne ne
      soit réécrite. C'est ce que font un rattachement et un choix de
      bilan, et l'horodatage seul ne les voit pas.

    La version comparée est celle des lignes prises en `FOR UPDATE` par
    `ecrire_bilan` (porteur et horodatage le plus récent, le même calcul que
    la lecture) : appelé sous le verrou, ce garde ferme aussi les deux
    enregistrements qui se croisent dans la même seconde. Lue AVANT le
    verrou, la version laissait passer les deux : le second écrasait le
    premier, et les deux écrans disaient « Enregistré ».
    """
    if corps.bilan_personne_id == porteur and corps.updated_at == horodatage:
        return
    raise ErreurApi(
        "fiche_perimee",
        "La fiche a changé depuis son chargement. Rechargez-la avant "
        "d'enregistrer : en l'état, cet enregistrement écraserait le bilan "
        "du foyer.",
        409,
    )


def _appliquer_miroirs(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne: Personne,
    avant: dict,
    recu: dict,
) -> None:
    """Les miroirs du bilan vers la ligne CRM de `personne` (état civil,
    coordonnées, date de naissance, coordonnées du foyer), partagés par le
    `PUT` complet et la route étroite de l'état civil.

    `avant` : le bilan composé tel qu'il était AVANT l'écriture (lu sous le
    verrou d'`ecrire_bilan`) ; `recu` : ce que l'écran vient d'envoyer. Les
    règles de pose et de correction comparent l'un à l'autre. L'appelant
    décide si les miroirs s'appliquent (physique, écran d'identité) ; une
    adresse du cabinet saisie lève 422 avant tout commit."""
    # CE QUE LE BILAN PORTAIT AVANT CETTE ECRITURE (cas d'un email CORRIGE
    # dans le bilan, qui ne redescendait pas sur la ligne CRM du mail de
    # confirmation de RDV parce que la colonne n'etait plus vide). `avant`
    # est capturé par l'appelant avant
    # d'écrire : au miroir coordonnees plus bas, comparer la nouvelle valeur a CELLE-CI plutot
    # qu'a `personne.email` distingue une vraie correction du conseiller
    # (la valeur du bilan change) d'une simple resoumission de ce qu'il
    # portait deja (l'ecran rouvert, pas retouche) - sans rouvrir le trou
    # d'origine que la garde `not personne.email` fermait
    # (une valeur plus fraiche posee par un autre canal entre-temps).
    email_avant = _coordonnee_de_la_fiche(avant, "email")
    # Même capture pour le téléphone et les coordonnées du foyer : sans
    # elle, un numéro ou une adresse corrigés au bilan restaient anciens
    # au CRM.
    # Une saisie refusée se marque (`_valeur_avant`) :
    # sans elle, la correction qui la suit ne redescendait jamais.
    personne1_avant = avant.get("personne1")
    telephone_avant = _valeur_avant(
        personne1_avant.get("telephone")
        if isinstance(personne1_avant, dict) else None,
        _coordonnee_de_la_fiche(avant, "telephone"),
    )
    # Même capture pour la date de naissance : sans elle, une
    # correction faite au bilan ne redescendait jamais sur la colonne que
    # le criblage des gels compare au registre et que le rapport LCB-FT
    # imprime.
    date_naissance_avant = _valeur_avant(
        personne1_avant.get("dateNaissance")
        if isinstance(personne1_avant, dict) else None,
        _date_naissance_de_la_fiche(avant),
    )
    foyer_avant = {
        cle: _valeur_avant(
            avant.get(cle),
            _coordonnee_du_foyer(avant, cle, colonne),
        )
        for cle, colonne in _COORDONNEES_DU_FOYER
    }
    # Miroir : la date de naissance saisie dans le bilan est écrite sur
    # `personne` (source des anniversaires, du criblage des gels et du
    # rapport LCB-FT), seulement quand elle se parse. Elle POSE sur une
    # colonne vide et CORRIGE ce que le bilan avait lui-même posé, la règle
    # des coordonnées (`_pose_ou_corrige`) : le conseiller fait foi
    # sur ce qu'il retape. Une valeur posée par un
    # autre canal (PATCH lead, proposition OCR acceptée) reste
    # protégée tant que le bilan ne change pas la sienne. Une
    # correspondance au registre déjà posée ne disparaît pas pour autant :
    # elle se lève par un humain, avec son motif.
    date_naissance = _date_naissance_de_la_fiche(recu)
    # Une saisie illisible (`SAISIE_REFUSEE`), c'est le conseiller en
    # train de taper ce champ : la première date valide qui la suit est
    # sa correction (même règle que le téléphone).
    if date_naissance is not None and (
        personne.date_naissance is None
        or date_naissance_avant is SAISIE_REFUSEE
        or (
            date_naissance_avant is not None
            and personne.date_naissance == date_naissance_avant
            and date_naissance != date_naissance_avant
        )
    ):
        personne.date_naissance = date_naissance
    # Miroir coordonnées (un email ajouté au bilan doit redescendre sur la
    # ligne CRM qui sert aux envois) : le bilan pose sur une colonne vide,
    # il n'écrase jamais une valeur posée par un AUTRE canal entre-temps
    # (PATCH lead, proposition OCR acceptée). CORRIGER une valeur que le
    # bilan avait lui-même posée est un troisième cas (un email changé dans
    # le bilan doit atteindre le mail de confirmation de RDV, sans attendre
    # que la colonne CRM redevienne vide) : `email_bilan != email_avant` dit que
    # C'EST le conseiller qui vient de la changer ICI, pas une source
    # plus fraîche ailleurs - la comparaison porte sur ce que CE bilan
    # portait avant, jamais sur `personne.email`. Un email qui APPARAÎT
    # ou qui change répare en plus la file du RDV déjà planifié (rappel
    # de veille, relances) : sans email, rien n'avait pu être
    # programmé.
    email_bilan = _coordonnee_de_la_fiche(recu, "email")
    # Une adresse du cabinet n'est jamais celle d'un client (saisie sur une
    # fiche, elle attirerait les mails d'autres clients et leurs pièces).
    # SAISIE ICI : rien n'est commité,
    # la fiche entière se refuse et le conseiller lit le motif. DÉJÀ AU
    # BILAN (stock d'avant) : le miroir ne la pose pas, sans bloquer
    # l'enregistrement des autres champs.
    if (
        email_bilan
        and email_bilan != email_avant
        and est_une_adresse_du_cabinet(session, personne.cabinet_id, email_bilan)
    ):
        raise ErreurApi("email_adresse_du_cabinet", MESSAGE_REFUS, 422)
    if (
        email_bilan
        and (not personne.email or email_bilan != email_avant)
        and not est_une_adresse_du_cabinet(session, personne.cabinet_id, email_bilan)
    ):
        personne.email = email_bilan
        reparer_file_apres_email(session, personne, utilisateur.id)
    telephone_bilan = _coordonnee_de_la_fiche(recu, "telephone")
    if telephone_bilan and _pose_ou_corrige(
        personne.telephone, telephone_avant, telephone_bilan
    ):
        personne.telephone = telephone_bilan
    # Coordonnées du foyer : adresse, ville et code postal. Le bilan POSE
    # sur une colonne vide et n'écrase jamais ce qu'un autre canal a posé :
    # le portail public écrit les mêmes colonnes, et là c'est le client qui
    # fait foi. Il CORRIGE ce qu'il avait lui-même posé (`_pose_ou_corrige`).
    for cle, colonne in _COORDONNEES_DU_FOYER:
        valeur = _coordonnee_du_foyer(recu, cle, colonne)
        if valeur and _pose_ou_corrige(
            getattr(personne, colonne), foyer_avant[cle], valeur
        ):
            setattr(personne, colonne, valeur)
    # POSE SEULEMENT, jamais de correction : la
    # colonne pré-remplit le bilan, qui l'enregistre telle quelle ; la
    # règle de correction des coordonnées (`_pose_ou_corrige`) y verrait
    # ensuite une valeur « posée par le bilan » et écraserait l'import.
    for cle, colonne in _ETAT_CIVIL_VERS_LE_CRM:
        valeur = _etat_civil_de_la_fiche(recu, cle)
        if valeur and not getattr(personne, colonne):
            setattr(personne, colonne, valeur)
    # Nom et prenom (sans ce miroir, corriger le prenom sur la fiche
    # laissait le pipe afficher l'ancien). SEULE EXCEPTION
    # a la regle « le bilan pose, il n'ecrase jamais » : ici il ECRASE, parce
    # que la fiche est l'endroit ou le conseiller corrige une identite, et
    # qu'une identite fausse qui survit a sa correction se retrouve sur un
    # bulletin de souscription. Les autres colonnes se posent une fois et
    # viennent d'ailleurs (import, portail, OCR) ; celle-ci se relit et se
    # retape.
    #
    # Les autres prenoms (`autresPrenoms`) ne descendent PAS : `personne.prenom`
    # est le prenom d'usage, celui des listes et de la recherche. Les prenoms
    # d'etat civil restent au bilan, ils ne servent qu'aux documents.
    for champ in ("nom", "prenom"):
        valeur = _identite_de_la_fiche(recu, champ)
        if valeur and valeur != getattr(personne, champ):
            setattr(personne, champ, valeur)


@router.put(
    "/personnes/{personne_id}/fiche-patrimoniale", response_model=FichePatrimoniale
)
def enregistrer_fiche_patrimoniale(
    personne_id: uuid.UUID,
    corps: FichePatrimonialeCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    taille = len(json.dumps(corps.donnees, ensure_ascii=False).encode("utf-8"))
    if taille > TAILLE_MAX_OCTETS:
        raise ErreurApi(
            "champs_invalides",
            "Fiche patrimoniale trop volumineuse.",
            422,
            {"donnees": f"{taille} octets, {TAILLE_MAX_OCTETS} max"},
        )
    reference = bilan_foyer.resoudre(session, utilisateur, personne)
    # Le chemin d'écriture unique : ce routeur l'emprunte comme tout
    # le monde, il ne le double pas. `materialiser` dit ce qu'un
    # enregistrement de fiche a de particulier face à une écriture machine :
    # la ligne existe après, même vide, et les deux lignes concernées sont
    # réécrites même à contenu identique. Le verrou optimiste se lève SOUS le
    # `FOR UPDATE` et AVANT toute création de ligne : un écran périmé ne
    # laisse derrière lui ni écrasement ni ligne de bilan vide.
    with bilan_foyer.ecrire_bilan(
        session,
        utilisateur,
        personne,
        materialiser=True,
        verifier_version=lambda porteur, horodatage: _refuser_si_perimee(
            corps, porteur, horodatage
        ),
    ) as ecriture:
        # CE QUE LE BILAN PORTAIT AVANT CETTE ÉCRITURE, capturé avant le
        # `.clear()` : les miroirs comparent la saisie reçue à celle-ci
        # (`_appliquer_miroirs`). Copie de surface : `clear` et `update`
        # remplacent les clés sans muter leurs valeurs.
        avant = dict(ecriture.donnees)
        ecriture.donnees.clear()
        # Un lien de détention vers une société retirée ne s'écrit pas
        # (services/societes_fiche.py) : l'écran le nettoie, l'API aussi.
        # Une ligne de trésorerie ou de dette sans rien de saisi non plus :
        # c'est là que les grilles des anciennes fiches se reprennent. Une
        # ligne d'objectif sans rien de saisi non plus : même règle, même
        # raison, le bouton « + » pose une ligne vide que l'écran garde le
        # temps qu'on la remplisse.
        ecriture.donnees.update(
            bilan_foyer.epurer_objectifs_vides(
                epurer_lignes_vides(nettoyer_detentions(corps.donnees))
            )
        )
    fiche = ecriture.ligne_propre
    fiche_reference = ecriture.ligne_reference
    # LES MIROIRS NE VALENT QUE POUR UNE PHYSIQUE (sinon une écriture sur la
    # fiche d'une société peut changer le nom de la société sans qu'on l'ait
    # demandé).
    #
    # LA CHAÎNE ENTIÈRE COMPTE. Une écriture automatique peut poser un
    # bilan de PERSONNE dans la fiche visée, `personne1.nom` compris. Sur
    # une morale, l'enregistrement automatique de la fiche société
    # repassait ensuite ici, et le miroir
    # d'identité - le SEUL qui écrase - recopiait ce nom d'humain sur
    # `personne.nom`, c'est-à-dire sur la RAISON SOCIALE. La société changeait
    # de nom toute seule, partout où elle est listée, et rien à l'écran ne
    # permettait de la renommer.
    #
    # Une morale n'a ni état civil, ni foyer, ni coordonnées personnelles :
    # `personne1` n'existe pas dans `DonneesSociete`, et aucun de ces huit
    # miroirs (ville et code postal compris) n'a de sens pour
    # elle. Sa raison sociale, son email et son téléphone se corrigent sur SA
    # fiche (bloc 03) et par le PATCH de la base client, jamais par ricochet
    # d'un bilan de particulier.
    #
    # ET SEULEMENT DEPUIS UN ÉCRAN QUI MONTRE L'IDENTITÉ
    # (`corps.miroirs_identite`). La fiche société écrit le document
    # du DIRIGEANT pour ses exercices sans jamais montrer son état
    # civil : sans ce garde, une frappe sur un chiffre d'affaires réappliquait
    # un `personne1` lu dix minutes plus tôt et annulait une correction de nom
    # faite ailleurs entre-temps. Le verrou optimiste ne voit pas ce cas : il
    # protège le document, pas la ligne CRM.
    if personne.nature != "morale" and corps.miroirs_identite:
        _appliquer_miroirs(session, utilisateur, personne, avant, corps.donnees)
    session.commit()
    session.refresh(fiche)
    if fiche_reference is not fiche:
        session.refresh(fiche_reference)
    # Ce qui est rendu est ce qui sera relu : la même composition que le GET,
    # pas l'écho de ce qui a été envoyé. Un membre qui écrit ses clés
    # personnelles voit revenir les clés communes de la référence, y compris
    # celles qu'il n'a pas envoyées.
    donnees = (
        fiche.donnees
        if fiche_reference is fiche
        else bilan_foyer.composer(fiche.donnees, fiche_reference.donnees)
    )
    return {
        "donnees": donnees,
        "personne": _resume_personne(personne),
        "updated_at": _plus_recent(fiche, fiche_reference),
        **_etat_bilan(session, personne_id, reference, fiche.donnees),
        # La personne vient d'être lue sous la garde d'écriture
        # (`personne_du_perimetre` en périmètre d'écriture) : écrivable.
        "peut_ecrire": True,
    }


class EtatCivilMembreCorps(BaseModel):
    """L'état civil d'UN membre (`personne1` de sa ligne) et la version de
    sa ligne propre lue par `?propre=true` (nulle : jamais écrite)."""

    personne1: dict[str, Any]
    updated_at: datetime | None


class EtatCivilMembre(BaseModel):
    personne1: dict[str, Any]
    # Nul seulement si rien n'a été écrit sur un membre sans ligne
    # (`personne1` vide) : il n'y a pas de version à rendre.
    updated_at: datetime | None

    @field_serializer("updated_at")
    def _serialiser_updated_at(self, valeur: datetime | None) -> str | None:
        return iso_z(valeur)


@router.put(
    "/personnes/{personne_id}/fiche-patrimoniale/etat-civil",
    response_model=EtatCivilMembre,
)
def enregistrer_etat_civil_du_membre(
    personne_id: uuid.UUID,
    corps: EtatCivilMembreCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """L'état civil d'un membre écrit sur SA ligne seule.

    L'écran du foyer est chargé sur le porteur du bilan, et l'état civil de
    l'autre membre s'y saisit aussi : le `PUT` complet l'écrirait sur la
    ligne du porteur. Ici seul `personne1` change, une clé personnelle :
    `ecrire_bilan` sans `materialiser` ne réécrit pas la ligne de référence,
    dont le contenu commun est identique.

    Le verrou optimiste ne regarde que la ligne PROPRE, sous le `FOR UPDATE`
    d'`ecrire_bilan` : l'autosave du porteur ne périme pas l'état civil du
    conjoint, ni l'inverse. Pas de `verifier_version`, qui prend la plus
    récente des deux lignes."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if personne.nature == "morale":
        raise ErreurApi("personne_morale", MESSAGE_MORALE, 422)
    taille = len(json.dumps(corps.personne1, ensure_ascii=False).encode("utf-8"))
    if taille > TAILLE_MAX_OCTETS:
        raise ErreurApi(
            "champs_invalides",
            "État civil trop volumineux.",
            422,
            {"personne1": f"{taille} octets, {TAILLE_MAX_OCTETS} max"},
        )
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        propre = ecriture.ligne_propre
        if (propre.updated_at if propre is not None else None) != corps.updated_at:
            raise ErreurApi(
                "fiche_perimee",
                "L'état civil a changé depuis son chargement. Rechargez la "
                "fiche avant d'enregistrer : en l'état, cet enregistrement "
                "écraserait une autre saisie.",
                409,
            )
        avant = dict(ecriture.donnees)
        ecriture.donnees["personne1"] = corps.personne1
    # Seul `personne1` est passé : les coordonnées du foyer, communes, ne
    # descendent pas par cette route.
    _appliquer_miroirs(
        session, utilisateur, personne, avant, {"personne1": corps.personne1}
    )
    session.commit()
    fiche = ecriture.ligne_propre
    if fiche is not None:
        session.refresh(fiche)
    donnees = fiche.donnees if fiche is not None else {}
    return {
        "personne1": donnees.get("personne1") or {},
        "updated_at": fiche.updated_at if fiche is not None else None,
    }


@router.get("/personnes/{personne_id}/parcours-vente")
def lire_parcours_de_vente(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """L'étape du parcours de vente (prospect,
    R0, R1) et la date du prochain rendez-vous, pour le petit
    badge à côté du nom. L'opportunité en cours prime ; sans elle, la dernière."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    opportunite = session.scalars(
        sa.select(Opportunite)
        .where(Opportunite.personne_id == personne.id)
        .order_by(
            (Opportunite.statut == "en_cours").desc(), Opportunite.created_at.desc()
        )
        .limit(1)
    ).first()
    return {
        "etape": opportunite.etape if opportunite else None,
        "statut": personne.statut,
        "date_prochain_rdv": (
            opportunite.date_prochain_rdv.isoformat()
            if opportunite and opportunite.date_prochain_rdv else None
        ),
    }


# Une ligne d'audit pèse quelques kilo-octets : au-delà, ce n'est pas une saisie.
TAILLE_MAX_CHAMPS_SOCIETE = 50_000
# Les quatre exercices d'une ligne d'audit (`exercicesDe` côté écran).
EXERCICES_PAR_SOCIETE = 4


class ChampsSocieteCorps(BaseModel):
    """Les champs de la société à écrire, et eux seuls.

    `exercices` ne voyage pas en tableau entier : seulement les cases
    modifiées, par rang (`{"0": {"chiffreAffaires": "200 000"}}`). Un tableau
    lu dix minutes plus tôt effacerait sinon un exercice corrigé entre-temps
    sur le bilan société.
    """

    champs: dict[str, str | dict[str, dict[str, str]]]


@router.patch("/personnes/{societe_id}/audit-societe")
def ecrire_audit_societe(
    societe_id: uuid.UUID,
    corps: ChampsSocieteCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """Écrit à la source les champs d'une société rattachée.

    Une société rattachée à la fiche d'un client se relit, à chaque lecture,
    sur la ligne d'audit de son dirigeant (`societes_rattachees_a_jour`). Une
    saisie faite sur la fiche du client était donc écrasée à la relecture, et
    l'écran ne montrait plus aucun champ. Cette route écrit sur la ligne
    d'audit elle-même : la valeur se lit partout, bilan société compris.

    **Champ par champ, case par case pour les exercices, sans verrou de
    version** : renvoyer la ligne entière écraserait une correction faite
    entre-temps depuis le bilan société.

    - 404 : société ou dirigeant hors du périmètre d'écriture.
    - 409 `societe_sans_audit` : la société n'est pas née d'une ligne d'audit,
      ou le bilan de son dirigeant est porté par un membre du foyer qu'on ne
      peut pas écrire.
    - 422 `champs_invalides` : un champ qui n'appartient pas à la société
      (rôle, détention, mandat, remontées : propres à chaque détenteur), une
      forme invalide, ou un corps démesuré.
    """
    hors = sorted(set(corps.champs) - set(bilan_foyer.CLES_SOCIETE_RELUES))
    exercices = corps.champs.get("exercices")
    mal_formes = [
        cle for cle, valeur in corps.champs.items()
        if (cle == "exercices") != isinstance(valeur, dict)
    ]
    rangs_hors = [
        rang for rang in (exercices or {})
        if not (rang.isdigit() and int(rang) < EXERCICES_PAR_SOCIETE)
    ] if isinstance(exercices, dict) else []
    taille = len(json.dumps(corps.champs, ensure_ascii=False).encode("utf-8"))
    if hors or mal_formes or rangs_hors or not corps.champs or taille > TAILLE_MAX_CHAMPS_SOCIETE:
        raise ErreurApi(
            "champs_invalides",
            "Seuls les champs de la société s'écrivent à la source.",
            422,
            {
                **{cle: "propre au détenteur" for cle in hors},
                **{cle: "forme invalide" for cle in mal_formes},
                **({"exercices": "rang hors des quatre exercices"} if rangs_hors else {}),
            },
        )
    societe = personne_du_perimetre(session, utilisateur, societe_id)
    if (
        societe.nature != "morale"
        or not societe.dirigeant_id
        or not societe.societe_origine_id
    ):
        raise ErreurApi(
            "societe_sans_audit",
            "Cette société n'a pas de ligne d'audit : ses champs se saisissent "
            "sur son bilan société.",
            409,
        )
    dirigeant = personne_du_perimetre(session, utilisateur, societe.dirigeant_id)
    # La lecture résout le foyer sans périmètre (`societes_rattachees_a_jour`) :
    # l'écriture doit viser le même bilan, sinon elle tombe sur une copie que
    # personne ne relit.
    porteur_lu = bilan_foyer.resoudre(session, None, dirigeant).personne_id
    with bilan_foyer.ecrire_bilan(session, utilisateur, dirigeant) as ecriture:
        if ecriture.reference.personne_id != porteur_lu:
            raise ErreurApi(
                "societe_sans_audit",
                "Le bilan du dirigeant de cette société est porté par un membre "
                "de son foyer que vous ne pouvez pas modifier.",
                409,
            )
        ligne = next(
            (
                l for l in ecriture.donnees.get("societes") or []
                if isinstance(l, dict) and l.get("id") == societe.societe_origine_id
            ),
            None,
        )
        if ligne is None:
            raise ErreurApi(
                "societe_sans_audit",
                "La ligne d'audit de cette société a été retirée de la fiche "
                "de son dirigeant.",
                409,
            )
        for cle, valeur in corps.champs.items():
            if cle == "exercices" and isinstance(valeur, dict):
                ligne["exercices"] = _exercices_completes(ligne.get("exercices"), valeur)
            else:
                ligne[cle] = valeur
        ecrite = {cle: ligne.get(cle) for cle in corps.champs}
    session.commit()
    return {"dirigeant_id": str(dirigeant.id), "champs": ecrite}


def _exercices_completes(
    existants: Any, cases: dict[str, dict[str, str]]
) -> list[dict[str, Any]]:
    """Les exercices de la source, les seules cases saisies remplacées."""
    exercices = [
        dict(e) if isinstance(e, dict) else {}
        for e in (existants if isinstance(existants, list) else [])
    ]
    while len(exercices) < EXERCICES_PAR_SOCIETE:
        exercices.append({})
    for rang, valeurs in cases.items():
        exercices[int(rang)].update(valeurs)
    return exercices
