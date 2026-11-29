"""Transport « session », plus les refus propres à l'onboarding par
cabinet : identifiants refusés, double
authentification, compte Google, trop de tentatives, Yousign injoignable.
Aucun appel réseau : `httpx.MockTransport` joue Yousign."""

import io
import zipfile
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.services.yousign_session import (
    APP,
    CompteSansMotDePasse,
    DoubleAuthentification,
    ErreurSignature,
    IdentifiantsRefuses,
    PrestataireInjoignable,
    SessionExpiree,
    SessionYoutrust,
    TropDeTentatives,
    _attente_apres_429,
    _eclater_le_paquet,
    _journalisable,
)


@pytest.fixture
def sans_attente(monkeypatch):
    """Les reprises apres 429 temporisent pour de vrai. La suite n'a pas a le payer :
    on capture les attentes plutot que de les dormir, et on peut les verifier."""
    dormi: list[float] = []
    monkeypatch.setattr(
        "app.services.yousign_session.time.sleep", lambda s: dormi.append(s)
    )
    return dormi


class _Faux:
    """Un prestataire simule : repond aux appels d'API, et journalise ce qu'on lui demande."""

    def __init__(self, reponses: dict | None = None, connexion_ok: bool = True) -> None:
        self.appels: list[tuple[str, str]] = []
        # Les corps JSON envoyes, pour verifier CE QU'ON DEMANDE et pas seulement a qui.
        self.corps_envoyes: list[dict] = []
        self.reponses = reponses or {}
        self.connexion_ok = connexion_ok
        self.connexions = 0

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.path
        self.appels.append((requete.method, chemin))
        if requete.method in ("POST", "PUT") and requete.headers.get("content-type", "").startswith("application/json"):
            import json as _json

            try:
                self.corps_envoyes.append(_json.loads(requete.content or b"{}"))
            except ValueError:  # pragma: no cover - corps non JSON
                pass

        # Le parcours de connexion, reduit a son squelette : amorce -> ecran -> retour.
        if chemin == "/authentication/login":
            self.connexions += 1
            return httpx.Response(200, text="connecte")
        # Compte qui refuse : la session ne s'etablit pas, donc AUCUN appel ne passe.
        # C'est ainsi que le prestataire se comporte, et c'est ce qui fait que la
        # connexion se conclut sur `/me` et pas sur le parcours de redirections.
        if not self.connexion_ok:
            return httpx.Response(401, json={"message": "Authentication Required"})

        cle = f"{requete.method} {chemin}"
        if cle in self.reponses:
            valeur = self.reponses[cle]
            return valeur(requete) if callable(valeur) else valeur
        return httpx.Response(200, json={})


def _session(faux: _Faux) -> SessionYoutrust:
    client = httpx.Client(transport=httpx.MockTransport(faux), follow_redirects=False)
    return SessionYoutrust("cabinet@exemple.test", "secret", client=client)


# --------------------------------------------------------------------- la session


def test_chaque_appel_porte_origin():
    """Sans `Origin`, l'API ne rend pas 401 : elle deconnecte. Le defaut serait cherche
    du cote des identifiants, qui sont pourtant bons."""
    vus = []

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path != "/authentication/login":
            vus.append(requete.headers.get("origin"))
        return httpx.Response(200, json={"email": "cabinet@exemple.test"})

    _session(_Faux()).demander("GET", "/me")
    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    session.demander("GET", "/me")
    assert vus and all(origine == APP for origine in vus)


def test_session_expiree_est_reprise_une_fois_puis_rejouee():
    etat = {"appels": 0}

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        etat["appels"] += 1
        if etat["appels"] == 1:  # premiere fois : session morte
            return httpx.Response(401, json={"message": "Authentication Required"})
        return httpx.Response(200, json={"ok": True})

    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    reponse = session.demander("GET", "/signature_requests/abc")
    assert reponse.status_code == 200


