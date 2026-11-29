"""Checklist de conformité du parcours de vente : l'état par
personne, et le geste de cocher-décocher un document.

Le refus d'avancée et l'écriture des dérogations vivent dans le PATCH
d'étape (`app/routers/prospects.py`) ; ici, seulement la lecture et
les cases. Le référentiel des documents exigés par étape :
`app/services/conformite_etapes.py`."""

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from sqlalchemy.orm import Session as SessionSql, aliased

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.models.conformite_etapes import ConformiteEtape, DerogationConformite
from app.models.crm import Opportunite, Personne, QuestionnaireEnvoi
from app.models.organisation import Utilisateur
from app.schemas.conformite_etapes import (
    RappelsMailConformite,
)
from app.services import lcbft_controle, lcbft_declenchement
from app.services.conformite_etapes import (
    CASES_DERIVEES,
    DOCUMENTS_PAR_ETAPE,
)
from app.services.personnes import nom_affichage_py

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)


def _nom(prenom: str | None, nom: str | None) -> str | None:
    if not prenom and not nom:
        return None
    return nom_affichage_py(prenom, nom)


def _cases_derivees(
    session: SessionSql, personne_id: uuid.UUID
) -> dict[str, dict[str, Any]]:
    """L'état des cases que le contrôle LCB-FT décide.

    LE CONTRÔLE LE PLUS RÉCENT DE CHAQUE MODÈLE FAIT FOI, et lui seul. La
    vigilance est constante : un dossier ne reste pas complet sur un contrôle
    périmé, et un contrôle qui repasse en refus DÉCOCHE la case.

    UN REFUS PROPOSÉ NE COCHE RIEN. C'est une escalade, pas une étape
    franchie : la compter dans le « dossier complet » serait exactement à
    l'envers. Une vigilance RENFORCÉE, elle, coche - ce n'est pas un échec,
    c'est un contrôle qui a conclu, et ce qu'elle impose en plus
    (justificatifs, examen renforcé, visio) se tient ailleurs.
    """
    Auteur = aliased(Utilisateur, name="auteur_lcbft")
    lignes = session.execute(
        sa.select(
            QuestionnaireEnvoi.modele,
            QuestionnaireEnvoi.score,
            QuestionnaireEnvoi.niveau_retenu,
            QuestionnaireEnvoi.engagement_le,
            QuestionnaireEnvoi.valide_par,
            Auteur.prenom.label("auteur_prenom"),
            Auteur.nom.label("auteur_nom"),
        )
        .outerjoin(Auteur, QuestionnaireEnvoi.valide_par == Auteur.id)
        .where(
            QuestionnaireEnvoi.personne_id == personne_id,
            QuestionnaireEnvoi.modele.in_(tuple(CASES_DERIVEES.values())),
            QuestionnaireEnvoi.valide_le.is_not(None),
        )
        # `valide_le` puis `id` : deux contrôles figés dans la même
        # transaction partagent l'horodatage serveur, et l'ordre deviendrait
        # celui du plan d'exécution.
        .order_by(QuestionnaireEnvoi.valide_le.desc(), QuestionnaireEnvoi.id.desc())
    ).all()

    dernier: dict[str, Any] = {}
    for ligne in lignes:
        dernier.setdefault(ligne.modele, ligne)

    vierge = {"fait": False, "fait_le": None, "fait_par": None, "fait_par_nom": None}
    etats: dict[str, dict[str, Any]] = {}
    for case, modele in CASES_DERIVEES.items():
        ligne = dernier.get(modele)
        niveau = None
        if ligne is not None:
            niveau = lcbft_controle.niveau_effectif(ligne)
        if ligne is None or niveau == "refus_propose":
            etats[case] = dict(vierge)
            continue
        etats[case] = {
            "fait": True,
            "fait_le": ligne.engagement_le,
            "fait_par": ligne.valide_par,
            "fait_par_nom": _nom(ligne.auteur_prenom, ligne.auteur_nom),
        }
    return etats


