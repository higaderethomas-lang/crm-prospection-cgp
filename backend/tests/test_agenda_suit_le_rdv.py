"""L'événement Google Agenda suit le rendez-vous.

Corriger en PATCH, retirer en DELETE (404/410 = fait). Google est simulé au
niveau HTTP (`httpx.post/patch/delete/get` du
module, patron de `test_agenda_google.py`) : on compte les appels réellement
émis, avec leur jeton.

Ce que ces tests verrouillent :
- une invitation puis un report : 1 POST puis 1 PATCH sur le même
  événement, jamais un second POST ;
- pause, perte, rendez-vous quitté avant sa date : 1 DELETE, et un 410 ou
  une panne ne refusent jamais le geste ;
- le PATCH et le DELETE partent avec le jeton du CRÉATEUR de l'événement,
  jamais celui de qui fait le geste (une assistante) ;
- un événement passé (rendez-vous honoré) ne se déplace pas.
"""

from datetime import date, datetime, time, timedelta, timezone

import httpx
import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app.config import reglages
from app.main import app
from app.models.crm import Opportunite
from app.models.emails import CompteGoogle, EmailProgramme
from app.routers.mails import obtenir_envoyeur
from app.services import agenda_google
from app.services.chiffrement import chiffrer
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris
from tests.factories import (
    make_lead,
    make_prospect_avec_opportunite,
    make_rendez_vous,
    make_utilisateur,
)

CLE_TEST = Fernet.generate_key().decode()


class FauxGoogle:
    """Google Agenda au niveau HTTP : chaque appel est noté (méthode, chemin,
    paramètres, jeton, corps), la réponse se règle par méthode."""

    def __init__(self) -> None:
        self.appels: list[dict] = []
        self.statut = {"POST": 200, "PATCH": 200, "DELETE": 204, "GET": 200}
        self.prochain_id = "evt-1"

    def _repondre(self, methode: str, url: str, **kwargs) -> httpx.Response:
        self.appels.append(
            {
                "methode": methode,
                "url": url,
                "params": kwargs.get("params") or {},
                "jeton": (kwargs.get("headers") or {}).get("Authorization"),
                "json": kwargs.get("json"),
            }
        )
        statut = self.statut[methode]
        corps: dict = {}
        if methode == "POST":
            corps = {"id": self.prochain_id}
        elif methode == "PATCH":
            corps = {"id": url.rsplit("/", 1)[-1]}
        return httpx.Response(statut, json=corps, request=httpx.Request(methode, url))

    def methodes(self) -> list[str]:
        return [appel["methode"] for appel in self.appels]


@pytest.fixture
def google(monkeypatch) -> FauxGoogle:
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "google_redirect_uri", "https://crm.test/cb")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)
    # Le jeton d'accès NOMME le refresh token dont il vient : c'est ce qui
    # dit quelle boîte a parlé.
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda _id, _secret, refresh: {
            "access_token": f"at-{refresh}",
            "scope": f"openid {agenda_google.SCOPE_AGENDA}",
        },
    )
    faux = FauxGoogle()
    for methode in ("post", "patch", "delete", "get"):
        monkeypatch.setattr(
            agenda_google.httpx,
            methode,
            lambda url, _m=methode.upper(), **kwargs: faux._repondre(_m, url, **kwargs),
        )
    return faux


class EnvoyeurEspion:
    def __init__(self) -> None:
        self.appels: list[tuple] = []

    def envoyer(self, expediteur_id, destinataire, sujet, corps) -> bool:
        self.appels.append((expediteur_id, destinataire, sujet, corps))
        return True


@pytest.fixture
def envoyeur():
    espion = EnvoyeurEspion()
    app.dependency_overrides[obtenir_envoyeur] = lambda: espion
    return espion


def _boite(session, utilisateur_id, refresh: str) -> None:
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_id,
            refresh_token=chiffrer(refresh),
            adresse=f"{refresh}@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()


