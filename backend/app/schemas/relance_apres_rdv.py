"""Schémas de la relance d'après-rendez-vous proposée au CGP."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, field_serializer

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z as _iso_z


class EtatRelanceApresRdv(BaseModel):
    """L'encart de la fiche. Hors proposition, `proposee` est faux
    et tout le reste est nul : l'encart ne se rend pas, il n'a pas d'aperçu
    à porter. Même forme qu'`EtatRelanceProposee`, délibérément :
    le front en fait deux encarts jumeaux."""

    proposee: bool
    #: Jours métier (Europe/Paris) écoulés depuis le rendez-vous tenu.
    jours: int | None
    #: Le rendez-vous que cette relance suit. Il porte l'idempotence : une
    #: seule relance par rendez-vous, et le suivant en rouvre une neuve.
    rendez_vous_id: uuid.UUID | None
    rendez_vous_le: date | None
    destinataire: str | None
    sujet: str | None
    corps: str | None


class RelanceApresRdvEnvoyee(BaseModel):
    """La ligne posée dans la file d'envoi par le clic « Envoyer la
    relance ». `envoyer_le` est immédiat : le déclencheur la prend au
    passage suivant."""

    id: uuid.UUID
    destinataire: str
    envoyer_le: datetime

    @field_serializer("envoyer_le")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)  # type: ignore[return-value]
