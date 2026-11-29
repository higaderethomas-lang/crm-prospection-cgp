"""Ecran Leads : liste, stats de prospection, création, édition, import,
interactions."""

import logging
import math
import uuid
from collections.abc import Sequence
from datetime import date, datetime, timezone
from time import monotonic
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Query
from sqlalchemy.orm import Session as SessionSql, aliased
from sqlalchemy.sql import Select

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import AppelLead, Interaction
from app.models.crm import ImportLot, Personne
from app.models.organisation import Utilisateur
from app.pagination import (
    PaginationDep,
    appliquer_pagination,
    appliquer_recherche_par_mots,
    appliquer_tri,
    compter,
    enveloppe_paginee,
)
from app.schemas.leads import (
    AppelLeadCorps,
    AppelLeadElement,
    DernierAppel,
    CorpsDoublons,
    DoublonLigne,
    ListeAppelsLead,
    ImportLeadsReponse,
    ImportLeadsRequete,
    InteractionCreation,
    InteractionElement,
    LeadCreation,
    LeadElement,
    LigneDoublon,
    LigneImport,
    LeadPatch,
    ListeInteractions,
    ListeLeads,
    ReponseDoublons,
    StatsProspectionReponse,
    StatutLeadEnum,
)
from app.services.appels_lead import (
    ARCHIVANTS,
    annuler_dernier_appel,
    bloque_jusqu_au,
    enregistrer_appel,
    verifier_non_bloque,
)
from app.services.adresses_du_cabinet import (
    adresses_du_cabinet,
    refuser_une_adresse_du_cabinet,
)
from app.services.doublons import Candidat, Verdict, chercher_doublons, cle_email
from app.services.emails_programmes import annuler_mails_en_attente
from app.services import pot_commun
from app.services.horloge import aujourdhui_paris
from app.services.personnes import (
    CONSEILLER_NOM,
    appliquer_filtres_equipe,
    appliquer_filtres_equipe_auteur,
    appliquer_periode,
    colonne_peut_ecrire,
    colonnes_funnel_prospection,
    conseiller_impose,
    joindre_conseiller,
    nom_affichage,
    nom_affichage_py,
    personne_du_perimetre,
    resoudre_cabinet,
    restreindre_au_perimetre,
    valider_conseiller_pour_personne,
    valider_periode,
    verifier_conseiller_visible,
    verifier_filtres_equipe,
)
from app.services.stockage_photos import telecharger_et_enregistrer
from app.schemas.telephones import telephone_plausible

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)
_journal = logging.getLogger(__name__)

#: Temps cumulé que l'import consacre aux photos (voir l'import).
BUDGET_PHOTOS_SECONDES = 30.0

# Champs de la barre de recherche des listes Leads et Prospects.
CHAMPS_RECHERCHE_PERSONNE = [
    Personne.nom,
    Personne.prenom,
    Personne.email,
    Personne.telephone,
]

COLONNES_TRI_LEADS = {
    "prenom": Personne.prenom,
    "nom": Personne.nom,
    "telephone": Personne.telephone,
    # Tous les tableaux sont triables : Email était la seule colonne muette de
    # l'onglet Leads.
    "email": Personne.email,
    "conseiller_nom": CONSEILLER_NOM,
    # Les colonnes du fichier de phoning : Holding / Société, CA, Résultat.
    "entreprise": Personne.entreprise,
    "entreprise_ca": Personne.entreprise_ca,
    "entreprise_resultat": Personne.entreprise_resultat,
    "statut_lead": Personne.statut_lead,
    "statut_lead_depuis": Personne.statut_lead_depuis,
    "created_at": Personne.created_at,
    "updated_at": Personne.updated_at,
}

# Les champs de fiche qu'apporte le fichier de phoning, recopiés tels quels
# de la ligne d'import.
CHAMPS_FICHE_IMPORT = {
    "annee_naissance", "entreprise_siren", "entreprise_forme", "entreprise_ca",
    "entreprise_resultat", "entreprise_exercice", "entreprise_naf",
    "entreprise_ville", "entreprise_region", "societe_op_nom", "societe_op_siren",
    "societe_op_ca", "entreprise_effectif", "entreprise_activite",
    "entreprise_autres", "commentaire_import", "source_donnees", "base_legale",
    "date_collecte", "date_purge",
}