def test_deux_refus_de_suite_ne_bouclent_pas():
    """Boucler ferait compter des tentatives chez le prestataire jusqu'au blocage."""

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        return httpx.Response(401, json={"message": "Authentication Required"})

    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    with pytest.raises(SessionExpiree, match="Réglages"):
        session.demander("GET", "/me")


def test_page_de_deconnexion_rendue_en_200_compte_comme_une_session_perdue():
    """Le cas qui trompe : 200, en-tetes honnetes, et le corps est la page de logout."""
    page = '<html><head><meta http-equiv="refresh" content="0;url=\'https://api.yousign.app/authentication/logout\'" />'
    reponse = httpx.Response(200, text=page, headers={"content-type": "text/html; charset=utf-8"})
    assert SessionYoutrust._session_perdue(reponse) is True


def test_le_mot_de_passe_ne_part_jamais_dans_un_journal():
    assert "hunter2" not in _journalisable('{"password":"hunter2","code":400}')


def test_ni_le_cookie_de_session_ni_un_jeton_ne_partent_dans_un_journal():
    """Le prestataire renvoie parfois ce qu'on lui a envoye. Un journal de box part en
    piece jointe de ticket : un cookie de session vaut le compte du cabinet."""
    masque = _journalisable('{"cookie":"sid=abcdef","access_token":"ey.JWT","code":401}')
    assert "abcdef" not in masque
    assert "ey.JWT" not in masque


def test_le_secret_d_un_webhook_ne_part_pas_dans_un_journal():
    """Le corps de reponse d'un webhook cree (`creer_webhook`) porte `secretKey` :
    un refus logue en aval (banc d'onboarding) ne doit pas l'exposer."""
    masque = _journalisable('{"id":"wh_1","secretKey":"abcd"}')
    assert "abcd" not in masque


@pytest.mark.parametrize(
    "code, attendu",
    [
        (429, "limite le rythme"),
        (403, "droits nécessaires"),
        (413, "taille acceptée"),
        (503, "momentanément indisponible"),
    ],
)
def test_le_refus_du_prestataire_arrive_en_francais_a_l_ecran(code, attendu, sans_attente):
    """L'ANGLAIS DU PRESTATAIRE N'ATTEINT PAS L'ECRAN DU CONSEILLER. Le message partait
    brut, verbe HTTP et chemin d'API compris : « a refusé l'appel (POST
    /signature_requests) : 429 {"message":"Too Many Requests"} ». Le technique vit
    desormais dans `detail`, que seul le journal lit."""

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        if requete.url.path == "/me":
            return httpx.Response(200, json={"email": "cabinet@exemple.test"})
        return httpx.Response(code, json={"message": "Too Many Requests, retry later"})

    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    with pytest.raises(ErreurSignature) as capture:
        session.demander("POST", "/signature_requests")
    message = str(capture.value)
    assert attendu in message, message
    assert "Too Many Requests" not in message, message
    assert "POST" not in message and "/signature_requests" not in message, message
    assert f"code {code}" in message, message
    # Le technique n'est pas perdu : il reste lisible par le journal et par le code qui
    # doit reconnaitre un refus precis.
    assert "Too Many Requests" in capture.value.detail


# ------------------------------------------------------------------ les reprises 429


def _poignee_429(refus: int, entetes: dict | None = None):
    """Le prestataire refuse `refus` fois en 429, puis accepte."""
    etat = {"vus": 0}

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        if requete.url.path == "/me":
            return httpx.Response(200, json={"email": "cabinet@exemple.test"})
        etat["vus"] += 1
        if etat["vus"] <= refus:
            return httpx.Response(429, json={"message": "Too Many Requests"}, headers=entetes or {})
        return httpx.Response(201, json={"id": "req-1"})

    return poignee, etat


def _session_de(poignee) -> SessionYoutrust:
    return SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )


