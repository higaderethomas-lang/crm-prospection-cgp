"""L'enveloppe de signature : N documents, une demande
chez le prestataire, un mail par signataire.

Le routeur ne porte que le périmètre, la lecture du corps et les DEUX
TRANSACTIONS : l'envoi est acquis avant tout appel réseau, la
référence s'écrit après. Les règles vivent dans
`services/enveloppe_signature.py`.
"""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter
from sqlalchemy.orm import Session as SessionSql

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.crm import Personne
from app.models.organisation import Utilisateur
from app.models.reglementaire import EnveloppeSignature
from app.routers.mails import EnvoyeurDep
from app.routers.reglementaire import relancer_signataires
from app.schemas.enveloppes_signature import ConfirmerEnveloppeCorps, CorpsEnveloppe
from app.services import enveloppe_signature, horloge
from app.services.personnes import personne_du_perimetre, restreindre_au_perimetre

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)


def _enveloppe_du_perimetre(
    session: SessionSql, utilisateur: Utilisateur, enveloppe_id: uuid.UUID
) -> EnveloppeSignature:
    requete = restreindre_au_perimetre(
        session,
        sa.select(EnveloppeSignature)
        .join(Personne, EnveloppeSignature.personne_id == Personne.id)
        .where(EnveloppeSignature.id == enveloppe_id),
        utilisateur,
    )
    enveloppe = session.execute(requete).scalar_one_or_none()
    if enveloppe is None:
        raise introuvable("Enveloppe introuvable.")
    return enveloppe


@router.post("/personnes/{personne_id}/enveloppes-signature", status_code=201)
def creer_enveloppe(
    personne_id: uuid.UUID,
    corps: CorpsEnveloppe,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """L'envoi. Gardes puis écriture en une transaction, commit,
    puis le prestataire, puis la référence."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    clients = [
        enveloppe_signature.SignataireClient(s.personne_id, s.nom, s.email)
        for s in corps.signataires
    ]
    index_par_personne = {s.personne_id: i for i, s in enumerate(corps.signataires)}
    if len(index_par_personne) != len(corps.signataires):
        raise ErreurApi("champs_invalides", "Un signataire ne figure qu'une fois.", 422)
    documents = []
    for d in corps.documents:
        designes = d.signataires if d.signataires is not None else list(index_par_personne)
        inconnus = [str(p) for p in designes if p not in index_par_personne]
        if inconnus:
            raise ErreurApi(
                "champs_invalides",
                "Un signataire de document doit être un signataire de l'enveloppe.",
                422,
                {"personnes": ", ".join(inconnus)},
            )
        documents.append(
            enveloppe_signature.DocumentDemande(
                d.document_id, tuple(index_par_personne[p] for p in designes)
            )
        )
    enveloppe, demande = enveloppe_signature.envoyer(
        session,
        utilisateur,
        personne,
        nom=corps.nom,
        expire_le=corps.expire_le,
        signataires=clients,
        documents=documents,
    )
    session.commit()
    enveloppe_signature.expedier(session, enveloppe, demande)
    session.refresh(enveloppe)
    return {
        **enveloppe_signature.element(session, enveloppe),
        "signature_electronique": enveloppe_signature.signal_signature(session, demande),
    }


@router.get("/personnes/{personne_id}/enveloppes-signature")
def lister_enveloppes(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    personne_du_perimetre(session, utilisateur, personne_id)
    return {
        "elements": [
            enveloppe_signature.element(session, e)
            for e in enveloppe_signature.lister(
                session, personne_id,
                titulaires_visibles=restreindre_au_perimetre(
                    session, sa.select(Personne.id), utilisateur
                ),
            )
        ]
    }


@router.get("/personnes/{personne_id}/enveloppes-signature/candidats")
def candidats_enveloppe(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """Ce que le wizard montre. La vérité des états est ici."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    return enveloppe_signature.candidats(session, utilisateur, personne)


@router.post("/enveloppes-signature/{enveloppe_id}/confirmer")
def confirmer_enveloppe(
    enveloppe_id: uuid.UUID,
    corps: ConfirmerEnveloppeCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    enveloppe = _enveloppe_du_perimetre(session, utilisateur, enveloppe_id)
    horloge.refuser_date_future(corps.date_signature, "date_signature")
    enveloppe_signature.confirmer(
        session, enveloppe, corps.date_signature, utilisateur.id
    )
    session.commit()
    session.refresh(enveloppe)
    return enveloppe_signature.element(session, enveloppe)


@router.post("/enveloppes-signature/{enveloppe_id}/refuser")
def refuser_enveloppe(
    enveloppe_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    enveloppe = _enveloppe_du_perimetre(session, utilisateur, enveloppe_id)
    enveloppe_signature.refuser(session, enveloppe)
    session.commit()
    session.refresh(enveloppe)
    return enveloppe_signature.element(session, enveloppe)


@router.post("/enveloppes-signature/{enveloppe_id}/annuler")
def annuler_enveloppe(
    enveloppe_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """L'annulation chez nous est acquise AVANT l'appel au prestataire, qui
    ne lève jamais : une panne de Yousign ne rend pas l'annulation
    impossible, elle laisse une demande orpheline que le rappel du
    prestataire ignorera, l'enveloppe n'étant plus `envoyee`."""
    enveloppe = _enveloppe_du_perimetre(session, utilisateur, enveloppe_id)
    reference = enveloppe_signature.annuler(session, enveloppe)
    session.commit()
    enveloppe_signature.annuler_chez_le_prestataire(
        session, utilisateur, [reference] if reference else []
    )
    session.refresh(enveloppe)
    return enveloppe_signature.element(session, enveloppe)


@router.post("/enveloppes-signature/{enveloppe_id}/relancer", status_code=201)
def relancer_enveloppe(
    enveloppe_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    envoyeur: EnvoyeurDep,
) -> dict:
    """Un mail au premier signataire en attente de l'enveloppe : la relance
    de signature, par le même chemin que la relance d'un document."""
    enveloppe = _enveloppe_du_perimetre(session, utilisateur, enveloppe_id)
    document = enveloppe_signature.premier_document_a_relancer(enveloppe, session)
    if document is None:
        raise ErreurApi(
            "aucun_signataire_a_relancer",
            "Aucun signataire avec une adresse n'attend sur cette enveloppe.",
            409,
        )
    return relancer_signataires(document.id, session, utilisateur, envoyeur)
