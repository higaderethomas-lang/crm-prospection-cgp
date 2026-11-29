"""Ecrans Prospects et Pipe : liste, kanban, promotion, changement d'étape,
rendez-vous, pause, perte, signature."""

import uuid
from datetime import date, datetime, time, timezone
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Query, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as SessionSql, aliased
from sqlalchemy.sql import Select

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import AppelLead, Interaction, Potentiel, RendezVous
from app.models.conformite_etapes import DerogationConformite
from app.models.crm import Opportunite, Personne
from app.models.organisation import Utilisateur
from app.pagination import (
    PaginationDep,
    appliquer_pagination,
    appliquer_recherche_par_mots,
    appliquer_tri,
    compter,
    enveloppe_paginee,
)
from app.schemas.profil_client import profil_de
from app.schemas.prospects import (
    ORDRE_DES_ETAPES,
    CorpsChangementEtape,
    CorpsCommentaireRendezVous,
    CorpsReportRdv,
    CorpsCreationProspect,
    CorpsEntreeDansLePipe,
    CorpsNoShow,
    CorpsPause,
    CorpsPerte,
    CorpsPromotion,
    CorpsReassignationConseiller,
    CorpsSignature,
    Kanban,
    ReassignationConseillerReponse,
    ElementProspect,
    ElementRendezVous,
    Etape,
    ListeProspects,
    ListeRendezVous,
)
from app.services import agenda_opportunite, bilan_foyer, horloge, sortie_pipe
from app.services import lcbft_controle
from app.services.adresses_du_cabinet import refuser_une_adresse_du_cabinet
from app.services.emails_programmes import (
    annuler_mails_en_attente,
    programmer_mails_avancee,
    reprogrammer_rappel_apres_report,
)
from app.services.appels_lead import enregistrer_appel, verifier_non_bloque
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris, maintenant_paris
from app.services.potentiels import (
    CHAMPS_MONTANTS,
    agregats_par_personnes,
    ecrire_estimation,
    somme_potentiel,
)
from app.services.personnes import (
    CONSEILLER_NOM,
    valider_conseiller_pour_personne,
    nom_affichage_py,
    appliquer_filtres_equipe,
    appliquer_periode,
    colonne_peut_ecrire,
    joindre_conseiller,
    resoudre_cabinet,
    personne_du_perimetre,
    restreindre_au_perimetre,
    verifier_conseiller_visible,
    verifier_filtres_equipe,
    valider_periode,
)

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

# Le rendez-vous créé porte le type de l'étape visée.
TYPE_RENDEZ_VOUS_PAR_ETAPE = {
    "r_moins_1": "presentation",
    "r0": "bilan_patrimonial",
    "r1": "strategie",
    "r2": "allocation",
    "r_sign": "signature",
}

# Un rendez-vous hors pipe (appel, autre) est un objet À PART, il n'entre
# JAMAIS dans la logique du pipe. Le badge rdv_manque, le report, le no-show
# et la réactivation ne lisent que ces types-là : sans ce filtre, un appel
# consigné après coup devenait "le dernier rendez-vous" et absorbait ou
# masquait les gestes du pipe (appel reporté à la place du vrai RDV, 409
# pas_de_rdv à tort, badge lapin effacé, rappel reprogrammé sur un appel).
TYPES_RDV_PIPE = tuple(TYPE_RENDEZ_VOUS_PAR_ETAPE.values())

# Le code court, celui que le pipe et le kanban affichent déjà. Lu aussi par le
# journal et par le nom d'un rendez-vous reporté (« R1 bis »).
CODE_COURT_ETAPE = {
    "r_moins_1": "R-1",
    "r0": "R0",
    "r1": "R1",
    "r2": "R2",
    "r_sign": "Rsign",
}

# LE RENDEZ-VOUS REPORTÉ PORTE SON RANG : R1 reporté devient « R1 bis »,
# reporté encore « R1 ter ».
# raccourci: au-delà de « decies » (dix reports du même rendez-vous), le nom
# garde « decies ». Plafond : un cas jamais vu. Upgrade : un rang chiffré.
SUFFIXES_DE_REPORT = (
    "bis", "ter", "quater", "quinquies", "sexies", "septies", "octies",
    "nonies", "decies",
)

# Le téléphone est cherché aussi : mêmes champs que la liste des leads, une
# même barre ne cherche pas autre chose selon l'onglet.
CHAMPS_RECHERCHE = [Personne.nom, Personne.prenom, Personne.email, Personne.telephone]

# "Dernier rendez-vous de l'opportunité", ordre unique partagé par le badge
# `rdv_manque` et `_dernier_rdv_planifie` : les deux doivent toujours
# désigner la MÊME ligne, sinon le no-show marque un rendez-vous que le badge
# n'est pas en train de lire.
#
# `created_at` reste la clé principale (c'est bien la dernière ligne écrite de
# l'historique). Le départage porte sur `date_prevue` : `id` vaut
# `gen_random_uuid()`, il n'est pas monotone et ne départage donc rien - à
# `created_at` égal (deux lignes écrites dans la même transaction), le
# "dernier" était tiré au hasard. `id` reste en dernier recours pour que
# l'ordre soit total.
#
# Rang de statut : à `created_at` ET `date_prevue` égaux, cas atteint dès
# qu'une avancée crée sa ligne honorée et sa ligne planifiée dans la même
# transaction pour un rendez-vous fixé au jour même, la ligne planifiée est
# toujours la plus récente : elle est créée en dernier.
_RANG_PLANIFIE = sa.case((RendezVous.statut == "planifie", 1), else_=0)

ORDRE_DERNIER_RDV = (
    RendezVous.created_at.desc(),
    RendezVous.date_prevue.desc(),
    _RANG_PLANIFIE.desc(),
    RendezVous.id.desc(),
)


# Les trois façons de quitter le pipe. La signature (après Rsign) en est une :
# le dossier n'est plus travaillé, il reste dans la liste, filtre « signés ».
STATUTS_DE_SORTIE = ("perdue", "en_pause", "signee")


def _champ_derniere_sortie(champ: str) -> Any:
    """Champ de la dernière opportunité SORTIE du pipe de la personne, en
    sous-requête corrélée : la même ligne que celle que la réactivation
    remettrait dans le pipe (`updated_at` puis `id` décroissants).
    Alias obligatoire : `opportunite` est déjà dans la requête externe,
    jointe sur `en_cours`."""
    sortie = aliased(Opportunite)
    return (
        sa.select(getattr(sortie, champ))
        .where(
            sortie.personne_id == Personne.id,
            # Les sorties du pipe (perte, pause, signature) lues d'un seul
            # endroit : c'est la dernière qui décrit l'état courant. Un
            # prospect perdu puis repris puis mis en pause est en pause, pas
            # perdu.
            sortie.statut.in_(STATUTS_DE_SORTIE),
        )
        .order_by(sortie.updated_at.desc(), sortie.id.desc())
        .limit(1)
        .correlate(Personne)
        .scalar_subquery()
    )


def _statut_opportunite() -> Any:
    """L'état de pipe de la personne, tel que la liste l'expose.

    « Perdu » ne se DÉDUIT pas de l'absence d'opportunité `en_cours` : le
    conjoint créé depuis un foyer, qui n'a aucune opportunité du tout, tomberait
    dans les perdus. Une personne sans opportunité n'est pas perdue, elle n'a
    pas encore d'affaire. L'état est donc lu, jamais déduit : `en_cours` quand
    l'opportunité du pipe existe, sinon le statut de la dernière sortie,
    `null` quand la personne n'a jamais eu d'opportunité."""
    return sa.case(
        # `Opportunite` est jointe sur `statut = 'en_cours'` : sa présence VAUT
        # l'état, on relit la colonne plutôt qu'un littéral pour rester dans le
        # même type énuméré des deux côtés du CASE.
        (Opportunite.id.is_not(None), Opportunite.statut),
        else_=_champ_derniere_sortie("statut"),
    )


def _entree_dans_le_pipe() -> Any:
    """Le jour où le dossier est entré dans le pipe (la période de « CRM &
    prospection » lit les prospects par leur entrée dans le pipe, pas par la
    création de la fiche, souvent un lead bien plus ancien). L'opportunité
    `en_cours` quand elle existe, sinon la dernière sortie, la même que
    `_statut_opportunite` relit. Une réactivation remet la même ligne dans le
    pipe : son entrée reste la première.
    Nulle pour une personne jamais entrée dans le pipe : une période choisie
    l'écarte, « Tout » la garde."""
    return sa.case(
        (Opportunite.id.is_not(None), Opportunite.created_at),
        else_=_champ_derniere_sortie("created_at"),
    )


