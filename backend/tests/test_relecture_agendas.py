"""Relecture des agendas : le rendez-vous suit son événement Google.

Google est simulé au niveau HTTP : la liste de la fenêtre et la lecture
d'un événement par identifiant.

Ce que ces tests verrouillent :
- un événement annulé (ou disparu) annule un rendez-vous annulable, ses
  mails en attente avec lui, et plus rien ne part ensuite ;
- un rendez-vous d'étape n'est PAS annulé par l'agenda, seul l'identifiant
  est oublié ;
- un événement déplacé à J+3 rejoue le report : ligne neuve planifiée,
  rappel à J+2 9h à Paris ;
- une correction faite dans l'application après la dernière modification
  Google n'est pas écrasée ;
- un agenda en panne n'arrête pas la passe des autres.
"""

import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app.config import reglages
from app.envoyer_emails import envoyer_emails_dus
from app.models.activite import RendezVous
from app.models.emails import CompteGoogle, EmailProgramme
from app.services import agenda_google, relecture_agendas
from app.services.chiffrement import chiffrer
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris
from tests.factories import (
    make_prospect_avec_opportunite,
    make_rendez_vous,
    make_utilisateur,
)

CLE_TEST = Fernet.generate_key().decode()


class FauxGoogle:
    """La liste de la fenêtre et la lecture par identifiant, par boîte (le
    jeton nomme la boîte). `pannes` : les jetons qui reçoivent un 500."""

    def __init__(self) -> None:
        self.evenements: dict[str, dict] = {}
        self.pannes: set[str] = set()
        self.appels: list[tuple[str, str]] = []

    def get(self, url: str, **kwargs) -> httpx.Response:
        jeton = kwargs["headers"]["Authorization"]
        self.appels.append((jeton, url))
        requete = httpx.Request("GET", url)
        if jeton in self.pannes:
            return httpx.Response(500, json={}, request=requete)
        if url == agenda_google.URL_EVENEMENTS:
            return httpx.Response(
                200, json={"items": list(self.evenements.values())}, request=requete
            )
        evenement = self.evenements.get(url.rsplit("/", 1)[-1])
        if evenement is None:
            return httpx.Response(404, json={}, request=requete)
        return httpx.Response(200, json=evenement, request=requete)


@pytest.fixture
def google(monkeypatch) -> FauxGoogle:
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda _id, _secret, refresh: {
            "access_token": f"at-{refresh}",
            "scope": f"openid {agenda_google.SCOPE_AGENDA}",
        },
    )
    faux = FauxGoogle()
    monkeypatch.setattr(agenda_google.httpx, "get", faux.get)
    return faux


def _boite(session, utilisateur_id, refresh: str) -> None:
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_id,
            refresh_token=chiffrer(refresh),
            adresse=f"{refresh}@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
            envois_actifs_depuis=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
    )
    session.flush()


def _a_paris(jour: date, heure: time) -> datetime:
    return datetime.combine(jour, heure, tzinfo=FUSEAU_PARIS)


