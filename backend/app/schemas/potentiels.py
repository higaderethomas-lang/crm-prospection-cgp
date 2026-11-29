"""Schémas des potentiels business d'une personne.

Le business potentiel se SAISIT à la main, à chaque étape du pipe : PU
(prime unique), PP (prime périodique annualisée), PS (produits structurés)
et, pour les domaines non financiers, la prime annuelle HT. Aucune
proposition ni affaire ne vient l'ajuster ou le convertir.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z as _iso_z

# Valeurs de l'enum Postgres `domaine`.
DomaineLitteral = Literal[
    "epargne", "retraite", "prevoyance", "sante", "emprunteur", "immobilier"
]


def _serialiser_montant(valeur: Decimal | None) -> float:
    """Pydantic sérialise un `Decimal` en chaîne par défaut ; l'API sert un
    nombre JSON. Colonne nulle -> 0 en sortie (cohérent avec les totaux)."""
    return 0.0 if valeur is None else float(valeur)


class LigneCreationPotentiel(BaseModel):
    """Une ligne du corps de POST."""

    domaine: DomaineLitteral
    assureur_pressenti: str | None = None
    produit_pressenti: str | None = None
    montant_pu: Decimal = Field(default=Decimal("0"), ge=0, lt=10**12, decimal_places=2)
    montant_pp_annualise: Decimal = Field(
        default=Decimal("0"), ge=0, lt=10**12, decimal_places=2
    )
    montant_ps: Decimal = Field(default=Decimal("0"), ge=0, lt=10**12, decimal_places=2)
    prime_annuelle_ht: Decimal = Field(
        default=Decimal("0"), ge=0, lt=10**12, decimal_places=2
    )
    commentaire: str | None = None

    def a_montant_positif(self) -> bool:
        """Ligne valide si au moins un montant est strictement positif."""
        return any(
            montant > 0
            for montant in (
                self.montant_pu,
                self.montant_pp_annualise,
                self.montant_ps,
                self.prime_annuelle_ht,
            )
        )


class CorpsCreationPotentiels(BaseModel):
    lignes: list[LigneCreationPotentiel]


class PatchPotentiel(BaseModel):
    """Édition en place : absent = inchangé, `null` explicite = effacement.
    La distinction se fait par `exclude_unset` côté routeur, pas par ce
    schéma.

    `domaine` fait exception : la colonne est `NOT NULL` en base, un `null`
    explicite est donc refusé (422), pas silencieusement ignoré."""

    domaine: DomaineLitteral | None = None
    assureur_pressenti: str | None = None
    produit_pressenti: str | None = None
    montant_pu: Decimal | None = Field(default=None, ge=0, lt=10**12, decimal_places=2)
    montant_pp_annualise: Decimal | None = Field(
        default=None, ge=0, lt=10**12, decimal_places=2
    )
    montant_ps: Decimal | None = Field(default=None, ge=0, lt=10**12, decimal_places=2)
    prime_annuelle_ht: Decimal | None = Field(
        default=None, ge=0, lt=10**12, decimal_places=2
    )
    commentaire: str | None = None

    @field_validator("domaine", mode="before")
    @classmethod
    def _domaine_non_effacable(cls, valeur: object) -> object:
        if valeur is None:
            raise ValueError("domaine ne peut pas être effacé (null).")
        return valeur


class ElementPotentiel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    personne_id: uuid.UUID
    domaine: str
    assureur_pressenti: str | None
    produit_pressenti: str | None
    montant_pu: Decimal | None
    montant_pp_annualise: Decimal | None
    montant_ps: Decimal | None
    prime_annuelle_ht: Decimal | None
    commentaire: str | None
    auteur_id: uuid.UUID | None
    # Toujours nul : il n'y a pas d'affaire dans cette application. Gardé
    # pour la forme de l'API, qu'un écran porté lit sans condition.
    affaire_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime

    @field_serializer(
        "montant_pu", "montant_pp_annualise", "montant_ps", "prime_annuelle_ht"
    )
    def _serialiser_montants(self, valeur: Decimal | None) -> float:
        return _serialiser_montant(valeur)

    @field_serializer("created_at", "updated_at")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class TotauxPotentiel(BaseModel):
    montant_pu: Decimal
    montant_pp_annualise: Decimal
    montant_ps: Decimal
    prime_annuelle_ht: Decimal

    @field_serializer(
        "montant_pu", "montant_pp_annualise", "montant_ps", "prime_annuelle_ht"
    )
    def _serialiser_montants(self, valeur: Decimal) -> float:
        return float(valeur)


class EnveloppePotentiels(BaseModel):
    elements: list[ElementPotentiel]
    totaux: TotauxPotentiel
    # Étape de l'opportunité `en_cours`. Nulle = hors pipe (dossier signé,
    # prospect perdu ou en pause, jamais entré).
    etape_en_cours: str | None = None
    # L'ÉTAT DE PIPE de la personne : `en_cours`, `perdue`, `en_pause`,
    # `signee`, ou nul quand elle n'a JAMAIS eu d'opportunité.
    # `etape_en_cours` ne le distingue pas : elle est nulle dans les quatre
    # cas qui ne sont pas `en_cours`, et l'écran ne propose une étape
    # d'entrée que dans le dernier.
    statut_opportunite: Literal["en_cours", "perdue", "en_pause", "signee"] | None = None
    # `lead` ou `prospect`.
    statut_personne: str | None = None
    # Le conseiller de la fiche : la modale de business d'un lead pose la
    # date du premier rendez-vous sur SA grille d'agenda. Nuls = fiche sans
    # conseiller.
    conseiller_id: uuid.UUID | None = None
    conseiller_nom: str | None = None
    # Objectifs cochés au bilan patrimonial de la fiche (bilan COMMUN au
    # foyer, lu par `bilan_foyer`). Liste vide = rien de coché.
    objectifs_bilan: list[str] = []


class EnveloppeLignesCreees(BaseModel):
    elements: list[ElementPotentiel]


class ElementEstimation(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    etape: str
    etape_precedente: str | None
    montant_pu: Decimal | None
    montant_pp_annualise: Decimal | None
    montant_ps: Decimal | None
    prime_annuelle_ht: Decimal | None
    auteur_id: uuid.UUID | None
    auteur_nom: str | None
    created_at: datetime

    @field_serializer(
        "montant_pu", "montant_pp_annualise", "montant_ps", "prime_annuelle_ht"
    )
    def _serialiser_montants(self, valeur: Decimal | None) -> float:
        return _serialiser_montant(valeur)

    @field_serializer("created_at")
    def _serialiser_date(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class EnveloppeHistorique(BaseModel):
    elements: list[ElementEstimation]