def _a_paris(jour: date, heure: time) -> datetime:
    return datetime.combine(jour, heure, tzinfo=FUSEAU_PARIS)


def _garder(opportunite, createur_id, debut: datetime, evenement_id="evt-9") -> None:
    opportunite.evenement_agenda_id = evenement_id
    opportunite.evenement_agenda_utilisateur_id = createur_id
    opportunite.evenement_agenda_le = debut
    opportunite.agenda_modifie_le = datetime.now(timezone.utc) - timedelta(days=1)


def _mail_avec_agenda(client, personne, jour: date, heure: str = "14:30"):
    return client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json={
            "destinataire": personne.email,
            "sujet": "Henri BERTIN - Bilan patrimonial",
            "corps": "Bonjour Anne,\n\nÀ bientôt.",
            "agenda": {"date_rdv": jour.isoformat(), "heure_rdv": heure, "avec_visio": False},
        },
    )


def test_invitation_puis_report_un_post_puis_un_patch_sur_le_meme_evenement(
    client, session, utilisateur_dev, google, envoyeur
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    j5 = aujourdhui_paris() + timedelta(days=5)
    j8 = aujourdhui_paris() + timedelta(days=8)

    assert _mail_avec_agenda(client, personne, j5).status_code == 201
    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": j8.isoformat(), "heure_rdv": "10:00"},
    )

    assert reponse.status_code == 200, reponse.text
    assert google.methodes() == ["POST", "PATCH"]
    patch = google.appels[1]
    assert patch["url"].endswith("/events/evt-1")
    assert patch["params"]["sendUpdates"] == "all"
    assert patch["json"]["start"]["dateTime"] == _a_paris(j8, time(10, 0)).isoformat()
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id == "evt-1"
    assert opportunite.evenement_agenda_le == _a_paris(j8, time(10, 0))


def test_seconde_invitation_d_un_rendez_vous_a_venir_corrige_sans_second_post(
    client, session, utilisateur_dev, google, envoyeur
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    j5 = aujourdhui_paris() + timedelta(days=5)

    _mail_avec_agenda(client, personne, j5)
    reponse = _mail_avec_agenda(client, personne, j5 + timedelta(days=1), "09:00")

    assert reponse.status_code == 201
    assert reponse.json()["agenda"]["invitation_creee"] is True
    assert google.methodes() == ["POST", "PATCH"]
    assert google.appels[1]["json"]["attendees"] == [{"email": personne.email}]


def test_evenement_passe_ne_se_deplace_pas_l_invitation_en_cree_un_neuf(
    client, session, utilisateur_dev, google, envoyeur
):
    """Le rendez-vous honoré reste dans l'agenda tel qu'il était : c'est
    l'histoire."""
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    _garder(opportunite, utilisateur_dev.id, datetime.now(timezone.utc) - timedelta(days=2))
    google.prochain_id = "evt-neuf"

    _mail_avec_agenda(client, personne, aujourdhui_paris() + timedelta(days=5))

    assert google.methodes() == ["POST"]
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id == "evt-neuf"


def test_report_par_une_assistante_part_avec_le_jeton_du_createur(
    client, session, utilisateur_dev, google
):
    """`client` (utilisateur_dev) fait le geste, l'événement vit dans la
    boîte de sa conseillère : c'est elle qui parle à Google."""
    _boite(session, utilisateur_dev.id, "rt-assistante")
    conseillere = make_utilisateur(session, nom="Bertin", prenom="Henri")
    _boite(session, conseillere.id, "rt-conseillere")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    j3 = aujourdhui_paris() + timedelta(days=3)
    _garder(opportunite, conseillere.id, _a_paris(j3, time(15, 0)))

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": (j3 + timedelta(days=1)).isoformat()},
    )

    assert reponse.status_code == 200, reponse.text
    (patch,) = google.appels
    assert patch["jeton"] == "Bearer at-rt-conseillere"
    # Sans heure saisie, l'événement garde la sienne.
    assert patch["json"]["start"]["dateTime"] == _a_paris(
        j3 + timedelta(days=1), time(15, 0)
    ).isoformat()


