"""Le .ics joint à la confirmation automatique d'un rendez-vous.

Ce que ces tests verrouillent :
- le fichier est un VEVENT RFC 5545 en heure de Paris : fuseau nommé, bloc VTIMEZONE,
  UID stable par opportunité et étape, SEQUENCE en secondes ;
- il part joint à la confirmation automatique, et seulement à elle ;
- au report, le rappel porte le même UID avec une SEQUENCE plus grande, et
  seulement si la confirmation en portait un ;
- un adaptateur qui ne sait pas joindre envoie quand même le mail.
"""

import base64
import email
from datetime import date, datetime, time, timedelta, timezone

import httpx
import pytest
import sqlalchemy as sa

from app.envoyer_emails import envoyer_emails_dus
from app.models.emails import CompteGoogle, EmailProgramme
from app.services import gmail_auth, invitation_ics
from app.services.emails import PARTI
from app.services.horloge import aujourdhui_paris
from tests.factories import make_prospect_avec_opportunite

MAINTENANT = datetime(2026, 11, 7, 10, 0, tzinfo=timezone.utc)


def _lignes(contenu: bytes) -> list[str]:
    return contenu.decode("utf-8").split("\r\n")


def test_le_rendez_vous_se_dit_en_heure_de_paris_avec_son_fuseau():
    contenu = invitation_ics.invitation_ics(
        uid="rdv-1-bilan_patrimonial@crm",
        date_rdv=date(2026, 3, 30),
        heure_rdv=time(14, 30),
        resume="Henri BERTIN - Bilan patrimonial",
        sequence=invitation_ics.sequence_a(MAINTENANT),
        maintenant=MAINTENANT,
    )

    lignes = _lignes(contenu)
    assert contenu.endswith(b"\r\n")
    assert "METHOD:PUBLISH" in lignes
    assert "BEGIN:VTIMEZONE" in lignes
    assert f"TZID:{invitation_ics.FUSEAU}" in lignes
    assert "DTSTART;TZID=Europe/Paris:20260330T143000" in lignes
    assert "DTEND;TZID=Europe/Paris:20260330T153000" in lignes
    assert "UID:rdv-1-bilan_patrimonial@crm" in lignes
    assert f"SEQUENCE:{int(MAINTENANT.timestamp())}" in lignes
    assert "DTSTAMP:20261107T100000Z" in lignes


def test_sans_heure_un_evenement_d_une_journee_sans_fuseau():
    lignes = _lignes(
        invitation_ics.invitation_ics(
            uid="u", date_rdv=date(2026, 11, 20), heure_rdv=None, resume="R0",
            sequence=1, maintenant=MAINTENANT,
        )
    )

    assert "DTSTART;VALUE=DATE:20261120" in lignes
    assert "DTEND;VALUE=DATE:20261121" in lignes
    assert "BEGIN:VTIMEZONE" not in lignes


def test_le_resume_est_echappe_et_plie_sans_couper_un_caractere():
    lignes = _lignes(
        invitation_ics.invitation_ics(
            uid="u", date_rdv=date(2026, 11, 20), heure_rdv=time(9, 0),
            resume="Stratégie, allocation; " + "é" * 60, sequence=1, maintenant=MAINTENANT,
        )
    )

    resume = [ligne for ligne in lignes if ligne.startswith("SUMMARY:")][0]
    assert resume.split(":", 1)[1].startswith("Stratégie\\, allocation\\; ")
    assert all(len(ligne.encode("utf-8")) <= 75 for ligne in lignes)


def test_envoyer_message_joint_la_piece_en_multipart_mixed(monkeypatch):
    capture: dict = {}

    def faux_post(url, **kwargs):
        capture.update(kwargs)
        return httpx.Response(200, json={}, request=httpx.Request("POST", url))

    monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)

    gmail_auth.envoyer_message(
        "at", "client@exemple.fr", "Objet", "Corps", "<p>Corps</p>",
        [("rendez-vous.ics", b"BEGIN:VCALENDAR\r\n", "text/calendar")],
    )

    message = email.message_from_bytes(base64.urlsafe_b64decode(capture["json"]["raw"]))
    assert message.get_content_type() == "multipart/mixed"
    (piece,) = [p for p in message.walk() if p.get_filename()]
    assert piece.get_filename() == "rendez-vous.ics"
    assert piece.get_content_type() == "text/calendar"
    assert piece.get_payload(decode=True) == b"BEGIN:VCALENDAR\r\n"


