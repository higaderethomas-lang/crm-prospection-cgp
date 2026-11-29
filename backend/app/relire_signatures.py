"""Relecture de secours des demandes de signature Yousign.

`python -m app.relire_signatures` (cron toutes les 10 min, `deploy/crontab`) :
pour chaque compte Yousign `connecte`, relit chez Yousign au plus 20 demandes
en attente et conclut celles qui sont signées, comme le rappel
(`cycle_signature.conclure_demande`) ; prévient l'expéditeur d'un refus,
d'une expiration ou d'une suppression ; rapatrie un PDF signé manquant
(`app/services/relecture_signatures.py`).

Une panne de Yousign arrête le compte pour la passe, jamais ne le met « à
reconnecter » ; le cron fait le recul.
"""

import logging

# AVANT `relecture_signatures` : `cycle_signature` importé seul peut tomber
# dans un import circulaire qui passe par `reglementaire` (ImportError).
# L'API ne le voit pas, `app.main` charge `reglementaire` d'abord ; un cron,
# si. Tenu par
# `test_relecture_signatures::test_le_cron_s_importe_seul`.
import app.services.reglementaire  # noqa: F401
from app.db import Session
from app.battements import noter_passage
from app.journalisation import configurer_journalisation_cron
from app.services import relecture_signatures

logger = logging.getLogger(__name__)


def principal() -> None:
    configurer_journalisation_cron()
    with Session() as session:
        bilan = relecture_signatures.relire(session)
    print(
        f"relecture des signatures : {bilan['comptes']} comptes relus, "
        f"{bilan['relues']} demandes relues, {bilan['conclues']} conclues, "
        f"{bilan['notifiees']} notifications, {bilan['pdf_rapatries']} PDF rapatriés, "
        f"{bilan['comptes_en_panne']} comptes arrêtés sur panne"
    )
    # Le battement dit « la relecture lit » :
    # tous les comptes arrêtés sur panne, rien n'a été relu, il ne se note pas.
    # Aucun compte à relire, la passe a bien eu lieu.
    if bilan["comptes"] == 0 or bilan["comptes_en_panne"] < bilan["comptes"]:
        noter_passage("relire_signatures")


if __name__ == "__main__":
    principal()
