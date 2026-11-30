"""Le journal du coût de l'IA : une ligne par appel payé, son appelant, ses compteurs.

Le compteur se branche au point d'envoi, jamais chez l'appelant : un appelant
qui doit se compter lui-même finit par l'oublier, et des appels payés passent
pour « 0 appel ». L'appelant se lit sur la pile (`fichier:fonction`), pour
qu'une facture qui triple s'attribue. Un coup de mémoire ne coûte rien et ne s'écrit pas.

Un journal illisible ne fait jamais tomber l'appel : l'erreur se dit en
warning, l'appel compte pour rien.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import sqlalchemy as sa

journal = logging.getLogger(__name__)

_ICI = Path(__file__).resolve().parent
_RACINE_APP = _ICI.parents[1]
# Les méthodes du client Mistral sont la porte elle-même, pas un appelant.
_METHODES_DE_LA_PORTE = {
    "mistral_ocr.py": frozenset(
        {
            "_envoyer",
            "_post",
            "_journaliser",
            "ocr",
            "extraire",
            "transcrire",
            "extraire_conversation",
            "_json_ou_seconde_demande",
            "_lire_ou_redemander",
            "_journaliser_echec",
            # L'ancrage sert toutes les lectures (pièces, avis, conformité du
            # cabinet) : l'appelant est celui qui l'a demandé, sinon la
            # consommation par usage les confond.
            "_extraire_ancre",
        }
    ),
}


@dataclass(frozen=True)
class Appel:
    fournisseur: str
    modele: str
    appelant: str
    jetons_entree: int = 0
    jetons_sortie: int = 0
    pages: int = 0
    secondes_audio: float = 0.0
    cout_eur_ht: float | None = None
    geste: bool = False
    au_dela_du_plafond: bool = False
    cabinet_id: uuid.UUID | None = None
    utilisateur_id: uuid.UUID | None = None


def appelant(profondeur_max: int = 40) -> str:
    """Le premier cadre de la pile hors de la porte : `chemin/relatif.py:fonction`."""
    cadre = sys._getframe(1)
    for _ in range(profondeur_max):
        if cadre is None:
            break
        chemin = Path(cadre.f_code.co_filename)
        nom = cadre.f_code.co_name
        dans_la_porte = chemin.parent == _ICI or nom in _METHODES_DE_LA_PORTE.get(chemin.name, ())
        if not dans_la_porte:
            try:
                relatif = str(chemin.resolve().relative_to(_RACINE_APP))
            except ValueError:
                relatif = chemin.name
            return f"{relatif}:{nom}"
        cadre = cadre.f_back
    return "inconnu"


def _en_base(appel: Appel) -> None:
    from app.db import Session
    from app.models.plateforme import AppelIA

    with Session() as session:
        session.add(AppelIA(**asdict(appel)))
        session.commit()


# Remplacé par les tests (`tests/conftest.py`), jamais en production.
recepteur: Callable[[Appel], None] = _en_base


# Le coût du jour se relit en base au plus toutes les 30 s (une lecture par
# appel prendrait une connexion de plus au pool à chaque appel). Entre deux
# lectures, ce que CE process a payé s'ajoute : une boucle ne passe pas sous
# le plafond le temps du délai. Un compte par cabinet (`None` : hors cabinet).
DELAI_RELECTURE_S = 30.0
_verrou = threading.Lock()
_lu: dict[uuid.UUID | None, dict] = {}


def cout_du_jour_estime(cabinet_id: uuid.UUID | None = None) -> float:
    from app.services.horloge import aujourdhui_paris

    jour = aujourdhui_paris()
    with _verrou:
        lu = _lu.get(cabinet_id)
        frais = (
            lu is not None
            and lu["jour"] == jour
            and time.monotonic() - lu["a"] < DELAI_RELECTURE_S
        )
        if frais:
            return lu["cout"] + lu["depuis"]
    cout = cout_du_jour(cabinet_id)
    with _verrou:
        _lu[cabinet_id] = {"a": time.monotonic(), "jour": jour, "cout": cout, "depuis": 0.0}
    return cout


def _compter(appel: Appel) -> None:
    with _verrou:
        lu = _lu.get(appel.cabinet_id)
        if lu is not None:
            lu["depuis"] += appel.cout_eur_ht or 0.0


def oublier_le_cout_lu() -> None:
    with _verrou:
        _lu.clear()


def enregistrer(appel: Appel) -> None:
    _compter(appel)
    journal.info(
        "appel IA %s %s par %s : %s EUR HT%s",
        appel.fournisseur,
        appel.modele,
        appel.appelant,
        "?" if appel.cout_eur_ht is None else f"{appel.cout_eur_ht:.4f}",
        " (au-delà du plafond du jour, geste)" if appel.au_dela_du_plafond else "",
    )
    try:
        recepteur(appel)
    except Exception:  # noqa: BLE001 - le journal ne fait jamais tomber l'appel
        journal.warning("journal de l'IA illisible : appel non compté", exc_info=True)


def cout_du_jour(cabinet_id: uuid.UUID | None = None) -> float:
    """Somme des coûts estimés depuis minuit, heure de Paris, pour ce cabinet
    (`None` : les appels hors cabinet)."""
    from app.db import Session
    from app.models.plateforme import AppelIA
    from app.services.horloge import maintenant_paris

    minuit = maintenant_paris().replace(hour=0, minute=0, second=0, microsecond=0)
    with Session() as session:
        somme = session.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(AppelIA.cout_eur_ht), 0.0)).where(
                AppelIA.le >= minuit,
                AppelIA.cabinet_id.is_(None)
                if cabinet_id is None
                else AppelIA.cabinet_id == cabinet_id,
            )
        )
    return float(somme or 0.0)