def _requete_prospects() -> Select:
    """Squelette commun à la liste et au kanban : la personne, son opportunité
    `en_cours` si elle en a une (jointure externe : un prospect perdu reste
    dans la liste, sans étape) et le nom dénormalisé de son conseiller."""
    # Le badge "RDV manqué" tient au dernier rendez-vous de
    # l'opportunité. Un lapin sans remplaçant planifié = statut non_honore en
    # tête d'historique ; la replanification écrit une ligne planifiée
    # plus récente et le badge retombe.
    dernier_statut_rdv = (
        sa.select(RendezVous.statut)
        .where(
            RendezVous.opportunite_id == Opportunite.id,
            # Types du pipe seulement : un rendez-vous libre ne
            # requalifie jamais le badge (cf. TYPES_RDV_PIPE).
            RendezVous.type.in_(TYPES_RDV_PIPE),
        )
        .order_by(*ORDRE_DERNIER_RDV)
        .limit(1)
        .correlate(Opportunite)
        .scalar_subquery()
    )
    # La carte kanban marque les opportunités passées en force. La
    # traçabilité doit se voir, pas seulement s'archiver.
    derogation_existe = (
        sa.select(DerogationConformite.id)
        .where(DerogationConformite.opportunite_id == Opportunite.id)
        .correlate(Opportunite)
        .exists()
    )
    requete = (
        sa.select(
            Personne,
            Opportunite.id.label("opportunite_id"),
            Opportunite.etape.label("etape"),
            Opportunite.date_prochain_rdv.label("date_prochain_rdv"),
            Opportunite.heure_prochain_rdv.label("heure_prochain_rdv"),
            sa.func.coalesce(dernier_statut_rdv == "non_honore", False).label(
                "rdv_manque"
            ),
            _statut_opportunite().label("statut_opportunite"),
            # La perte des seules lignes perdues
            # (sans opportunité en cours). Sans le CASE, un prospect réattaqué
            # après une vieille perte l'exposerait encore.
            sa.case(
                (Opportunite.id.is_(None), _champ_derniere_sortie("issue_perte"))
            ).label("issue_perte"),
            sa.case(
                (Opportunite.id.is_(None), _champ_derniere_sortie("commentaire_perte"))
            ).label("commentaire_perte"),
            # La date de reprise, portée par la sortie en pause.
            sa.case(
                (Opportunite.id.is_(None), _champ_derniere_sortie("date_relance"))
            ).label("date_relance"),
            derogation_existe.label("derogation_conformite"),
            CONSEILLER_NOM,
        )
        .outerjoin(
            Opportunite,
            sa.and_(
                Opportunite.personne_id == Personne.id,
                Opportunite.statut == "en_cours",
            ),
        )
    )
    requete = requete.where(Personne.statut == "prospect")
    return joindre_conseiller(requete)


def _element(
    ligne: Any,
    agregats: dict[uuid.UUID, dict[str, Any]],
    objectifs: dict[uuid.UUID, list[str]],
    foyers: dict[uuid.UUID, list[dict[str, str | None]]] | None = None,
) -> dict[str, Any]:
    personne = ligne.Personne
    return {
        "id": personne.id,
        "civilite": personne.civilite,
        "nom": personne.nom,
        "prenom": personne.prenom,
        "nature": personne.nature,
        "statut": personne.statut,
        "telephone": personne.telephone,
        "email": personne.email,
        "conseiller_id": personne.conseiller_id,
        "conseiller_nom": ligne.conseiller_nom,
        "etape": ligne.etape,
        "date_prochain_rdv": ligne.date_prochain_rdv,
        "heure_prochain_rdv": ligne.heure_prochain_rdv,
        "opportunite_id": ligne.opportunite_id,
        "potentiel": agregats[personne.id],
        "statut_opportunite": ligne.statut_opportunite,
        "profil": profil_de(personne, objectifs.get(personne.id, [])),
        "photo_url": personne.photo_url,
        "rdv_manque": ligne.rdv_manque,
        "issue_perte": ligne.issue_perte,
        "commentaire_perte": ligne.commentaire_perte,
        "date_relance": ligne.date_relance,
        "derogation_conformite": ligne.derogation_conformite,
        # Servi par la liste et le kanban (`colonne_peut_ecrire`) ; absent de
        # la relecture d'une mutation, que la garde a laissée passer.
        "peut_ecrire": ligne._mapping.get("peut_ecrire", True),
        # Le foyer nommé comme sur la fiche.
        "membres_foyer": (foyers or {}).get(personne.id, []),
        "created_at": personne.created_at,
        "updated_at": personne.updated_at,
    }


