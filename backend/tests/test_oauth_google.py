"""Connexion de la boîte Google d'un CGP.

Trois routes, un seul but : obtenir puis conserver un refresh token qui
permette d'envoyer DEPUIS la boîte du CGP. Aucun appel réseau : le module
`gmail_auth` est monkeypatché.

Le callback est PUBLIC et doit l'être : le navigateur y arrive depuis
accounts.google.com, en navigation, sans le header `Authorization` que porte
tout le reste de l'API. Ce qui l'authentifie, c'est le `state`, défi PKCE du
vérificateur porté par le cookie HttpOnly posé par `/demarrer` dans le même
navigateur ; puis l'adresse de la boîte, comparée à celle du compte (refus
`autre_adresse`).
"""

from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from app.config import reglages
from app.models.emails import CompteGoogle
from app.routers import oauth_google
from tests.socle import EMAIL_UTILISATEUR_DEV
from app.services import gmail_auth
from app.services.chiffrement import chiffrer, dechiffrer

CLE_TEST = Fernet.generate_key().decode()

# Le jeton en clair du test « jamais de jeton en clair en base ».
#
# **Il était « rt », et c'est ce qui rendait la CI instable**. La
# vérification cherche le clair dans le chiffré ; un chiffré Fernet fait une
# centaine de caractères base64 tirés au hasard, où une séquence de deux
# lettres apparaît une fois sur quarante environ. Le test tombait donc seul,
# sur un jeton parfaitement bien chiffré, et bloquait le déploiement le temps
# qu'on relance. Constaté sur `...vBrtDaWFSwiKu4...`.
#
# Un clair long et distinctif ne peut pas sortir d'un tirage : l'assertion
# garde son sens et perd son hasard.
CLAIR_RECONNAISSABLE = "refresh-token-en-clair-a-ne-jamais-stocker"

# PKCE : le `state` est le défi S256 du vérificateur porté par le
# cookie. Les tests posent en base ce défi et envoient le cookie à la main :
# l'URL de base du TestClient est http, un cookie `Secure` n'y repartirait pas
# tout seul.
VERIFICATEUR = "v" * 64
ETAT = gmail_auth.defi_pkce(VERIFICATEUR)


def _callback(client, requete: str, verificateur: str | None = VERIFICATEUR):
    entetes = (
        {"cookie": f"{oauth_google.nom_cookie()}={verificateur}"}
        if verificateur
        else {}
    )
    return client.get(
        f"/api/v1/oauth/google/callback?{requete}",
        headers=entetes,
        follow_redirects=False,
    )


@pytest.fixture
def google_configure(monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(
        reglages, "google_redirect_uri", "https://crm.test/api/v1/oauth/google/callback"
    )
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)


def _compte(session, utilisateur_id) -> CompteGoogle | None:
    return session.get(CompteGoogle, utilisateur_id)


def test_statut_sans_boite_connectee(client, google_configure):
    reponse = client.get("/api/v1/oauth/google/statut")
    assert reponse.status_code == 200
    assert reponse.json() == {
        "connectee": False,
        "adresse": None,
        "configuree": True,
        "envois_actifs": False,
    }


def test_demarrer_rend_l_url_et_pose_le_state(
    client, session, utilisateur_dev, google_configure
):
    """`/demarrer` REND l'URL, il ne redirige pas : il est authentifié, donc
    appelé en fetch avec le Bearer, et une redirection vers accounts.google.com
    depuis un fetch serait bloquée par le CORS."""
    reponse = client.get("/api/v1/oauth/google/demarrer")
    assert reponse.status_code == 200
    url = reponse.json()["url_autorisation"]
    assert url.startswith("https://accounts.google.com/")

    compte = _compte(session, utilisateur_dev.id)
    assert compte is not None and compte.state
    assert compte.state in url


