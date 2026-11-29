"""Schémas de la lecture des créneaux d'agenda."""

from datetime import date

from pydantic import BaseModel


class CreneauAgenda(BaseModel):
    """Une heure déjà prise, et l'intitulé du rendez-vous qui l'occupe.

    `HH:MM` en heure de Paris. Les deux bornes sont nulles pour un événement
    d'une journée entière : lui inventer 00:00-00:00 dirait au conseiller
    qu'il est libre l'après-midi. Une fin à `24:00` dit un rendez-vous qui
    déborde sur le lendemain, dont la suite se lit sur la colonne suivante.

    `intitule` : nul quand l'événement n'a pas de titre. Attention à
    l'affichage : l'écran peut être tourné vers un client, et ce titre
    nomme quelqu'un d'autre.
    """

    debut: str | None
    fin: str | None
    intitule: str | None = None
    # `google` (agenda du conseiller) ou `crm` (rendez-vous du pipe) : la
    # grille les distingue, et un rendez-vous du CRM non
    # poussé dans Google ne disparaît plus de la semaine.
    source: str = "google"


class JourAgenda(BaseModel):
    """Un jour de la plage demandée, et ce qui l'occupe.

    TOUS LES JOURS DE LA PLAGE SORTENT, même libres : un jour absent de la
    réponse et un jour libre ne se distinguent pas à l'écran, et la grille
    de la semaine a besoin de ses sept colonnes.
    """

    jour: date
    creneaux: list[CreneauAgenda] = []


class CreneauxDeLaPlage(BaseModel):
    """`disponible` à faux = la modale n'affiche pas d'agenda et la date se
    saisit à la main, comme avant ce lot. Motifs : `boite_non_connectee`,
    `google_non_configure`, `scope_manquant` (reconnecter la boîte),
    `echec`."""

    disponible: bool
    motif: str | None = None
    jours: list[JourAgenda] = []
