"""Battements des crons : chaque passe réussie le dit, un cron mort se voit.

Chaque tâche périodique (`python -m app.<module>`, voir README.md) appelle
`noter_passage(nom)` en fin de passe RÉUSSIE ; `battements_perimes` en tire
une phrase par battement plus vieux que le seuil de sa cadence, lue par
`controle_configuration.anomalies_exploitation`, donc par `/health/detail`.
Le fichier vit dans `LOGS_DIR/battements/`. Sans `LOGS_DIR`, rien n'est écrit
ni contrôlé.
"""

import logging
import time
from datetime import timedelta
from pathlib import Path

from app.config import reglages

logger = logging.getLogger(__name__)

#: Seuil d'alerte par cadence : la cadence plus la marge d'une passe qui
#: s'étire (une collecte de nuit dure jusqu'à quatre heures).
SEUILS: dict[str, timedelta] = {
    "10 min": timedelta(hours=1),
    # Toutes les heures à la minute 20 (collecter_depot) : trois
    # passes manquées de suite avant d'alerter.
    "horaire": timedelta(hours=3),
    # Toutes les 30 min de 5h00 à 20h30 UTC : la nuit laisse 8 h 30 sans
    # passe, le seuil la couvre sans alerter (relire_agendas).
    "journée": timedelta(hours=12),
    "quotidien": timedelta(hours=26),
    # Une collecte de nuit qui finit vers 2h quand l'écran tenait le verrou,
    # puis vers 6h la nuit suivante, espace ses passes de 28 h.
    "quotidien long": timedelta(hours=30),
    "hebdomadaire": timedelta(days=8),
    # Le deuxième dimanche du mois (collecter_documents) : deux passes
    # normales peuvent être à 35 jours l'une de l'autre (2026-11-08 puis
    # 2026-12-13), plus la durée de la passe.
    "mensuel": timedelta(days=37),
}

#: Un battement par tâche périodique, du nom de son module. Garde :
#: `tests/test_battements.py`.
CADENCES: dict[str, str] = {
    "relire_signatures": "10 min",
    "envoyer_emails": "10 min",
    "relire_agendas": "journée",
    "rafraichir_gels_avoirs": "quotidien",
    "regles_leads_quotidiennes": "quotidien",
    "alerter_conformite_cabinet": "quotidien",
    "rafraichir_google": "hebdomadaire",
}

#: Posé au premier contrôle, jamais réécrit : un battement encore absent est
#: toléré le temps de sa cadence après lui, sinon la mise en service (ou un
#: volume neuf) déclencherait tout d'un coup.
REPERE_MISE_EN_SERVICE = ".mise_en_service"


def _dossier() -> Path | None:
    return Path(reglages.logs_dir) / "battements" if reglages.logs_dir else None


def noter_passage(nom: str) -> None:
    """Touche le battement `nom`. Ne lève jamais : la passe a fait son
    travail, un volume plein ne doit pas la faire sortir en erreur."""
    dossier = _dossier()
    if dossier is None:
        return
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / nom).touch()
    except OSError:
        logger.warning("Battement %s non écrit dans %s", nom, dossier, exc_info=True)


def _duree(age: timedelta) -> str:
    heures = int(age.total_seconds() // 3600)
    return f"{heures} h" if heures < 48 else f"{heures // 24} j"


def battements_perimes() -> list[str]:
    """Une phrase actionnable par cron sans passe réussie depuis plus que le
    seuil de sa cadence. Vide sans `LOGS_DIR`."""
    dossier = _dossier()
    if dossier is None:
        return []
    maintenant = time.time()
    repere = dossier / REPERE_MISE_EN_SERVICE
    try:
        if not repere.exists():
            dossier.mkdir(parents=True, exist_ok=True)
            repere.touch()
        mise_en_service = repere.stat().st_mtime
    except OSError:
        logger.warning("Repère des battements illisible dans %s", dossier, exc_info=True)
        mise_en_service = maintenant
    anomalies: list[str] = []
    for nom, cadence in CADENCES.items():
        seuil = SEUILS[cadence]
        try:
            age = timedelta(seconds=maintenant - (dossier / nom).stat().st_mtime)
        except FileNotFoundError:
            if timedelta(seconds=maintenant - mise_en_service) > seuil:
                anomalies.append(
                    f"Cron `{nom}` ({cadence}) : jamais de passe réussie depuis la "
                    f"mise en service des battements (seuil {_duree(seuil)}). Vérifier "
                    "sa ligne dans le crontab."
                )
            continue
        if age > seuil:
            anomalies.append(
                f"Cron `{nom}` ({cadence}) sans passe réussie depuis {_duree(age)} "
                f"(seuil {_duree(seuil)}) : la tâche ne tourne plus "
                "ou la passe échoue. Lire son log, puis la rejouer à la main."
            )
    return anomalies