def test_demarrer_sans_configuration_repond_503(client, monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", None)
    reponse = client.get("/api/v1/oauth/google/demarrer")
    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "google_non_configure"
    # Le message ne nomme aucune variable d'environnement : ces routes sont
    # atteintes en navigation, il ne doit rien apprendre à l'utilisateur.
    assert "GOOGLE_CLIENT" not in reponse.json()["erreur"]["message"]


def test_callback_est_public(client_anonyme, session, utilisateur_dev, google_configure, monkeypatch):
    """Sans cette propriété la connexion est impossible à terminer en
    production, alors que les tests d'un callback authentifié passeraient.

    Ce test est une VRAIE preuve, contrairement à un test qui surchargerait l'authentification :
    `client_anonyme` fait un appel HTTP sans en-tête d'authentification, et le
    conftest ne surcharge que la session base, jamais
    `utilisateur_courant`. La garde est donc réellement exercée. Son jumeau
    `test_statut_exige_l_authentification` en bas de fichier prouve que le même
    client prend bien un 401 sur une route protégée : sans lui, une
    neutralisation accidentelle de l'authentification rendrait ce test-ci
    silencieusement vide.
    """
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": CLAIR_RECONNAISSABLE},
    )
    monkeypatch.setattr(
        oauth_google.gmail_auth, "adresse_du_compte", lambda at: EMAIL_UTILISATEUR_DEV
    )

    reponse = _callback(client_anonyme, f"code=le-code&state={ETAT}")
    assert reponse.status_code == 307
    assert reponse.headers["location"].endswith("/reglages?google=ok")

    compte = _compte(session, utilisateur_dev.id)
    # Jamais de jeton en clair en base, et il se relit bien.
    assert (
        compte.refresh_token
        and CLAIR_RECONNAISSABLE.encode() not in compte.refresh_token
    )
    assert dechiffrer(compte.refresh_token) == CLAIR_RECONNAISSABLE
    assert compte.adresse == EMAIL_UTILISATEUR_DEV
    assert compte.connecte_le is not None


def test_callback_apres_revocation_par_le_cron_ne_relache_pas_l_arriere(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Le cron (`rafraichir_google.py`) efface `refresh_token` sur
    `invalid_grant` sans toucher `envois_actifs_depuis`. Une reconnexion via
    ce callback doit remettre cette date à nul, sinon l'ancienne date
    d'activation relâcherait tout l'arriéré accumulé depuis la révocation."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
            refresh_token=None,
            envois_actifs_depuis=datetime(2026, 8, 1, tzinfo=timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": CLAIR_RECONNAISSABLE},
    )
    monkeypatch.setattr(
        oauth_google.gmail_auth, "adresse_du_compte", lambda at: EMAIL_UTILISATEUR_DEV
    )

    reponse = _callback(client_anonyme, f"code=le-code&state={ETAT}")
    assert reponse.headers["location"].endswith("google=ok")

    compte = _compte(session, utilisateur_dev.id)
    assert compte.refresh_token is not None
    assert compte.envois_actifs_depuis is None


def test_le_state_est_a_usage_unique(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Un state qui resterait valable laisserait quiconque le récupère
    (historique de navigateur, journal d'accès, en-tête Referer) faire écraser
    le jeton par le sien : les mails partiraient de SA boîte."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": "rt"},
    )
    monkeypatch.setattr(
        oauth_google.gmail_auth, "adresse_du_compte", lambda at: EMAIL_UTILISATEUR_DEV
    )

    premier = _callback(client_anonyme, f"code=c1&state={ETAT}")
    assert premier.headers["location"].endswith("google=ok")

    second = _callback(client_anonyme, f"code=c2&state={ETAT}")
    assert second.headers["location"].endswith("google=invalide")


def test_state_perime_refuse(
    client_anonyme, session, utilisateur_dev, google_configure
):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc) - timedelta(hours=2),
        )
    )
    session.flush()
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=invalide")


def test_callback_sans_code_ni_erreur_redirige(client_anonyme, google_configure):
    """Google revient sans `code` ni `error` : appel tronqué, lien recopié à la
    main. Aucune trace applicative ne doit s'afficher en pleine page."""
    reponse = _callback(client_anonyme, f"state={ETAT}")
    assert reponse.status_code == 307
    assert reponse.headers["location"].endswith("google=invalide")