def _dernier_appel_lateral():
    """Le dernier appel de chaque lead, joint en LATERAL : une seule
    requête pour toute la page, pas une par ligne."""
    auteur = aliased(Utilisateur, name="auteur_appel")
    return (
        sa.select(
            AppelLead.resultat.label("resultat"),
            AppelLead.appele_le.label("appele_le"),
            AppelLead.commentaire.label("commentaire"),
            AppelLead.date_prevue.label("date_prevue"),
            nom_affichage(auteur.prenom, auteur.nom).label("auteur_nom"),
        )
        .select_from(AppelLead)
        .outerjoin(auteur, AppelLead.auteur_id == auteur.id)
        .where(AppelLead.personne_id == Personne.id)
        .order_by(
            AppelLead.appele_le.desc(),
            AppelLead.created_at.desc(),
            AppelLead.id.desc(),
        )
        .limit(1)
        .lateral("dernier_appel")
    )


def _rdv_pris_le():
    """« Pris le » du fichier de phoning : l'heure du dernier appel
    conclu en RDV, nulle si aucun."""
    return (
        sa.select(sa.func.max(AppelLead.appele_le))
        .where(AppelLead.personne_id == Personne.id, AppelLead.resultat == "rdv")
        .scalar_subquery()
    )


def _construire_element(ligne) -> LeadElement:
    """LeadElement depuis une ligne de `_select_lead` : regroupe le dernier
    appel et calcule `bloque_jusqu_au` / `opposition`."""
    champs = dict(ligne._mapping)
    resultat = champs.pop("dernier_appel_resultat")
    appele_le = champs.pop("dernier_appel_appele_le")
    auteur_nom = champs.pop("dernier_appel_auteur_nom")
    commentaire = champs.pop("dernier_appel_commentaire")
    date_prevue = champs.pop("dernier_appel_date_prevue")
    if resultat is not None:
        champs["dernier_appel"] = DernierAppel(
            resultat=resultat,
            appele_le=appele_le,
            auteur_nom=auteur_nom,
            commentaire=commentaire,
            date_prevue=date_prevue,
        )
    champs["bloque_jusqu_au"] = bloque_jusqu_au(champs["statut_lead"], appele_le)
    champs["opposition"] = champs["statut_lead"] == "opposition"
    return LeadElement(**champs)


def _select_lead() -> Select:
    dernier = _dernier_appel_lateral()
    precedent = aliased(Utilisateur, name="conseiller_precedent")
    return joindre_conseiller(
        sa.select(
            Personne.id,
            Personne.civilite,
            Personne.nom,
            Personne.prenom,
            # Un lead personne morale se lit dans la
            # colonne Société, pas dans la colonne Dirigeant.
            Personne.nature,
            Personne.date_naissance,
            Personne.telephone,
            Personne.email,
            Personne.origine,
            Personne.statut_lead,
            Personne.archive,
            Personne.conseiller_id,
            CONSEILLER_NOM,
            Personne.titre_poste,
            Personne.entreprise,
            Personne.linkedin_url,
            Personne.import_lot_id,
            Personne.photo_url,
            Personne.date_relance,
            Personne.statut_lead_depuis,
            Personne.profil_lead,
            Personne.entreprise_ville,
            Personne.entreprise_forme,
            Personne.entreprise_siren,
            Personne.entreprise_naf,
            Personne.entreprise_effectif,
            Personne.entreprise_activite,
            Personne.entreprise_ca,
            Personne.entreprise_resultat,
            Personne.base_legale,
            Personne.date_collecte,
            Personne.date_purge,
            Personne.annee_naissance,
            Personne.entreprise_exercice,
            Personne.entreprise_region,
            Personne.entreprise_autres,
            Personne.societe_op_nom,
            Personne.societe_op_siren,
            Personne.societe_op_ca,
            Personne.commentaire_import,
            Personne.source_donnees,
            _rdv_pris_le().label("rdv_pris_le"),
            Personne.info_donnee_le,
            Personne.conseiller_precedent_id,
            nom_affichage(precedent.prenom, precedent.nom).label("conseiller_precedent_nom"),
            Personne.created_at,
            Personne.updated_at,
            dernier.c.resultat.label("dernier_appel_resultat"),
            dernier.c.appele_le.label("dernier_appel_appele_le"),
            dernier.c.auteur_nom.label("dernier_appel_auteur_nom"),
            dernier.c.commentaire.label("dernier_appel_commentaire"),
            dernier.c.date_prevue.label("dernier_appel_date_prevue"),
        )
    ).outerjoin(dernier, sa.true()).outerjoin(
        precedent, Personne.conseiller_precedent_id == precedent.id
    )


def _element_lead(session: SessionDep, personne_id: uuid.UUID) -> LeadElement:
    ligne = session.execute(_select_lead().where(Personne.id == personne_id)).one()
    return _construire_element(ligne)