def _rendez_vous_garde(session, createur_id, type_rdv, jour, heure, etape="r0"):
    """Une opportunité, son rendez-vous planifié, et l'événement Google qui
    le décrit, posé par l'application il y a une heure."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape=etape)
    rdv = make_rendez_vous(session, opportunite, type=type_rdv, date_prevue=jour)
    rdv.heure_prevue = heure
    opportunite.date_prochain_rdv = jour
    opportunite.heure_prochain_rdv = heure
    opportunite.evenement_agenda_id = f"evt-{rdv.id}"
    opportunite.evenement_agenda_utilisateur_id = createur_id
    opportunite.evenement_agenda_le = _a_paris(jour, heure)
    opportunite.agenda_modifie_le = datetime.now(timezone.utc) - timedelta(hours=1)
    session.flush()
    return personne, opportunite, rdv


def _rappel(session, personne, rdv, expediteur_id, envoyer_le) -> EmailProgramme:
    ligne = EmailProgramme(
        personne_id=personne.id,
        rendez_vous_id=rdv.id,
        type="rappel_veille",
        destinataire=personne.email,
        sujet="Rappel de votre rendez-vous",
        corps="À demain.",
        envoyer_le=envoyer_le,
        expediteur_id=expediteur_id,
    )
    session.add(ligne)
    session.flush()
    return ligne


def _evenement(identifiant: str, debut: datetime, **champs) -> dict:
    return {
        "id": identifiant,
        "status": "confirmed",
        "start": {"dateTime": debut.isoformat(), "timeZone": "Europe/Paris"},
        "end": {"dateTime": (debut + timedelta(hours=1)).isoformat()},
        "updated": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    } | champs


class EnvoyeurQuiPart:
    def __init__(self) -> None:
        self.destinataires: list[str] = []

    def envoyer(self, expediteur_id, destinataire, sujet, corps) -> bool:
        self.destinataires.append(destinataire)
        return True


def test_evenement_annule_annule_le_rendez_vous_et_son_rappel_rien_ne_part(
    session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    j2 = aujourdhui_paris() + timedelta(days=2)
    personne, opportunite, rdv = _rendez_vous_garde(
        session, utilisateur_dev.id, "autre", j2, time(10, 0)
    )
    # Échu : sans la relecture, la passe d'envoi le ferait partir.
    rappel = _rappel(
        session, personne, rdv, utilisateur_dev.id,
        datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    google.evenements[opportunite.evenement_agenda_id] = _evenement(
        opportunite.evenement_agenda_id, _a_paris(j2, time(10, 0)), status="cancelled"
    )

    bilan = relecture_agendas.relire(session)

    assert bilan["annules"] == 1
    session.refresh(rdv)
    session.refresh(rappel)
    session.refresh(opportunite)
    assert rdv.statut == "annule"
    assert rappel.statut == "annule"
    assert opportunite.evenement_agenda_id is None
    envoyeur = EnvoyeurQuiPart()
    envoyer_emails_dus(session, envoyeur)
    assert personne.email not in envoyeur.destinataires


def test_evenement_disparu_vaut_annulation(session, utilisateur_dev, google):
    """Absent de la liste et 404 à la lecture : supprimé pour de bon."""
    _boite(session, utilisateur_dev.id, "rt-dev")
    j2 = aujourdhui_paris() + timedelta(days=2)
    _, opportunite, rdv = _rendez_vous_garde(
        session, utilisateur_dev.id, "appel", j2, time(10, 0)
    )
    identifiant = opportunite.evenement_agenda_id

    relecture_agendas.relire(session)

    session.refresh(rdv)
    assert rdv.statut == "annule"
    # On a demandé à l'agenda, on n'a pas deviné.
    assert ("Bearer at-rt-dev", f"{agenda_google.URL_EVENEMENTS}/{identifiant}") in google.appels
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id is None


def test_un_rendez_vous_d_etape_n_est_pas_annule_par_l_agenda(
    session, utilisateur_dev, google
):
    """L'étape se referme par report, lapin ou avancée, jamais par
    l'agenda."""
    _boite(session, utilisateur_dev.id, "rt-dev")
    j2 = aujourdhui_paris() + timedelta(days=2)
    personne, opportunite, rdv = _rendez_vous_garde(
        session, utilisateur_dev.id, "bilan_patrimonial", j2, time(10, 0)
    )
    rappel = _rappel(
        session, personne, rdv, utilisateur_dev.id, _a_paris(j2 - timedelta(days=1), time(9, 0))
    )
    google.evenements[opportunite.evenement_agenda_id] = _evenement(
        opportunite.evenement_agenda_id, _a_paris(j2, time(10, 0)), status="cancelled"
    )

    relecture_agendas.relire(session)

    session.refresh(rdv)
    session.refresh(rappel)
    session.refresh(opportunite)
    assert rdv.statut == "planifie"
    assert rappel.statut == "en_attente"
    assert opportunite.evenement_agenda_id is None