class EnvoyeurQuiJoint:
    """Adaptateur qui sait joindre : il note les pièces de chaque mail."""

    def __init__(self) -> None:
        self.mails: list[tuple[str, str, list]] = []

    def envoyer(self, *args) -> bool:
        raise AssertionError("remettre est préféré")

    def remettre(self, expediteur_id, destinataire, sujet, corps, pieces_jointes=()) -> str:
        self.mails.append((destinataire, sujet, list(pieces_jointes)))
        return PARTI


@pytest.fixture
def envois_actifs(session, utilisateur_dev):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=b"jeton-chiffre-factice",
            envois_actifs_depuis=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
    )
    session.flush()


def _ligne(session, personne_id, type_mail) -> EmailProgramme:
    return session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == personne_id, EmailProgramme.type == type_mail
        )
    ).scalar_one()


def _pieces_du_mail(envoyeur, ligne: EmailProgramme) -> list:
    ((_, _, pieces),) = [m for m in envoyeur.mails if m[:2] == (ligne.destinataire, ligne.sujet)]
    return pieces


def _ics(pieces) -> list[str]:
    ((nom, contenu, mime),) = pieces
    assert (nom, mime) == ("rendez-vous.ics", "text/calendar")
    return _lignes(contenu)


def _champ(lignes, prefixe) -> str:
    return next(ligne for ligne in lignes if ligne.startswith(prefixe)).split(":", 1)[1]


def test_confirmation_puis_report_le_rappel_deplace_le_meme_evenement(
    client, session, envois_actifs
):
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r_moins_1")
    j5 = aujourdhui_paris() + timedelta(days=5)
    j9 = aujourdhui_paris() + timedelta(days=9)
    client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": j5.isoformat(), "heure_rdv": "10:00"},
    )
    envoyeur = EnvoyeurQuiJoint()

    envoyer_emails_dus(session, envoyeur)

    pieces = _pieces_du_mail(envoyeur, _ligne(session, personne.id, "confirmation_rdv"))
    confirmation = _ics(pieces)
    uid = f"rdv-{opportunite.id}-bilan_patrimonial@crm"
    assert _champ(confirmation, "UID") == uid
    assert _champ(confirmation, "DTSTART;TZID") == f"{j5.strftime('%Y%m%d')}T100000"
    sequence_confirmation = int(_champ(confirmation, "SEQUENCE"))
    assert _ligne(session, personne.id, "confirmation_rdv").ics_sequence == sequence_confirmation

    client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": j9.isoformat(), "heure_rdv": "16:00"},
    )
    rappel = _ligne(session, personne.id, "rappel_veille")
    assert rappel.ics_sequence == sequence_confirmation + 1
    envoyer_emails_dus(session, envoyeur, maintenant=rappel.envoyer_le + timedelta(minutes=1))

    pieces = _pieces_du_mail(envoyeur, rappel)
    report = _ics(pieces)
    assert _champ(report, "UID") == uid
    assert int(_champ(report, "SEQUENCE")) > sequence_confirmation
    assert _champ(report, "DTSTART;TZID") == f"{j9.strftime('%Y%m%d')}T160000"


def test_sans_ics_a_la_confirmation_le_rappel_du_report_n_en_porte_pas(
    client, session, envois_actifs
):
    """Confirmation envoyée à la main depuis la modale (anti-double) :
    aucun .ics n'est parti, le report n'en pose pas chez le client."""
    personne, _ = make_prospect_avec_opportunite(session, etape="r_moins_1")
    client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r0",
            "date_rdv": (aujourdhui_paris() + timedelta(days=5)).isoformat(),
            "confirmation_manuelle_envoyee": True,
        },
    )
    client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": (aujourdhui_paris() + timedelta(days=9)).isoformat()},
    )
    rappel = _ligne(session, personne.id, "rappel_veille")
    envoyeur = EnvoyeurQuiJoint()

    envoyer_emails_dus(session, envoyeur, maintenant=rappel.envoyer_le + timedelta(minutes=1))

    pieces = _pieces_du_mail(envoyeur, rappel)
    assert pieces == []
    assert rappel.ics_sequence is None


def test_un_adaptateur_qui_ne_joint_pas_envoie_quand_meme(client, session, envois_actifs):
    personne, _ = make_prospect_avec_opportunite(session, etape="r_moins_1")
    client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": (aujourdhui_paris() + timedelta(days=5)).isoformat()},
    )
    envoyes: list[str] = []

    class EnvoyeurSansPieces:
        def envoyer(self, expediteur_id, destinataire, sujet, corps) -> bool:
            envoyes.append(destinataire)
            return True

    envoyer_emails_dus(session, EnvoyeurSansPieces())

    assert personne.email in envoyes
    assert _ligne(session, personne.id, "confirmation_rdv").statut == "envoye"
