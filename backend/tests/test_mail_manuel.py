"""Envoi immédiat d'un mail depuis la boîte Gmail du CGP.

La modale « Préparer le mail » n'ouvre plus le client mail du poste : elle
POSTe ce qu'elle a composé et le back l'envoie DEPUIS la boîte Google du CGP
connecté.

Ce que ces tests verrouillent :

- le mail composé arrive tel quel à l'envoyeur (destinataire, sujet, corps),
  depuis la boîte du CGP AUTHENTIFIÉ (jamais une autre) ;
- une trace `email_programme` déjà `envoye` est posée, et seulement si le
  mail est parti : c'est elle que le journal de la personne lit ;
- les trois refus se distinguent, parce que le front en fait trois écrans
  différents : 409 sans boîte connectée (lien vers les Réglages), 503 sans
  configuration Google sur l'installation (rien à faire pour le CGP), 502
  sur une panne Gmail (retenter) ;
- l'invitation Google Agenda passe AVANT l'envoi, parce que le lien
  Meet doit être dans le corps, et ne fait JAMAIS échouer le mail.
"""

import uuid
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app.config import reglages
from app.main import app
from app.models.emails import CompteGoogle, EmailProgramme
from app.routers.mails import obtenir_envoyeur
from app.services import agenda_google
from app.services.chiffrement import chiffrer
from tests.factories import (
    make_cabinet,
    make_personne,
    make_prospect_avec_opportunite,
    make_rendez_vous,
    make_utilisateur,
)

CLE_TEST = Fernet.generate_key().decode()


class EnvoyeurEspion:
    """Envoyeur injecté : capture l'appel au lieu de parler à Google."""

    def __init__(self, resultat: bool = True) -> None:
        self.resultat = resultat
        self.appels: list[tuple] = []

    def envoyer(self, expediteur_id, destinataire, sujet, corps) -> bool:
        self.appels.append((expediteur_id, destinataire, sujet, corps))
        return self.resultat


@pytest.fixture
def google_configure(monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "google_redirect_uri", "https://crm.test/cb")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)


@pytest.fixture
def boite_connectee(session, utilisateur_dev, google_configure):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    return utilisateur_dev


@pytest.fixture
def envoyeur(session):
    """Envoyeur injecté par surcharge de dépendance : les tests n'appellent
    jamais Google. La surcharge est retirée par la fixture `client`, qui
    vide `dependency_overrides` en sortie."""
    espion = EnvoyeurEspion()
    app.dependency_overrides[obtenir_envoyeur] = lambda: espion
    return espion


def _traces(session, personne_id) -> list[EmailProgramme]:
    return list(
        session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne_id
            )
        ).scalars()
    )


def _corps(**surcharges) -> dict:
    return {
        "destinataire": "l.martin@exemple.com",
        "sujet": "Luc MARTIN et Henri BERTIN - Bilan patrimonial",
        "corps": "Bonjour Luc,\n\nÀ jeudi.",
    } | surcharges


def test_envoi_nominal_part_depuis_la_boite_du_cgp(
    client, session, boite_connectee, envoyeur
):
    personne = make_personne(session)

    reponse = client.post(f"/api/v1/personnes/{personne.id}/mails", json=_corps())

    assert reponse.status_code == 201, reponse.text
    assert envoyeur.appels == [
        (
            boite_connectee.id,
            "l.martin@exemple.com",
            "Luc MARTIN et Henri BERTIN - Bilan patrimonial",
            "Bonjour Luc,\n\nÀ jeudi.",
        )
    ]
    corps = reponse.json()
    assert corps["destinataire"] == "l.martin@exemple.com"
    assert corps["envoye_le"].endswith("Z")


def test_le_mail_parti_est_trace_envoye(client, session, boite_connectee, envoyeur):
    """La trace est la moitié visible de l'envoi : le journal de la personne
    lit les lignes `email_programme` au statut `envoye`."""
    personne = make_personne(session)

    reponse = client.post(f"/api/v1/personnes/{personne.id}/mails", json=_corps())

    (trace,) = _traces(session, personne.id)
    assert str(trace.id) == reponse.json()["id"]
    assert trace.statut == "envoye"
    assert trace.type == "mail_manuel"
    assert trace.expediteur_id == boite_connectee.id
    assert trace.destinataire == "l.martin@exemple.com"
    assert trace.sujet == "Luc MARTIN et Henri BERTIN - Bilan patrimonial"
    assert trace.corps == "Bonjour Luc,\n\nÀ jeudi."
    assert trace.rendez_vous_id is None
    # Daté comme un envoi du déclencheur : il compte dans le
    # plafond de la boîte et comme envoi récent (`envoyer_emails`).
    assert trace.envoye_le is not None
    assert trace.envoye_le == trace.envoyer_le


