"""Schémas de la relance de pièces proposée au CGP."""

import uuid
from datetime import datetime

from pydantic import BaseModel, field_serializer

#: La convention de date de l'API vit à un seul endroit.
from app.schemas.dates import iso_z as _iso_z


class EtatRelanceProposee(BaseModel):
    """L'encart du journal. Hors proposition, `proposee` est faux
    et tout le reste est nul : l'encart ne se rend pas, il n'a pas d'aperçu
    à porter."""

    proposee: bool
    #: Jours métier (Europe/Paris) écoulés depuis la naissance du lien.
    jours: int | None
    lien_cree_le: datetime | None
    destinataire: str | None
    sujet: str | None
    corps: str | None

    @field_serializer("lien_cree_le")
    def _serialiser_dates(self, valeur: datetime | None) -> str | None:
        return _iso_z(valeur)


class RelanceEnvoyee(BaseModel):
    """La ligne posée dans la file des envois par le clic « Envoyer la
    relance ». `envoyer_le` est immédiat : le déclencheur la prend au
    passage suivant."""

    id: uuid.UUID
    destinataire: str
    envoyer_le: datetime

    @field_serializer("envoyer_le")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)  # type: ignore[return-value]
