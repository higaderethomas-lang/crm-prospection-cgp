"""Schémas du journal unifié d'une personne."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, field_serializer

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z as _iso_z


class EntreeJournal(BaseModel):
    id: uuid.UUID
    type: Literal[
        "interaction", "rdv", "derogation_conformite", "piece_deposee",
        "verdict_piece", "email_envoye", "lien_depot", "criblage",
    ]
    date: datetime
    libelle: str
    auteur: str | None

    @field_serializer("date")
    def _serialiser_date(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class ListeJournal(BaseModel):
    elements: list[EntreeJournal]
    total: int
    page: int
    par_page: int


class DetailMailJournal(BaseModel):
    """Le contenu RÉELLEMENT envoyé d'un mail du journal.

    Servi à la demande, une ligne à la fois : le corps d'un mail pèse
    plusieurs kilo-octets et une page de journal en compte vingt-cinq.

    Ni date ni auteur : la ligne du journal les porte déjà, et le
    front les a en main quand il ouvre le détail. `destinataire` est le seul
    champ que la ligne ne dit pas, et c'est celui que le contrôle demande.
    """

    id: uuid.UUID
    sujet: str
    corps: str
    destinataire: str
