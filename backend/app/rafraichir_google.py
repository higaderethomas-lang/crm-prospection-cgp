"""Rafraîchissement périodique des boîtes Google connectées.

`python -m app.rafraichir_google` : pour chaque CGP qui a connecté sa boîte,
échange le refresh token contre un access token, qu'on jette aussitôt. Seul
compte l'USAGE : il remet les deux compteurs de Google à zéro.

POURQUOI CE CRON EXISTE. Deux échéances courent en permanence : le refresh
token meurt après SIX MOIS SANS USAGE, et Google supprime les clients OAuth
restés inutilisés aussi longtemps. Un CGP qui ne fait avancer aucune étape
pendant six mois perdrait sa connexion sans rien avoir fait de mal. Hebdomadaire
suffit très largement (26 occasions de rattraper une panne avant l'échéance) ;
c'est le sens de la ligne de cron de `deploy/README.md`.

Google ne fait PAS tourner le refresh token : la réponse ne contient pas de
nouveau jeton, celui d'origine reste valable. Rien à réécrire, donc, sauf sur
révocation.

Pas de `exiger_base_locale` : ce n'est pas un seed, c'est le chemin
d'exploitation normal, comme `app/envoyer_emails.py`.
"""

import logging
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.db import Session
from app.battements import noter_passage
from app.journalisation import configurer_journalisation_cron
from app.models.emails import CompteGoogle
from app.services import gmail_auth
from app.services.chiffrement import CleChiffrementAbsente, dechiffrer

logger = logging.getLogger(__name__)

# Le refus par lequel Google dit que le jeton est mort pour de bon : accès
# révoqué par le CGP, mot de passe changé, ou six mois passés. Distinct d'une
# panne passagère, qui ne doit rien effacer.
REFUS_DEFINITIF = "invalid_grant"


def effacer_connexion_revoquee(compte: CompteGoogle) -> None:
    """Efface le jeton et l'adresse d'une boîte que Google a révoquée
    (`invalid_grant`), sans commiter : l'appelant le fait. Partagée avec le
    déclencheur d'envoi (`app/envoyer_emails.py`), qui apprend la
    révocation au premier envoi au lieu d'attendre le passage hebdomadaire.

    raccourci: on efface sur invalid_grant sans distinguer une révocation
    individuelle d'un changement de client OAuth, qui révoquerait tout le
    monde d'un coup. Upgrade si ça arrive : refuser d'effacer quand toute la
    passe est révoquée."""
    compte.refresh_token = None
    compte.adresse = None
    logger.warning(
        "google_jeton_revoque",
        extra={
            "evenement": {
                "type": "google_jeton_revoque",
                "utilisateur_id": str(compte.utilisateur_id),
            }
        },
    )


def rafraichir_comptes(session: SessionSql) -> dict[str, int]:
    """Rafraîchit chaque boîte connectée. Renvoie le bilan (`comptes`,
    `rafraichis`, `revoques`, `echecs`). Commite elle-même, compte par compte :
    une panne au milieu du lot laisse acquis ce qui a été fait."""
    if not (
        reglages.google_client_id
        and reglages.google_client_secret
        and reglages.cle_chiffrement_secrets
    ):
        return {"comptes": 0, "rafraichis": 0, "revoques": 0, "echecs": 0}

    comptes = list(
        session.execute(
            sa.select(CompteGoogle).where(CompteGoogle.refresh_token.is_not(None))
        ).scalars()
    )
    bilan = {"comptes": len(comptes), "rafraichis": 0, "revoques": 0, "echecs": 0}

    for compte in comptes:
        try:
            refresh_token = dechiffrer(compte.refresh_token)
        except (CleChiffrementAbsente, ValueError):
            # Colonne illisible (clé tournée) : ni un succès ni une
            # révocation, ce compte-là ne doit pas faire tomber le lot.
            logger.warning(
                "google_jeton_illisible",
                extra={
                    "evenement": {
                        "type": "google_jeton_illisible",
                        "utilisateur_id": str(compte.utilisateur_id),
                    }
                },
            )
            bilan["echecs"] += 1
            continue
        try:
            gmail_auth.rafraichir_jeton(
                reglages.google_client_id,
                reglages.google_client_secret,
                refresh_token,
            )
        except gmail_auth.ErreurGoogle as erreur:
            if REFUS_DEFINITIF in str(erreur):
                # La boîte est déconnectée pour de bon : on efface, sinon
                # l'application afficherait « connectée » et le cron d'envoi
                # retenterait éternellement.
                effacer_connexion_revoquee(compte)
                bilan["revoques"] += 1
            else:
                bilan["echecs"] += 1
            session.commit()
            continue
        except Exception:
            logger.exception("rafraichissement_google_echoue")
            bilan["echecs"] += 1
            session.commit()
            continue
        compte.rafraichi_le = datetime.now(timezone.utc)
        bilan["rafraichis"] += 1
        session.commit()

    return bilan


def principal() -> None:
    configurer_journalisation_cron()
    with Session() as session:
        bilan = rafraichir_comptes(session)
    print(
        f"boîtes Google : {bilan['comptes']} connectées, "
        f"{bilan['rafraichis']} rafraîchies, {bilan['revoques']} révoquées, "
        f"{bilan['echecs']} en échec"
    )
    noter_passage("rafraichir_google")


if __name__ == "__main__":
    principal()