def _lire_element(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> dict[str, Any]:
    """Réponse des mutations : la même forme que la liste, relue après écriture."""
    requete = restreindre_au_perimetre(
        session,
        _requete_prospects().where(Personne.id == personne_id),
        utilisateur,
    )
    ligne = session.execute(requete).one_or_none()
    if ligne is None:
        raise introuvable("Prospect introuvable.")
    return _element(
        ligne,
        agregats_par_personnes(session, [personne_id]),
        bilan_foyer.objectifs_par_personne(session, utilisateur, [ligne.Personne]),
        bilan_foyer.membres_foyer_par_personne(session, utilisateur, [ligne.Personne]),
    )


def _opportunite_en_cours(session: SessionSql, personne_id: uuid.UUID) -> Opportunite:
    opportunite = session.execute(
        sa.select(Opportunite).where(
            Opportunite.personne_id == personne_id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()
    if opportunite is None:
        raise ErreurApi(
            "pas_de_pipe",
            "Cette personne n'a pas d'opportunité en cours.",
            409,
        )
    return opportunite


def _dernier_rdv_planifie(
    session: SessionSql, opportunite_id: uuid.UUID
) -> RendezVous | None:
    """La DERNIÈRE ligne DU PIPE de l'historique, seulement si elle est
    planifiée. Les rendez-vous libres sont hors jeu : un appel
    consigné après coup ne doit ni absorber un report ni masquer le RDV à
    marquer manqué (cf. TYPES_RDV_PIPE).
    Jamais un filtre sur statut=planifie : un recul peut laisser une
    ligne planifiée d'une étape déjà quittée (l'avancée, elle, l'honore) ;
    un no-show ou un report qui la retrouverait requalifierait l'historique."""
    dernier = session.execute(
        sa.select(RendezVous)
        .where(
            RendezVous.opportunite_id == opportunite_id,
            RendezVous.type.in_(TYPES_RDV_PIPE),
        )
        .order_by(*ORDRE_DERNIER_RDV)
        .limit(1)
    ).scalar_one_or_none()
    if dernier is None or dernier.statut != "planifie":
        return None
    return dernier


def _creer_rendez_vous(
    session: SessionSql,
    opportunite_id: uuid.UUID,
    etape: str,
    date_rdv: date,
    heure_rdv: time | None,
    auteur_id: uuid.UUID,
) -> RendezVous:
    """Renvoie la ligne créée : le recul y pose son motif. Les autres
    appelants ignorent le retour. `auteur_id` : qui planifie, lu par le
    journal."""
    rdv = RendezVous(
        opportunite_id=opportunite_id,
        type=TYPE_RENDEZ_VOUS_PAR_ETAPE[etape],
        date_prevue=date_rdv,
        heure_prevue=heure_rdv,
        statut="planifie",
        auteur_id=auteur_id,
    )
    session.add(rdv)
    return rdv


def _rendez_vous_a_honorer(
    session: SessionSql, opportunite_id: uuid.UUID, etape: str
) -> RendezVous | None:
    """La ligne à marquer honorée pour l'étape quittée : la plus récente du
    type porté par cette étape, et seulement si elle est encore `planifie`.
    Le type est la seule trace de l'étape sur un rendez-vous (la table n'en
    porte pas), et `TYPE_RENDEZ_VOUS_PAR_ETAPE` est bijectif.

    Un lapin (`non_honore`) ou un report ne sont jamais recouverts :
    l'historique garde l'événement, et le rendez-vous qui a fini par avoir
    lieu reçoit sa propre ligne."""
    dernier = session.execute(
        sa.select(RendezVous)
        .where(
            RendezVous.opportunite_id == opportunite_id,
            RendezVous.type == TYPE_RENDEZ_VOUS_PAR_ETAPE[etape],
        )
        .order_by(*ORDRE_DERNIER_RDV)
        .limit(1)
    ).scalar_one_or_none()
    if dernier is None or dernier.statut != "planifie":
        return None
    return dernier


def _annuler_relance(session: SessionSql, opportunite: Opportunite) -> None:
    """Referme la relance d'agenda posée par la mise en pause : le
    prospect est repris, l'appel du 15 novembre n'a plus lieu d'être.

    Sans cela, la reprise effaçait `date_relance` et laissait la ligne
    `planifie`. Elle restait dans la fiche et ressortait dans l'agenda à la
    pause suivante, qui remettait l'opportunité `en_pause` et faisait donc
    resservir toutes ses relances planifiées. La pause libère déjà ses
    réservations et annule ses mails en attente : sa troisième trace se
    referme au même titre.

    REPÈRE : la relance est l'appel daté du jour que la pause a posé des deux
    côtés (`opportunite.date_relance` et `rendez_vous.date_prevue`). Le type
    seul ne suffit pas, un appel consigné depuis la fiche le porte
    aussi ; la date est le seul lien que la pause ait laissé entre les deux
    lignes, d'où l'appel AVANT l'effacement de `date_relance`.

    JAMAIS un filtre `statut = planifie` dans la requête, même doctrine que
    `_dernier_rdv_planifie` : une relance déjà honorée, manquée ou reportée
    est un fait constaté, elle ne se réécrit pas, et une ligne plus ancienne
    ne doit pas prendre sa place. Une relance encore `planifie` dont la date
    est passée se referme quand même : personne n'a constaté qu'elle avait eu
    lieu, et elle n'aura pas lieu comme prévu."""
    if opportunite.date_relance is None:
        return
    relance = session.execute(
        sa.select(RendezVous)
        .where(
            RendezVous.opportunite_id == opportunite.id,
            RendezVous.type == "appel",
            RendezVous.date_prevue == opportunite.date_relance,
        )
        .order_by(*ORDRE_DERNIER_RDV)
        .limit(1)
    ).scalar_one_or_none()
    if relance is not None and relance.statut == "planifie":
        relance.statut = "annule"


@router.get("/prospects", response_model=ListeProspects)
def lister_prospects(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    pages: PaginationDep,
    etape: Annotated[Etape | None, Query()] = None,
    perdus: Annotated[bool, Query()] = False,
    en_pause: Annotated[bool, Query()] = False,
    hors_pipe: Annotated[bool, Query()] = False,
    signes: Annotated[bool, Query()] = False,
    actifs: Annotated[bool, Query()] = False,
    recherche: Annotated[str | None, Query()] = None,
    conseiller_id: Annotated[uuid.UUID | None, Query()] = None,
    cabinet_id: Annotated[uuid.UUID | None, Query()] = None,
    reseau_id: Annotated[uuid.UUID | None, Query()] = None,
    date_debut: Annotated[date | None, Query()] = None,
    date_fin: Annotated[date | None, Query()] = None,
    tri: Annotated[str | None, Query()] = None,
    ordre: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Couvre toutes les personnes au statut `prospect` du
    périmètre, y compris celles dont l'opportunité est perdue.
    `perdus=true` : seulement celles dont la dernière opportunité
    est PERDUE, le filtre de l'onglet qui les rendait indiscernables.

    Le filtre ne lit pas `Opportunite.id IS NULL` (l'absence d'opportunité en
    cours) : le conjoint créé depuis un foyer, sans aucune opportunité,
    s'y retrouverait classé perdu (cf. `_statut_opportunite`).

    `en_pause=true` : la population voisine, disjointe
    des perdus. Les deux filtres lisent la MÊME expression que la liste sert,
    ils ne peuvent donc pas diverger d'elle.

    `hors_pipe=true` : la troisième population, celle qui
    n'a JAMAIS eu d'opportunité (conjoint de foyer, société créée depuis la
    fiche). Disjointe des deux précédentes : elle n'est pas sortie du
    pipe, elle n'y est jamais entrée, et `perdus=true` ne la rend pas.

    `signes=true` : les dossiers sortis du pipe par leur signature, après
    Rsign. Disjoints des trois autres populations : ils ne sont ni perdus, ni
    en pause, et ils sont entrés dans le pipe.

    `actifs=true` : le complément des QUATRE,
    ce que l'onglet Prospects montre par défaut. Le paramètre est optionnel et
    FAUX par défaut : la liste sert toujours toute la population, le masquage
    est une vue de l'écran et non une nouvelle règle de l'API.

    `date_debut` / `date_fin` : bornes inclusives sur l'entrée
    dans le pipe (`_entree_dans_le_pipe`), au jour de Paris.
    """
    verifier_filtres_equipe(session, utilisateur, cabinet_id, reseau_id)
    valider_periode(date_debut, date_fin)
    requete = restreindre_au_perimetre(session, _requete_prospects(), utilisateur)
    requete = appliquer_filtres_equipe(requete, conseiller_id, cabinet_id, reseau_id)
    requete = appliquer_periode(requete, _entree_dans_le_pipe(), date_debut, date_fin)
    requete = appliquer_recherche_par_mots(requete, recherche, CHAMPS_RECHERCHE)
    if etape is not None:
        requete = requete.where(Opportunite.etape == etape)
    if perdus:
        requete = requete.where(_statut_opportunite() == "perdue")
    if en_pause:
        requete = requete.where(_statut_opportunite() == "en_pause")
    if hors_pipe:
        requete = requete.where(_statut_opportunite().is_(None))
    if signes:
        requete = requete.where(_statut_opportunite() == "signee")
    if actifs:
        # Le complément des trois précédents, la vue par défaut de l'onglet
        # Prospects : ce qui n'est pas dans le pipe ne s'y voit qu'en
        # cliquant sur son filtre.
        #
        # « `en_cours` » et rien d'autre : les fiches hors pipe sont exclues
        # d'office de la vue, comme les perdus. Le filtre « pas une sortie »
        # gardait le statut NUL de la personne jamais entrée dans le pipe.
        # Elle a son propre filtre, `hors_pipe`, et une recherche
        # par son nom la retrouve toujours.
        requete = requete.where(_statut_opportunite() == "en_cours")

    total = compter(session, requete)
    requete = appliquer_tri(
        requete,
        tri,
        ordre,
        colonnes={
            "prenom": Personne.prenom,
            "nom": Personne.nom,
            "telephone": Personne.telephone,
            "conseiller_nom": CONSEILLER_NOM,
            "etape": Opportunite.etape,
            "date_prochain_rdv": Opportunite.date_prochain_rdv,
            "montant_pu": somme_potentiel("montant_pu"),
            "montant_pp_annualise": somme_potentiel("montant_pp_annualise"),
            "montant_ps": somme_potentiel("montant_ps"),
            "created_at": Personne.created_at,
        },
        # DERNIER AJOUT EN TÊTE : une fiche société qu'on vient de créer
        # apparaît en premier, pas au milieu de la page. Une fiche qu'on vient
        # de créer est celle qu'on va ouvrir : l'alphabet la rangeait à sa
        # lettre, donc n'importe où, et sur une liste paginée souvent hors de
        # la première page.
        #
        # Le tri par NOM reste à un clic sur sa colonne, et le troisième clic
        # (qui efface le tri, `SortableHead`) redonne cet ordre-ci : rien ne
        # se perd, seul le défaut change.
        tri_defaut="created_at",
        ordre_defaut="desc",
        # `created_at` est l'horodatage de TRANSACTION : un import en lot pose
        # la même valeur sur toutes ses lignes. Le départage par `id` est donc
        # ce qui tient la pagination, pas un raffinement.
        departage=Personne.id,
    )
    lignes = session.execute(
        appliquer_pagination(requete, pages).add_columns(
            colonne_peut_ecrire(session, utilisateur)
        )
    ).all()
    personnes = [ligne.Personne for ligne in lignes]
    references = bilan_foyer.references_par_foyer(session, utilisateur, personnes)
    objectifs = bilan_foyer.objectifs_par_personne(
        session, utilisateur, personnes, references
    )
    foyers = bilan_foyer.membres_foyer_par_personne(
        session, utilisateur, personnes, references
    )
    agregats = agregats_par_personnes(session, [personne.id for personne in personnes])
    return enveloppe_paginee(
        [_element(ligne, agregats, objectifs, foyers) for ligne in lignes], total, pages
    )


def _sommer(montants: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        champ: sum((ligne[champ] for ligne in montants), start=0)
        for champ in CHAMPS_MONTANTS
    }


@router.get("/crm/kanban", response_model=Kanban)
def lire_kanban(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    recherche: Annotated[str | None, Query()] = None,
    conseiller_id: Annotated[uuid.UUID | None, Query()] = None,
    cabinet_id: Annotated[uuid.UUID | None, Query()] = None,
    reseau_id: Annotated[uuid.UUID | None, Query()] = None,
    date_debut: Annotated[date | None, Query()] = None,
    date_fin: Annotated[date | None, Query()] = None,
) -> dict[str, Any]:
    """Le pipe commercial, non paginé. Deux populations : les totaux globaux
    portent sur les prospects du pipe (opportunité `en_cours` ; perdus, en
    pause et signés exclus : sinon le bandeau ne vaut plus la somme des
    colonnes et un perdu reste compté à vie), les cartes (et donc les
    sous-totaux de colonne) sur ceux que la recherche retient en plus.

    raccourci: tout le périmètre est chargé en mémoire et les totaux sont
    sommés en Python. Plafond : le nombre de prospects visibles d'un seul
    tenant (l'endpoint est non paginé). Passer les totaux en agrégat SQL le
    jour où un cabinet dépasse quelques milliers de cartes.

    `date_debut` / `date_fin` : la période de l'onglet Pipe, sur l'entrée dans
    le pipe comme la liste. Elle borne les DEUX populations : le bandeau reste
    la somme des colonnes.
    """
    verifier_filtres_equipe(session, utilisateur, cabinet_id, reseau_id)
    valider_periode(date_debut, date_fin)
    visibles = appliquer_periode(
        appliquer_filtres_equipe(
            restreindre_au_perimetre(session, _requete_prospects(), utilisateur),
            conseiller_id,
            cabinet_id,
            reseau_id,
        ),
        _entree_dans_le_pipe(),
        date_debut,
        date_fin,
    ).add_columns(colonne_peut_ecrire(session, utilisateur))
    lignes_visibles = session.execute(visibles).all()
    agregats = agregats_par_personnes(
        session, [ligne.Personne.id for ligne in lignes_visibles]
    )

    lignes_cartes = session.execute(
        appliquer_recherche_par_mots(visibles, recherche, CHAMPS_RECHERCHE)
        .where(Opportunite.id.is_not(None))
        .order_by(
            Opportunite.date_prochain_rdv.asc().nulls_last(),
            Personne.nom,
            Personne.id,
        )
    ).all()
    personnes = [ligne.Personne for ligne in lignes_cartes]
    references = bilan_foyer.references_par_foyer(session, utilisateur, personnes)
    objectifs = bilan_foyer.objectifs_par_personne(
        session, utilisateur, personnes, references
    )
    foyers = bilan_foyer.membres_foyer_par_personne(
        session, utilisateur, personnes, references
    )

    etapes = []
    for etape in ORDRE_DES_ETAPES:
        cartes = [ligne for ligne in lignes_cartes if ligne.etape == etape]
        etapes.append(
            {
                "etape": etape,
                "cartes": [
                    _element(ligne, agregats, objectifs, foyers) for ligne in cartes
                ],
                "totaux": _sommer(
                    [agregats[ligne.Personne.id] for ligne in cartes]
                ),
            }
        )

    lignes_pipe = [
        ligne for ligne in lignes_visibles if ligne.opportunite_id is not None
    ]
    montants_pipe = [agregats[ligne.Personne.id] for ligne in lignes_pipe]
    totaux = _sommer(montants_pipe)
    totaux["nb_contrats"] = sum(
        1
        for montants in montants_pipe
        if any(montants[champ] > 0 for champ in CHAMPS_MONTANTS)
    )
    totaux["nb_prospects"] = len(lignes_pipe)
    return {"etapes": etapes, "totaux": totaux}


@router.post("/leads/{personne_id}/promotion", response_model=ElementProspect)
def promouvoir_lead(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsPromotion,
) -> dict[str, Any]:
    """Aucune contrainte de date : la promotion accepte une date
    passée là où le changement d'étape la refuse.

    La seule porte de la conversion d'un lead en prospect, pour la liste des
    leads comme pour la fiche.
    """
    # Verrou de ligne : deux promotions simultanées ne lisent pas le même
    # « dernier appel » et n'écrivent pas deux appels « RDV ».
    personne = personne_du_perimetre(
        session, utilisateur, personne_id, verrouiller=True
    )
    if personne.statut != "lead":
        raise ErreurApi("deja_prospect", "Cette personne n'est plus un lead.", 409)

    # LA PROMOTION ÉCRIT UN APPEL « RDV » DANS LE JOURNAL. Donner
    # une date de rendez-vous EST la prise de rendez-vous : le
    # journal le dit comme le ferait le conseiller au téléphone, et le statut
    # `rdv_pris`, `statut_lead_depuis` et la purge de la relance en découlent
    # (`enregistrer_appel`). Le blocage est vérifié AVANT tout changement : un
    # lead en opposition ou « pas intéressé » récent reste un lead (409).
    verifier_non_bloque(session, personne)
    dernier = session.execute(
        sa.select(AppelLead.resultat)
        .where(AppelLead.personne_id == personne.id)
        .order_by(
            AppelLead.appele_le.desc(),
            AppelLead.created_at.desc(),
            AppelLead.id.desc(),
        )
        .limit(1)
    ).scalar_one_or_none()
    if dernier != "rdv":
        # La promotion accepte une date passée, pas le journal : un RDV
        # du matin même ou d'hier est daté de maintenant.
        maintenant = datetime.now(timezone.utc)
        date_prevue = datetime.combine(
            corps.date_rdv, corps.heure_rdv or time(10, 0), tzinfo=FUSEAU_PARIS
        )
        enregistrer_appel(
            session,
            personne,
            utilisateur.id,
            "rdv",
            date_prevue=max(date_prevue, maintenant),
            commentaire=None,
        )

    personne.statut = "prospect"
    # Un lead archivé encore `rdv_pris` entrerait archivé dans le pipe.
    # Un lead « pas intéressé » l'est aussi : le convertir dit qu'on l'a
    # rappelé, et il entrerait invisible.
    personne.archive = False
    opportunite = Opportunite(
        personne_id=personne.id,
        conseiller_id=personne.conseiller_id,
        etape=corps.etape,
        statut="en_cours",
        date_prochain_rdv=corps.date_rdv,
        heure_prochain_rdv=corps.heure_rdv,
    )
    session.add(opportunite)
    try:
        session.flush()
        _creer_rendez_vous(
            session, opportunite.id, corps.etape, corps.date_rdv, corps.heure_rdv,
            utilisateur.id,
        )
        # L'invitation du mail de PlanifierRDVModal, partie juste avant
        # (`agenda_opportunite.adopter`).
        agenda_opportunite.adopter(session, opportunite)
        session.commit()
    except IntegrityError:
        # `uq_opportunite_personne_en_cours` est le verrou : une
        # promotion concurrente a déjà ouvert le pipe de cette personne.
        session.rollback()
        raise ErreurApi(
            "deja_prospect", "Cette personne n'est plus un lead.", 409
        ) from None
    return _lire_element(session, utilisateur, personne_id)


@router.patch("/prospects/{personne_id}/etape", response_model=ElementProspect)
def changer_etape(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsChangementEtape,
) -> dict[str, Any]:
    """Les règles sont vérifiées avant toute écriture : un 409 ne
    laisse pas de rendez-vous derrière lui."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    opportunite = _opportunite_en_cours(session, personne.id)

    # L'adjacence est vérifiée en premier : sans elle, "avancée" et "recul" ne
    # veulent rien dire (étape cible identique ou distante de deux crans).
    position_actuelle = ORDRE_DES_ETAPES.index(opportunite.etape)
    position_cible = ORDRE_DES_ETAPES.index(corps.etape_cible)
    if abs(position_cible - position_actuelle) != 1:
        raise ErreurApi(
            "etape_invalide",
            "L'étape cible doit être adjacente à l'étape courante.",
            409,
        )
    # Jour métier Europe/Paris (services/horloge.py) : en UTC, entre
    # minuit à Paris et minuit UTC, « aujourd'hui » serait encore hier.
    if corps.date_rdv < aujourdhui_paris():
        raise ErreurApi(
            "date_passee", "La date de rendez-vous ne peut pas être passée.", 409
        )
    # L'AVANCÉE N'A PAS DE GARDE MÉTIER sur le potentiel confirmé ni sur la
    # conformité de l'étape quittée : sans bloc dans la modale, le conseiller
    # n'aurait ni la case qui satisfait la garde ni le moyen de forcer. Elles ne
    # protégeraient rien, elles bloqueraient seulement. Un contrôle porte sur
    # les clients, pas sur les prospects : mieux vaut laisser le conseiller
    # compléter au fil de l'eau que bloquer trop.
    # Ce qui n'est pas exigé reste VISIBLE : la checklist et ses manquants se
    # lisent et se cochent depuis la fiche.
    # Il ne reste donc que les gardes de cohérence : adjacence et date.
    if position_cible > position_actuelle:
        # Une garde métier qui MORD, à la différence des deux écartées
        # plus haut : un refus d'accompagnement proposé par le LCB-FT
        # suspend l'avancée tant qu'un nouveau
        # contrôle n'a pas conclu autrement. Reculer reste possible.
        motif_refus = lcbft_controle.refus_propose(session, personne.id)
        if motif_refus is not None:
            raise ErreurApi("refus_lcbft", motif_refus, 409)
        # PAS DE R2 SANS BUSINESS : le business potentiel se saisit depuis le
        # pipe, au déplacement, et le R2 présente la stratégie bâtie sur lui.
        # Aucune allocation ni proposition n'est exigée : il n'y en a pas
        # dans cette application.
        if corps.etape_cible == "r2" and session.execute(
            sa.select(Potentiel.id).where(Potentiel.personne_id == personne.id).limit(1)
        ).scalar_one_or_none() is None:
            raise ErreurApi(
                "business_requis",
                "Créez le business potentiel avant de passer en R2.",
                409,
            )
    etape_precedente = opportunite.etape
    # Pydantic a déjà rogné les espaces : une saisie blanche vaut absence.
    commentaire = corps.commentaire or None

    if position_cible > position_actuelle:
        # Avancer veut dire que le rendez-vous de l'étape quittée a eu lieu.
        quitte = _rendez_vous_a_honorer(session, opportunite.id, etape_precedente)
        if quitte is None:
            quitte = RendezVous(
                opportunite_id=opportunite.id,
                type=TYPE_RENDEZ_VOUS_PAR_ETAPE[etape_precedente],
                date_prevue=aujourdhui_paris(),
                auteur_id=utilisateur.id,
            )
            session.add(quitte)
        # UN RENDEZ-VOUS QUI N'A PAS ENCORE EU LIEU NE S'HONORE PAS.
        # Rien ne bloque l'avancée : le conseiller prépare son pipe en avance ou
        # rattrape sa saisie, c'est son métier, pas une faute. Mais écrire
        # « honoré » sur une date future serait un MENSONGE de l'historique (un
        # R0 du 15 septembre affiché « Honoré » le 7). En conformité, cette ligne
        # dit qu'un entretien a eu lieu.
        #
        # `annule` et non `planifie` : passer à l'étape suivante veut dire que
        # ce rendez-vous ne se tiendra pas. Le laisser planifié en poserait
        # DEUX à venir sur la même personne, dans le tableau de bord comme
        # dans la fiche. Le statut existe déjà pour ce sens exact, le front
        # porte son badge, et la
        # règle « date passée = honoré, sinon non » est celle que la modale
        # de rendez-vous hors pipe applique déjà (`RendezVousSection.tsx`).
        #
        # L'HEURE COMPTE AUSSI LE JOUR MÊME : un R0 de 16 h quitté à 3 h 10 ne
        # passe pas « honoré ». Sans heure posée, le jour suffit.
        # Minuit passé entre les deux lectures : le jour lu est fini, son
        # rendez-vous aussi (sans ce cas, 00:05 du lendemain contre 14 h).
        aujourd_hui = aujourdhui_paris()
        maintenant = maintenant_paris()
        a_eu_lieu = quitte.date_prevue < aujourd_hui or (
            quitte.date_prevue == aujourd_hui
            and (
                quitte.heure_prevue is None
                or maintenant.date() > aujourd_hui
                or quitte.heure_prevue <= maintenant.time()
            )
        )
        if a_eu_lieu:
            quitte.statut = "honore"
            quitte.date_realisee = aujourd_hui
        else:
            quitte.statut = "annule"
        # Une saisie blanche vaut absence, jamais effacement : sans ce garde,
        # une avancée sans commentaire écraserait un commentaire déjà posé
        # sur cette ligne (ex : le motif d'un recul précédent).
        if commentaire is not None:
            quitte.commentaire = commentaire
        # La ligne honorée est écrite avant la planifiée : à `created_at`
        # transactionnel égal, c'est le rang de statut d'ORDRE_DERNIER_RDV qui
        # garantit que la planifiée reste "la dernière".
        session.flush()

    opportunite.etape = corps.etape_cible
    opportunite.date_prochain_rdv = corps.date_rdv
    # Ecrasée avec la date, présente ou non : sans ça, l'heure du
    # rendez-vous quitté collerait au nouveau.
    opportunite.heure_prochain_rdv = corps.heure_rdv
    cible = _creer_rendez_vous(
        session, opportunite.id, corps.etape_cible, corps.date_rdv, corps.heure_rdv,
        utilisateur.id,
    )
    # L'événement Google du rendez-vous quitté : retiré s'il
    # était encore à venir, laissé à l'histoire s'il est passé, gardé s'il
    # décrit déjà le rendez-vous cible (le mail de la modale part avant).
    agenda_opportunite.apres_changement_d_etape(
        session, opportunite, corps.date_rdv, corps.heure_rdv
    )
    if position_cible < position_actuelle:
        # Le rendez-vous quitté n'a pas eu lieu : le commentaire documente la
        # décision de reculer, il se range sur le rendez-vous à venir.
        cible.commentaire = commentaire
    # Le journal d'estimations photographie le business à chaque transition.
    ecrire_estimation(
        session, personne.id, corps.etape_cible, etape_precedente, utilisateur.id
    )
    # Aucune dérogation n'est écrite ici : une dérogation dit « quelqu'un a
    # forcé et il assume » (`force_par`). Sans geste de forçage, en écrire une
    # automatiquement mentirait sur son auteur et noierait les dérogations
    # réelles déjà en base. Elles restent lues partout où elles le sont
    # (fiche, journal, carte du kanban).
    # Mails automatiques : l'avancée programme la confirmation et le
    # rappel de la veille du rendez-vous cible (et annule celui du rendez-vous
    # quitté) ; le recul annule le rappel devenu sans objet et ne programme
    # rien, il n'y a rien à confirmer au client. Le recul ne touche PAS les
    # relances de pièces (`sortie_de_pipe=False`) : le dossier
    # continue, et la J+7 ne se reprogramme jamais une fois éteinte.
    session.flush()
    if position_cible > position_actuelle:
        programmer_mails_avancee(
            session,
            personne,
            cible,
            corps.etape_cible,
            cree_par=utilisateur.id,
            confirmation_manuelle_envoyee=corps.confirmation_manuelle_envoyee,
        )
    else:
        annuler_mails_en_attente(session, personne.id, sortie_de_pipe=False)
    session.commit()
    return _lire_element(session, utilisateur, personne_id)


def _element_rendez_vous(rdv: RendezVous) -> dict[str, Any]:
    """Un routeur ne renvoie jamais l'objet ORM sous un `response_model`
    (convention du repo) : la forme exposée est construite ici, une seule
    fois pour la lecture de l'historique et sa modification."""
    return {
        "id": rdv.id,
        "type": rdv.type,
        "date_prevue": rdv.date_prevue,
        "heure_prevue": rdv.heure_prevue,
        "statut": rdv.statut,
        "motif_non_honore": rdv.motif_non_honore,
        "commentaire": rdv.commentaire,
        "titre": rdv.titre,
        "created_at": rdv.created_at,
    }


@router.get("/personnes/{personne_id}/rendez-vous", response_model=ListeRendezVous)
def lister_rendez_vous(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
) -> dict[str, Any]:
    """L'historique des rendez-vous de la personne (toutes
    opportunités confondues), le plus récent en premier."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    lignes = session.execute(
        sa.select(RendezVous)
        .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
        .where(Opportunite.personne_id == personne.id)
        # Ordre total, sinon Postgres rend deux lignes ex aequo dans l'ordre du
        # heap : une avancée qui fabrique sa ligne honorée du jour et planifie
        # la suivante au jour même en produit deux, et la moindre
        # réécriture les permuterait dans la fiche.
        .order_by(
            RendezVous.date_prevue.desc(),
            RendezVous.created_at.desc(),
            _RANG_PLANIFIE.desc(),
            RendezVous.id.desc(),
        )
    ).scalars()
    return {"elements": [_element_rendez_vous(rdv) for rdv in lignes]}


# Seuls ces deux types se posent hors d'une action du pipe : ce sont
# les seuls qu'une annulation manuelle peut viser. Un type d'étape
# reste le témoin du parcours du pipe, il se referme par report/lapin/avancée,
# jamais par une annulation posée à la main sur la fiche.
TYPES_RENDEZ_VOUS_ANNULABLES = ("appel", "autre")


@router.patch("/rendez-vous/{rendez_vous_id}", response_model=ElementRendezVous)
def modifier_rendez_vous(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    rendez_vous_id: uuid.UUID,
    corps: CorpsCommentaireRendezVous,
) -> dict[str, Any]:
    """Périmètre par la personne de l'opportunité du
    rendez-vous : hors périmètre ou inexistant, 404, jamais 403."""
    rdv = session.execute(
        restreindre_au_perimetre(
            session,
            sa.select(RendezVous)
            .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
            .join(Personne, Opportunite.personne_id == Personne.id)
            .where(RendezVous.id == rendez_vous_id),
            utilisateur,
        )
    ).scalar_one_or_none()
    if rdv is None:
        raise introuvable()
    # `{}` (champ absent) ne touche à rien : `commentaire` par défaut à None
    # serait sinon indiscernable d'un `{"commentaire": null}` explicite et
    # effacerait la note à chaque relecture-écriture. Champ fourni : Pydantic
    # a déjà rogné les espaces, une saisie blanche efface la note
    # (sciemment différent du changement d'étape sur ce point).
    if "commentaire" in corps.model_fields_set:
        rdv.commentaire = corps.commentaire or None
    # Même sémantique que `commentaire` : une saisie blanche efface le nom.
    if "titre" in corps.model_fields_set:
        rdv.titre = corps.titre or None
    # `statut` n'accepte que `annule` (le schéma refuse le reste) : le type
    # se regarde ici, à l'exécution, une donnée de la ligne et non du corps.
    if corps.statut is not None:
        if rdv.type not in TYPES_RENDEZ_VOUS_ANNULABLES:
            raise ErreurApi(
                "type_non_annulable",
                "Seuls les rendez-vous hors pipe (Appel, Autre) peuvent être "
                "annulés depuis la fiche.",
                422,
            )
        rdv.statut = corps.statut
        # Son événement Google, s'il est celui que l'opportunité garde :
        # retiré, le client prévenu. L'heure est exigée : sans
        # elle, un appel du même jour que le rendez-vous d'étape gardé
        # retirerait l'événement de l'étape.
        opportunite = session.get(Opportunite, rdv.opportunite_id)
        if rdv.heure_prevue is not None and agenda_opportunite.est_celui_du_rendez_vous(
            opportunite, rdv.date_prevue, rdv.heure_prevue
        ):
            agenda_opportunite.retirer(session, opportunite)
    session.commit()
    return _element_rendez_vous(rdv)


@router.post("/prospects/{personne_id}/entree-pipe", response_model=ElementProspect)
def faire_entrer_dans_le_pipe(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsEntreeDansLePipe,
) -> dict[str, Any]:
    """Ouvre une PREMIÈRE opportunité à l'étape choisie.

    Un conjoint créé depuis un foyer et une société créée depuis la fiche
    entrent volontairement SANS opportunité : ce sont des contacts, pas
    des affaires qu'on travaille. Ce geste permet au conseiller de dire
    qu'il décide de les travailler.

    DISTINCT DE LA RÉACTIVATION, qui ANNULE une sortie : ici il n'y a
    rien à annuler, l'opportunité n'a jamais existé. Les confondre aurait
    fait resservir une étape d'origine qui n'existe pas.

    Le rendez-vous ne se crée que si une date est donnée, comme à la
    promotion d'un lead : sans date, la personne est rangée à son étape et
    rien n'est programmé.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if personne.statut != "prospect":
        raise ErreurApi("pas_de_pipe", "Cette personne n'est pas un prospect.", 409)
    if corps.etape == "r_sign":
        raise ErreurApi(
            "etape_invalide",
            "On n'entre pas dans le pipe à l'étape Rsign : choisir R-1 à R2.",
            422,
        )
    # AUCUNE opportunité, jamais : ni en cours, ni sortie. Une sortie se
    # réactive, elle ne se recrée pas : sinon deux lignes
    # coexisteraient et l'historique de la perte serait perdu.
    existante = session.execute(
        sa.select(Opportunite.id).where(Opportunite.personne_id == personne.id)
    ).first()
    if existante is not None:
        raise ErreurApi(
            "deja_dans_le_pipe",
            "Cette personne a déjà une opportunité : utilisez la "
            "réactivation pour la remettre dans le pipe.",
            409,
        )
    opportunite = Opportunite(
        personne_id=personne.id,
        conseiller_id=personne.conseiller_id,
        etape=corps.etape,
        statut="en_cours",
        date_prochain_rdv=corps.date_rdv,
        heure_prochain_rdv=corps.heure_rdv,
    )
    session.add(opportunite)
    session.flush()
    if corps.date_rdv is not None:
        _creer_rendez_vous(
            session, opportunite.id, corps.etape, corps.date_rdv, corps.heure_rdv,
            utilisateur.id,
        )
    agenda_opportunite.adopter(session, opportunite)
    session.commit()
    return _lire_element(session, utilisateur, personne.id)


@router.post("/prospects/{personne_id}/reactivation", response_model=ElementProspect)
def reactiver_prospect(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
) -> dict[str, Any]:
    """Remet dans le pipe une opportunité qui en est sortie.

    Annule une perte (le pendant du bouton Désarchiver des leads : sans lui,
    un "Marquer perdu" par erreur est définitif) et couvre aussi la sortie
    de pause : on doit pouvoir sortir un prospect de pause et le remettre
    dans le pipe. Un seul geste pour les deux sorties, plutôt qu'un endpoint
    par état : la dernière opportunité sortie repasse `en_cours` à son étape
    d'origine et les qualificatifs de sa sortie s'effacent. Les règles sont
    vérifiées avant toute écriture (même principe que le changement d'étape)."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if personne.statut != "prospect":
        raise ErreurApi(
            "pas_de_pipe", "Cette personne n'est pas un prospect.", 409
        )
    en_cours = session.execute(
        sa.select(Opportunite).where(
            Opportunite.personne_id == personne.id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()
    if en_cours is not None:
        raise ErreurApi(
            "deja_en_cours", "Cette personne est déjà dans le pipe.", 409
        )
    # Même ordre que `_champ_derniere_sortie` : la ligne remise dans le pipe
    # est exactement celle dont la liste affiche l'état.
    sortie = session.execute(
        sa.select(Opportunite)
        .where(
            Opportunite.personne_id == personne.id,
            Opportunite.statut.in_(STATUTS_DE_SORTIE),
        )
        .order_by(Opportunite.updated_at.desc(), Opportunite.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if sortie is not None and sortie.statut == "signee":
        # Une signature n'est pas une sortie qu'on annule : le dossier est
        # gagné, il ne revient pas dans le pipe par la reprise.
        raise ErreurApi(
            "dossier_signe",
            "Ce dossier est signé : il ne se remet pas dans le pipe.",
            409,
        )
    if sortie is None:
        raise ErreurApi(
            "pas_de_pipe",
            "Cette personne n'a pas d'opportunité perdue ni en pause.",
            409,
        )
    perdue = sortie
    perdue.statut = "en_cours"
    agenda_opportunite.adopter(session, perdue)
    perdue.motif_perte = None
    # L'issue et le commentaire s'effacent avec le motif, la
    # réactivation annule la perte entière.
    perdue.issue_perte = None
    perdue.commentaire_perte = None
    # Le prospect est repris, il n'attend plus. La relance d'agenda
    # se referme AVANT l'effacement de la date, qui est le seul repère
    # permettant de la retrouver.
    _annuler_relance(session, perdue)
    perdue.date_relance = None
    # Mails automatiques : le rendez-vous planifié revit avec le pipe
    # (la perte n'a pas touché rendez_vous), son rappel revit avec lui.
    # Sans ligne planifiée (perte post-lapin) ou date déjà
    # passée : rien.
    dernier = _dernier_rdv_planifie(session, perdue.id)
    if dernier is not None:
        reprogrammer_rappel_apres_report(
            session, personne, dernier, expediteur_id=utilisateur.id
        )
    session.commit()
    return _lire_element(session, utilisateur, personne_id)


@router.post("/prospects/{personne_id}/signature", response_model=ElementProspect)
def signer_dossier(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsSignature,
) -> dict[str, Any]:
    """La signature après Rsign : le dossier est marqué signé (gagné) et sort
    du pipe (`sortie_pipe.signer_et_sortir`). Ni client ni affaire : la
    personne reste un prospect, la liste la retrouve par `signes=true`.

    Toutes les règles sont vérifiées avant la première écriture, un refus ne
    laisse donc rien derrière lui. La date est celle d'une signature déjà
    faite : une date future est une incohérence (422, comme partout où une
    signature se constate)."""
    horloge.refuser_date_future(corps.date_signature, "date_signature")
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    # Verrou de ligne : deux signatures concurrentes lisent la même
    # opportunité en cours ; la seconde attend, puis ne la trouve plus.
    opportunite = session.execute(
        sa.select(Opportunite)
        .where(Opportunite.personne_id == personne.id, Opportunite.statut == "en_cours")
        .with_for_update()
    ).scalar_one_or_none()
    if opportunite is None:
        raise ErreurApi(
            "pas_de_pipe", "Aucune opportunité en cours pour cette personne.", 409
        )
    if opportunite.etape != "r_sign":
        raise ErreurApi(
            "etape_invalide",
            "La signature n'est possible qu'à l'étape Rsign.",
            409,
            {"etape": opportunite.etape},
        )
    # Un refus d'accompagnement proposé par le LCB-FT bloque la signature
    # comme il bloque l'avancée : on ne signe pas tant qu'un humain n'a pas
    # tranché par un nouveau contrôle.
    motif_refus = lcbft_controle.refus_propose(session, personne.id)
    if motif_refus is not None:
        raise ErreurApi("refus_lcbft", motif_refus, 409)
    sortie_pipe.signer_et_sortir(
        session, personne, opportunite, corps.date_signature,
        corps.commentaire or None, utilisateur.id,
    )
    session.commit()
    return _lire_element(session, utilisateur, personne_id)


@router.post("/prospects/{personne_id}/rdv/report", response_model=ElementProspect)
def reporter_rdv(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsReportRdv,
) -> dict[str, Any]:
    """Nouvelle date de rendez-vous sans changement d'étape.
    La ligne `rendez_vous` planifiée courante passe `reporte`, une nouvelle
    ligne `planifie` est écrite et `date_prochain_rdv` suit : les deux
    écritures restent alignées."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    opportunite = _opportunite_en_cours(session, personne.id)
    # Jour métier Europe/Paris, comme le changement d'étape.
    if corps.date_rdv < aujourdhui_paris():
        raise ErreurApi(
            "date_passee", "La date de rendez-vous ne peut pas être passée.", 409
        )

    reporter_le_rendez_vous(
        session, personne, opportunite, corps.date_rdv, corps.heure_rdv, utilisateur.id
    )
    # L'événement Google gardé suit la nouvelle date, avec le jeton de son
    # créateur (`agenda_opportunite`). Jamais un refus.
    agenda_opportunite.deplacer(session, opportunite, corps.date_rdv, corps.heure_rdv)
    session.commit()
    return _lire_element(session, utilisateur, personne_id)


def reporter_le_rendez_vous(
    session: SessionSql,
    personne: Personne,
    opportunite: Opportunite,
    date_rdv: date,
    heure_rdv: time | None,
    auteur_id: uuid.UUID,
) -> RendezVous:
    """Le report lui-même, sans contrôle ni commit : la ligne
    planifiée courante passe `reporte`, une nouvelle ligne `planifie` est
    écrite, `date_prochain_rdv` suit et le rappel est reprogrammé. Extrait
    pour que la relecture des agendas (`relecture_agendas`) rejoue
    exactement ce geste quand le rendez-vous a été déplacé dans Google."""
    # Absent après un lapin : le report écrit alors directement la
    # nouvelle ligne, c'est le chemin de replanification.
    dernier_planifie = _dernier_rdv_planifie(session, opportunite.id)
    if dernier_planifie is not None:
        dernier_planifie.statut = "reporte"

    opportunite.date_prochain_rdv = date_rdv
    opportunite.heure_prochain_rdv = heure_rdv
    nouveau = _creer_rendez_vous(
        session, opportunite.id, opportunite.etape, date_rdv, heure_rdv, auteur_id,
    )
    if dernier_planifie is not None:
        # Le nouveau rendez-vous porte le rang du
        # report, et le journal le raconte en une ligne. L'ancien reste,
        # `reporte`, visible sur la fiche comme au journal.
        code = CODE_COURT_ETAPE[opportunite.etape]
        nouveau.titre = nom_du_report(dernier_planifie.titre, code)
        session.add(Interaction(
            personne_id=personne.id,
            auteur_id=auteur_id,
            texte=(
                f"Rendez-vous {dernier_planifie.titre or code} du "
                f"{dernier_planifie.date_prevue:%d/%m/%Y} reporté au "
                f"{date_rdv:%d/%m/%Y} ({nouveau.titre})."
            ),
        ))
    # Mails automatiques : le rappel en attente suit la nouvelle date.
    # Pas de nouvelle confirmation, la modale de report porte le bloc de mail
    # manuel.
    session.flush()
    reprogrammer_rappel_apres_report(
        session, personne, nouveau, expediteur_id=auteur_id, report=True
    )
    return nouveau


def nom_du_report(titre_reporte: str | None, code_etape: str) -> str:
    """« R1 » devient « R1 bis », « R1 bis » devient « R1 ter ». Un nom
    donné par le conseiller garde sa base : « Point retraite » devient
    « Point retraite bis ». Borné à la colonne (120)."""
    base = (titre_reporte or "").strip() or code_etape
    rang = 0
    for indice, suffixe in enumerate(SUFFIXES_DE_REPORT):
        if base.endswith(f" {suffixe}"):
            base = base[: -len(suffixe) - 1]
            rang = min(indice + 1, len(SUFFIXES_DE_REPORT) - 1)
            break
    suffixe = SUFFIXES_DE_REPORT[rang]
    return f"{base[: 120 - len(suffixe) - 1]} {suffixe}"


@router.post("/rendez-vous/{rendez_vous_id}/report", response_model=ElementRendezVous)
def reporter_un_rendez_vous(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    rendez_vous_id: uuid.UUID,
    corps: CorpsReportRdv,
) -> dict[str, Any]:
    """« Reporter » sur la ligne d'un rendez-vous planifié de la fiche.
    Le même geste que le report de l'opportunité, visé par la ligne : seul
    le prochain rendez-vous d'étape d'une opportunité en cours se reporte,
    l'étape ne bouge pas. Rend le nouveau rendez-vous."""
    rdv = session.execute(
        restreindre_au_perimetre(
            session,
            sa.select(RendezVous)
            .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
            .join(Personne, Opportunite.personne_id == Personne.id)
            .where(RendezVous.id == rendez_vous_id),
            utilisateur,
        )
    ).scalar_one_or_none()
    if rdv is None:
        raise introuvable()
    opportunite = session.get(Opportunite, rdv.opportunite_id)
    # Un appel ou un « autre » n'a pas d'étape ; une ligne déjà
    # qualifiée, ou une planifiée laissée derrière lui par un recul, n'est
    # pas celle que le report déplacerait : la ligne visée doit être exactement
    # le prochain rendez-vous d'étape.
    dernier = (
        _dernier_rdv_planifie(session, opportunite.id)
        if opportunite.statut == "en_cours"
        else None
    )
    if dernier is None or dernier.id != rdv.id:
        raise ErreurApi(
            "rdv_non_reportable",
            "Seul le prochain rendez-vous d'étape planifié se reporte.",
            409,
        )
    if corps.date_rdv < aujourdhui_paris():
        raise ErreurApi(
            "date_passee", "La date de rendez-vous ne peut pas être passée.", 409
        )
    personne = session.get(Personne, opportunite.personne_id)
    nouveau = reporter_le_rendez_vous(
        session, personne, opportunite, corps.date_rdv, corps.heure_rdv, utilisateur.id
    )
    # L'événement Google gardé suit, exactement comme au report.
    agenda_opportunite.deplacer(session, opportunite, corps.date_rdv, corps.heure_rdv)
    session.commit()
    return _element_rendez_vous(nouveau)


@router.post("/prospects", response_model=ElementProspect, status_code=201)
def creer_prospect(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    corps: CorpsCreationProspect,
) -> dict[str, Any]:
    """`statut_lead` reste nul : cette personne n'est jamais
    passée par le funnel d'appel, les stats d'appel l'excluent.

    L'étape d'entrée se choisit (à la création d'un prospect, le conseiller
    dit à quelle étape de rendez-vous il entre), par défaut `r_moins_1` :
    rien ne change pour qui ne choisit pas. La promotion d'un lead le permet
    aussi, les deux portes du pipe se rejoignent."""
    # Avant toute écriture : un conseiller inexistant casserait la clé étrangère
    # et un conseiller hors périmètre créerait la personne chez un autre cabinet.
    verifier_conseiller_visible(session, utilisateur, corps.conseiller_id)
    cabinet_id = resoudre_cabinet(
        session, utilisateur, corps.cabinet_id, corps.conseiller_id
    )
    # Une adresse du cabinet n'est jamais celle d'un client : refus avant
    # toute écriture.
    refuser_une_adresse_du_cabinet(session, cabinet_id, corps.email)
    personne = Personne(
        cabinet_id=cabinet_id,
        conseiller_id=corps.conseiller_id,
        statut="prospect",
        civilite=corps.civilite,
        nom=corps.nom,
        prenom=corps.prenom,
        email=corps.email,
        telephone=corps.telephone,
        ville=corps.ville,
        code_postal=corps.code_postal,
        profession=corps.profession,
        origine=corps.origine,
        notes_objectifs=corps.notes_objectifs,
    )
    session.add(personne)
    session.flush()
    opportunite = Opportunite(
        personne_id=personne.id,
        conseiller_id=corps.conseiller_id,
        etape=corps.etape,
        statut="en_cours",
        date_prochain_rdv=corps.date_rdv,
        heure_prochain_rdv=corps.heure_rdv,
    )
    session.add(opportunite)
    session.flush()
    if corps.date_rdv is not None:
        _creer_rendez_vous(
            session, opportunite.id, corps.etape, corps.date_rdv, corps.heure_rdv,
            utilisateur.id,
        )
    session.commit()
    return _lire_element(session, utilisateur, personne.id)


@router.patch("/prospects/{personne_id}/perte", status_code=204)
def declarer_perte(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsPerte,
) -> Response:
    """La personne reste `prospect`, seule l'opportunité sort du
    pipe : la carte quitte le kanban, la ligne reste dans la liste."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    opportunite = _opportunite_en_cours(session, personne.id)
    # Hors cible n'existe que jusqu'à la fin de R-1 ou R0 : on ne va pas
    # en R1 avec quelqu'un qui n'est pas dans la cible.
    if corps.motif == "hors_cible" and opportunite.etape not in ("r_moins_1", "r0"):
        raise ErreurApi(
            "motif_invalide",
            "Hors cible ne s'applique qu'aux étapes R-1 et R0.",
            409,
        )
    opportunite.statut = "perdue"
    opportunite.motif_perte = corps.motif
    # L'issue fermée et le commentaire libre.
    opportunite.issue_perte = corps.issue
    opportunite.commentaire_perte = corps.commentaire
    # Mails automatiques : la sortie du pipe annule le rappel en attente.
    annuler_mails_en_attente(session, personne.id)
    # Et l'événement Google du rendez-vous qui n'aura pas lieu.
    agenda_opportunite.retirer(session, opportunite)
    session.commit()
    return Response(status_code=204)


@router.patch("/prospects/{personne_id}/pause", response_model=ElementProspect)
def mettre_en_pause(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsPause,
) -> dict[str, Any]:
    """Met le prospect en pause : il n'est pas vraiment perdu, le
    conseiller va le relancer.

    La pause est la SOEUR de la perte, pas une notion nouvelle : même
    sortie du pipe par le statut de l'opportunité, même reprise par la
    réactivation. Deux notions voisines, un seul mécanisme. Ce qui la
    distingue tient en deux points : elle n'est pas une perte (aucun motif,
    aucune issue), et elle exige une date de reprise, qu'elle inscrit dans
    l'agenda.

    L'étape n'est jamais effacée : la reprise repose la carte là où elle
    était. Les rendez-vous déjà planifiés ne sont pas requalifiés, exactement
    comme à la perte : ils revivront avec l'opportunité si elle est reprise.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    opportunite = _opportunite_en_cours(session, personne.id)
    # Jour métier Europe/Paris, comme au report : une relance datée d'hier
    # n'apparaîtrait jamais dans l'agenda, autant la refuser à la saisie.
    if corps.date_relance < aujourdhui_paris():
        raise ErreurApi(
            "date_passee", "La date de relance ne peut pas être passée.", 409
        )

    opportunite.statut = "en_pause"
    opportunite.date_relance = corps.date_relance
    # La pause met une relance dans l'agenda. L'agenda du produit, c'est
    # `rendez_vous` : un appel planifié, du type hors pipe déjà prévu pour ça.
    # Pas un type nouveau, parce qu'une relance EST un appel à
    # passer, et parce que les types du pipe sont bijectifs avec les étapes -
    # en inventer un sixième casserait cette bijection dont dépendent
    # `_rendez_vous_a_honorer` et le report.
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="appel",
            date_prevue=corps.date_relance,
            statut="planifie",
            auteur_id=utilisateur.id,
        )
    )
    # Mails automatiques : la sortie du pipe annule le rappel en attente,
    # comme à la perte. Le rendez-vous qu'il annonçait n'aura pas lieu.
    annuler_mails_en_attente(session, personne.id)
    # Son événement Google non plus : la reprise ne le rétablit
    # pas, une nouvelle invitation en posera un neuf.
    agenda_opportunite.retirer(session, opportunite)
    session.commit()
    return _lire_element(session, utilisateur, personne_id)


@router.post("/prospects/{personne_id}/rdv/no-show", response_model=ElementProspect)
def declarer_no_show(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsNoShow,
) -> dict[str, Any]:
    """Le lapin est un événement sur le rendez-vous, pas une
    sortie du pipe. Le dernier RDV planifié passe `non_honore` avec son motif,
    `date_prochain_rdv` retombe (plus rien n'est planifié), le prospect reste
    à son étape. La replanification passe par le report."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    opportunite = _opportunite_en_cours(session, personne.id)
    dernier_planifie = _dernier_rdv_planifie(session, opportunite.id)
    if dernier_planifie is None:
        raise ErreurApi(
            "pas_de_rdv", "Aucun rendez-vous planifié à marquer manqué.", 409
        )
    # Un rendez-vous qui n'a pas encore eu lieu ne peut pas avoir été manqué
    # (un RDV du 22 marqué manqué le 19 verrait ses rappels annulés). Même
    # doctrine que l'avancée, qui refuse d'écrire « honoré » sur un
    # rendez-vous à venir. Jour métier Europe/Paris.
    if dernier_planifie.date_prevue > aujourdhui_paris():
        raise ErreurApi(
            "rdv_a_venir",
            "Ce rendez-vous n'a pas encore eu lieu : il ne peut pas être marqué manqué.",
            409,
        )
    dernier_planifie.statut = "non_honore"
    dernier_planifie.motif_non_honore = corps.motif
    opportunite.date_prochain_rdv = None
    opportunite.heure_prochain_rdv = None
    # Mails automatiques : plus de rendez-vous tenu, plus de rappel. La
    # replanification reprogrammera le sien.
    annuler_mails_en_attente(session, personne.id)
    session.commit()
    return _lire_element(session, utilisateur, personne_id)


@router.patch(
    "/personnes/{personne_id}/conseiller",
    response_model=ReassignationConseillerReponse,
)
def reassigner_conseiller(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    corps: CorpsReassignationConseiller,
) -> dict:
    """Réassigne le conseiller d'une personne. Les personnes importées
    sans conseiller n'appartiennent à personne et seul le drawer des LEADS
    sait réassigner (restreint au statut lead). Ce chemin vaut pour
    TOUT statut : la fiche est partagée. Même garde de visibilité que les
    filtres d'équipe ; null = désassignation explicite. Le conseiller doit
    EN PLUS être rattaché au cabinet de la personne :
    affecté à un cabinet voisin du même réseau, il ne verrait jamais son
    propre client, le périmètre lit `personne.cabinet_id`."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    valider_conseiller_pour_personne(
        session, utilisateur, corps.conseiller_id, personne.cabinet_id
    )
    personne.conseiller_id = corps.conseiller_id
    # Les opportunités EN COURS suivent la fiche : le
    # kanban et les filtres d'équipe lisent `opportunite.conseiller_id`,
    # figé sur l'ancien conseiller sans ce réalignement. Une opportunité
    # close (perdue, gagnée) est de l'histoire : elle ne bouge pas.
    session.execute(
        sa.update(Opportunite)
        .where(
            Opportunite.personne_id == personne.id,
            Opportunite.statut == "en_cours",
        )
        .values(conseiller_id=corps.conseiller_id)
    )
    session.commit()
    conseiller_nom = None
    if personne.conseiller_id is not None:
        conseiller = session.get(Utilisateur, personne.conseiller_id)
        conseiller_nom = nom_affichage_py(conseiller.prenom, conseiller.nom)
    return {
        "id": personne.id,
        "conseiller_id": personne.conseiller_id,
        "conseiller_nom": conseiller_nom,
    }
