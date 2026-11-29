"""Relecture des agendas Google des conseillers.

`python -m app.relire_agendas` (cron toutes les 30 minutes en journée,
`deploy/crontab`) : pour chaque conseiller qui garde un événement de
rendez-vous dans la fenêtre « hier à 90 jours », relit ces événements chez
Google ; un événement annulé ou disparu annule le rendez-vous (types
annulables seulement), un événement déplacé rejoue le report
(`app/services/relecture_agendas.py`).

Une panne de Google saute le conseiller pour la passe ; le cron fait le recul.
"""

import logging

# AVANT `relecture_agendas` : `app.routers.prospects`, qu'elle importe au
# moment de rejouer le report, tombe seul dans le cycle lcbft_controle ->
# reglementaire -> operations.etapes -> lcbft_controle (ImportError,
# préexistant, même cas que `app.relire_signatures`). Tenu par
# `test_relecture_agendas::test_le_cron_s_importe_et_relit_seul`.
import app.services.reglementaire  # noqa: F401
from app.battements import noter_passage
from app.db import Session
from app.journalisation import configurer_journalisation_cron
from app.services import relecture_agendas

logger = logging.getLogger(__name__)


def principal() -> None:
    configurer_journalisation_cron()
    with Session() as session:
        bilan = relecture_agendas.relire(session)
    print(
        f"relecture des agendas : {bilan['conseillers']} conseillers, "
        f"{bilan['relus']} événements relus, {bilan['annules']} rendez-vous annulés, "
        f"{bilan['deplaces']} reportés, {bilan['oublies']} événements oubliés, "
        f"{bilan['en_panne']} agendas en panne"
    )
    noter_passage("relire_agendas")


if __name__ == "__main__":
    principal()