def test_refus_de_l_utilisateur_redirige_sans_json(
    client_anonyme, google_configure
):
    """Ces routes sont atteintes en NAVIGATION : une erreur JSON s'afficherait
    en pleine page chez l'utilisateur."""
    reponse = _callback(client_anonyme, "error=access_denied")
    assert reponse.status_code == 307
    assert reponse.headers["location"].endswith("google=refus")


def test_echec_google_redirige_sans_json(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()

    def refuse(*a, **k):
        raise gmail_auth.ErreurGoogle("code expiré")

    monkeypatch.setattr(oauth_google.gmail_auth, "echanger_code", refuse)
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=erreur")


def test_sans_adresse_lisible_rien_n_est_range(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """L'adresse n'est pas décorative, elle dit à quel
    compte appartient la boîte. Illisible = refus : on ne range pas un jeton
    qu'on ne sait pas attribuer."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": "rt"},
    )

    def explose(at):
        raise RuntimeError("userinfo indisponible")

    monkeypatch.setattr(oauth_google.gmail_auth, "adresse_du_compte", explose)

    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=erreur")
    compte = _compte(session, utilisateur_dev.id)
    assert compte.refresh_token is None


def _connecter(session, utilisateur_dev) -> None:
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()


def test_statut_apres_connexion(
    client, session, utilisateur_dev, google_configure, monkeypatch
):
    _connecter(session, utilisateur_dev)
    reponse = client.get("/api/v1/oauth/google/statut")
    assert reponse.json() == {
        "connectee": True,
        "adresse": "cgp@exemple.fr",
        "configuree": True,
        "envois_actifs": False,
    }


def test_statut_exige_l_authentification(client_anonyme):
    assert client_anonyme.get("/api/v1/oauth/google/statut").status_code == 401


def test_activer_envois_exige_l_authentification(client_anonyme):
    assert client_anonyme.post("/api/v1/oauth/google/envois").status_code == 401


def test_couper_envois_exige_l_authentification(client_anonyme):
    assert client_anonyme.delete("/api/v1/oauth/google/envois").status_code == 401


def test_statut_dit_envois_inactifs_sans_refresh_token(
    client, session, utilisateur_dev
):
    """Le contrat dit vrai ssi connectée ET activée : une date restée posée
    sans refresh_token (boîte révoquée avant le fix qui la remet à nul) ne
    doit rendre ni connectee ni envois_actifs vrais."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=None,
            envois_actifs_depuis=datetime(2026, 8, 1, tzinfo=timezone.utc),
        )
    )
    session.flush()

    corps = client.get("/api/v1/oauth/google/statut").json()

    assert corps["connectee"] is False
    assert corps["envois_actifs"] is False


def test_demarrer_committe_le_state(
    client, session, utilisateur_dev, google_configure, monkeypatch
):
    """Anti-régression correctif 1 : le conftest surcharge `obtenir_session`
    par une fonction qui n'est pas un générateur, donc rien n'est jamais
    fermé en fin de requête et les assertions relisent la MÊME session dans
    la MÊME transaction. Un `flush()` y suffit, ce qui masquerait un routeur
    qui ne committe jamais et perdrait le state en production dès la
    fermeture de la session. On espionne `commit()` directement pour
    verrouiller le vrai comportement plutôt que l'état relu par le test."""
    appels = {"n": 0}
    commit_origine = session.commit

    def commit_espion():
        appels["n"] += 1
        commit_origine()

    monkeypatch.setattr(session, "commit", commit_espion)
    reponse = client.get("/api/v1/oauth/google/demarrer")

    assert reponse.status_code == 200
    assert appels["n"] >= 1