def test_rendez_vous_de_la_personne_rattache_a_la_trace(
    client, session, boite_connectee, envoyeur
):
    personne, opportunite = make_prospect_avec_opportunite(session)
    rdv = make_rendez_vous(session, opportunite)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(rendez_vous_id=str(rdv.id)),
    )

    assert reponse.status_code == 201, reponse.text
    (trace,) = _traces(session, personne.id)
    assert trace.rendez_vous_id == rdv.id


def test_rendez_vous_d_une_autre_personne_refuse(
    client, session, boite_connectee, envoyeur
):
    """Sans ce contrôle, un identifiant étranger rattacherait la trace au
    rendez-vous de quelqu'un d'autre (ou finirait en 500 de clé étrangère)."""
    personne = make_personne(session)
    _, autre_opportunite = make_prospect_avec_opportunite(session)
    rdv_etranger = make_rendez_vous(session, autre_opportunite)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(rendez_vous_id=str(rdv_etranger.id)),
    )

    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"
    assert envoyeur.appels == []
    assert _traces(session, personne.id) == []


def test_sans_boite_connectee_409_qui_renvoie_aux_reglages(
    client, session, google_configure, envoyeur
):
    personne = make_personne(session)

    reponse = client.post(f"/api/v1/personnes/{personne.id}/mails", json=_corps())

    assert reponse.status_code == 409
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "boite_non_connectee"
    # Le message est affiché tel quel par la modale : il doit dire où aller.
    assert "Réglages" in erreur["message"]
    assert envoyeur.appels == []
    assert _traces(session, personne.id) == []


def test_sans_configuration_google_503(client, session, monkeypatch, envoyeur):
    """Même code que la connexion Google : l'installation n'a pas ses identifiants Google,
    le CGP ne peut rien y faire lui-même."""
    monkeypatch.setattr(reglages, "google_client_id", None)
    personne = make_personne(session)

    reponse = client.post(f"/api/v1/personnes/{personne.id}/mails", json=_corps())

    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "google_non_configure"
    assert envoyeur.appels == []
    assert _traces(session, personne.id) == []


def test_echec_gmail_502_et_rien_de_trace(client, session, boite_connectee):
    """Jeton révoqué, quota, panne : l'envoyeur rend False. Rien ne doit
    être tracé comme envoyé, sinon le journal affirmerait un mail parti."""
    espion = EnvoyeurEspion(resultat=False)
    app.dependency_overrides[obtenir_envoyeur] = lambda: espion
    personne = make_personne(session)

    reponse = client.post(f"/api/v1/personnes/{personne.id}/mails", json=_corps())

    assert reponse.status_code == 502
    assert reponse.json()["erreur"]["code"] == "envoi_echoue"
    assert len(espion.appels) == 1
    assert _traces(session, personne.id) == []


def test_personne_hors_perimetre_404(client, session, boite_connectee, envoyeur):
    autre_cabinet = make_cabinet(session)
    etranger = make_utilisateur(session, cabinet=autre_cabinet)
    personne = make_personne(
        session, cabinet_id=autre_cabinet.id, conseiller_id=etranger.id
    )

    reponse = client.post(f"/api/v1/personnes/{personne.id}/mails", json=_corps())

    assert reponse.status_code == 404
    assert envoyeur.appels == []


def test_personne_inexistante_404(client, session, boite_connectee, envoyeur):
    reponse = client.post(f"/api/v1/personnes/{uuid.uuid4()}/mails", json=_corps())

    assert reponse.status_code == 404
    assert envoyeur.appels == []


@pytest.mark.parametrize(
    "surcharges",
    [
        {"destinataire": ""},
        {"destinataire": "pas-une-adresse"},
        # L'ancien motif lâche laissait passer ces deux fautes de
        # frappe ; la règle commune (`schemas/adresses_mail.py`) les refuse.
        {"destinataire": "jean@mail.f"},
        {"destinataire": "jean@mail..fr"},
        {"destinataire": 123},
        {"sujet": ""},
        {"corps": ""},
    ],
)
def test_champs_invalides_422(
    client, session, boite_connectee, envoyeur, surcharges
):
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails", json=_corps(**surcharges)
    )

    assert reponse.status_code == 422
    assert envoyeur.appels == []


def test_sans_authentification_401(client_anonyme, session):
    personne = make_personne(session)
    reponse = client_anonyme.post(
        f"/api/v1/personnes/{personne.id}/mails", json=_corps()
    )
    assert reponse.status_code == 401


# ---------------------------------------------------------------------------
# Invitation Google Agenda et Google Meet
# ---------------------------------------------------------------------------

MEET = "https://meet.google.com/abc-defg-hij"