def _etat(
    session: SessionSql, utilisateur: Utilisateur, personne: Personne
) -> dict[str, Any]:
    """L'état complet : checklist de l'opportunité (l'en cours, sinon la plus
    récente : la trace reste lisible après signature ou perte), TOUTES les
    dérogations de la personne (dénormalisées, elles survivent au cycle de
    vie des opportunités), et l'étape et le statut de l'opportunité servie."""
    personne_id = personne.id
    # LES CASES RLAB NE SONT SERVIES QUE SI LE LCB-FT EST DÛ.
    # Sur un dossier standard, une case « RLAB1 » vierge se lirait comme un
    # manque, alors qu'aucun contrôle n'est attendu.
    declenchement = lcbft_declenchement.declenchement_client(
        session, utilisateur, personne
    )
    lcbft_du = declenchement.requis
    servie = session.execute(
        sa.select(Opportunite.id, Opportunite.etape, Opportunite.statut)
        .where(Opportunite.personne_id == personne_id)
        .order_by(
            (Opportunite.statut == "en_cours").desc(),
            Opportunite.created_at.desc(),
        )
        .limit(1)
    ).one_or_none()
    opportunite_id = None if servie is None else servie.id

    cases: dict[tuple[str, str], Any] = {}
    if opportunite_id is not None:
        Auteur = aliased(Utilisateur, name="auteur_case")
        lignes = session.execute(
            sa.select(
                ConformiteEtape.etape,
                ConformiteEtape.document,
                ConformiteEtape.fait,
                ConformiteEtape.fait_le,
                ConformiteEtape.fait_par,
                Auteur.prenom.label("auteur_prenom"),
                Auteur.nom.label("auteur_nom"),
            )
            .outerjoin(Auteur, ConformiteEtape.fait_par == Auteur.id)
            .where(ConformiteEtape.opportunite_id == opportunite_id)
        ).all()
        cases = {(ligne.etape, ligne.document): ligne for ligne in lignes}

    derivees = _cases_derivees(session, personne_id)

    etapes = []
    for etape, documents in DOCUMENTS_PAR_ETAPE.items():
        elements = []
        for document in documents:
            if document in CASES_DERIVEES:
                # DÉRIVÉE du contrôle LCB-FT, jamais lue en base : une
                # case cochée à la main auparavant ne doit pas faire croire
                # à un contrôle qui n'a jamais eu lieu.
                if not lcbft_du:
                    continue
                elements.append({"document": document, **derivees[document]})
                continue
            ligne = cases.get((etape, document))
            if ligne is None or not ligne.fait:
                # Absente ou décochée : même état vierge.
                elements.append(
                    {
                        "document": document,
                        "fait": False,
                        "fait_le": None,
                        "fait_par": None,
                        "fait_par_nom": None,
                    }
                )
            else:
                elements.append(
                    {
                        "document": document,
                        "fait": True,
                        "fait_le": ligne.fait_le,
                        "fait_par": ligne.fait_par,
                        "fait_par_nom": _nom(ligne.auteur_prenom, ligne.auteur_nom),
                    }
                )
        etapes.append({"etape": etape, "documents": elements})

    Forceur = aliased(Utilisateur, name="forceur_derogation")
    derogations = [
        {
            "id": ligne.id,
            "etape_cible": ligne.etape_cible,
            "documents_manquants": ligne.documents_manquants,
            "force_le": ligne.force_le,
            "force_par": ligne.force_par,
            "force_par_nom": _nom(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in session.execute(
            sa.select(
                DerogationConformite.id,
                DerogationConformite.etape_cible,
                DerogationConformite.documents_manquants,
                DerogationConformite.force_le,
                DerogationConformite.force_par,
                Forceur.prenom.label("auteur_prenom"),
                Forceur.nom.label("auteur_nom"),
            )
            .outerjoin(Forceur, DerogationConformite.force_par == Forceur.id)
            .where(DerogationConformite.personne_id == personne_id)
            # Antichronologique, comme le journal ; `id` ferme
            # l'ordre à horodatage égal.
            .order_by(DerogationConformite.force_le.desc(), DerogationConformite.id)
        ).all()
    ]
    return {
        "etapes": etapes,
        "derogations": derogations,
        # Ce qu'il faut à la fiche pour savoir quoi dire : les
        # étapes déjà quittées sont celles dont les documents sont dus, les
        # suivantes sont le parcours à venir. Sans cette distinction, un
        # prospect neuf afficherait sept manquants et l'alerte deviendrait du
        # papier peint. Le statut, lui, dit si les cases sont cochables.
        "etape_courante": None if servie is None else servie.etape,
        "statut_opportunite": None if servie is None else servie.statut,
    }


@router.get("/conformite-etapes/rappels-mail", response_model=RappelsMailConformite)
def lire_rappels_mail(utilisateur: UtilisateurDep) -> dict[str, Any]:
    """Les lignes de rappel du mail de rendez-vous, par
    étape. Servies pour une seule raison : le front en portait
    une copie en dur (`PreparerMailRdv`), et le premier
    oubli de synchronisation aurait annoncé au conseiller un document qui
    n'existe plus. La source est `services/conformite_etapes`, à côté de la
    checklist qu'elles répètent."""
    from app.services.conformite_etapes import lignes_rappel_mail

    return {"lignes": lignes_rappel_mail()}


