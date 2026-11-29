"""Relance d'après-rendez-vous proposée au CGP.

Deux routes : l'état de la proposition pour une personne, et l'envoi d'un
clic. Le calcul et la pose dans la file vivent dans
`app/services/relance_apres_rdv.py` ; ce module ne fait que le périmètre, la
traduction en JSON et le 409 du cas « plus proposée ».

Router à part et pas une clé de plus sur le journal, même motif que
son jumeau : le journal est un agrégat en LECTURE de ce qui s'est passé, la
proposition est une action à venir.
"""

import uuid

from fastapi import APIRouter

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi
from app.schemas.relance_apres_rdv import (
    EtatRelanceApresRdv,
    RelanceApresRdvEnvoyee,
)
from app.services import relance_apres_rdv
from app.services.personnes import personne_du_perimetre

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)


@router.get(
    "/personnes/{personne_id}/relance-apres-rdv",
    response_model=EtatRelanceApresRdv,
)
def lire_relance_apres_rdv(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> EtatRelanceApresRdv:
    """L'état de la proposition : proposée ou non, depuis combien de
    jours le rendez-vous est tenu sans suite, et le mail prêt à partir. Rendu
    à la signature du CGP connecté : c'est lui qui l'enverra."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    etat = relance_apres_rdv.etat(session, personne, utilisateur.id)
    return EtatRelanceApresRdv(**vars(etat))


@router.post(
    "/personnes/{personne_id}/relance-apres-rdv/envoi",
    response_model=RelanceApresRdvEnvoyee,
    status_code=201,
)
def envoyer_relance_apres_rdv(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> RelanceApresRdvEnvoyee:
    """Le clic « Envoyer la relance » : pose le mail dans la file avec une
    échéance immédiate. Aucun corps en entrée : le serveur rend le mail
    lui-même, comme tous ceux de la file (un aperçu affiché
    n'est pas un brouillon éditable).

    Idempotent : un second clic rend la MÊME ligne, 201 aussi. 409
    `relance_non_proposee` si l'état a changé entre l'affichage et le clic
    (rendez-vous replanifié, prospect perdu)."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    ligne = relance_apres_rdv.poser_relance(session, personne, utilisateur.id)
    if ligne is None:
        raise ErreurApi(
            "relance_non_proposee",
            "La relance n'est plus proposée pour ce contact.",
            409,
        )
    reponse = RelanceApresRdvEnvoyee(
        id=ligne.id, destinataire=ligne.destinataire, envoyer_le=ligne.envoyer_le
    )
    session.commit()
    return reponse
