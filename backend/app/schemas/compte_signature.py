"""Corps et réponses du compte Yousign du cabinet."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CorpsCompteYousign(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    mot_de_passe: str = Field(min_length=1, max_length=200)
    workspace_id: str | None = Field(default=None, max_length=200)
    consentement: bool = False


class EspaceYousign(BaseModel):
    id: str
    nom: str


class EtatCompteYousign(BaseModel):
    configure: bool
    modifiable: bool
    email_masque: str | None
    espace: EspaceYousign | None
    etat: Literal["connecte", "a_reconnecter"] | None
    message: str | None
    dernier_controle_le: datetime | None
    consentement_le: datetime | None
    consentement_par: str | None
    cabinet_nom: str