def test_createur_sans_jeton_rien_n_est_touche_et_le_report_reussit(
    client, session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-assistante")
    conseillere = make_utilisateur(session, nom="Mercier", prenom="Claude")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    j3 = aujourdhui_paris() + timedelta(days=3)
    _garder(opportunite, conseillere.id, _a_paris(j3, time(15, 0)))

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": (j3 + timedelta(days=1)).isoformat()},
    )

    assert reponse.status_code == 200
    assert google.appels == []
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id == "evt-9"


@pytest.mark.parametrize("statut_google", [204, 410, 404])
def test_pause_d_un_rendez_vous_a_venir_retire_l_evenement(
    client, session, utilisateur_dev, google, statut_google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    _garder(opportunite, utilisateur_dev.id, _a_paris(aujourdhui_paris() + timedelta(days=3), time(10, 0)))
    google.statut["DELETE"] = statut_google

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": (aujourdhui_paris() + timedelta(days=30)).isoformat()},
    )

    assert reponse.status_code == 200, reponse.text
    (suppression,) = google.appels
    assert suppression["methode"] == "DELETE"
    assert suppression["url"].endswith("/events/evt-9")
    assert suppression["params"]["sendUpdates"] == "all"
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id is None


def test_panne_google_a_la_perte_ne_refuse_pas_le_geste(
    client, session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    _garder(opportunite, utilisateur_dev.id, _a_paris(aujourdhui_paris() + timedelta(days=3), time(10, 0)))
    google.statut["DELETE"] = 500

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/perte",
        json={"motif": "pas_interesse", "issue": "definitive", "commentaire": "Ne donne pas suite."},
    )

    assert reponse.status_code == 204
    assert google.methodes() == ["DELETE"]
    # Rien n'a pu être fait : l'événement reste suivi.
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id == "evt-9"


def test_avancee_avant_la_date_retire_l_evenement_du_rendez_vous_quitte(
    client, session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    _garder(opportunite, utilisateur_dev.id, _a_paris(aujourdhui_paris() + timedelta(days=3), time(10, 0)))

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r1", "date_rdv": (aujourdhui_paris() + timedelta(days=10)).isoformat()},
    )

    assert reponse.status_code == 200, reponse.text
    assert google.methodes() == ["DELETE"]
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id is None


def test_avancee_apres_un_rendez_vous_honore_laisse_l_evenement_a_l_histoire(
    client, session, utilisateur_dev, google
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    _garder(opportunite, utilisateur_dev.id, datetime.now(timezone.utc) - timedelta(days=1))

    client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r1", "date_rdv": (aujourdhui_paris() + timedelta(days=10)).isoformat()},
    )

    assert google.appels == []
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id is None


def test_avancee_garde_l_evenement_que_le_mail_vient_de_poser_pour_la_cible(
    client, session, utilisateur_dev, google, envoyeur
):
    """Le mail de la modale part AVANT le changement d'étape : l'événement
    qu'il pose décrit déjà le rendez-vous cible, il ne se retire pas."""
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    j10 = aujourdhui_paris() + timedelta(days=10)

    _mail_avec_agenda(client, personne, j10, "11:00")
    client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r1", "date_rdv": j10.isoformat(), "heure_rdv": "11:00"},
    )

    assert google.methodes() == ["POST"]
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id == "evt-1"


def test_mail_en_echec_garde_l_evenement_pour_la_tentative_suivante(
    client, session, utilisateur_dev, google
):
    """Gmail refuse : l'événement est déjà chez le client, la nouvelle
    tentative le corrige au lieu d'en poser un second."""

    class EnvoyeurEnPanne(EnvoyeurEspion):
        def envoyer(self, *args) -> bool:
            return False

    app.dependency_overrides[obtenir_envoyeur] = lambda: EnvoyeurEnPanne()
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    j5 = aujourdhui_paris() + timedelta(days=5)

    assert _mail_avec_agenda(client, personne, j5).status_code == 502
    assert _mail_avec_agenda(client, personne, j5).status_code == 502

    assert google.methodes() == ["POST", "PATCH"]