def test_un_429_est_temporise_puis_rejoue_et_l_envoi_passe(sans_attente):
    """Abandonner au premier 429 laissait le conseiller relancer a la main un envoi qui
    n'avait rien d'invalide. Le prestataire limite le rythme : on attend, on rejoue."""
    poignee, etat = _poignee_429(refus=1)
    reponse = _session_de(poignee).demander("POST", "/signature_requests", attendu=(201,))
    assert reponse.status_code == 201
    assert etat["vus"] == 2  # un refus, une reprise
    assert sans_attente == [1.0]  # la premiere attente du repli exponentiel


def test_les_reprises_429_sont_BORNEES(sans_attente):
    """Trois appels au plus : cet appel est fait dans une requete HTTP, derriere un
    conseiller qui vient de cliquer. Une attente qui s'etire vaut un second clic."""
    poignee, etat = _poignee_429(refus=99)
    with pytest.raises(TropDeTentatives, match="limite le rythme"):
        _session_de(poignee).demander("POST", "/signature_requests", attendu=(201,))
    assert etat["vus"] == 3, etat
    assert sans_attente == [1.0, 2.0]


def test_le_retry_after_du_prestataire_prime_sur_notre_repli(sans_attente):
    """Lui seul connait sa fenetre. Notre repli exponentiel n'est qu'un defaut."""
    poignee, _etat = _poignee_429(refus=1, entetes={"Retry-After": "5"})
    _session_de(poignee).demander("POST", "/signature_requests", attendu=(201,))
    assert sans_attente == [5.0]


def test_un_retry_after_demesure_est_PLAFONNE():
    """`Retry-After: 3600` bloquerait une requete HTTP une heure. Au-dela du plafond, on
    rend la main au conseiller avec un message qu'il comprend."""
    reponse = httpx.Response(429, headers={"Retry-After": "3600"})
    assert _attente_apres_429(reponse, 0) == 10.0


def test_un_retry_after_en_DATE_http_est_lu_aussi():
    """La norme admet les deux formes, et un client qui n'en lit qu'une redemande trop
    tot - donc reprend un 429, donc consomme ses reprises pour rien."""
    from email.utils import format_datetime

    dans_trois_secondes = datetime.now(timezone.utc) + timedelta(seconds=3)
    reponse = httpx.Response(429, headers={"Retry-After": format_datetime(dans_trois_secondes)})
    assert 1.0 <= _attente_apres_429(reponse, 0) <= 4.0


def test_un_retry_after_illisible_retombe_sur_le_repli():
    reponse = httpx.Response(429, headers={"Retry-After": "bientot"})
    assert _attente_apres_429(reponse, 0) == 1.0
    assert _attente_apres_429(reponse, 1) == 2.0


def test_une_PANNE_RESEAU_n_est_JAMAIS_rejouee(sans_attente):
    """LA GARDE QUI EMPECHE DEUX DEMANDES POUR UN MEME DOCUMENT. Un 429 est un refus
    AVANT traitement : rien n'a ete cree, rejouer ne peut rien dupliquer. Une coupure
    reseau, elle, ne dit PAS si l'appel est passe - rejouer creerait une seconde demande
    de signature chez le prestataire, et le client recevrait deux invitations."""
    vus = []

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path in ("/authentication/login",):
            return httpx.Response(200, text="connecte")
        if requete.url.path == "/me":
            return httpx.Response(200, json={"email": "cabinet@exemple.test"})
        vus.append(requete.url.path)
        raise httpx.ReadTimeout("delai depasse", request=requete)

    with pytest.raises(PrestataireInjoignable, match="injoignable"):
        _session_de(poignee).demander("POST", "/signature_requests", attendu=(201,))
    assert vus == ["/signature_requests"], vus
    assert sans_attente == []


# ------------------------------------------------------------ la connexion simultanee


