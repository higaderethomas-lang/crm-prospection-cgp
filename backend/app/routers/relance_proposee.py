"""Relance de pièces proposée au CGP.

Deux routes : l'état de la proposition pour une personne, et l'envoi d'un
clic. Le calcul et la pose dans la file vivent dans
`app/services/relance_proposee.py` ; ce module ne fait que le périmètre,
la traduction en JSON et le 409 du cas « plus proposée ».

Router à part et pas une clé de plus sur le journal : le journal
est un agrégat en LECTURE de ce qui s'est passé, la proposition est une
action à venir. Elle s'affiche en tête du journal côté écran, elle ne s'y
range pas côté API.
"""

import uuid

from fastapi import APIRouter

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi
from app.schemas.relance_proposee import EtatRelanceProposee, RelanceEnvoyee
from app.services import relance_proposee
from app.services.personnes import personne_du_perimetre

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)


@router.get(
    "/personnes/{personne_id}/relance-proposee",
    response_model=EtatRelanceProposee,
)
def lire_relance_proposee(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> EtatRelanceProposee:
    """L'état de la proposition : proposée ou non, depuis combien
    de jours le lien est muet, et le mail prêt à partir. Rendu à la
    signature du CGP connecté : c'est lui qui l'enverra."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    etat = relance_proposee.etat(session, personne, utilisateur.id)
    return EtatRelanceProposee(**vars(etat))


@router.post(
    "/personnes/{personne_id}/relance-proposee/envoi",
    response_model=RelanceEnvoyee,
    status_code=201,
)
def envoyer_relance_proposee(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> RelanceEnvoyee:
    """Le clic « Envoyer la relance » : pose le mail dans la file des
    mails programmés avec une échéance immédiate et annule la relance
    automatique J+7
    encore en attente. Aucun corps en entrée : le serveur rend le mail
    lui-même, comme tous ceux de la file (un aperçu affiché n'est pas un
    brouillon éditable).

    Idempotent : un second clic rend la MÊME ligne, 201 aussi (même forme
    qu'une ligne créée ou réutilisée). 409 `relance_non_proposee` si
    l'état a changé entre l'affichage et le clic (pièce déposée, lien
    révoqué, prospect perdu)."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    ligne = relance_proposee.poser_relance(session, personne, utilisateur.id)
    if ligne is None:
        raise ErreurApi(
            "relance_non_proposee",
            "La relance n'est plus proposée pour ce contact.",
            409,
        )
    reponse = RelanceEnvoyee(
        id=ligne.id, destinataire=ligne.destinataire, envoyer_le=ligne.envoyer_le
    )
    session.commit()
    return reponse