CORPS_AVEC_ANCRE = (
    "Bonjour Luc,\n\nÀ jeudi.\n\n"
    "Lien de la visioconférence : {lien_visio}\n\n{signature}"
)


def _agenda(**surcharges) -> dict:
    return {"date_rdv": "2026-08-20", "heure_rdv": "14:30", "avec_visio": True} | (
        surcharges
    )


@pytest.fixture
def invitations(monkeypatch):
    """Remplace l'appel à Google Agenda par un espion : aucun réseau, et on
    voit ce que le routeur lui passe."""
    appels: list[dict] = []
    resultat = {"invitation": agenda_google.Invitation(True, lien_visio=MEET)}

    def fausse_creation(refresh_token_chiffre, **kwargs):
        appels.append(kwargs | {"jeton_present": bool(refresh_token_chiffre)})
        return resultat["invitation"]

    monkeypatch.setattr(agenda_google, "creer_invitation", fausse_creation)
    return {"appels": appels, "resultat": resultat}


def test_le_lien_meet_entre_dans_le_corps_avant_l_envoi(
    client, session, boite_connectee, envoyeur, invitations
):
    """L'ORDRE EST IMPOSÉ : l'événement se crée d'abord, sinon le lien
    n'existe pas encore quand le mail part."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda()),
    )

    assert reponse.status_code == 201, reponse.text
    corps_envoye = envoyeur.appels[0][3]
    assert MEET in corps_envoye
    assert "{lien_visio}" not in corps_envoye
    # La trace montre ce que le client a reçu, pas une ancre.
    (trace,) = _traces(session, personne.id)
    assert MEET in trace.corps
    assert reponse.json()["agenda"] == {
        "invitation_creee": True,
        "lien_visio": MEET,
        "motif": None,
    }


def test_l_invitation_recoit_le_creneau_et_l_invite_de_la_modale(
    client, session, boite_connectee, envoyeur, invitations
):
    personne = make_personne(session)

    client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda()),
    )

    (appel,) = invitations["appels"]
    assert appel["date_rdv"].isoformat() == "2026-08-20"
    assert appel["heure_rdv"].isoformat() == "14:30:00"
    assert appel["invite"] == "l.martin@exemple.com"
    assert appel["avec_visio"] is True
    assert appel["titre"] == "Luc MARTIN et Henri BERTIN - Bilan patrimonial"
    assert appel["jeton_present"] is True
    # Sans étape dite (ancien front) : aucune, la couleur générique suivra.
    assert appel["etape"] is None


def test_l_etape_du_rendez_vous_part_avec_l_invitation(
    client, session, boite_connectee, envoyeur, invitations
):
    """L'étape choisie dans la modale donne sa
    couleur à l'événement Google."""
    personne = make_personne(session)

    client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda(etape="r1")),
    )

    (appel,) = invitations["appels"]
    assert appel["etape"] == "r1"


def test_une_etape_inconnue_est_refusee(client, session, boite_connectee, envoyeur, invitations):
    personne = make_personne(session)
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda(etape="r9")),
    )
    assert reponse.status_code == 422
    assert invitations["appels"] == []


def test_jeton_sans_scope_agenda_le_mail_part_quand_meme(
    client, session, boite_connectee, envoyeur, invitations
):
    """LE PIÈGE PRINCIPAL : tous les conseillers connectés avant ce lot ont
    un jeton sans le scope d'agenda. Leur mail doit partir, la ligne du lien
    disparaître, et la réponse dire quoi faire."""
    invitations["resultat"]["invitation"] = agenda_google.Invitation(
        False, motif=agenda_google.MOTIF_SCOPE_MANQUANT
    )
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda()),
    )

    assert reponse.status_code == 201, reponse.text
    corps_envoye = envoyeur.appels[0][3]
    assert "{lien_visio}" not in corps_envoye
    assert "Lien de la visioconférence" not in corps_envoye
    assert "À jeudi." in corps_envoye
    assert reponse.json()["agenda"]["motif"] == "scope_manquant"
    assert reponse.json()["agenda"]["invitation_creee"] is False
    assert len(_traces(session, personne.id)) == 1


def test_sans_agenda_demande_aucune_invitation_et_ancre_retiree(
    client, session, boite_connectee, envoyeur, invitations
):
    """Case décochée avec une ancre restée dans le texte : elle disparaît au
    lieu de partir en clair chez le client."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE),
    )

    assert reponse.status_code == 201, reponse.text
    assert invitations["appels"] == []
    assert "{lien_visio}" not in envoyeur.appels[0][3]
    assert reponse.json()["agenda"] is None


def test_invitation_sans_visio_ne_touche_pas_au_corps(
    client, session, boite_connectee, envoyeur, invitations
):
    """Rendez-vous en présentiel : l'invitation part, le Meet est inutile."""
    invitations["resultat"]["invitation"] = agenda_google.Invitation(True)
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(agenda=_agenda(avec_visio=False)),
    )

    assert reponse.status_code == 201, reponse.text
    assert envoyeur.appels[0][3] == "Bonjour Luc,\n\nÀ jeudi."
    assert reponse.json()["agenda"] == {
        "invitation_creee": True,
        "lien_visio": None,
        "motif": None,
    }


