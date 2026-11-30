"""Suivi des signatures : un écran du menu, un seul tableau des documents de
conformité client partis en signature (DER, lettre de mission, bilan
patrimonial, contrôle LCB-FT).

Deux vues :
- `en_cours` : documents au statut `envoye_signature` expédiés par une
  enveloppe (sans enveloppe, un document n'est pas vraiment en cours) ;
- `signees` : documents signés depuis `JOURS_SIGNEES_RECENTES` jours ;
- `a_mettre_a_jour` : DER et lettres de mission signés avant le dernier
  changement de statut du cabinet (signal sans blocage, calculé à la lecture,
  voir `services/documents_a_mettre_a_jour.py`). Le drapeau `a_mettre_a_jour`
  se lit aussi sur les lignes des autres vues.

Relancer : la relance reste celle de l'enveloppe
(`POST /enveloppes-signature/{id}/relancer`), geste humain. L'écran la
propose quand le dossier attend depuis `JOURS_AVANT_RELANCE` jours, comptés
depuis l'envoi ou la dernière relance ; chaque ligne sert l'enveloppe en vol
qui porte son document.

raccourci: la dernière relance se lit sur les mails `relance_signature`
partis pour la PERSONNE après l'envoi (le mail n'est pas rattaché à son
document) : une relance pour un document de la personne compte pour ses
autres documents en vol. Upgrade : rattacher `email_programme` au document.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.models.crm import Personne
from app.models.emails import EmailProgramme
from app.models.organisation import Cabinet
from app.models.reglementaire import (
    DocumentGenere,
    EnveloppeDocument,
    EnveloppeSignature,
    SignataireDocument,
)
from app.schemas.dates import DatetimeZ
from app.services import documents_a_mettre_a_jour, horloge
from app.services.horloge import aujourdhui_paris
from app.services.personnes import (
    CONSEILLER_NOM,
    appliquer_filtres_equipe,
    joindre_conseiller,
    restreindre_au_perimetre,
    verifier_filtres_equipe,
)
from app.services.signature_electronique import titre_du_document

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

#: Jours sans réponse au-delà desquels l'écran propose « Relancer ».
JOURS_AVANT_RELANCE = 5
#: Fenêtre des « signées récemment ».
JOURS_SIGNEES_RECENTES = 30
#: Une liste à traiter, pas une archive. raccourci: `total` et
#: `nb_a_relancer` se comptent sur les lignes servies, plafonnées ici ;
#: upgrade : un `count()` séparé si un cabinet dépasse ce plafond en vol.
PLAFOND = 200


class PersonneSuivie(BaseModel):
    id: uuid.UUID
    nom: str
    prenom: str | None
    statut: str
    # `physique` ou `morale` : une société s'ouvre sur sa fiche société.
    nature: str


class LigneSuiviSignature(BaseModel):
    document_id: uuid.UUID
    type: str
    libelle: str
    personne: PersonneSuivie
    conseiller_nom: str | None
    # L'enveloppe en vol qui porte le document : c'est elle qui se relance.
    # Nulle dans la vue des signées.
    enveloppe_id: uuid.UUID | None
    envoyee_le: DatetimeZ | None
    signe_le: date | None
    date_limite: date | None
    en_retard: bool
    nb_signataires: int
    nb_signes: int
    derniere_relance_le: DatetimeZ | None
    jours_sans_reponse: int | None
    a_relancer: bool
    # DER ou lettre de mission signés avant un changement de statut du cabinet.
    a_mettre_a_jour: bool = False


class SuiviSignatures(BaseModel):
    elements: list[LigneSuiviSignature]
    total: int
    nb_a_relancer: int


def _envoyee_le_document() -> sa.ScalarSelect:
    """La date d'envoi de CE document : l'enveloppe qui l'a expédié. Pas de
    repli sur `finalise_le` ou `genere_le` : une ligne sans enveloppe n'est
    pas vraiment en cours de signature, elle ne doit pas apparaître."""
    return (
        sa.select(sa.func.max(EnveloppeSignature.envoyee_le))
        .select_from(EnveloppeDocument)
        .join(EnveloppeSignature, EnveloppeSignature.id == EnveloppeDocument.enveloppe_id)
        .where(EnveloppeDocument.document_genere_id == DocumentGenere.id)
        .correlate(DocumentGenere)
        .scalar_subquery()
    )


def _enveloppe_en_vol() -> sa.ScalarSelect:
    """L'enveloppe encore ouverte (`envoyee`) qui porte le document, la plus
    récente s'il y en avait plusieurs."""
    return (
        sa.select(EnveloppeSignature.id)
        .select_from(EnveloppeDocument)
        .join(EnveloppeSignature, EnveloppeSignature.id == EnveloppeDocument.enveloppe_id)
        .where(
            EnveloppeDocument.document_genere_id == DocumentGenere.id,
            EnveloppeSignature.statut == "envoyee",
        )
        .order_by(EnveloppeSignature.envoyee_le.desc())
        .limit(1)
        .correlate(DocumentGenere)
        .scalar_subquery()
    )


def _compte(*conditions: sa.ColumnElement) -> sa.ScalarSelect:
    return (
        sa.select(sa.func.count())
        .where(SignataireDocument.document_genere_id == DocumentGenere.id, *conditions)
        .correlate(DocumentGenere)
        .scalar_subquery()
    )


