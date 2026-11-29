"""Mémoire de l'API : une mesure par heure, puis `malloc_trim(0)`.

Un processus Python qui ouvre un fil par passe peut monter à plus d'un Go
en quelques minutes et se faire tuer par le noyau au plafond de son
conteneur ; `MALLOC_ARENA_MAX=2` divise ce pic par deux environ (glibc
donne une arène par fil, jusqu'à huit par cœur, et garde dans chacune la
mémoire libérée à son plus haut). L'API a ce profil : 40 fils d'anyio,
des rendus PDF Playwright, aucune mesure.
`MALLOC_ARENA_MAX: "2"` se pose dans l'environnement du conteneur ; ce
module rend la dérive lisible : un événement `memoire_api` par heure (RSS,
malloc en usage et libre retenu via `mallinfo2`, RSS après `malloc_trim(0)`).
Un RSS qui retombe après le trim dit la fragmentation (et la soigne) ; des Mo
« en usage » qui montent d'heure en heure disent une rétention.

Bibliothèque standard seule ; ne lève jamais, rend None hors Linux (macOS,
musl, glibc avant 2.33).
"""

import asyncio
import ctypes
import logging
from collections.abc import Callable

from app.journalisation import journaliser_evenement

logger = logging.getLogger(__name__)

INTERVALLE_SECONDES = 3600
_MO = 1024 * 1024
_INCONNUE = object()
_libc: object = _INCONNUE


class _MallInfo2(ctypes.Structure):
    _fields_ = [
        (nom, ctypes.c_size_t)
        for nom in (
            "arena", "ordblks", "smblks", "hblks", "hblkhd",
            "usmblks", "fsmblks", "uordblks", "fordblks", "keepcost",
        )
    ]


def glibc():
    """La glibc du processus avec `mallinfo2` et `malloc_trim`, ou None."""
    global _libc
    if _libc is _INCONNUE:
        try:
            libc = ctypes.CDLL("libc.so.6")
            libc.mallinfo2.restype = _MallInfo2
            libc.mallinfo2.argtypes = []
            libc.malloc_trim.restype = ctypes.c_int
            libc.malloc_trim.argtypes = [ctypes.c_size_t]
            _libc = libc
        except (OSError, AttributeError):
            _libc = None
    return _libc


def lire_rss_mo(chemin: str = "/proc/self/status") -> int:
    """RSS courant en Mo ; 0 si le fichier manque (hors Linux)."""
    try:
        with open(chemin, encoding="utf-8") as fichier:
            for ligne in fichier:
                if ligne.startswith("VmRSS:"):
                    return int(ligne.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def mesurer_et_rendre(
    libc=_INCONNUE, lire_rss: Callable[[], int] = lire_rss_mo
) -> dict[str, int] | None:
    """Mesure, journalise `memoire_api`, puis rend au système les pages libres
    de toutes les arènes. None sans glibc ou si la mesure échoue."""
    try:
        libc = glibc() if libc is _INCONNUE else libc
        if libc is None:
            return None
        info = libc.mallinfo2()
        rss = lire_rss()
        libc.malloc_trim(0)
        mesure = {
            "rss_mo": rss,
            "malloc_en_usage_mo": info.uordblks // _MO,
            "malloc_libre_mo": info.fordblks // _MO,
            "rss_apres_trim_mo": lire_rss(),
        }
        journaliser_evenement("memoire_api", **mesure)
        return mesure
    except Exception:  # noqa: BLE001 - une mesure en panne ne touche jamais l'API
        logger.warning("Mesure de la mémoire de l'API impossible", exc_info=True)
        return None


async def boucle_horaire() -> None:
    """Tâche du cycle de vie (`main._cycle_de_vie`) : une mesure au démarrage,
    puis une par heure. Hors de la boucle d'événements (`to_thread`) : le trim
    d'un gros tas prend des dizaines de millisecondes."""
    while True:
        await asyncio.to_thread(mesurer_et_rendre)
        await asyncio.sleep(INTERVALLE_SECONDES)