def test_callback_committe_la_consommation_du_state_avant_echanger_code(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Anti-régression correctifs 1 et 2 : le commit qui consomme le state
    doit avoir lieu AVANT l'appel à `echanger_code`. Sans ça, une exception
    levée après la consommation ferait rollback jusqu'au dernier commit et
    restaurerait le state : la propriété « usage unique » ne tiendrait plus,
    alors que ce test resterait vert avec un simple `flush()` (même session,
    même transaction dans le conftest)."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()

    compteur_commits = {"n": 0}
    commits_avant_echange = {"n": None}
    commit_origine = session.commit

    def commit_espion():
        compteur_commits["n"] += 1
        commit_origine()

    def echanger_code_espion(*a, **k):
        commits_avant_echange["n"] = compteur_commits["n"]
        return {"access_token": "at", "refresh_token": "rt"}

    monkeypatch.setattr(session, "commit", commit_espion)
    monkeypatch.setattr(oauth_google.gmail_auth, "echanger_code", echanger_code_espion)
    monkeypatch.setattr(
        oauth_google.gmail_auth, "adresse_du_compte", lambda at: EMAIL_UTILISATEUR_DEV
    )

    reponse = _callback(client_anonyme, f"code=le-code&state={ETAT}")

    assert reponse.status_code == 307
    assert commits_avant_echange["n"] is not None
    assert commits_avant_echange["n"] >= 1


def test_deconnexion_oublie_le_jeton_et_l_adresse(
    client, session, utilisateur_dev, google_configure, monkeypatch
):
    """La déconnexion révoque best-effort chez Google
    puis oublie tout localement ; un échec de révocation distante ne bloque
    jamais l'oubli local."""
    from app.services.chiffrement import chiffrer

    compte = CompteGoogle(
        utilisateur_id=utilisateur_dev.id,
        refresh_token=chiffrer("jeton-a-revoquer"),
        adresse="cgp@exemple.fr",
    )
    session.add(compte)
    session.commit()

    revoques = []
    monkeypatch.setattr(
        "app.services.gmail_auth.revoquer_jeton", lambda j: revoques.append(j)
    )
    reponse = client.delete("/api/v1/oauth/google/")
    assert reponse.status_code == 204
    assert revoques == ["jeton-a-revoquer"]
    session.expire_all()
    ligne = _compte(session, utilisateur_dev.id)
    assert ligne.refresh_token is None
    assert ligne.adresse is None

    statut = client.get("/api/v1/oauth/google/statut").json()
    assert statut == {
        "connectee": False,
        "adresse": None,
        "configuree": True,
        "envois_actifs": False,
    }


def test_deconnexion_survit_a_l_echec_de_revocation(
    client, session, utilisateur_dev, google_configure, monkeypatch
):
    from app.services.chiffrement import chiffrer

    compte = CompteGoogle(
        utilisateur_id=utilisateur_dev.id,
        refresh_token=chiffrer("jeton"),
    )
    session.add(compte)
    session.commit()

    def _panne(jeton):
        raise RuntimeError("Google injoignable")

    monkeypatch.setattr("app.services.gmail_auth.revoquer_jeton", _panne)
    assert client.delete("/api/v1/oauth/google/").status_code == 204
    session.expire_all()
    assert _compte(session, utilisateur_dev.id).refresh_token is None


def test_deconnexion_sans_boite_est_idempotente(client, google_configure):
    assert client.delete("/api/v1/oauth/google/").status_code == 204


def test_statut_dit_l_installation_non_configuree(client):
    """Sans identifiants Google, le statut le
    dit : le front masque le bouton au lieu de laisser cliquer vers une
    erreur rouge. La route reste 200 : ne pas être configuré n'est pas une
    panne."""
    reponse = client.get("/api/v1/oauth/google/statut")
    assert reponse.status_code == 200
    assert reponse.json()["configuree"] is False


def test_statut_dit_que_les_envois_sont_coupes_par_defaut(client, session, utilisateur_dev):
    """Connecter ne suffit pas : le statut le dit au front."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()

    corps = client.get("/api/v1/oauth/google/statut").json()

    assert corps["connectee"] is True
    assert corps["envois_actifs"] is False


def test_activer_les_envois_pose_l_instant_present(client, session, utilisateur_dev):
    """L'activation est horodatée maintenant, jamais dans le passé."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    avant = datetime.now(timezone.utc)

    reponse = client.post("/api/v1/oauth/google/envois")

    assert reponse.status_code == 204
    compte = _compte(session, utilisateur_dev.id)
    assert compte.envois_actifs_depuis is not None
    assert compte.envois_actifs_depuis >= avant
    assert client.get("/api/v1/oauth/google/statut").json()["envois_actifs"] is True


def test_activer_sans_boite_connectee_est_refuse(client):
    """Activer les envois d'une boîte qui n'existe pas n'a pas de sens."""
    reponse = client.post("/api/v1/oauth/google/envois")

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "google_non_connectee"


def test_couper_les_envois_remet_a_nul_et_est_idempotent(client, session, utilisateur_dev):
    """Le CGP part en congés : il coupe sans déconnecter sa boîte."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
            envois_actifs_depuis=datetime(2026, 8, 1, tzinfo=timezone.utc),
        )
    )
    session.flush()

    assert client.delete("/api/v1/oauth/google/envois").status_code == 204
    compte = _compte(session, utilisateur_dev.id)
    assert compte.envois_actifs_depuis is None
    # La boîte, elle, reste connectée.
    assert compte.refresh_token is not None
    # Idempotent : couper deux fois ne casse rien.
    assert client.delete("/api/v1/oauth/google/envois").status_code == 204


def test_deconnecter_la_boite_coupe_aussi_les_envois(
    client, session, utilisateur_dev, monkeypatch
):
    """Sinon une reconnexion relâcherait tout l'arriéré accumulé depuis."""
    monkeypatch.setattr("app.services.gmail_auth.revoquer_jeton", lambda j: None)
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
            envois_actifs_depuis=datetime(2026, 8, 1, tzinfo=timezone.utc),
        )
    )
    session.flush()

    assert client.delete("/api/v1/oauth/google/").status_code == 204

    compte = _compte(session, utilisateur_dev.id)
    assert compte.refresh_token is None
    assert compte.envois_actifs_depuis is None