@router.get("/leads", response_model=ListeLeads)
def lister_leads(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    pages: PaginationDep,
    archive: bool = False,
    statut_lead: Annotated[StatutLeadEnum | None, Query()] = None,
    recherche: str | None = None,
    conseiller_id: uuid.UUID | None = None,
    cabinet_id: uuid.UUID | None = None,
    reseau_id: uuid.UUID | None = None,
    relance_avant: date | None = None,
    date_debut: date | None = None,
    date_fin: date | None = None,
    tri: str | None = None,
    ordre: str | None = None,
    # Gestion des leads : « Mes leads », « Pot commun » (sans
    # conseiller), « Attribués » (avec conseiller).
    vue: Literal["mes_leads", "pot_commun", "attribues"] | None = None,
) -> dict:
    verifier_filtres_equipe(session, utilisateur, cabinet_id, reseau_id)
    valider_periode(date_debut, date_fin)
    requete = _select_lead().where(
        Personne.statut == "lead", Personne.archive == archive
    )
    # Période de l'onglet : les leads ARRIVÉS dans la fenêtre, même colonne
    # que la tuile « Leads ».
    requete = appliquer_periode(requete, Personne.created_at, date_debut, date_fin)
    if statut_lead is not None:
        requete = requete.where(Personne.statut_lead == statut_lead)
    if vue == "mes_leads":
        requete = requete.where(Personne.conseiller_id == utilisateur.id)
    elif vue == "pot_commun":
        requete = requete.where(Personne.conseiller_id.is_(None))
    elif vue == "attribues":
        requete = requete.where(Personne.conseiller_id.is_not(None))
    if relance_avant is not None:
        # File à rappeler : les leads dont la relance est due.
        requete = requete.where(Personne.date_relance <= relance_avant)
    requete = restreindre_au_perimetre(session, requete, utilisateur)
    requete = appliquer_filtres_equipe(requete, conseiller_id, cabinet_id, reseau_id)
    # L'email est cherché aussi, comme sur Prospects et Clients : mêmes champs
    # partout. Mot à mot, comme Prospects et Clients : sans cela, une
    # recherche « Prénom Nom » rendait 0.
    requete = appliquer_recherche_par_mots(requete, recherche, CHAMPS_RECHERCHE_PERSONNE)
    total = compter(session, requete)
    requete = appliquer_tri(
        requete, tri, ordre, COLONNES_TRI_LEADS, "created_at", "desc",
        departage=Personne.id,
    )
    requete = appliquer_pagination(requete, pages).add_columns(
        colonne_peut_ecrire(session, utilisateur)
    )
    lignes = session.execute(requete).all()
    elements = [_construire_element(ligne) for ligne in lignes]
    return enveloppe_paginee(elements, total, pages)


