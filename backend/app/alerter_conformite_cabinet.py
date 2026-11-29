"""Producteur des alertes d'échéance de conformité des cabinets.

`python -m app.alerter_conformite_cabinet` : pour chaque cabinet `actif`,
pose les notifications de la cloche et les mails regroupés
(`app/services/conformite_cabinet/alertes.py`). Aucune logique d'envoi : le
déclencheur générique `app/envoyer_emails.py` envoie ce qui est échu.

Quotidien (une fois par nuit suffit, l'anti-doublon tient 25 jours). Commit
par cabinet : une
panne sur un cabinet laisse les autres faits, rien de moitié écrit ; le passage
suivant reprend, l'anti-doublon de 25 jours rend la reprise sans coût.
"""

import logging

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.db import Session
from app.battements import noter_passage
from app.journalisation import configurer_journalisation_cron
from app.models.organisation import Cabinet
from app.services.conformite_cabinet.alertes import alerter_cabinet
from app.services.horloge import aujourdhui_paris

logger = logging.getLogger(__name__)


def alerter_cabinets(session: SessionSql, au=None) -> dict[str, int]:
    jour = au or aujourdhui_paris()
    ids = list(
        session.execute(
            sa.select(Cabinet.id).where(Cabinet.statut == "actif").order_by(Cabinet.id)
        ).scalars()
    )
    notifications = 0
    en_echec = 0
    for cabinet_id in ids:
        try:
            cabinet = session.get(Cabinet, cabinet_id)
            notifications += alerter_cabinet(session, cabinet, jour)
            session.commit()
        except Exception:
            logger.exception("Alertes de conformité : cabinet %s en échec", cabinet_id)
            session.rollback()
            en_echec += 1
    return {"cabinets": len(ids), "notifications": notifications, "en_echec": en_echec}


def principal() -> None:
    configurer_journalisation_cron()
    with Session() as session:
        bilan = alerter_cabinets(session)
    print(
        f"alertes de conformité des cabinets : {bilan['cabinets']} cabinets examinés, "
        f"{bilan['notifications']} notifications posées, {bilan['en_echec']} en échec"
    )
    noter_passage("alerter_conformite_cabinet")


if __name__ == "__main__":
    principal()