def test_agenda_sans_heure_refuse(client, session, boite_connectee, envoyeur):
    """Un créneau d'agenda sans heure n'existe pas : le front désactive la
    case, le back ne l'accepte pas non plus."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(agenda={"date_rdv": "2026-08-20", "avec_visio": True}),
    )

    assert reponse.status_code == 422
    assert envoyeur.appels == []


def test_panne_gmail_apres_invitation_ne_trace_rien(
    client, session, boite_connectee, invitations
):
    """L'événement est parti, le mail non : rien n'est tracé (le journal
    n'affirme jamais un mail qui n'est pas parti) et le 502 reste le même."""
    espion = EnvoyeurEspion(resultat=False)
    app.dependency_overrides[obtenir_envoyeur] = lambda: espion
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda()),
    )

    assert reponse.status_code == 502
    assert reponse.json()["erreur"]["code"] == "envoi_echoue"
    assert _traces(session, personne.id) == []


def test_sans_boite_connectee_aucune_invitation_tentee(
    client, session, google_configure, envoyeur, invitations
):
    """L'ordre des contrôles tient : le 409 tombe avant tout appel réseau,
    agenda compris."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ANCRE, agenda=_agenda()),
    )

    assert reponse.status_code == 409
    assert invitations["appels"] == []


# ---------------------------------------------------------------------------
# Présentiel ou visio, jamais les deux
#
# Le lien de la visio, ou l'adresse si le rendez-vous a lieu au domicile de
# la personne. L'adresse se saisit quand le
# rendez-vous est en présentiel, le Meet se pose quand il est en visio. Le
# mail et l'invitation portent l'un ou l'autre.
# ---------------------------------------------------------------------------

ADRESSE = "12 rue de la Paix, 75002 Paris"

CORPS_AVEC_ADRESSE = (
    "Bonjour Luc,\n\nÀ jeudi.\n\nAdresse du rendez-vous : {adresse}\n\n{signature}"
)


def test_l_adresse_entre_dans_le_corps_et_part_a_l_invitation(
    client, session, boite_connectee, envoyeur, invitations
):
    invitations["resultat"]["invitation"] = agenda_google.Invitation(True)
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(
            corps=CORPS_AVEC_ADRESSE,
            agenda=_agenda(avec_visio=False, adresse=ADRESSE),
        ),
    )

    assert reponse.status_code == 201, reponse.text
    corps_envoye = envoyeur.appels[0][3]
    assert f"Adresse du rendez-vous : {ADRESSE}" in corps_envoye
    assert "{adresse}" not in corps_envoye
    # L'invitation porte le lieu : c'est ce que le client ouvrira dans son
    # plan depuis l'événement.
    assert invitations["appels"][0]["adresse"] == ADRESSE
    # La trace montre ce que le client a reçu, pas une ancre.
    (trace,) = _traces(session, personne.id)
    assert ADRESSE in trace.corps


def test_adresse_et_visio_ensemble_sont_refuses(
    client, session, boite_connectee, envoyeur, invitations
):
    """LES DEUX NE COEXISTENT JAMAIS : un rendez-vous chez le client avec un
    lien Meet dans le même mail ne dit pas au client où se rendre."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(agenda=_agenda(avec_visio=True, adresse=ADRESSE)),
    )

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    assert envoyeur.appels == []
    assert invitations["appels"] == []


def test_une_ancre_d_adresse_restee_dans_le_texte_ne_part_jamais_en_clair(
    client, session, boite_connectee, envoyeur, invitations
):
    """Le conseiller a posé l'ancre, puis basculé en visio : la ligne
    disparaît au lieu d'envoyer « {adresse} » chez le client."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ADRESSE, agenda=_agenda(avec_visio=True)),
    )

    assert reponse.status_code == 201, reponse.text
    corps_envoye = envoyeur.appels[0][3]
    assert "{adresse}" not in corps_envoye
    assert "Adresse du rendez-vous" not in corps_envoye


def test_sans_agenda_demande_l_ancre_d_adresse_est_retiree(
    client, session, boite_connectee, envoyeur
):
    """Même filet que l'ancre de visio : elle est résolue à chaque envoi,
    invitation demandée ou non."""
    personne = make_personne(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/mails",
        json=_corps(corps=CORPS_AVEC_ADRESSE),
    )

    assert reponse.status_code == 201, reponse.text
    assert "{adresse}" not in envoyeur.appels[0][3]
