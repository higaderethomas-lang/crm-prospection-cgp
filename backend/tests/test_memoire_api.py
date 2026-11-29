"""Mesure horaire de la mémoire de l'API."""

import asyncio
import platform

import pytest

from app import memoire_api


class _FausseGlibc:
    def __init__(self) -> None:
        self.trims = 0

    def mallinfo2(self):
        class Info:
            uordblks = 300 * 1024 * 1024
            fordblks = 500 * 1024 * 1024

        return Info()

    def malloc_trim(self, _pad: int) -> int:
        self.trims += 1
        return 1


def test_la_mesure_ne_leve_pas_et_rend_none_hors_linux():
    if platform.system() == "Linux":
        pytest.skip("hors Linux seulement")
    assert memoire_api.mesurer_et_rendre() is None


def test_la_mesure_journalise_puis_rend(monkeypatch):
    evenements = []
    monkeypatch.setattr(
        memoire_api, "journaliser_evenement", lambda type_, **c: evenements.append((type_, c))
    )
    libc = _FausseGlibc()
    rss = iter([1200, 790])
    mesure = memoire_api.mesurer_et_rendre(libc=libc, lire_rss=lambda: next(rss))
    assert mesure == {"rss_mo": 1200, "malloc_en_usage_mo": 300, "malloc_libre_mo": 500, "rss_apres_trim_mo": 790}
    assert libc.trims == 1
    assert evenements == [("memoire_api", mesure)]


def test_une_glibc_en_panne_ne_leve_pas():
    class EnPanne:
        def mallinfo2(self):
            raise OSError("symbole absent")

    assert memoire_api.mesurer_et_rendre(libc=EnPanne(), lire_rss=lambda: 0) is None


def test_la_boucle_mesure_puis_attend_une_heure(monkeypatch):
    appels, attentes = [], []
    monkeypatch.setattr(memoire_api, "mesurer_et_rendre", lambda: appels.append(1))

    async def dormir(secondes):
        attentes.append(secondes)
        if len(attentes) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(memoire_api.asyncio, "sleep", dormir)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(memoire_api.boucle_horaire())
    assert len(appels) == 2
    assert attentes == [3600, 3600]
