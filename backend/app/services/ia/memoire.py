"""La mémoire des lectures : relire le même document au même modèle ne repaie pas.

Une part notable des lectures porte sur un contenu déjà lu (un document
redéposé). En mémoire du process, bornée, pour les seules LECTURES (OCR,
classement) : une
rédaction se redemande pour être réécrite, elle ne se garde jamais ici.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict

CAPACITE = 128


class Memoire:
    def __init__(self, capacite: int = CAPACITE) -> None:
        self._capacite = capacite
        self._entrees: OrderedDict[str, object] = OrderedDict()
        self._verrou = threading.Lock()

    def lire(self, cle: str) -> object | None:
        with self._verrou:
            valeur = self._entrees.get(cle)
            if valeur is not None:
                self._entrees.move_to_end(cle)
            return valeur

    def garder(self, cle: str, valeur: object) -> None:
        with self._verrou:
            self._entrees[cle] = valeur
            self._entrees.move_to_end(cle)
            while len(self._entrees) > self._capacite:
                self._entrees.popitem(last=False)

    def vider(self) -> None:
        with self._verrou:
            self._entrees.clear()


def cle(*parties: object) -> str:
    """Empreinte stable d'une demande (modèle, consigne, contenu)."""
    brut = json.dumps(parties, sort_keys=True, ensure_ascii=False, default=repr)
    return hashlib.sha256(brut.encode()).hexdigest()


LECTURES = Memoire()