def test_annuler_un_appel_sans_heure_ne_retire_pas_l_evenement_de_l_etape(
    client, session, utilisateur_dev, google
):
    """Sans heure, seul le jour se comparerait, et un
    appel du même jour retirerait l'événement du rendez-vous d'étape."""
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    j3 = aujourdhui_paris() + timedelta(days=3)
    _garder(opportunite, utilisateur_dev.id, _a_paris(j3, time(10, 0)))
    appel = make_rendez_vous(session, opportunite, type="appel", date_prevue=j3)

    reponse = client.patch(f"/api/v1/rendez-vous/{appel.id}", json={"statut": "annule"})

    assert reponse.status_code == 200, reponse.text
    assert google.appels == []
    session.refresh(opportunite)
    assert opportunite.evenement_agenda_id == "evt-9"


def test_annuler_l_appel_de_l_evenement_le_retire(client, session, utilisateur_dev, google):
    _boite(session, utilisateur_dev.id, "rt-dev")
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    j3 = aujourdhui_paris() + timedelta(days=3)
    _garder(opportunite, utilisateur_dev.id, _a_paris(j3, time(10, 0)))
    appel = make_rendez_vous(session, opportunite, type="appel", date_prevue=j3)
    appel.heure_prevue = time(10, 0)

    client.patch(f"/api/v1/rendez-vous/{appel.id}", json={"statut": "annule"})

    assert google.methodes() == ["DELETE"]


def test_promotion_d_un_lead_adopte_l_evenement_du_mail_puis_le_report_le_corrige(
    client, session, utilisateur_dev, google, envoyeur
):
    """PlanifierRDVModal : le mail et son invitation partent AVANT la
    promotion, quand aucune opportunité n'existe encore. L'événement attend
    sur la trace du mail, la promotion l'adopte."""
    _boite(session, utilisateur_dev.id, "rt-dev")
    lead = make_lead(session, statut_lead="rdv_pris")
    j5 = aujourdhui_paris() + timedelta(days=5)

    assert _mail_avec_agenda(client, lead, j5, "14:30").status_code == 201
    promotion = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"etape": "r0", "date_rdv": j5.isoformat(), "heure_rdv": "14:30"},
    )
    assert promotion.status_code == 200, promotion.text
    report = client.post(
        f"/api/v1/prospects/{lead.id}/rdv/report",
        json={"date_rdv": (j5 + timedelta(days=2)).isoformat(), "heure_rdv": "09:00"},
    )

    assert report.status_code == 200, report.text
    assert google.methodes() == ["POST", "PATCH"]
    assert google.appels[1]["url"].endswith("/events/evt-1")
    (trace,) = session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == lead.id, EmailProgramme.type == "mail_manuel"
        )
    ).scalars()
    # Adopté : la trace ne le propose plus à une autre opportunité.
    assert trace.evenement_agenda_id is None


def test_un_evenement_passe_du_mail_n_est_pas_adopte(
    client, session, utilisateur_dev, google, envoyeur
):
    _boite(session, utilisateur_dev.id, "rt-dev")
    lead = make_lead(session, statut_lead="rdv_pris")
    _mail_avec_agenda(client, lead, aujourdhui_paris() + timedelta(days=5))
    trace = session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == lead.id, EmailProgramme.type == "mail_manuel"
        )
    ).scalar_one()
    trace.evenement_agenda_le = datetime.now(timezone.utc) - timedelta(hours=1)
    session.flush()

    client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"etape": "r0", "date_rdv": aujourdhui_paris().isoformat()},
    )

    opportunite = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == lead.id)
    ).scalar_one()
    assert opportunite.evenement_agenda_id is None