def test_demarrer_pose_le_cookie_et_le_defi(
    client, session, utilisateur_dev, google_configure
):
    """C2 : le vérificateur part en cookie HttpOnly, seul son défi S256 est en
    base et dans l'URL (comme `state` ET `code_challenge`)."""
    from urllib.parse import parse_qs, urlparse

    reponse = client.get("/api/v1/oauth/google/demarrer")
    assert reponse.status_code == 200
    cookie = reponse.headers["set-cookie"]
    assert cookie.startswith("__Host-oauth_google=")
    for attribut in ("HttpOnly", "Secure", "Path=/", "Max-Age=1800", "SameSite=lax"):
        assert attribut in cookie, attribut
    verificateur = cookie.split(";", 1)[0].split("=", 1)[1]
    parametres = parse_qs(urlparse(reponse.json()["url_autorisation"]).query)
    compte = _compte(session, utilisateur_dev.id)
    assert compte.state == gmail_auth.defi_pkce(verificateur)
    assert parametres["state"] == [compte.state]
    assert parametres["code_challenge"] == [compte.state]
    assert parametres["code_challenge_method"] == ["S256"]


def test_en_http_local_le_cookie_n_est_pas_secure(
    client, google_configure, monkeypatch
):
    monkeypatch.setattr(
        reglages, "google_redirect_uri", "http://localhost:8000/api/v1/oauth/google/callback"
    )
    cookie = client.get("/api/v1/oauth/google/demarrer").headers["set-cookie"]
    assert cookie.startswith("oauth_google=")
    assert "Secure" not in cookie


