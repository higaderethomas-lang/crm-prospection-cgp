"""Battements des crons.

Un cron qui ne tourne plus ne dirait rien : la ligne de crontab
échouerait dans un log du serveur que personne ne lit. Chaque cron touche son
battement en fin de passe réussie ; `/health/detail` (donc le heartbeat) dit
celui qui est périmé.
"""

import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import battements
from app.config import reglages



@pytest.fixture
def logs(tmp_path, monkeypatch):
    monkeypatch.setattr(reglages, "logs_dir", str(tmp_path))
    return tmp_path


def _vieillir(chemin: Path, heures: float) -> None:
    instant = time.time() - heures * 3600
    os.utime(chemin, (instant, instant))


def test_un_cron_quotidien_vieux_de_30_h_est_nomme(logs):
    battements.noter_passage("rafraichir_gels_avoirs")
    _vieillir(logs / "battements" / "rafraichir_gels_avoirs", 30)
    for nom in battements.CADENCES:
        if nom != "rafraichir_gels_avoirs":
            battements.noter_passage(nom)
    (anomalie,) = battements.battements_perimes()
    assert "rafraichir_gels_avoirs" in anomalie
    assert "30 h" in anomalie and "26 h" in anomalie


def test_frais_rien_a_dire(logs):
    for nom in battements.CADENCES:
        battements.noter_passage(nom)
    assert battements.battements_perimes() == []


def test_absent_tolere_pendant_une_cadence_apres_la_mise_en_service(logs):
    """La mise en service ne déclenche pas tout : un battement jamais écrit
    est toléré le temps de sa cadence, puis dit."""
    assert battements.battements_perimes() == []
    repere = logs / "battements" / battements.REPERE_MISE_EN_SERVICE
    assert repere.exists()
    _vieillir(repere, 2)
    perimes = battements.battements_perimes()
    # Deux heures : seuls les crons de dix minutes (seuil 1 h) sont en retard.
    assert sorted(re.search(r"`(\S+)`", p).group(1) for p in perimes) == sorted(
        nom for nom, cadence in battements.CADENCES.items() if cadence == "10 min"
    )
    assert all("jamais" in p for p in perimes)


def test_sans_logs_dir_aucun_controle(monkeypatch):
    monkeypatch.setattr(reglages, "logs_dir", None)
    battements.noter_passage("envoyer_emails")
    assert battements.battements_perimes() == []


def test_une_passe_qui_leve_ne_touche_pas_le_battement(logs, monkeypatch):
    from app import regles_leads_quotidiennes as cron

    def panne(*_args):
        raise RuntimeError("base injoignable")

    # Les handlers du cron resteraient posés sur la racine après le test.
    monkeypatch.setattr(cron, "configurer_journalisation_cron", lambda: None)
    monkeypatch.setattr(cron.pot_commun, "appliquer_regle_des_trois_mois", panne)
    monkeypatch.setattr(cron.pot_commun, "purger_leads_echus", lambda *_a: 0)
    with pytest.raises(SystemExit):
        cron.principal()
    assert not (logs / "battements" / "regles_leads_quotidiennes").exists()

    monkeypatch.setattr(cron.pot_commun, "appliquer_regle_des_trois_mois", lambda *_a: 0)
    cron.principal()
    assert (logs / "battements" / "regles_leads_quotidiennes").exists()


def test_anomalies_exploitation_porte_les_battements(logs, session):
    from app.controle_configuration import anomalies_exploitation

    battements.noter_passage("rafraichir_google")
    _vieillir(logs / "battements" / "rafraichir_google", 24 * 9)
    anomalies = anomalies_exploitation(session, datetime.now(timezone.utc))
    assert any("rafraichir_google" in a and "8 j" in a for a in anomalies)


def test_garde_chaque_cron_a_sa_cadence_et_note_son_passage():
    """Chaque tâche périodique de `CADENCES` existe, note son passage et
    configure la journalisation des crons."""
    import importlib
    import inspect

    for nom in battements.CADENCES:
        source = inspect.getsource(importlib.import_module("app." + nom))
        assert f'noter_passage("{nom}")' in source, nom
        assert "configurer_journalisation_cron()" in source, nom


def test_seuils():
    assert battements.SEUILS == {
        "10 min": timedelta(hours=1),
        "horaire": timedelta(hours=3),
        "journée": timedelta(hours=12),
        "quotidien": timedelta(hours=26),
        "quotidien long": timedelta(hours=30),
        "hebdomadaire": timedelta(days=8),
        "mensuel": timedelta(days=37),
    }
    assert set(battements.CADENCES.values()) <= set(battements.SEUILS)


