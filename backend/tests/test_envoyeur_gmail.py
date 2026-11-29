"""L'adaptateur qui envoie réellement, derrière l'interface `EnvoyeurEmail`.

Un envoi qui n'est pas parti rend False : la ligne repasse `en_attente` et le
prochain passage du cron retentera. L'adaptateur ne lève jamais : une panne
Google ne doit pas interrompre le lot.
"""

from datetime import datetime, timezone

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy.exc import OperationalError

from app.config import reglages
from app.models.emails import CompteGoogle
from app.services import emails as service_emails
from app.services import gmail_auth
from app.services.chiffrement import chiffrer
from tests.factories import make_utilisateur

CLE_TEST = Fernet.generate_key().decode()


@pytest.fixture
def google_configure(monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "google_redirect_uri", "https://crm.test/cb")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)


@pytest.fixture
def boite_connectee(session, utilisateur_dev, google_configure):
    """Connectée ET activée : la plupart des tests de ce fichier veulent une
    boîte qui envoie effectivement. La garde 1 a sa propre paire de
    tests ci-dessous, pour le cas connectée-mais-pas-activée."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
            envois_actifs_depuis=datetime.now(timezone.utc),
        )
    )
    session.flush()
    return utilisateur_dev


def test_envoi_reussi(session, boite_connectee, monkeypatch):
    capture = {}
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )

    def faux_envoi(access_token, destinataire, sujet, corps, corps_html=None):
        capture.update(
            access_token=access_token,
            destinataire=destinataire,
            sujet=sujet,
            corps=corps,
            corps_html=corps_html,
        )

    monkeypatch.setattr(service_emails.gmail_auth, "envoyer_message", faux_envoi)

    envoyeur = service_emails.envoyeur_configure(session)
    parti = envoyeur.envoyer(
        boite_connectee.id, "client@exemple.fr", "Objet", "Corps\n\nÀ demain."
    )

    assert parti is True
    assert capture["access_token"] == "at-frais"
    assert capture["destinataire"] == "client@exemple.fr"


def test_le_mail_part_en_deux_parties_texte_et_html(
    session, boite_connectee, monkeypatch
):
    """Le corps texte figé part tel quel, et
    sa version HTML l'accompagne. Le texte reste la source, le HTML est
    dérivé ici et n'est jamais stocké."""
    capture = {}
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )

    def faux_envoi(access_token, destinataire, sujet, corps, corps_html=None):
        capture.update(corps=corps, corps_html=corps_html)

    monkeypatch.setattr(service_emails.gmail_auth, "envoyer_message", faux_envoi)

    corps = "Bonjour Luc,\n\nDéposez ici : https://exemple.fr/depot/abc"
    service_emails.envoyeur_configure(session).envoyer(
        boite_connectee.id, "client@exemple.fr", "Objet", corps
    )

    assert capture["corps"] == corps
    assert "Bonjour Luc,<br><br>" in capture["corps_html"]
    assert '<a href="https://exemple.fr/depot/abc"' in capture["corps_html"]


def test_sans_expediteur_rien_ne_part(session, google_configure):
    envoyeur = service_emails.envoyeur_configure(session)
    assert envoyeur.envoyer(None, "client@exemple.fr", "Objet", "Corps") is False


def test_expediteur_sans_boite_connectee_rien_ne_part(
    session, utilisateur_dev, google_configure
):
    envoyeur = service_emails.envoyeur_configure(session)
    assert (
        envoyeur.envoyer(utilisateur_dev.id, "client@exemple.fr", "Objet", "Corps")
        is False
    )


def test_panne_google_rend_false_sans_lever(session, boite_connectee, monkeypatch):
    """Une panne ne doit pas interrompre le lot : la ligne repasse en attente
    et le prochain passage retentera."""

    def refuse(*a):
        raise gmail_auth.ErreurGoogle("invalid_grant")

    monkeypatch.setattr(service_emails.gmail_auth, "rafraichir_jeton", refuse)
    envoyeur = service_emails.envoyeur_configure(session)
    assert (
        envoyeur.envoyer(boite_connectee.id, "client@exemple.fr", "Objet", "Corps")
        is False
    )


def _reponse_google(url, statut, corps):
    return httpx.Response(statut, json=corps, request=httpx.Request("POST", url))


