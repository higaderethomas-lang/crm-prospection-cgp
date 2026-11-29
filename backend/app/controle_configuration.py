"""Ce que la configuration et l'exploitation taisent, et qu'elles ne
devraient pas.

Aucun de ces contrôles n'empêche l'API de démarrer : ils rendent l'anomalie
VISIBLE (une ligne de journal en ERREUR au démarrage, un événement
`configuration_anomalie`, et `/health/detail`). Les anomalies d'exploitation
sont des états de base : registre des gels jamais chargé ou périmé, mails
envoyables en retard, crons sans battement.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session as SessionSql

from app import battements, envoyer_emails
from app.config import reglages
from app.db import Session
from app.journalisation import journaliser_evenement
from app.services import criblage
from app.services.horloge import aujourdhui_paris

logger = logging.getLogger(__name__)

# Au-delà, une ligne envoyable encore en attente est une anomalie d'exploitation.
RETARD_ENVOI_ANOMALIE = timedelta(hours=2)


def anomalies_configuration() -> list[str]:
    """La liste des replis de configuration actifs, chacun dit en une phrase
    actionnable. Vide quand tout va bien : un contrôle qui parle toujours ne
    se lit plus."""
    anomalies: list[str] = []
    if len(reglages.jwt_secret) < 32:
        anomalies.append(
            "JWT_SECRET fait moins de 32 caractères : les jetons de session "
            "sont trop faciles à forger. En générer un avec "
            "`python -c \"import secrets; print(secrets.token_urlsafe(48))\"`."
        )
    if not reglages.cle_chiffrement_secrets:
        anomalies.append(
            "CLE_CHIFFREMENT_SECRETS absente : les liens de dépôt, la connexion "
            "Google et le compte Yousign refuseront de s'enregistrer."
        )
    return anomalies


def journaliser_anomalies_configuration() -> None:
    """Appelée au démarrage (`main._cycle_de_vie`). Une ligne de journal en
    ERREUR par anomalie, plus un événement structuré : `docker logs` comme le
    flux d'événements portent la même information, et le déploiement n'a plus
    besoin d'aller la chercher."""
    for anomalie in anomalies_configuration():
        logger.error("Configuration : %s", anomalie)
        journaliser_evenement("configuration_anomalie", detail=anomalie)


def anomalies_exploitation(
    session: SessionSql, maintenant: datetime | None = None
) -> list[str]:
    """Les états de base qui dégradent un geste réglementaire en silence.
    Vide dans le cas courant (cron des gels passé cette semaine), une phrase
    actionnable sinon.

    Le seuil des gels est CELUI du criblage (`registre_utilisable`, 7
    jours) : le contrôle colle au moteur, il ne crie ni avant ni après lui.

    Les mails programmés : une ligne
    envoyable qui attend depuis plus de `RETARD_ENVOI_ANOMALIE` dit que le
    cron d'envoi ne tourne plus, ou que Gmail refuse tout. Le cron passe
    toutes les quelques minutes : deux heures ne s'expliquent pas autrement.

    Les battements des crons (`deploy/sonde_worker.py`) : une phrase par cron de `deploy/crontab` sans
    passe réussie depuis le seuil de sa cadence (`app/battements.py`).
    """
    anomalies: list[str] = []
    en_retard = envoyer_emails.lignes_en_retard(
        session, maintenant or datetime.now(timezone.utc), RETARD_ENVOI_ANOMALIE
    )
    if en_retard:
        anomalies.append(
            f"{en_retard} mail(s) programmé(s) envoyable(s) en attente depuis plus "
            f"de {int(RETARD_ENVOI_ANOMALIE.total_seconds() // 3600)} h : le cron "
            "d'envoi (deploy/crontab) ne tourne plus ou Gmail refuse tout. Lire "
            "le journal `envoi_gmail_echoue` et relancer `python -m app.envoyer_emails`."
        )

    dernier = criblage.dernier_import(session)
    if dernier is None:
        anomalies.append(
            "Registre des gels d'avoirs JAMAIS chargé : le criblage rend "
            "« indisponible » et le rapport LCB-FT part en « reste à "
            "vérifier ». Premier chargement : "
            "`python -m app.rafraichir_gels_avoirs` (le cron de 3h45, "
            "deploy/crontab, prend ensuite le relais)."
        )
    else:
        age = aujourdhui_paris() - dernier.importe_le
        if age > timedelta(days=criblage.JOURS_AVANT_PEREMPTION):
            anomalies.append(
                f"Registre des gels d'avoirs périmé ({age.days} jours, seuil "
                f"{criblage.JOURS_AVANT_PEREMPTION}) : le criblage rend "
                "« indisponible ». Le cron de 3h45 (deploy/crontab) ne tourne "
                "plus ou échoue : relancer "
                "`python -m app.rafraichir_gels_avoirs`."
            )

    anomalies.extend(battements.battements_perimes())
    return anomalies


def sante() -> dict[str, object]:
    """Corps de `/health`. **Identique à l'octet près quand tout va bien**
    (`{"statut": "ok"}`) : le smoke de `deploy.sh` et les clients existants
    ne voient aucun changement. Les champs n'apparaissent que s'il y a
    quelque chose à dire, et le statut reste `ok` - c'est un témoin, pas une
    panne.

    La partie exploitation lit la base en best-effort : `/health` est un
    témoin de VIE, une base injoignable ne le fait pas tomber (le smoke lit
    son 200 pour conclure, et une base morte se voit déjà sur tous les
    autres endpoints).
    """
    corps: dict[str, object] = {"statut": "ok"}
    anomalies = anomalies_configuration()
    if anomalies:
        corps["anomalies_configuration"] = anomalies
    try:
        with Session() as session:
            exploitation = anomalies_exploitation(session)
    except Exception:
        # Une ligne quand même : ce module existe contre les anomalies
        # muettes, le best-effort ne doit pas en devenir une.
        logger.warning(
            "Contrôle d'exploitation impossible depuis /health", exc_info=True
        )
        exploitation = []
    if exploitation:
        corps["anomalies_exploitation"] = exploitation
    return corps