@router.get("/crm/stats/prospection", response_model=StatsProspectionReponse)
def stats_prospection(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    conseiller_id: uuid.UUID | None = None,
    cabinet_id: uuid.UUID | None = None,
    reseau_id: uuid.UUID | None = None,
    date_debut: date | None = None,
    date_fin: date | None = None,
    base: Literal["cohorte", "activite"] = "cohorte",
) -> dict:
    # Deux bases de fenêtrage :
    # - "cohorte" (défaut, formule de la maquette) : par date de CRÉATION du
    #   lead ; reste le défaut, sert les agrégats non périodisés.
    # - "activite" : par date du DERNIER geste d'appel (statut_lead_depuis,
    #   migration 0007) ; sert les tuiles de l'onglet Leads (« combien j'ai
    #   appelé aujourd'hui », mêmes mots = mêmes chiffres). Limite assumée :
    #   seul le dernier changement de statut est horodaté, un lead rappelé plus
    #   tard quitte la fenêtre de son premier appel (upgrade : un journal
    #   d'événements).
    verifier_filtres_equipe(session, utilisateur, cabinet_id, reseau_id)
    valider_periode(date_debut, date_fin)
    colonne_fenetre = (
        Personne.statut_lead_depuis if base == "activite" else Personne.created_at
    )
    requete_population = sa.select(*colonnes_funnel_prospection()).where(
        Personne.statut_lead.is_not(None)
    )
    requete_population = restreindre_au_perimetre(
        session, requete_population, utilisateur
    )
    requete_population = appliquer_filtres_equipe(
        requete_population, conseiller_id, cabinet_id, reseau_id
    )
    requete_population = appliquer_periode(
        requete_population, colonne_fenetre, date_debut, date_fin
    )
    population = session.execute(requete_population).one()

    # Appelés, décrochés, RDV pris : les APPELS du journal, fenêtrés sur
    # `appele_le` dans les deux bases. Un lead rappelé trois fois
    # compte trois appels ; le premier ne quitte plus la fenêtre au rappel.
    # Attribution : la barre d'équipe filtre l'AUTEUR de l'appel, et l'appel
    # sur un lead devenu prospect compte toujours.
    requete_appels = (
        sa.select(
            sa.func.count().label("appeles"),
            sa.func.count(sa.case((AppelLead.decroche.is_(True), 1))).label(
                "decroches"
            ),
            sa.func.count(sa.case((AppelLead.resultat == "rdv", 1))).label(
                "rdv_pris"
            ),
        )
        .select_from(AppelLead)
        .join(Personne, Personne.id == AppelLead.personne_id)
    )
    requete_appels = restreindre_au_perimetre(session, requete_appels, utilisateur)
    requete_appels = appliquer_filtres_equipe_auteur(
        requete_appels, AppelLead.auteur_id, conseiller_id, cabinet_id, reseau_id
    )
    # Le conseiller borné ne compte que SES appels : son
    # périmètre laisse voir les leads sans conseiller, que ses confrères
    # appellent aussi.
    impose = conseiller_impose(session, utilisateur)
    if impose is not None:
        requete_appels = requete_appels.where(AppelLead.auteur_id == impose)
    requete_appels = appliquer_periode(
        requete_appels, AppelLead.appele_le, date_debut, date_fin
    )
    appels = session.execute(requete_appels).one()

    requete_actifs = sa.select(
        sa.func.count(sa.case((Personne.archive.is_(False), 1))).label("nb_actifs"),
        sa.func.count(sa.case((Personne.archive.is_(True), 1))).label("nb_archives"),
    ).where(Personne.statut == "lead")
    requete_actifs = restreindre_au_perimetre(session, requete_actifs, utilisateur)
    requete_actifs = appliquer_filtres_equipe(
        requete_actifs, conseiller_id, cabinet_id, reseau_id
    )
    requete_actifs = appliquer_periode(
        requete_actifs, Personne.created_at, date_debut, date_fin
    )
    actifs = session.execute(requete_actifs).one()

    # Arrondi "supérieur sur les demis" (fidèle au
    # `Math.round` du front) : round() Python fait un arrondi bancaire,
    # qui divergerait sur un taux pile à x.5.
    taux_decroche_pct = (
        math.floor(appels.decroches / appels.appeles * 100 + 0.5)
        if appels.appeles
        else 0
    )
    taux_rdv_pct = (
        math.floor(appels.rdv_pris / appels.decroches * 100 + 0.5)
        if appels.decroches
        else 0
    )
    return {
        "leads": population.leads,
        "appeles": appels.appeles,
        "decroches": appels.decroches,
        "taux_decroche_pct": taux_decroche_pct,
        "rdv_pris": appels.rdv_pris,
        "taux_rdv_pct": taux_rdv_pct,
        "nb_actifs": actifs.nb_actifs,
        "nb_archives": actifs.nb_archives,
    }


@router.post("/leads", response_model=LeadElement, status_code=201)
def creer_lead(
    corps: LeadCreation, session: SessionDep, utilisateur: UtilisateurDep
) -> LeadElement:
    # Visibilité du conseiller AVANT la résolution du cabinet (même ordre que
    # la création d'un prospect) : un conseiller invalide doit répondre 404, jamais un 409
    # cabinet_ambigu né d'une déduction qui n'a rien trouvé.
    verifier_conseiller_visible(session, utilisateur, corps.conseiller_id)
    cabinet_id = resoudre_cabinet(
        session, utilisateur, corps.cabinet_id, corps.conseiller_id
    )
    # Une adresse du cabinet n'est jamais celle d'un client.
    refuser_une_adresse_du_cabinet(session, cabinet_id, corps.email)
    # Un numéro en opposition ne rentre jamais.
    pot_commun.refuser_numero_en_opposition(session, corps.telephone)
    personne = Personne(
        cabinet_id=cabinet_id,
        conseiller_id=corps.conseiller_id,
        statut="lead",
        nom=corps.nom,
        prenom=corps.prenom,
        telephone=corps.telephone,
        email=corps.email,
        origine=corps.origine,
        statut_lead="nouveau",
        statut_lead_depuis=datetime.now(timezone.utc),
        archive=False,
    )
    pot_commun.poser_rgpd_par_defaut(personne, aujourdhui_paris())
    session.add(personne)
    session.commit()
    return _element_lead(session, personne.id)