@pytest.mark.parametrize(
    ("statut_jeton", "corps_jeton", "statut_envoi", "corps_envoi", "motif"),
    [
        (200, {"access_token": "at"}, 200, {"id": "m1"}, "parti"),
        (400, {"error": "invalid_grant"}, None, None, "revoque"),
        (503, {"error": "backend_error"}, None, None, "reseau"),
        (429, {"error": "rate_limit_exceeded"}, None, None, "limite"),
        (200, {"access_token": "at"}, 429, {"error": {"message": "Too many requests"}}, "limite"),
        (
            200, {"access_token": "at"}, 403,
            {"error": {"message": "Daily user sending limit exceeded.", "errors": [{"reason": "dailyLimitExceeded"}]}},
            "limite",
        ),
        (200, {"access_token": "at"}, 400, {"error": {"message": "Invalid To header"}}, "refus"),
        (200, {"access_token": "at"}, 503, {"error": {"message": "Backend Error"}}, "reseau"),
    ],
)
def test_le_motif_d_une_remise(
    session, boite_connectee, monkeypatch,
    statut_jeton, corps_jeton, statut_envoi, corps_envoi, motif,
):
    """La remise dit POURQUOI
    elle n'est pas partie. Révoquée, au quota, injoignable valent pour toute
    la boîte ; un 4xx ne vaut que pour ce message ; un 5xx n'est pas un refus."""

    def faux_post(url, **kwargs):
        if url == gmail_auth.URL_JETON:
            return _reponse_google(url, statut_jeton, corps_jeton)
        return _reponse_google(url, statut_envoi, corps_envoi)

    monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)
    envoyeur = service_emails.envoyeur_configure(session)
    assert envoyeur.remettre(boite_connectee.id, "client@exemple.fr", "Objet", "Corps") == motif


def test_une_coupure_reseau_se_lit_reseau(session, boite_connectee, monkeypatch):
    def coupe(url, **kwargs):
        raise httpx.ConnectError("coupé", request=httpx.Request("POST", url))

    monkeypatch.setattr(gmail_auth.httpx, "post", coupe)
    envoyeur = service_emails.envoyeur_configure(session)
    assert envoyeur.remettre(boite_connectee.id, "client@exemple.fr", "Objet", "Corps") == "reseau"


def test_cle_tournee_rien_ne_part_et_rien_ne_casse(
    session, boite_connectee, monkeypatch
):
    """La clé du .env a changé : les jetons stockés sont illisibles. Ils
    doivent se lire « pas de boîte connectée », pas faire tomber le lot. Cas
    réel d'une rotation de clé sur un coffre de credentials."""
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", Fernet.generate_key().decode())
    envoyeur = service_emails.envoyeur_configure(session)
    assert (
        envoyeur.envoyer(boite_connectee.id, "client@exemple.fr", "Objet", "Corps")
        is False
    )


def test_un_cgp_au_jeton_illisible_n_empeche_pas_l_envoi_de_l_autre(
    session, utilisateur_dev, google_configure, monkeypatch
):
    """La boucle du cron (app/envoyer_emails.py) appelle `envoyer()` CGP par
    CGP. Un jeton illisible chez l'un (clé tournée, colonne corrompue) ne
    doit ni lever ni empêcher l'envoi du suivant, sous peine de faire tomber
    tout le lot."""
    autre_cle = Fernet(Fernet.generate_key())
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            # Chiffré avec une clé différente de celle posée par
            # `google_configure` : illisible pour l'installation.
            refresh_token=autre_cle.encrypt(b"rt-illisible"),
        )
    )
    autre = make_utilisateur(session)
    session.add(
        CompteGoogle(
            utilisateur_id=autre.id,
            refresh_token=chiffrer("rt-valide"),
            envois_actifs_depuis=datetime.now(timezone.utc),
        )
    )
    # commit, pas flush : le premier appel à `envoyer()` va lever et
    # déclencher un `session.rollback()` (except de EnvoyeurGmail.envoyer),
    # qui reviendrait sinon jusqu'à annuler ces deux insertions non
    # committées, faisant disparaître le compte "autre" avant qu'on ait pu
    # prouver qu'il envoie bien.
    session.commit()

    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )
    monkeypatch.setattr(
        service_emails.gmail_auth, "envoyer_message", lambda *a: None
    )

    envoyeur = service_emails.envoyeur_configure(session)

    assert (
        envoyeur.envoyer(utilisateur_dev.id, "illisible@exemple.fr", "Objet", "Corps")
        is False
    )
    assert (
        envoyeur.envoyer(autre.id, "valide@exemple.fr", "Objet", "Corps") is True
    )