def test_evenement_deplace_a_j3_rejoue_le_report_et_le_rappel(
    session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    j1 = aujourdhui_paris() + timedelta(days=1)
    j3 = aujourdhui_paris() + timedelta(days=3)
    personne, opportunite, rdv = _rendez_vous_garde(
        session, utilisateur_dev.id, "bilan_patrimonial", j1, time(10, 0)
    )
    rappel = _rappel(
        session, personne, rdv, utilisateur_dev.id, _a_paris(aujourdhui_paris(), time(9, 0))
    )
    google.evenements[opportunite.evenement_agenda_id] = _evenement(
        opportunite.evenement_agenda_id, _a_paris(j3, time(14, 0))
    )

    bilan = relecture_agendas.relire(session)

    assert bilan["deplaces"] == 1
    session.refresh(rdv)
    session.refresh(rappel)
    session.refresh(opportunite)
    assert rdv.statut == "reporte"
    nouveau = session.execute(
        sa.select(RendezVous).where(
            RendezVous.opportunite_id == opportunite.id,
            RendezVous.statut == "planifie",
        )
    ).scalar_one()
    assert (nouveau.type, nouveau.date_prevue, nouveau.heure_prevue) == (
        "bilan_patrimonial", j3, time(14, 0)
    )
    assert opportunite.date_prochain_rdv == j3
    assert rappel.rendez_vous_id == nouveau.id
    assert rappel.envoyer_le == _a_paris(j3 - timedelta(days=1), time(9, 0))
    assert opportunite.evenement_agenda_le == _a_paris(j3, time(14, 0))


def test_une_correction_faite_dans_l_application_apres_google_n_est_pas_ecrasee(
    session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    j1 = aujourdhui_paris() + timedelta(days=1)
    _, opportunite, rdv = _rendez_vous_garde(
        session, utilisateur_dev.id, "bilan_patrimonial", j1, time(10, 0)
    )
    opportunite.agenda_modifie_le = datetime.now(timezone.utc)
    une_heure_avant = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    google.evenements[opportunite.evenement_agenda_id] = _evenement(
        opportunite.evenement_agenda_id,
        _a_paris(j1 + timedelta(days=2), time(14, 0)),
        updated=une_heure_avant,
    )

    bilan = relecture_agendas.relire(session)

    assert bilan["deplaces"] == 0
    session.refresh(rdv)
    assert (rdv.statut, rdv.date_prevue) == ("planifie", j1)


def test_un_agenda_en_panne_n_arrete_pas_la_passe(session, utilisateur_dev, google):
    _boite(session, utilisateur_dev.id, "rt-dev")
    autre = make_utilisateur(session, nom="Sorel", prenom="Gilles")
    _boite(session, autre.id, "rt-autre")
    j2 = aujourdhui_paris() + timedelta(days=2)
    _, opportunite_panne, rdv_panne = _rendez_vous_garde(
        session, autre.id, "autre", j2, time(10, 0)
    )
    _, opportunite, rdv = _rendez_vous_garde(
        session, utilisateur_dev.id, "autre", j2, time(11, 0)
    )
    google.pannes.add("Bearer at-rt-autre")
    for opp, heure in ((opportunite_panne, 10), (opportunite, 11)):
        google.evenements[opp.evenement_agenda_id] = _evenement(
            opp.evenement_agenda_id, _a_paris(j2, time(heure, 0)), status="cancelled"
        )

    bilan = relecture_agendas.relire(session)

    assert bilan["en_panne"] == 1
    session.refresh(rdv)
    session.refresh(rdv_panne)
    assert rdv.statut == "annule"
    assert rdv_panne.statut == "planifie"


def test_hors_fenetre_rien_n_est_relu(session, utilisateur_dev, google):
    _boite(session, utilisateur_dev.id, "rt-dev")
    loin = aujourdhui_paris() + timedelta(days=120)
    _rendez_vous_garde(session, utilisateur_dev.id, "autre", loin, time(10, 0))

    bilan = relecture_agendas.relire(session)

    assert bilan["relus"] == 0


def test_le_cron_s_importe_et_relit_seul():
    """`python -m app.relire_agendas` part d'un interpréteur neuf, et la
    relecture importe le routeur des prospects au moment de rejouer un
    report : les deux imports doivent passer sans `app.main`."""
    sortie = subprocess.run(
        [sys.executable, "-c", "import app.relire_agendas; import app.routers.prospects"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert sortie.returncode == 0, sortie.stderr[-800:]