@router.patch("/leads/{id}", response_model=LeadElement)
def modifier_lead(
    id: uuid.UUID, corps: LeadPatch, session: SessionDep, utilisateur: UtilisateurDep
) -> LeadElement:
    requete = restreindre_au_perimetre(
        session,
        sa.select(Personne).where(Personne.id == id, Personne.statut == "lead"),
        utilisateur,
    )
    personne = session.execute(requete).scalar_one_or_none()
    if personne is None:
        raise introuvable("Lead introuvable.")

    champs = corps.model_dump(exclude_unset=True)
    if "nom" in champs:
        nom = (champs["nom"] or "").strip()
        if not nom:
            raise ErreurApi(
                "champs_invalides",
                "Le nom ne peut pas être effacé.",
                422,
                {"nom": "valeur requise"},
            )
        champs["nom"] = nom
    if "archive" in champs and champs["archive"] is None:
        raise ErreurApi(
            "champs_invalides",
            "archive ne peut pas être effacé.",
            422,
            {"archive": "valeur requise"},
        )
    if "statut_lead" in champs and champs["statut_lead"] is None:
        raise ErreurApi(
            "champs_invalides",
            "statut_lead ne peut pas être effacé.",
            422,
            {"statut_lead": "valeur requise"},
        )
    if "conseiller_id" in champs:
        # Garde commune avec la réassignation de la fiche : visibilité
        # ET rattachement au cabinet du lead, comme la réassignation de la
        # fiche : un conseiller d'un cabinet voisin ne verrait jamais son
        # propre lead.
        valider_conseiller_pour_personne(
            session, utilisateur, champs["conseiller_id"], personne.cabinet_id
        )
    # L'e-mail, quand il CHANGE : une adresse du cabinet n'est jamais celle
    # d'un client. Une valeur déjà en base (import d'avant) ne bloque pas
    # l'enregistrement d'un autre champ.
    if champs.get("email") and champs["email"] != personne.email:
        refuser_une_adresse_du_cabinet(session, personne.cabinet_id, champs["email"])
    # Le téléphone se contrôle quand il CHANGE : l'import
    # ne le contrôle pas, délibérément, et le tiroir renvoie toujours tous ses
    # champs ; un lead importé avec deux numéros dans la case ne doit pas
    # devenir impossible à enregistrer pour une valeur qu'on n'a pas touchée.
    if "telephone" in champs and champs["telephone"] != personne.telephone:
        try:
            champs["telephone"] = telephone_plausible(champs["telephone"])
        except ValueError as erreur:
            raise ErreurApi(
                "champs_invalides",
                "Corps de requête invalide.",
                422,
                {"telephone": str(erreur)},
            ) from erreur
        pot_commun.refuser_numero_en_opposition(session, champs["telephone"])
    # Une relance datée d'hier ne sortirait jamais dans une file « à
    # rappeler » : refusée à la saisie, comme la pause. Seulement
    # quand la date CHANGE : réenregistrer un lead dont la relance est déjà
    # échue ne doit pas échouer pour une valeur qu'on n'a pas touchée.
    nouvelle_relance = champs.get("date_relance")
    if (
        nouvelle_relance is not None
        and nouvelle_relance != personne.date_relance
        and nouvelle_relance < aujourdhui_paris()
    ):
        raise ErreurApi(
            "date_passee", "La date de relance ne peut pas être passée.", 409
        )
    # Badge d'âge : l'horodatage ne bouge que sur un vrai changement,
    # re-sélectionner le même statut ne remet pas le compteur à zéro.
    if "statut_lead" in champs and champs["statut_lead"] != personne.statut_lead:
        # Opposition et « pas intéressé » récent : le statut ne se contourne
        # pas par la fiche.
        verifier_non_bloque(session, personne)
        personne.statut_lead_depuis = datetime.now(timezone.utc)
        # Opposition posée par la fiche : même empreinte que par le journal.
        if champs["statut_lead"] == "opposition":
            pot_commun.enregistrer_opposition(
                session, champs.get("telephone", personne.telephone)
            )

    # Quitter "à rappeler" purge la relance : sans ça, la file "À
    # rappeler aujourd'hui" garderait des faux positifs à vie. Une
    # `date_relance` explicite dans le même corps prime (posée par la boucle).
    if champs.get("statut_lead") not in (None, "a_rappeler"):
        personne.date_relance = None

    for champ, valeur in champs.items():
        setattr(personne, champ, valeur)

    # Statuts terminaux du funnel d'appel : archivage forcé seulement quand ce
    # geste (le corps de CETTE requête) pose explicitement un statut terminal ;
    # sinon un désarchivage explicite (`archive: false`) sur
    # un lead déjà terminal resterait bloqué pour toujours.
    if champs.get("statut_lead") in ARCHIVANTS:
        personne.archive = True

    # Mails automatiques : l'archivage annule les rappels en attente.
    # Filet de sécurité : un lead pur n'a pas de rendez-vous de pipe (la
    # promotion désarchive), il n'y a donc rien à annuler en pratique.
    if personne.archive:
        annuler_mails_en_attente(session, personne.id)
    session.commit()
    return _element_lead(session, id)


