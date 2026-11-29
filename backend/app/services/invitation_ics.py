"""Le fichier .ics joint à la confirmation automatique d'un rendez-vous.

L'invitation Google Agenda ne sert que le conseiller qui l'a cochée, et
seulement depuis la modale ; sans .ics, la confirmation automatique ne
donnerait au client qu'une phrase (« le 20 novembre à 14 h 30 ») à recopier
dans son agenda. Un .ics
joint s'ajoute d'un clic dans tout agenda (Outlook, Apple, Google), sans
connecteur ni réglage.

CE QU'IL EST : un événement RFC 5545, `METHOD:PUBLISH` (une information à
ajouter, pas une invitation qui attend une réponse : le client répond au
mail). Son `UID` est STABLE pour un rendez-vous d'étape d'une opportunité :
un rendez-vous reporté renvoie le même événement, que l'agenda du client met
à jour parce que sa `SEQUENCE` a grandi (l'horodatage d'envoi, en secondes).

L'HEURE SE DIT À PARIS (`DTSTART;TZID=Europe/Paris`), avec le bloc
`VTIMEZONE` que la RFC exige pour tout TZID : un rendez-vous de mars pris en
février reste à 14 h 30 après le changement d'heure, ce qu'une heure UTC
ne garantit qu'au prix d'un calcul fait le jour de l'envoi. Un
rendez-vous sans heure (le front ne l'exige pas) est un événement
d'une journée : on n'invente pas une heure que personne n'a dite.

Fonction pure : aucune lecture de base ni de configuration. La glue (quelle
ligne porte un .ics, avec quelle séquence) vit dans
`app/services/emails_programmes.py:invitation_jointe`.
"""

from datetime import date, datetime, time, timedelta, timezone

MIME_ICS = "text/calendar"
NOM_FICHIER_ICS = "rendez-vous.ics"
FUSEAU = "Europe/Paris"
# Même durée par défaut que l'invitation Google (`agenda_google`) : le modèle
# ne porte pas la durée d'un rendez-vous.
DUREE_PAR_DEFAUT_MINUTES = 60

# Le fuseau de Paris tel que la RFC 5545 le décrit (règles en vigueur depuis
# 1996 : dernier dimanche de mars et d'octobre). Exigé par tout `TZID`.
_VTIMEZONE_PARIS = (
    "BEGIN:VTIMEZONE",
    f"TZID:{FUSEAU}",
    "BEGIN:DAYLIGHT",
    "TZOFFSETFROM:+0100",
    "TZOFFSETTO:+0200",
    "TZNAME:CEST",
    "DTSTART:19700329T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU",
    "END:DAYLIGHT",
    "BEGIN:STANDARD",
    "TZOFFSETFROM:+0200",
    "TZOFFSETTO:+0100",
    "TZNAME:CET",
    "DTSTART:19701025T030000",
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU",
    "END:STANDARD",
    "END:VTIMEZONE",
)


def uid_du_rendez_vous(opportunite_id: object, type_rendez_vous: str) -> str:
    """L'UID stable : une opportunité et son étape, nommée par le type de son
    rendez-vous (bijectif, `TYPE_RENDEZ_VOUS_PAR_ETAPE`). Le report garde
    l'étape, donc l'UID : c'est ce qui fait déplacer l'événement chez
    le client au lieu d'en poser un second."""
    return f"rdv-{opportunite_id}-{type_rendez_vous}@crm"


def sequence_a(instant: datetime) -> int:
    """La SEQUENCE d'un envoi : son horodatage en secondes. Croissante d'un
    envoi au suivant sans rien stocker, et tenue sous 2^31 jusqu'en 2038."""
    return int(instant.timestamp())


def _echapper(texte: str) -> str:
    """Le texte d'une propriété : antislash, point-virgule, virgule et retours
    échappés (RFC 5545, 3.3.11)."""
    return (
        (texte or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _plier(ligne: str) -> list[str]:
    """Une ligne de plus de 75 octets se plie (RFC 5545, 3.1), sans couper un
    caractère multi-octets."""
    sortie: list[str] = []
    courante = ""
    for caractere in ligne:
        limite = 75 if not sortie else 74
        if len((courante + caractere).encode("utf-8")) > limite:
            sortie.append(courante)
            courante = caractere
        else:
            courante += caractere
    sortie.append(courante)
    return [sortie[0], *(" " + suite for suite in sortie[1:])]


def _utc(instant: datetime) -> str:
    return instant.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def invitation_ics(
    *,
    uid: str,
    date_rdv: date,
    heure_rdv: time | None,
    resume: str,
    sequence: int,
    maintenant: datetime,
) -> bytes:
    """L'événement du rendez-vous, en octets UTF-8, fins de ligne CRLF."""
    lignes = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CRM Prospection//Rendez-vous//FR",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    if heure_rdv is None:
        lignes += [
            "BEGIN:VEVENT",
            f"DTSTART;VALUE=DATE:{date_rdv.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(date_rdv + timedelta(days=1)).strftime('%Y%m%d')}",
        ]
    else:
        debut = datetime.combine(date_rdv, heure_rdv)
        fin = debut + timedelta(minutes=DUREE_PAR_DEFAUT_MINUTES)
        lignes += [
            *_VTIMEZONE_PARIS,
            "BEGIN:VEVENT",
            f"DTSTART;TZID={FUSEAU}:{debut.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND;TZID={FUSEAU}:{fin.strftime('%Y%m%dT%H%M%S')}",
        ]
    lignes += [
        f"UID:{uid}",
        f"DTSTAMP:{_utc(maintenant)}",
        f"SEQUENCE:{sequence}",
        f"SUMMARY:{_echapper(resume)}",
    ]
    lignes += ["STATUS:CONFIRMED", "TRANSP:OPAQUE", "END:VEVENT", "END:VCALENDAR"]
    pliees = [morceau for ligne in lignes for morceau in _plier(ligne)]
    return ("\r\n".join(pliees) + "\r\n").encode("utf-8")
