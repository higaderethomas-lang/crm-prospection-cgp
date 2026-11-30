"""Schémas de l'analyse IA des rendez-vous."""

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.schemas.texte import SansOctetNul

# Un transcript vide ou blanc n'a rien à analyser : 422.
Transcript = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1), SansOctetNul
]


class CorpsAnalyseTranscript(BaseModel):
    transcript: Transcript


class ChampApplique(BaseModel):
    champ: str
    valeur: str
    # Jamais nulle : l'extraction pose `suppose` quand la certitude est
    # absente ou hors vocabulaire.
    certitude: str
    citation: str | None


class ChampAConfirmer(ChampApplique):
    proposition_id: uuid.UUID


class Conflit(BaseModel):
    proposition_id: uuid.UUID
    champ: str
    valeur_actuelle: str | None
    valeur_proposee: str
    certitude: str
    citation: str | None


class ReponseAnalyse(BaseModel):
    analyse_id: uuid.UUID
    resume: str
    connaissance_client: str
    champs_appliques: list[ChampApplique]
    a_confirmer: list[ChampAConfirmer]
    conflits: list[Conflit]
    patrimoine_ajoute: int
    # Lectures de passage du transcript que rien n'a pu lire, une par étape et
    # par passage : 0 quand tout a été lu.
    passages_perdus: int = 0


class ReponseAnalyseAudio(ReponseAnalyse):
    # Rendu sur les analyses AUDIO (le CGP relit ce que Voxtral a entendu) et
    # PDF (le texte extrait du document). Sur l'analyse d'un transcript collé,
    # il l'a déjà.
    transcript: str


class ElementProposition(BaseModel):
    id: uuid.UUID
    champ: str
    valeur: str
    valeur_actuelle: str | None
    citation: str | None
    certitude: str | None
    statut: str
    date_rdv: date


class ListePropositionsTranscript(BaseModel):
    elements: list[ElementProposition]


class CorpsActionProposition(BaseModel):
    action: Literal["adopter", "ecarter", "confirmer"]


class ReponseActionProposition(BaseModel):
    id: uuid.UUID
    statut: str
