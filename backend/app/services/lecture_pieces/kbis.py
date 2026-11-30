"""Lecture déterministe d'un extrait Kbis.

Le Kbis alimente le volet **Patrimoine professionnel** du bilan, en
champs scalaires : le client détient des parts de société, laquelle, sous
quelle forme. La VALORISATION n'en vient pas : un Kbis porte le capital
social, qui n'est pas la valeur des parts du client. La confondre
gonflerait un patrimoine ; elle reste au conseiller.
"""

import re

from pydantic import BaseModel

from app.services.lecture_pieces.communs import (
    valeur_apres_ancre,
)

_SIREN = re.compile(r"\b(\d{3}[\s.]?\d{3}[\s.]?\d{3})\b")

_LIBELLES_KBIS = [
    "immatriculation au rcs, numero", "immatriculation au rcs", "numero rcs",
    "numero siren", "siren", "date d'immatriculation",
    "denomination ou raison sociale", "denomination", "raison sociale",
    "forme juridique", "capital social", "adresse du siege", "siege social",
    "activite principale (code ape)", "activite principale declaree",
    "activite principale", "activite", "duree de la personne morale",
    "gerant", "gerante", "president", "presidente", "directeur general",
    "commissaire aux comptes", "n. de gestion", "numero de gestion",
    "greffe", "date de cloture de l'exercice social",
]


class ChampsKbis(BaseModel):
    """Ce qu'on lit d'un Kbis, et ce que l'IA remplit à défaut."""

    denomination: str | None = None
    forme_juridique: str | None = None
    siren: str | None = None
    activite: str | None = None
    adresse_siege: str | None = None


def valider_siren(siren: str) -> bool:
    """Clé de Luhn du SIREN. C'est elle qui distingue un vrai SIREN d'un
    numéro de neuf chiffres croisé au passage (référence de dossier,
    téléphone sans espaces).

    Exception connue non gérée : La Poste (356000000), hors Luhn.
    """
    nu = re.sub(r"[\s.]", "", siren)
    if not re.fullmatch(r"\d{9}", nu):
        return False
    total = 0
    for rang, chiffre in enumerate(reversed(nu)):
        valeur = int(chiffre)
        if rang % 2 == 1:
            valeur *= 2
            if valeur > 9:
                valeur -= 9
        total += valeur
    return total % 10 == 0


def _premier_siren_valide(texte: str) -> str | None:
    for brut in _SIREN.findall(texte):
        candidat = re.sub(r"[\s.]", "", brut)
        if valider_siren(candidat):
            return candidat
    return None


def lire_kbis(texte: str) -> ChampsKbis | None:
    """Les champs d'un Kbis, ou None si la règle ne conclut pas.

    **Garde de conclusion** : sans SIREN VALIDE et sans
    dénomination, on ne conclut pas. La clé de Luhn est ce qui évite de
    prendre un numéro de dossier pour un SIREN et de nommer une société
    qui n'existe pas.
    """
    if not texte or not texte.strip():
        return None
    siren = _premier_siren_valide(texte)
    denomination = valeur_apres_ancre(
        texte,
        ["denomination ou raison sociale", "raison sociale", "denomination"],
        libelles=_LIBELLES_KBIS,
    )
    if not (siren and denomination):
        return None

    return ChampsKbis(
        denomination=denomination,
        forme_juridique=valeur_apres_ancre(
            texte, ["forme juridique"], libelles=_LIBELLES_KBIS
        ),
        siren=siren,
        activite=valeur_apres_ancre(
            texte,
            ["activite principale declaree", "activite principale", "activite"],
            libelles=_LIBELLES_KBIS,
        ),
        adresse_siege=valeur_apres_ancre(
            texte, ["adresse du siege", "siege social"], libelles=_LIBELLES_KBIS
        ),
    )