def test_deux_appels_simultanes_ne_font_qu_une_connexion():
    """LE PRESTATAIRE COMPTE LES TENTATIVES. Deux requetes du back qui tombent en meme
    temps sur une session expiree doivent produire UNE reconnexion, pas deux : le second
    thread doit s'apercevoir, en prenant le verrou, que la session a deja ete reprise.

    Sans le compteur de generation, le test sur `_connectee` ne suffit pas : entre le
    401 constate par le second et l'obtention du verrou, le premier a pu reconnecter ET
    repartir, donc `_connectee` est deja True et la reconnexion se ferait quand meme.

    `/me` repond toujours 200 : c'est l'appel par lequel la connexion se VALIDE, et le
    faire echouer ferait echouer la connexion elle-meme au lieu du scenario voulu.
    """
    import threading
    import time

    etat = {"connexions": 0, "session_morte": False}
    verrou = threading.Lock()
    barriere = threading.Barrier(2)
    # LA FENETRE A FERMER EST PRECISE : les DEUX appels doivent avoir leur 401 en main
    # avant que l'un des deux ne reconnecte. Sinon le verrou de `_assurer_connexion`
    # serialise tout seul, le second trouve une session deja saine, et le scenario ne
    # se produit pas (constate : le test passait alors sans le correctif).
    les_deux_refuses = threading.Barrier(2, timeout=3)

    def poignee(requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.path
        if chemin == "/authentication/login":
            with verrou:
                etat["connexions"] += 1
            # LA LENTEUR EST LE TEST, ET L'ORDRE AUSSI. Sans l'attente, le premier
            # thread finit sa reconnexion avant que le second ne demande le verrou : le
            # scenario ne se produit pas et le test passe MEME SANS le correctif
            # (verifie deux fois). Et la session ne doit revivre qu'APRES l'attente,
            # sinon le second thread trouve une session saine des son premier appel et
            # ne tombe jamais dans la fenetre qu'on veut fermer.
            time.sleep(0.2)
            with verrou:
                etat["session_morte"] = False
            return httpx.Response(200, text="connecte")
        if chemin == "/me":
            return httpx.Response(200, json={"email": "cabinet@exemple.test"})
        with verrou:
            morte = etat["session_morte"]
            if morte:
                etat["refus"] = etat.get("refus", 0) + 1
        if morte:
            les_deux_refuses.wait()
            return httpx.Response(401, json={"message": "Authentication Required"})
        return httpx.Response(200, json={"ok": True})

    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    session.connecter()
    depart = etat["connexions"]
    etat["session_morte"] = True  # elle expire chez le prestataire, apres coup

    resultats = []
    erreurs = []

    def appeler():
        barriere.wait()
        try:
            resultats.append(session.demander("GET", "/signature_requests/abc").status_code)
        except Exception as erreur:  # noqa: BLE001 - remonte dans l'assertion, pas en silence
            erreurs.append(repr(erreur))

    fils = [threading.Thread(target=appeler) for _ in range(2)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()

    assert not erreurs, erreurs
    assert sorted(resultats) == [200, 200], resultats
    # LE TEST SE DECLARE NON CONCLUANT PLUTOT QUE DE MENTIR. Si les deux appels n'ont pas
    # vu la session morte, l'entrelacement voulu ne s'est pas produit et le comptage de
    # reconnexions ne prouve rien : mieux vaut un echec bruyant qu'un vert qui rassure.
    assert etat.get("refus", 0) >= 2, (
        f"scenario non reproduit : {etat.get('refus', 0)} appel(s) ont vu la session morte"
    )
    reconnexions = etat["connexions"] - depart
    assert reconnexions == 1, f"{reconnexions} reconnexions au lieu d'une"


# ------------------------------------------- les refus de l'onboarding


def _poignee_ecrans(
    apres_identifiant="/u/login/password?state=s2",
    ecran_mdp=None,
    ecran_identifiant=None,
    apres_resume="https://yousign.app/auth/workspace/requests",
):
    """Le vrai parcours de connexion : amorce, écran identifiant, écran mot
    de passe, retour, puis `/me`."""

    def identifiant_accepte(_requete):
        return httpx.Response(302, headers={"location": apres_identifiant})

    def mdp_accepte(_requete):
        return httpx.Response(302, headers={"location": "/authorize/resume?state=s3"})

    ecran_id = ecran_identifiant or identifiant_accepte
    ecran = ecran_mdp or mdp_accepte

    def poignee(requete: httpx.Request) -> httpx.Response:
        hote, chemin = requete.url.host, requete.url.path
        if chemin == "/authentication/login":
            return httpx.Response(
                302,
                headers={"location": "https://auth.yousign.app/u/login/identifier?state=s1"},
            )
        if hote == "auth.yousign.app" and chemin == "/u/login/identifier":
            if requete.method == "GET":
                return httpx.Response(200, text="<form></form>")
            return ecran_id(requete)
        if hote == "auth.yousign.app" and chemin == "/u/login/password":
            return ecran(requete)
        if hote == "auth.yousign.app" and chemin == "/authorize/resume":
            return httpx.Response(302, headers={"location": apres_resume})
        if hote == "yousign.app":
            return httpx.Response(200, text="application")
        if chemin == "/me":
            return httpx.Response(200, json={"email": "titulaire@cabinet.test"})
        return httpx.Response(200, json={})

    return poignee


def _session_ecrans(poignee) -> SessionYoutrust:
    return SessionYoutrust(
        "titulaire@cabinet.test",
        "secret",
        client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False),
    )


def test_la_connexion_par_les_ecrans_aboutit():
    session = _session_ecrans(_poignee_ecrans())
    session.connecter()
    assert session.demander("GET", "/me", attendu=(200,)).json()["email"] == "titulaire@cabinet.test"


def test_un_mot_de_passe_refuse_leve_identifiants_refuses():
    poignee = _poignee_ecrans(ecran_mdp=lambda _r: httpx.Response(400, text="Wrong password"))
    with pytest.raises(IdentifiantsRefuses) as refus:
        _session_ecrans(poignee).connecter()
    assert isinstance(refus.value, SessionExpiree)
    assert "mot de passe" in str(refus.value)


def test_l_ecran_de_double_authentification_est_reconnu():
    poignee = _poignee_ecrans(
        ecran_mdp=lambda _r: httpx.Response(302, headers={"location": "/u/mfa-otp-challenge?state=s4"})
    )
    with pytest.raises(DoubleAuthentification):
        _session_ecrans(poignee).connecter()


def test_un_compte_google_sans_mot_de_passe_est_reconnu():
    poignee = _poignee_ecrans(apres_identifiant="https://accounts.google.com/o/oauth2/v2/auth?state=g")
    with pytest.raises(CompteSansMotDePasse):
        _session_ecrans(poignee).connecter()


def test_trop_de_tentatives_a_la_connexion():
    poignee = _poignee_ecrans(ecran_mdp=lambda _r: httpx.Response(429, text="Too many"))
    with pytest.raises(TropDeTentatives) as refus:
        _session_ecrans(poignee).connecter()
    assert refus.value.statut == 429


def test_trop_de_tentatives_sur_l_ecran_identifiant():
    poignee = _poignee_ecrans(ecran_identifiant=lambda _r: httpx.Response(429, text="Too many"))
    with pytest.raises(TropDeTentatives) as refus:
        _session_ecrans(poignee).connecter()
    assert refus.value.statut == 429


def test_la_double_authentification_est_aussi_reconnue_apres_le_retour_d_autorisation():
    """Le second facteur peut n'apparaître qu'APRES la reprise de l'autorisation
    (`/authorize/resume`), pas seulement sur la redirection immédiate de l'écran mot de
    passe : les deux points d'apparition doivent être reconnus."""
    poignee = _poignee_ecrans(
        apres_resume="https://auth.yousign.app/u/mfa-otp-challenge?state=s4"
    )
    with pytest.raises(DoubleAuthentification):
        _session_ecrans(poignee).connecter()


def test_une_panne_5xx_sur_l_ecran_mot_de_passe_n_est_pas_prise_pour_des_identifiants_refuses():
    """Une panne Yousign (5xx) pendant la connexion n'est pas un refus d'identifiants :
    c'est une indisponibilité, et l'écran doit le dire."""
    poignee = _poignee_ecrans(ecran_mdp=lambda _r: httpx.Response(503, text="Service Unavailable"))
    with pytest.raises(PrestataireInjoignable) as refus:
        _session_ecrans(poignee).connecter()
    assert refus.value.statut == 503
    assert "ne répond pas" in str(refus.value)


def test_une_panne_5xx_persistante_sur_le_controle_final_n_est_pas_prise_pour_des_identifiants_refuses():
    """Trois `/me` en panne (5xx) après une amorce qui aboutit directement (sans écran) :
    ce n'est toujours pas un refus d'identifiants."""

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        return httpx.Response(500, text="Internal Server Error")

    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    with pytest.raises(PrestataireInjoignable) as refus:
        session.connecter()
    assert refus.value.statut == 500


def test_une_amorce_en_panne_5xx_ne_tombe_pas_dans_le_piege_des_identifiants_refuses():
    """Si Yousign est en panne dès l'amorce, l'écran de connexion n'apparaît jamais et
    tout retombe sur le contrôle `/me`, qui doit reconnaître la même panne."""

    def poignee(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    session = SessionYoutrust(
        "a@b.fr", "x", client=httpx.Client(transport=httpx.MockTransport(poignee), follow_redirects=False)
    )
    with pytest.raises(PrestataireInjoignable) as refus:
        session.connecter()
    assert refus.value.statut == 500


def test_yousign_injoignable_a_la_connexion():
    def poignee(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refus", request=requete)

    with pytest.raises(PrestataireInjoignable):
        _session_ecrans(poignee).connecter()


def test_le_code_du_refus_est_porte_par_l_erreur():
    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        if requete.url.path == "/me":
            return httpx.Response(200, json={"email": "titulaire@cabinet.test"})
        return httpx.Response(403, json={"message": "Forbidden"})

    with pytest.raises(ErreurSignature) as refus:
        _session_ecrans(poignee).demander("POST", "/webhooks", json={}, attendu=(201,))
    assert refus.value.statut == 403
    assert not isinstance(refus.value, TropDeTentatives)


# ------------------------------- une panne n'est jamais une session perdue
# Une maintenance de neuf heures côté Yousign a déjà fait rouvrir 2 861
# sessions sur un même cabinet.

_MAINTENANCE = (
    "<html><body>Maintenance en cours "
    "<a href='/authentication/logout'>x</a></body></html>"
)


def test_une_page_de_maintenance_en_503_n_est_pas_une_session_perdue(sans_attente):
    appels = []

    def poignee(requete: httpx.Request) -> httpx.Response:
        appels.append(requete.url.path)
        return httpx.Response(503, headers={"content-type": "text/html; charset=utf-8"}, text=_MAINTENANCE)

    session = _session_de(poignee)
    session._connectee = True
    with pytest.raises(ErreurSignature) as refus:
        session.demander("GET", "/signature_requests/abc", attendu=(200,))
    assert refus.value.statut == 503
    assert not isinstance(refus.value, SessionExpiree)
    assert appels == ["/signature_requests/abc"], "aucune reconnexion, aucun rejeu"


def test_session_perdue_401_oui_5xx_non():
    assert SessionYoutrust._session_perdue(httpx.Response(401)) is True
    panne = httpx.Response(503, headers={"content-type": "text/html"}, text=_MAINTENANCE)
    assert SessionYoutrust._session_perdue(panne) is False
    assert SessionYoutrust._session_perdue(httpx.Response(500)) is False


@pytest.mark.parametrize("code, classe", [(429, TropDeTentatives), (503, PrestataireInjoignable)])
def test_une_amorce_refusee_remonte_son_code_sans_poster_les_identifiants(code, classe, sans_attente):
    appels = []

    def poignee(requete: httpx.Request) -> httpx.Response:
        appels.append(requete.url.path)
        return httpx.Response(code, headers={"content-type": "text/html"}, text=_MAINTENANCE)

    with pytest.raises(classe) as refus:
        _session_de(poignee).connecter()
    assert refus.value.statut == code
    assert not isinstance(refus.value, SessionExpiree)
    assert appels == ["/authentication/login"]


def test_un_me_en_429_pendant_la_connexion_n_est_pas_une_session_expiree(sans_attente):
    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/authentication/login":
            return httpx.Response(200, text="connecte")
        return httpx.Response(429, json={"message": "Too Many Requests"})

    with pytest.raises(TropDeTentatives) as refus:
        _session_de(poignee).connecter()
    assert refus.value.statut == 429


def test_mot_de_passe_accepte_et_me_qui_tarde_est_indetermine(sans_attente):
    """L'écran a pris le mot de passe, c'est la session qui
    tarde. Jamais « vérifiez les identifiants »."""
    base = _poignee_ecrans()

    def poignee(requete: httpx.Request) -> httpx.Response:
        if requete.url.path == "/me":
            return httpx.Response(401, json={"message": "Authentication Required"})
        return base(requete)

    with pytest.raises(PrestataireInjoignable) as refus:
        _session_ecrans(poignee).connecter()
    assert not isinstance(refus.value, SessionExpiree)


def test_un_429_sur_l_ecran_mot_de_passe_est_rejoue_puis_la_connexion_passe(sans_attente):
    """Un 429 sur l'écran est un refus avant traitement,
    le rejouer ne compte pas une tentative d'identifiants de plus."""
    vus = {"mdp": 0}

    def ecran_mdp(_requete):
        vus["mdp"] += 1
        if vus["mdp"] == 1:
            return httpx.Response(429, text="Too many")
        return httpx.Response(302, headers={"location": "/authorize/resume?state=s3"})

    session = _session_ecrans(_poignee_ecrans(ecran_mdp=ecran_mdp))
    session.connecter()
    assert vus["mdp"] == 2
    assert sans_attente == [1.0]


def test_les_reprises_429_de_l_ecran_sont_bornees(sans_attente):
    vus = {"mdp": 0}

    def ecran_mdp(_requete):
        vus["mdp"] += 1
        return httpx.Response(429, text="Too many")

    with pytest.raises(TropDeTentatives):
        _session_ecrans(_poignee_ecrans(ecran_mdp=ecran_mdp)).connecter()
    assert vus["mdp"] == 3


# ------------------------------------------------- le paquet des signés


def _paquet(entrees: dict[str, bytes]) -> bytes:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as archive:
        for nom, contenu in entrees.items():
            archive.writestr(nom, contenu)
    return tampon.getvalue()


def test_le_paquet_s_eclate_dans_l_ordre_des_noms_deposes():
    paquet = _paquet({"Bilan.pdf": b"%PDF-bilan", "DER.pdf": b"%PDF-der"})
    assert _eclater_le_paquet(paquet, ["DER.pdf", "Bilan.pdf"], [], "sr_1") == [
        ("DER.pdf", b"%PDF-der"),
        ("Bilan.pdf", b"%PDF-bilan"),
    ]


def test_les_annexes_ne_sont_jamais_rendues_comme_signees():
    paquet = _paquet({"DER.pdf": b"%PDF-der", "Annexe.pdf": b"%PDF-annexe"})
    assert _eclater_le_paquet(paquet, ["DER.pdf"], ["Annexe.pdf"], "sr_1") == [
        ("DER.pdf", b"%PDF-der")
    ]


def test_un_paquet_sans_pdf_leve():
    with pytest.raises(ErreurSignature):
        _eclater_le_paquet(_paquet({"lisez-moi.txt": b"x"}), ["DER.pdf"], [], "sr_1")