def test_sans_configuration_l_envoyeur_est_non_branche(session, monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", None)
    envoyeur = service_emails.envoyeur_configure(session)
    assert isinstance(envoyeur, service_emails.NonBranche)


def test_panne_lecture_compte_rend_false_sans_lever(session, boite_connectee, monkeypatch):
    """Correctif 4 : si `session.get` casse (ex : Postgres qui redémarre en
    plein lot), l'exception ne doit PAS s'échapper de `envoyer` : sinon elle
    remplace, dans le `finally` du déclencheur (app/envoyer_emails.py),
    l'exception d'origine par un `PendingRollbackError` de la même session,
    et une ligne reste `envoye` sans qu'aucun mail ne soit parti. Le rollback
    posé dans l'`except` est ce qui évite ce `PendingRollbackError` :
    on prouve qu'il est bien appelé."""
    appels_rollback = {"n": 0}
    rollback_origine = session.rollback

    def rollback_espion():
        appels_rollback["n"] += 1
        rollback_origine()

    def get_casse(*a, **k):
        raise OperationalError("SELECT", {}, Exception("connexion perdue"))

    monkeypatch.setattr(session, "get", get_casse)
    monkeypatch.setattr(session, "rollback", rollback_espion)

    envoyeur = service_emails.envoyeur_configure(session)
    parti = envoyeur.envoyer(
        boite_connectee.id, "client@exemple.fr", "Objet", "Corps"
    )

    assert parti is False
    assert appels_rollback["n"] == 1


def test_boite_connectee_mais_envois_non_actifs_ne_part_pas(
    session, utilisateur_dev, google_configure, monkeypatch
):
    """La garde 1 : un jeton valide ne suffit pas, il faut avoir
    activé les envois. Boîte connectée mais `envois_actifs_depuis` nul."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    # Les deux mocks rendraient un envoi réussi si la garde ne coupait pas
    # avant : sans eux, un test qui passe ne prouverait rien (l'appel réseau
    # réel échouerait de toute façon, pour la mauvaise raison).
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "jeton"},
    )
    appels = []
    monkeypatch.setattr(
        service_emails.gmail_auth, "envoyer_message", lambda *a: appels.append(a)
    )

    envoyeur = service_emails.envoyeur_configure(session)
    parti = envoyeur.envoyer(
        utilisateur_dev.id, "client@exemple.fr", "Objet", "Corps"
    )

    assert parti is False
    # Rien n'est composé ni remis : on n'appelle même pas Google.
    assert appels == []


def test_boite_activee_envoie(session, boite_connectee, monkeypatch):
    """Miroir du précédent : avec l'activation posée (boite_connectee), le
    mail part."""
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "jeton"},
    )
    appels = []
    monkeypatch.setattr(
        service_emails.gmail_auth, "envoyer_message", lambda *a: appels.append(a)
    )

    envoyeur = service_emails.envoyeur_configure(session)
    parti = envoyeur.envoyer(
        boite_connectee.id, "client@exemple.fr", "Objet", "Corps"
    )

    assert parti is True
    assert len(appels) == 1


def test_la_variable_de_signature_est_substituee_a_l_envoi(
    session, boite_connectee, monkeypatch
):
    """Ni la file ni la modale ne
    portent le texte de la signature : elles gardent `{signature}`, et
    c'est l'envoi qui la pose. Deux conséquences vérifiées ici : le client
    ne reçoit JAMAIS la variable en clair, et la signature qui part est
    celle des Réglages au moment de l'envoi, pas celle qui existait à la
    programmation.
    """
    capture = {}
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )

    def faux_envoi(access_token, destinataire, sujet, corps, corps_html=None):
        capture.update(corps=corps, corps_html=corps_html)

    monkeypatch.setattr(service_emails.gmail_auth, "envoyer_message", faux_envoi)

    boite_connectee.signature_mail = "Henri BERTIN\nAssocié fondateur"
    session.flush()

    service_emails.envoyeur_configure(session).envoyer(
        boite_connectee.id,
        "client@exemple.fr",
        "Objet",
        "Bonjour Luc,\n\nÀ demain.\n\n{signature}",
    )

    assert "{signature}" not in capture["corps"]
    assert capture["corps"].endswith("Henri BERTIN\nAssocié fondateur")
    # La partie HTML porte la même signature, dérivée du même texte.
    assert "Associé fondateur" in capture["corps_html"]


def test_une_signature_corrigee_part_dans_un_mail_deja_en_file(
    session, boite_connectee, monkeypatch
):
    """Le corps figé ne contient plus la signature : corriger ses Réglages
    suffit, y compris pour les mails déjà programmés. Ce qui part est
    ce qui est dans les Réglages.
    """
    capture = {}
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )
    monkeypatch.setattr(
        service_emails.gmail_auth,
        "envoyer_message",
        lambda *a, **k: capture.update(corps=a[3]),
    )

    corps_fige = "Bonjour Luc,\n\n{signature}"
    boite_connectee.signature_mail = "Ancienne signature"
    session.flush()
    boite_connectee.signature_mail = "Nouvelle signature"
    session.flush()

    service_emails.envoyeur_configure(session).envoyer(
        boite_connectee.id, "client@exemple.fr", "Objet", corps_fige
    )

    assert capture["corps"].endswith("Nouvelle signature")
    assert "Ancienne" not in capture["corps"]
