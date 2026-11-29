"""Schémas de la conformité du parcours de vente."""

from pydantic import BaseModel


class RappelsMailConformite(BaseModel):
    """Les lignes de rappel du mail de rendez-vous, par étape :
    servies pour que le front n'en porte plus de copie en dur."""

    lignes: dict[str, str]

