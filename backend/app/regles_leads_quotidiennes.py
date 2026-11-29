"""Passage quotidien des règles de prospection sur les leads (`services/pot_commun`) :

1. la règle des trois mois (relance à plus de trois mois, ou trois mois sans
   action) rend le lead au pot commun de son cabinet ;
2. la purge RGPD efface les données des leads dont la date de purge est
   atteinte.

La clôture du mois (injoignables, pas intéressés, jamais appelés) reste un
geste du titulaire dans Mon cabinet.

`python -m app.regles_leads_quotidiennes`. Chaque passe est isolée : une passe
qui lève n'empêche pas l'autre. Sort en code 1 si une passe a levé.
"""

import logging
import sys

import sqlalchemy as sa

from app.battements import noter_passage
from app.db import Session
from app.journalisation import configurer_journalisation_cron
from app.models.organisation import Cabinet
from app.services import pot_commun
from app.services.horloge import aujourdhui_paris

logger = logging.getLogger(__name__)


def principal() -> None:
    configurer_journalisation_cron()
    echec = False
    jour = aujourdhui_paris()
    with Session() as session:
        try:
            cabinets = list(session.scalars(sa.select(Cabinet.id)))
            nb = pot_commun.appliquer_regle_des_trois_mois(session, cabinets, jour)
            session.commit()
            print(f"règle des trois mois : {nb} leads rendus au pot commun")
        except Exception:
            logger.exception("Règle des trois mois : passe en échec")
            session.rollback()
            echec = True
        try:
            nb = pot_commun.purger_leads_echus(session, jour)
            session.commit()
            print(f"purge RGPD : {nb} leads purgés")
        except Exception:
            logger.exception("Purge RGPD des leads : passe en échec")
            session.rollback()
            echec = True
    if echec:
        sys.exit(1)
    noter_passage("regles_leads_quotidiennes")


if __name__ == "__main__":
    principal()