@router.get("/personnes/{id}/interactions", response_model=ListeInteractions)
def lister_interactions(
    id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    personne_du_perimetre(session, utilisateur, id)

    Auteur = aliased(Utilisateur, name="auteur")
    requete = (
        sa.select(
            Interaction.id,
            Interaction.date,
            Interaction.texte,
            Interaction.auteur_id,
            nom_affichage(Auteur.prenom, Auteur.nom).label("auteur_nom"),
        )
        .outerjoin(Auteur, Interaction.auteur_id == Auteur.id)
        .where(Interaction.personne_id == id)
        .order_by(
            Interaction.date.desc(), Interaction.created_at.desc(), Interaction.id.asc()
        )
    )
    lignes = session.execute(requete).all()
    return {"elements": [InteractionElement(**ligne._mapping) for ligne in lignes]}


@router.post(
    "/personnes/{id}/interactions", response_model=InteractionElement, status_code=201
)
def creer_interaction(
    id: uuid.UUID,
    corps: InteractionCreation,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> InteractionElement:
    personne = personne_du_perimetre(session, utilisateur, id)

    interaction = Interaction(
        personne_id=id, texte=corps.texte, auteur_id=utilisateur.id
    )
    session.add(interaction)
    # "Dernière action" : posé explicitement, un ajout
    # d'interaction ne modifie aucune colonne de `personne` et ne
    # déclencherait donc pas `onupdate` tout seul.
    personne.updated_at = datetime.now(timezone.utc)
    session.commit()
    return InteractionElement(
        id=interaction.id,
        date=interaction.date,
        texte=interaction.texte,
        auteur_id=interaction.auteur_id,
        auteur_nom=nom_affichage_py(utilisateur.prenom, utilisateur.nom),
    )


@router.post("/leads/import", response_model=ImportLeadsReponse, status_code=201)
def importer_leads(
    corps: ImportLeadsRequete, session: SessionDep, utilisateur: UtilisateurDep
) -> ImportLeadsReponse:
    # Même ordre que creer_lead et la création d'un prospect : le conseiller
    # d'abord (404 avant tout 409 de cabinet).
    verifier_conseiller_visible(session, utilisateur, corps.conseiller_id)
    cabinet_id = resoudre_cabinet(
        session, utilisateur, corps.cabinet_id, corps.conseiller_id
    )
    # UNE ADRESSE DU CABINET N'EST JAMAIS CELLE D'UN LEAD
    # (`adresses_du_cabinet`) : la ligne
    # entre sans elle, comme une adresse fautive (`LigneImport._nettoyer_email`),
    # AVANT les doublons (deux lignes ne se ressemblent pas par une adresse qui
    # n'entrera pas) et avec la même joignabilité : sans téléphone, la ligne n'a
    # plus rien, 422 nommant la ligne comme `_joignable`, rien n'est écrit. Le
    # rapport d'import n'a pas de forme par ligne pour le dire : le journal
    # compte, sans la valeur.
    adresses = adresses_du_cabinet(session, cabinet_id)
    lignes: list[LigneImport] = []
    rangs_du_cabinet: set[int] = set()
    for rang, ligne in enumerate(corps.lignes):
        if ligne.email and cle_email(ligne.email) in adresses:
            if not (ligne.telephone or "").strip():
                raise ErreurApi(
                    "champs_invalides",
                    "Corps de requête invalide.",
                    422,
                    {f"lignes.{rang}": "Value error, Un lead sans téléphone ni email "
                     "ne peut être contacté."},
                )
            ligne = ligne.model_copy(update={"email": None})
            rangs_du_cabinet.add(rang)
        lignes.append(ligne)
    # Les doublons ne sont PAS créés : ni la
    # ligne qui en répète une autre du fichier, ni celle qui ressemble à une
    # fiche du périmètre. L'aperçu les a déjà montrés et retirés ; ce filet
    # couvre l'écran qui ne l'aurait pas fait, et la fiche créée entre les
    # deux.
    # Bornés au cabinet où les lignes entrent : chez un cabinet voisin, la
    # même personne est une autre relation client.
    verdicts = _verdicts(session, utilisateur, lignes, cabinet_id)
    rangs_doublons = {v.rang for v in verdicts}
    a_creer = [l for rang, l in enumerate(lignes) if rang not in rangs_doublons]
    # Les numéros en opposition ne rentrent jamais, d'aucun fichier :
    # écartés et comptés.
    a_creer_avant = len(a_creer)
    a_creer = [
        l for l in a_creer if not pot_commun.numero_en_opposition(session, l.telephone)
    ]
    oppositions_ecartees = a_creer_avant - len(a_creer)
    emails_du_cabinet = len(rangs_du_cabinet - rangs_doublons)
    lot = ImportLot(
        cabinet_id=cabinet_id,
        origine=corps.origine,
        nb_lignes=len(corps.lignes),
        auteur_id=utilisateur.id,
    )
    session.add(lot)
    session.flush()
    # raccourci: téléchargement des photos séquentiel et synchrone dans la
    # requête (jusqu'à 20 s par photo, redirections comprises :
    # `DELAI_TOTAL_SECONDES` de stockage_photos.py), BORNÉ : passé
    # `BUDGET_PHOTOS_SECONDES` cumulées, les photos suivantes ne sont plus
    # demandées et la ligne entre sans (comme un échec de téléchargement).
    # Plafond : un import de 500 lignes tient sous une minute de photos.
    # Aucun écran n'affiche de photo de personne. Upgrade si elles
    # reviennent à l'écran : tâche de fond avec sa propre session.
    debut_photos = monotonic()
    photos_abandonnees = 0
    ids_crees: list[uuid.UUID] = []
    for ligne in a_creer:
        # Id posé côté client (pas le server_default) : le nom de fichier de
        # la photo en a besoin avant l'insertion.
        personne_id = uuid.uuid4()
        ids_crees.append(personne_id)
        photo_url = None
        if ligne.photo_url:
            if monotonic() - debut_photos < BUDGET_PHOTOS_SECONDES:
                photo_url = telecharger_et_enregistrer(personne_id, ligne.photo_url)
            else:
                photos_abandonnees += 1
        session.add(
            Personne(
                id=personne_id,
                cabinet_id=cabinet_id,
                conseiller_id=corps.conseiller_id,
                statut="lead",
                statut_lead="nouveau",
                archive=False,
                origine=corps.origine,
                import_lot_id=lot.id,
                nom=ligne.nom,
                prenom=ligne.prenom,
                date_naissance=ligne.date_naissance,
                civilite=ligne.civilite,
                telephone=ligne.telephone,
                email=ligne.email,
                titre_poste=ligne.titre_poste,
                entreprise=ligne.entreprise,
                linkedin_url=ligne.linkedin_url,
                photo_url=photo_url,
                statut_lead_depuis=datetime.now(timezone.utc),
                **ligne.model_dump(include=CHAMPS_FICHE_IMPORT),
            )
        )
    for nouvelle in session.new:
        if isinstance(nouvelle, Personne) and nouvelle.import_lot_id == lot.id:
            pot_commun.poser_rgpd_par_defaut(nouvelle, aujourdhui_paris())
    # Ce que le fichier dit et qu'aucun champ ne reçoit : un commentaire de
    # la fiche, au nom de qui importe. Les personnes
    # d'abord : l'interaction n'a pas de relation ORM qui ordonnerait les
    # insertions, la clé étrangère refuserait.
    session.flush()
    for personne_id, ligne in zip(ids_crees, a_creer):
        if ligne.informations_supplementaires and ligne.informations_supplementaires.strip():
            session.add(Interaction(
                personne_id=personne_id,
                auteur_id=utilisateur.id,
                texte="Informations du fichier d'import :\n"
                + ligne.informations_supplementaires.strip(),
            ))
    session.commit()
    if emails_du_cabinet:
        _journal.warning(
            "import_leads_emails_du_cabinet_ecartes",
            extra={
                "evenement": {
                    "type": "import_leads_emails_du_cabinet_ecartes",
                    "import_lot_id": str(lot.id),
                    "nb": emails_du_cabinet,
                }
            },
        )
    if photos_abandonnees:
        _journal.warning(
            "import_leads_photos_abandonnees",
            extra={
                "evenement": {
                    "type": "import_leads_photos_abandonnees",
                    "import_lot_id": str(lot.id),
                    "nb": photos_abandonnees,
                }
            },
        )
    return ImportLeadsReponse(
        import_lot_id=lot.id,
        nb_importes=len(a_creer),
        lead_ids=ids_crees,
        # Compté sur les lignes créées : le nettoyage vit dans `LigneImport`
        # (`LigneImport`), et un doublon écarté n'est entré nulle part.
        nb_emails_ignores=sum(1 for ligne in a_creer if ligne.email_ignore),
        doublons=[DoublonLigne.model_validate(v, from_attributes=True) for v in verdicts],
        nb_oppositions_ecartees=oppositions_ecartees,
    )


def _verdicts(
    session: SessionSql,
    utilisateur: Utilisateur,
    lignes: Sequence[LigneImport | LigneDoublon],
    cabinet_id: uuid.UUID | None = None,
) -> list[Verdict]:
    return chercher_doublons(
        session,
        utilisateur,
        [
            Candidat(
                nom=ligne.nom,
                prenom=ligne.prenom,
                telephone=ligne.telephone,
                email=ligne.email,
                # Les deux lignes la portent (comme l'aperçu) : deux homonymes nés à des
                # dates différentes ne sont pas un doublon, ni à l'import ni à l'aperçu.
                date_naissance=ligne.date_naissance,
            )
            for ligne in lignes
        ],
        cabinet_id,
    )


@router.post("/crm/doublons", response_model=ReponseDoublons)
def verifier_doublons(
    corps: CorpsDoublons, session: SessionDep, utilisateur: UtilisateurDep
) -> ReponseDoublons:
    """Les doublons d'une liste de personnes à créer, SANS
    RIEN ÉCRIRE. L'aperçu de l'import les retire du lot, les modales d'ajout
    préviennent avant de créer (« Ajouter quand même »)."""
    return ReponseDoublons(
        doublons=[
            DoublonLigne.model_validate(v, from_attributes=True)
            for v in _verdicts(session, utilisateur, corps.lignes, corps.cabinet_id)
        ]
    )


def _lead_du_perimetre(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    id: uuid.UUID,
    verrouiller: bool = False,
) -> Personne:
    """Le lead visé, s'il est du périmètre. `verrouiller` pose un `FOR UPDATE` :
    deux écritures du journal sur le même lead se rangent l'une derrière
    l'autre au lieu de lire le même « dernier appel »."""
    requete = restreindre_au_perimetre(
        session,
        sa.select(Personne).where(Personne.id == id, Personne.statut == "lead"),
        utilisateur,
    )
    if verrouiller:
        requete = requete.with_for_update()
    personne = session.execute(requete).scalar_one_or_none()
    if personne is None:
        raise introuvable("Lead introuvable.")
    return personne


def _appels_du_lead(session: SessionDep, lead_id: uuid.UUID) -> list[AppelLeadElement]:
    auteur = aliased(Utilisateur, name="auteur")
    lignes = session.execute(
        sa.select(
            AppelLead.id,
            AppelLead.resultat,
            AppelLead.decroche,
            AppelLead.appele_le,
            AppelLead.date_prevue,
            AppelLead.commentaire,
            AppelLead.auteur_id,
            nom_affichage(auteur.prenom, auteur.nom).label("auteur_nom"),
        )
        .outerjoin(auteur, AppelLead.auteur_id == auteur.id)
        .where(AppelLead.personne_id == lead_id)
        .order_by(
            AppelLead.appele_le.desc(), AppelLead.created_at.desc(), AppelLead.id.desc()
        )
    ).all()
    return [AppelLeadElement(**ligne._mapping) for ligne in lignes]


@router.get("/leads/{id}/appels", response_model=ListeAppelsLead)
def lister_appels_lead(
    id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Le journal d'appels d'un lead, du plus récent au plus
    ancien."""
    _lead_du_perimetre(session, utilisateur, id)
    return {"elements": _appels_du_lead(session, id)}


@router.post("/leads/{id}/appels", response_model=LeadElement, status_code=201)
def enregistrer_appel_lead(
    id: uuid.UUID,
    corps: AppelLeadCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> LeadElement:
    """Enregistre un appel, le statut du lead en découle.
    La garde d'écriture est celle du routeur (`ECRITURE_DU_DOSSIER`), comme
    pour le PATCH."""
    lead = _lead_du_perimetre(session, utilisateur, id, verrouiller=True)
    enregistrer_appel(
        session,
        lead,
        utilisateur.id,
        corps.resultat,
        corps.date_prevue,
        corps.commentaire,
        info_donnee=corps.info_donnee,
    )
    session.commit()
    return _element_lead(session, id)


@router.delete("/leads/{id}/appels/dernier", response_model=LeadElement)
def annuler_dernier_appel_lead(
    id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> LeadElement:
    """Annule le dernier appel et rétablit l'état du
    précédent."""
    lead = _lead_du_perimetre(session, utilisateur, id, verrouiller=True)
    annuler_dernier_appel(session, lead)
    session.commit()
    return _element_lead(session, id)
