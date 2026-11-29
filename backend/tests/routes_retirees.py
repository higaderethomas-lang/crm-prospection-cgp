"""Deux gestes que l'écran ne sert plus, gardés pour les SEULS tests.

L'envoi unitaire d'un document (`POST /documents-reglementaires/{id}/signature/envoyer`)
et la signature constatée d'un signataire (`POST /signataires/{id}/signature`)
sont retirés de l'API servie : le front envoie par l'enveloppe Conformité
client et constate par elle. Les tests du cycle de signature (annulation,
refus, rappel Yousign, exemplaire signé...) s'en servent comme raccourci pour
poser un document `envoye_signature` ou une signature : `conftest` monte ce
routeur sur l'application de test uniquement. Le code est celui des routes
retirées, à l'identique ; il passe par les mêmes services que l'enveloppe.
"""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.crm import Personne
from app.models.reglementaire import DocumentGenere as DocumentGenereModele
from app.models.reglementaire import SignataireDocument
from app.routers.reglementaire import _document_du_perimetre, element_document
from app.schemas.reglementaire import (
    ConstaterSignatureCorps,
    ElementDocumentEnvoye,
    ElementDocumentGenere,
    EnvoyerSignatureCorps,
)
from app.services import bilan_foyer, cycle_signature, enveloppe_signature, horloge
from app.services.personnes import restreindre_au_perimetre

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)


@router.post(
    "/documents-reglementaires/{document_id}/signature/envoyer",
    response_model=ElementDocumentEnvoye,
)
def envoyer_en_signature(
    document_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    corps: EnvoyerSignatureCorps | None = None,
) -> dict:
    """Envoi en signature. Le corps est optionnel : sans lui, le
    client est l'unique signataire et aucune échéance n'est annoncée.

    L'adaptateur (`ServiceSignature`) est appelé **après le commit** de la
    transition gagnante, en deux temps. Sans prestataire configuré il ne fait
    rien et ne rend aucune référence : le document est `envoye_signature`, le
    conseiller le fait signer hors outil et constate chaque signature.
    Avec Yousign, la référence de la demande s'écrit dans une
    seconde transaction.

    **Deux transactions, et c'est la doctrine du repo, pas un détail.** Le
    prestataire, c'est une lecture du PDF puis quatre appels
    réseau (30 s chacun) : les tenir dans la transaction d'écriture
    immobiliserait une connexion du pool et les verrous de ligne jusqu'à deux
    minutes, ce que `finaliser_document` et `telecharger_pdf` s'interdisent
    déjà en toutes lettres. Et surtout, une panne du prestataire annulerait la
    transition ET les signataires posés : le geste qui marche sans
    prestataire se mettrait à échouer parce qu'on en a branché un.
    L'envoi est donc acquis d'abord, la référence ensuite."""
    document = _document_du_perimetre(session, utilisateur, document_id)
    personne = session.get(Personne, document.personne_id)
    # UNE ENVELOPPE D'UN DOCUMENT : l'envoi unitaire est le
    # cas particulier de l'envoi groupé, pas un autre chemin. Les gardes
    # (LCB-FT, bilan vide, statut), les signataires (le conseiller
    # devant, sur tous les types) et les deux transactions vivent dans le
    # service de l'enveloppe.
    if corps is not None and corps.signataires:
        clients = [
            enveloppe_signature.SignataireClient(l.personne_id, l.nom, l.email)
            for l in corps.signataires
        ]
    else:
        clients = [
            enveloppe_signature.SignataireClient(
                d.get("personne_id"), d["nom"], d.get("email")
            )
            for d in cycle_signature.signataires_par_defaut(
                session,
                personne,
                bilan_foyer.lire_bilan(session, utilisateur, personne),
            )
        ]
    try:
        enveloppe, demande = enveloppe_signature.envoyer(
            session,
            utilisateur,
            personne,
            nom=enveloppe_signature.libelle_du_document(session, document),
            expire_le=corps.date_limite if corps else None,
            signataires=clients,
            documents=[
                enveloppe_signature.DocumentDemande(
                    document.id, tuple(range(len(clients)))
                )
            ],
        )
    except ErreurApi as erreur:
        # Le contrat unitaire dit `statut_invalide` : il ne change pas.
        if erreur.code == "documents_non_finalises":
            raise ErreurApi(
                "statut_invalide",
                "Seul un document finalisé peut être envoyé en signature.",
                409,
            ) from erreur
        raise
    session.commit()
    enveloppe_signature.expedier(session, enveloppe, demande)
    session.refresh(document)
    return {
        **element_document(session, document),
        "signature_electronique": enveloppe_signature.signal_signature(session, demande),
    }


@router.post(
    "/signataires/{signataire_id}/signature",
    response_model=ElementDocumentGenere,
)
def constater_signature(
    signataire_id: uuid.UUID,
    corps: ConstaterSignatureCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """SIGNATURE CONSTATÉE : le conseiller marque qu'un signataire
    a signé. C'est ce qui fait tourner le cycle de bout en bout sans
    prestataire branché.

    Quand c'est la DERNIÈRE signature attendue, c'est la contre-signature :
    le document passe `signe`.

    CONSTATÉE veut dire PASSÉE : une date future est refusée."""
    horloge.refuser_date_future(corps.date, "date")

    ligne = session.execute(
        restreindre_au_perimetre(
            session,
            sa.select(SignataireDocument)
            .join(
                DocumentGenereModele,
                SignataireDocument.document_genere_id == DocumentGenereModele.id,
            )
            .join(Personne, DocumentGenereModele.personne_id == Personne.id)
            .where(SignataireDocument.id == signataire_id),
            utilisateur,
        )
    ).scalar_one_or_none()
    if ligne is None:
        raise introuvable("Signataire introuvable.")
    document = session.get(DocumentGenereModele, ligne.document_genere_id)
    horloge.refuser_signature_avant_generation(corps.date, [document.genere_le], "date")

    signataires = cycle_signature.constater_et_conclure(
        session, document, ligne, corps.date, utilisateur.id
    )
    session.commit()
    return element_document(session, document, signataires)
