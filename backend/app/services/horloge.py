"""Horloge métier : le jour « courant » du produit se lit en Europe/Paris.

`date.today()` est INTERDIT dans le code métier : il rend la date du fuseau
de la machine, UTC en prod. Entre minuit heure de Paris et minuit UTC (1 à
2 h selon la saison), « aujourd'hui » y est encore hier : anniversaires
servis un jour en retard, mois de classement qui bascule à 1 h ou 2 h du
matin, seuil « à jour » du rapport annuel décalé. Les CGP vivent en
heure de Paris : le jour métier est celui de Paris, jamais celui du
serveur. Même doctrine que le rappel des mails de rendez-vous
(`services/emails_programmes.py`).

Tout le périmètre (leads, prospects, analytics, conformité, gabarits
réglementaires) lit ce module : aucun `date.today()` ne reste dans `app/`
(`tests/test_garde_date_du_jour.py`).

La garde « date de signature future » vit ici aussi, `refuser_date_future`,
et lit l'heure de Paris.
"""

from datetime import date, datetime, timezone

import sqlalchemy as sa
from zoneinfo import ZoneInfo

from app.erreurs import ErreurApi

# LA déclaration du fuseau de Paris, partagée par les relances, les rappels,
# l'agenda et les crons. Le jour métier passe par
# `aujourdhui_paris()` ; le fuseau sert à qui compose une heure de Paris
# (rappel à 9 h, créneau d'agenda, horodatage d'un journal de cron).
FUSEAU_PARIS = ZoneInfo("Europe/Paris")


def aujourdhui_paris(maintenant: datetime | None = None) -> date:
    """La date du jour en Europe/Paris, seule source légitime
    d'« aujourd'hui » côté métier. `maintenant` sert aux tests (bornes
    été/hiver) ; sans lui, l'instant courant."""
    instant = maintenant or datetime.now(timezone.utc)
    return instant.astimezone(FUSEAU_PARIS).date()


def maintenant_paris() -> datetime:
    """L'instant courant à l'heure de Paris, pour comparer à l'HEURE d'un
    rendez-vous (`heure_prevue`, heure locale sans fuseau). Le jour, lui, se
    lit toujours par `aujourdhui_paris`."""
    return datetime.now(timezone.utc).astimezone(FUSEAU_PARIS)


def heure_paris_sql(colonne: sa.ColumnElement) -> sa.ColumnElement:
    """Pendant SQL de `date_paris` : l'horodatage stocké (timestamptz) lu en
    heure LOCALE de Paris, prêt à être tronqué au jour, au mois...

    La session est en `timezone=UTC` (`app/db.py`) : `date(colonne)` et
    `date_trunc(g, colonne)` couperaient au jour UTC, et un lead saisi entre
    0 h et 2 h du matin compterait la veille, ou le mois précédent le 1er.
    Une colonne `date` n'a pas de fuseau et passe telle quelle."""
    if isinstance(getattr(colonne, "type", None), sa.DateTime):
        return sa.func.timezone(FUSEAU_PARIS.key, colonne)
    return colonne


def date_paris(instant: datetime) -> date:
    """Le JOUR de Paris d'un horodatage stocké en UTC.

    `aujourdhui_paris` répond « quel jour sommes-nous » ; celle-ci répond
    « quel jour était-ce », et c'est ce qu'un document daté vient chercher.
    `instant.date()` rend le jour UTC : entre minuit à Paris et minuit UTC,
    un questionnaire validé à 01h32 s'imprimerait daté de la veille au
    milieu d'un dossier daté du jour. Un horodatage naïf est lu en UTC,
    comme le stockage (`DateTime(timezone=True)`).

    Écrite ici, et une seule fois : tout ce qui date un document ou un
    questionnaire passe par elle."""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(FUSEAU_PARIS).date()


def refuser_date_future(
    quand: date | None, champ: str, quoi: str = "La date de signature"
) -> None:
    """Une date déclarée ne se place jamais dans le futur : sur un document
    à valeur probante, c'est une incohérence d'audit.

    **Une seule écriture, pour deux routeurs** : `routers/reglementaire.py`
    et `routers/enveloppes_signature.py` (même code, même message, mêmes
    `details`).

    **Et elle borne sur PARIS.** Entre minuit à Paris et minuit UTC, le
    serveur est encore la veille : un conseiller qui daterait une signature
    du jour à 00h30 se verrait refuser sa propre journée. C'est exactement le
    défaut que ce module existe pour supprimer.
    """
    if quand is not None and quand > aujourdhui_paris():
        raise ErreurApi(
            "champs_invalides",
            f"{quoi} ne peut pas être dans le futur.",
            422,
            {champ: "date future"},
        )


def refuser_signature_avant_generation(
    quand: date | None, generes_le: list[datetime], champ: str
) -> None:
    """Une signature ne précède pas le document qu'elle signe : la borne du
    BAS, pendant de `refuser_date_future`.

    Sans elle, un DER généré en octobre 2026 se confirmerait « signé le
    01/01/1999 », et le Drive le rangerait ainsi. La borne est le JOUR DE
    PARIS de la génération du plus récent
    des documents signés ensemble, pas celui de l'envoi : un document généré,
    imprimé et signé au rendez-vous avant d'être « envoyé » dans l'outil reste
    confirmable à sa date. Une pièce générée APRÈS la signature papier ne
    l'est pas : la règle est celle de la génération."""
    if quand is None or not generes_le:
        return
    plancher = max(date_paris(instant) for instant in generes_le)
    if quand < plancher:
        raise ErreurApi(
            "champs_invalides",
            "La date de signature ne peut pas précéder la génération du "
            f"document ({plancher.strftime('%d/%m/%Y')}).",
            422,
            {champ: f"antérieure au {plancher.isoformat()}"},
        )