def _derniere_relance(envoyee_le: sa.ScalarSelect) -> sa.ScalarSelect:
    return (
        sa.select(sa.func.max(EmailProgramme.envoye_le))
        .where(
            EmailProgramme.personne_id == DocumentGenere.personne_id,
            EmailProgramme.type == "relance_signature",
            EmailProgramme.statut == "envoye",
            EmailProgramme.envoye_le >= envoyee_le,
        )
        .correlate(DocumentGenere)
        .scalar_subquery()
    )


def _jours_depuis(instant: datetime | None, aujourdhui: date) -> int | None:
    if instant is None:
        return None
    return (aujourdhui - horloge.date_paris(instant)).days


@router.get("/signatures/suivi", response_model=SuiviSignatures)
def suivi_des_signatures(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    vue: Literal["en_cours", "signees", "a_mettre_a_jour"] = "en_cours",
    conseiller_id: uuid.UUID | None = None,
    cabinet_id: uuid.UUID | None = None,
    reseau_id: uuid.UUID | None = None,
) -> dict:
    # La barre d'équipe des autres listes : cabinet ou réseau hors
    # périmètre, 404.
    verifier_filtres_equipe(session, utilisateur, cabinet_id, reseau_id)
    aujourdhui = aujourdhui_paris()
    envoyee_le = _envoyee_le_document()
    requete = joindre_conseiller(
        sa.select(
            DocumentGenere,
            Personne,
            CONSEILLER_NOM,
            envoyee_le.label("envoyee_le"),
            _enveloppe_en_vol().label("enveloppe_id"),
            Cabinet.statuts_modifies_le.label("statuts_modifies_le"),
            _derniere_relance(envoyee_le).label("derniere_relance_le"),
            _compte().label("nb_signataires"),
            _compte(SignataireDocument.signe_le.is_not(None)).label("nb_signes"),
            # Ceux que la relance peut joindre : sans eux, elle répond 409,
            # pas de bouton.
            _compte(
                SignataireDocument.signe_le.is_(None), SignataireDocument.email.is_not(None)
            ).label("nb_joignables"),
        )
        .select_from(DocumentGenere)
        .join(Personne, Personne.id == DocumentGenere.personne_id)
        .join(Cabinet, Cabinet.id == Personne.cabinet_id)
    )
    en_cours = vue == "en_cours"
    if en_cours:
        requete = requete.where(
            DocumentGenere.statut == "envoye_signature", envoyee_le.is_not(None)
        ).order_by(envoyee_le.asc(), DocumentGenere.id)
    elif vue == "a_mettre_a_jour":
        requete = requete.where(documents_a_mettre_a_jour.condition_sql()).order_by(
            DocumentGenere.signe_le.asc().nulls_last(), DocumentGenere.id
        )
    else:
        requete = requete.where(
            DocumentGenere.statut == "signe",
            DocumentGenere.signe_le >= aujourdhui - timedelta(days=JOURS_SIGNEES_RECENTES),
        ).order_by(DocumentGenere.signe_le.desc(), DocumentGenere.id)
    requete = appliquer_filtres_equipe(
        restreindre_au_perimetre(session, requete, utilisateur),
        conseiller_id, cabinet_id, reseau_id,
    )
    lignes = session.execute(requete.limit(PLAFOND)).all()

    elements = []
    for ligne in lignes:
        doc: DocumentGenere = ligne.DocumentGenere
        personne: Personne = ligne.Personne
        repere = max(
            (i for i in (ligne.envoyee_le, ligne.derniere_relance_le) if i is not None),
            default=None,
        )
        jours = _jours_depuis(repere, aujourdhui) if en_cours else None
        enveloppe_id = ligne.enveloppe_id if en_cours else None
        elements.append({
            "document_id": doc.id,
            "type": doc.type,
            "libelle": titre_du_document(doc.type),
            "personne": {
                "id": personne.id, "nom": personne.nom,
                "prenom": personne.prenom, "statut": personne.statut,
                "nature": personne.nature,
            },
            "conseiller_nom": ligne.conseiller_nom,
            "enveloppe_id": enveloppe_id,
            "envoyee_le": ligne.envoyee_le,
            "signe_le": doc.signe_le,
            "date_limite": doc.date_limite_signature,
            "en_retard": bool(
                en_cours and doc.date_limite_signature and doc.date_limite_signature < aujourdhui
            ),
            "nb_signataires": ligne.nb_signataires,
            "nb_signes": ligne.nb_signes,
            "derniere_relance_le": ligne.derniere_relance_le,
            "jours_sans_reponse": jours,
            "a_mettre_a_jour": documents_a_mettre_a_jour.est_a_mettre_a_jour(
                doc.type, doc.statut, doc.signe_le, doc.finalise_le,
                ligne.statuts_modifies_le,
            ),
            "a_relancer": (
                jours is not None
                and jours >= JOURS_AVANT_RELANCE
                and ligne.nb_joignables > 0
                and enveloppe_id is not None
            ),
        })
    return {
        "elements": elements,
        "total": len(elements),
        "nb_a_relancer": sum(1 for e in elements if e["a_relancer"]),
    }
