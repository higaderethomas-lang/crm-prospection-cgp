"""Profil d'une personne servi sur la liste des prospects.

`objectifs` ne vient PAS de la colonne `personne.objectifs` : aucun écran
n'écrit cette colonne. Le référentiel que le
conseiller remplit est l'onglet Objectifs du bilan, et c'est de là que la
liste se lit désormais (`bilan_foyer.objectifs_par_personne`).

Le profil investisseur (SRI, préférence ESG) est retiré avec la conformité
produit.
"""

from pydantic import BaseModel


class ProfilClient(BaseModel):
    objectifs: list[str] = []


def profil_de(personne, objectifs: list[str]) -> ProfilClient:  # noqa: ANN001, ARG001 - modèle SQLAlchemy
    """Profil d'une personne, tel que servi par l'API.

    `objectifs` est un PARAMÈTRE et non une lecture faite ici : il vient du
    bilan, qui se lit par lot pour ne pas faire un N+1 sur les listes."""
    return ProfilClient(objectifs=objectifs)