def test_l_url_d_un_autre_navigateur_est_refusee(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Le scénario C2 : A envoie son URL d'autorisation à B. B consent, mais
    son navigateur n'a pas le cookie de A : refus AVANT tout échange, et le
    state de A n'est pas consommé."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()

    def interdit(*a, **k):
        raise AssertionError("aucun échange sans le cookie du navigateur")

    monkeypatch.setattr(oauth_google.gmail_auth, "echanger_code", interdit)
    sans_cookie = _callback(client_anonyme, f"code=c&state={ETAT}", verificateur=None)
    autre_cookie = _callback(
        client_anonyme, f"code=c&state={ETAT}", verificateur="w" * 64
    )
    assert sans_cookie.headers["location"].endswith("google=invalide")
    assert autre_cookie.headers["location"].endswith("google=invalide")
    assert 'oauth_google=""' in autre_cookie.headers["set-cookie"]
    assert _compte(session, utilisateur_dev.id).state == ETAT


def test_un_state_non_ascii_rend_invalide_et_non_une_500(
    client_anonyme, google_configure
):
    """`state` vient de l'URL : `compare_digest` lèverait sur une chaîne non
    ASCII, la comparaison se fait en octets."""
    reponse = _callback(
        client_anonyme, "code=c&state=%C3%A9t%C3%A9", verificateur="w" * 64
    )
    assert reponse.headers["location"].endswith("google=invalide")


def test_le_verificateur_part_a_l_echange_et_le_cookie_est_efface(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    vu = {}

    def echange(client_id, client_secret, code, redirect_uri, code_verifier):
        vu["verificateur"] = code_verifier
        return {"access_token": "at", "refresh_token": CLAIR_RECONNAISSABLE}

    monkeypatch.setattr(oauth_google.gmail_auth, "echanger_code", echange)
    monkeypatch.setattr(
        oauth_google.gmail_auth, "adresse_du_compte", lambda at: EMAIL_UTILISATEUR_DEV
    )
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=ok")
    assert vu["verificateur"] == VERIFICATEUR
    assert 'oauth_google=""' in reponse.headers["set-cookie"]


def test_une_autre_boite_que_celle_du_compte_est_refusee(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    revoques = []
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": "rt-autre"},
    )
    monkeypatch.setattr(
        oauth_google.gmail_auth, "adresse_du_compte", lambda at: "autre@exemple.test"
    )
    monkeypatch.setattr(oauth_google.gmail_auth, "revoquer_jeton", revoques.append)
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=autre_adresse")
    assert _compte(session, utilisateur_dev.id).refresh_token is None
    assert revoques == ["rt-autre"]


def test_adresse_vide_rend_erreur_et_rien_n_est_range(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Le vrai `adresse_du_compte` ne lève jamais : il rend "" (échec réseau,
    email non vérifié). C'est ce chemin, et non l'exception, qui doit refuser."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": "rt"},
    )
    monkeypatch.setattr(oauth_google.gmail_auth, "adresse_du_compte", lambda at: "")
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=erreur")
    assert _compte(session, utilisateur_dev.id).refresh_token is None
    assert 'oauth_google=""' in reponse.headers["set-cookie"]


def test_email_non_verifie_rend_erreur_et_rien_n_est_range(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Bout en bout par le vrai `adresse_du_compte` (seul `httpx.get` est
    faux) : une adresse que Google ne certifie pas n'attribue pas la boîte."""
    import httpx

    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": "rt"},
    )
    monkeypatch.setattr(
        gmail_auth.httpx,
        "get",
        lambda url, **k: httpx.Response(
            200,
            json={"email": EMAIL_UTILISATEUR_DEV, "email_verified": False},
            request=httpx.Request("GET", url),
        ),
    )
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=erreur")
    assert _compte(session, utilisateur_dev.id).refresh_token is None


def test_la_casse_de_l_adresse_ne_compte_pas(
    client_anonyme, session, utilisateur_dev, google_configure, monkeypatch
):
    """Comparaison `strip().lower()` : Google peut rendre une autre casse que
    celle saisie à la création du compte."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            state=ETAT,
            state_cree_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "echanger_code",
        lambda *a, **k: {"access_token": "at", "refresh_token": "rt"},
    )
    monkeypatch.setattr(
        oauth_google.gmail_auth,
        "adresse_du_compte",
        lambda at: " " + EMAIL_UTILISATEUR_DEV.capitalize() + " ",
    )
    reponse = _callback(client_anonyme, f"code=c&state={ETAT}")
    assert reponse.headers["location"].endswith("google=ok")
    assert _compte(session, utilisateur_dev.id).refresh_token is not None
