"""Redirections revalidées des collecteurs curl_cffi
(`services/redirections_verifiees.py`).

`curl_cffi.requests.Session.get()`/`.head()` suivent par défaut jusqu'à 30
redirections sans jamais revalider la cible (`allow_redirects=True` par
défaut) : un domaine tiers compromis, détourné en DNS ou intercepté en MITM
pourrait faire suivre au serveur une requête vers une cible interne (réseau
Docker, service de métadonnées cloud, `localhost`) via une simple réponse
3xx. Aucun appel réseau réel ici : un client double enregistre les requêtes
et rend des réponses posées à l'avance.
"""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from curl_cffi import requests
from curl_cffi.const import CurlOpt

from app.services import redirections_verifiees as rv


class _ReponseDouble:
    def __init__(self, statut: int, url: str, entetes: dict | None = None) -> None:
        self.status_code = statut
        self.url = url
        self.headers = entetes or {}


class _ClientDouble:
    """Enregistre chaque appel et rend la prochaine réponse de la liste.
    `.get`/`.head`, comme le vrai `curl_cffi.requests.Session` : c'est ce que
    `redirections_verifiees._suivre` appelle, pour rester compatible avec les
    doubles déjà posés dans les tests des cinq collecteurs."""

    def __init__(self, reponses: list[_ReponseDouble]) -> None:
        self._reponses = list(reponses)
        self.appels: list[dict] = []
        self.curl_options: dict = {}
        self.epingles: list = []

    def _appeler(self, methode, url, **kwargs):
        self.appels.append({"method": methode, "url": url, **kwargs})
        self.epingles.append(self.curl_options.get(CurlOpt.RESOLVE))
        return self._reponses.pop(0)

    def get(self, url, **kwargs):
        return self._appeler("GET", url, **kwargs)

    def head(self, url, **kwargs):
        return self._appeler("HEAD", url, **kwargs)


# --- url_autorisee : mêmes règles que stockage_photos._url_autorisee -------


def test_url_autorisee_refuse_un_hote_prive(monkeypatch) -> None:
    monkeypatch.setattr(
        rv.socket, "getaddrinfo", lambda hote, port: [(None, None, None, None, ("10.0.0.5", 0))]
    )
    assert rv.url_autorisee("https://interne.example/x") is False


def test_url_autorisee_refuse_localhost(monkeypatch) -> None:
    monkeypatch.setattr(
        rv.socket, "getaddrinfo", lambda hote, port: [(None, None, None, None, ("127.0.0.1", 0))]
    )
    assert rv.url_autorisee("https://x/y") is False


def test_url_autorisee_refuse_le_service_de_metadonnees_cloud(monkeypatch) -> None:
    """169.254.169.254 (lien-local) : AWS/GCP/Azure y servent les identifiants
    de la machine, la cible réelle d'un SSRF réussi."""
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [(None, None, None, None, ("169.254.169.254", 0))],
    )
    assert rv.url_autorisee("https://x/y") is False


def test_url_autorisee_accepte_une_ip_publique(monkeypatch) -> None:
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [(None, None, None, None, ("93.184.216.34", 0))],
    )
    assert rv.url_autorisee("https://exemple.test/x") is True


def test_url_autorisee_refuse_un_schema_hors_http(monkeypatch) -> None:
    assert rv.url_autorisee("file:///etc/passwd") is False


def test_url_autorisee_refuse_hote_illisible(monkeypatch) -> None:
    """DNS qui échoue : refusé, jamais un 500."""

    def leve(hote, port):
        raise OSError("nom introuvable")

    monkeypatch.setattr(rv.socket, "getaddrinfo", leve)
    assert rv.url_autorisee("https://n-existe-pas.invalid/x") is False


def test_url_autorisee_refuse_l_espace_partage_100_64(monkeypatch) -> None:
    """100.64.0.0/10 (CGNAT) n'est ni privée ni réservée pour `ipaddress` :
    la liste noire la laissait passer."""
    monkeypatch.setattr(
        rv.socket, "getaddrinfo", lambda hote, port: [(None, None, None, None, ("100.64.0.1", 0))]
    )
    assert rv.url_autorisee("https://x/y") is False


def test_url_autorisee_refuse_une_ipv4_mappee_en_ipv6(monkeypatch) -> None:
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [(None, None, None, None, ("::ffff:127.0.0.1", 0, 0, 0))],
    )
    assert rv.url_autorisee("https://x/y") is False


@pytest.mark.parametrize("ip", ["0.0.0.0", "::", "::1", "fe80::1", "224.0.0.1"])
def test_url_autorisee_refuse_les_adresses_speciales(monkeypatch, ip) -> None:
    """`0.0.0.0` mène à la machine elle-même sous Linux ; `::1`, lien-local
    IPv6, multicast (que `is_global` dit global pour 224.0.0.1)."""
    monkeypatch.setattr(
        rv.socket, "getaddrinfo", lambda hote, port: [(None, None, None, None, (ip, 0))]
    )
    assert rv.url_autorisee("https://x/y") is False


def test_url_autorisee_refuse_un_hote_idn(monkeypatch) -> None:
    """curl convertit l'hôte en punycode : l'épingle posée sur le nom Unicode
    serait ignorée et curl résoudrait seul, rebinding compris. DNS simulé
    public : seul le refus du nom non ASCII peut rendre None."""
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [(None, None, None, None, ("93.184.216.34", 0))],
    )
    assert rv.adresse_autorisee("https://bücher.example/x") is None


@pytest.mark.parametrize("ip", ["64:ff9b::7f00:1", "::127.0.0.1"])
def test_url_autorisee_refuse_nat64_et_ipv4_compatible(monkeypatch, ip) -> None:
    """`is_global` accepte NAT64 (64:ff9b::/96) et l'ancienne forme
    IPv4-compatible (::/96), qui embarquent ici 127.0.0.1."""
    monkeypatch.setattr(
        rv.socket, "getaddrinfo", lambda hote, port: [(None, None, None, None, (ip, 0, 0, 0))]
    )
    assert rv.url_autorisee("https://x/y") is False


def test_une_seule_adresse_interne_parmi_plusieurs_suffit_a_refuser(monkeypatch) -> None:
    """Un hôte à plusieurs adresses : curl peut choisir n'importe laquelle,
    toutes doivent être globales."""
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [
            (None, None, None, None, ("93.184.216.34", 0)),
            (None, None, None, None, ("10.0.0.5", 0)),
        ],
    )
    assert rv.adresse_autorisee("https://x/y") is None


# --- get_verifie / head_verifie : le suivi lui-même -------------------------


@pytest.fixture(autouse=True)
def toute_ip_publique(monkeypatch):
    """Sauf test qui le redéfinit exprès : toute résolution DNS rend une IP
    publique, pour isoler le comportement de suivi de celui d'`url_autorisee`."""
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [(None, None, None, None, ("93.184.216.34", 0))],
    )


def test_sans_redirection_rend_la_reponse_telle_quelle() -> None:
    client = _ClientDouble([_ReponseDouble(200, "https://source.example/fiche")])

    reponse = rv.get_verifie(client, "https://source.example/fiche", timeout=5.0)

    assert reponse.status_code == 200
    assert client.appels == [
        {
            "method": "GET",
            "url": "https://source.example/fiche",
            "allow_redirects": False,
            "timeout": 5.0,
        }
    ]


def test_suit_une_redirection_vers_le_meme_site(monkeypatch) -> None:
    """Le cas justETF/Quantalys : un ISIN inconnu redirige vers une page de
    recherche du MÊME site. Le comportement doit rester celui d'un suivi
    automatique - seule la cible finale compte pour l'appelant."""
    client = _ClientDouble(
        [
            _ReponseDouble(
                302,
                "https://source.example/fiche?isin=X",
                {"location": "/recherche?q=X"},
            ),
            _ReponseDouble(200, "https://source.example/recherche?q=X"),
        ]
    )

    reponse = rv.get_verifie(client, "https://source.example/fiche?isin=X", timeout=5.0)

    assert reponse.status_code == 200
    assert reponse.url == "https://source.example/recherche?q=X"
    assert [a["url"] for a in client.appels] == [
        "https://source.example/fiche?isin=X",
        "https://source.example/recherche?q=X",
    ]
    assert all(a["allow_redirects"] is False for a in client.appels)


def test_refuse_une_redirection_vers_une_cible_interne(monkeypatch) -> None:
    """Le scénario redouté : le site tiers redirige (compromis, DNS
    détourné, MITM) vers une IP privée. Le saut ne doit jamais être suivi."""
    appels_dns: list[str] = []

    def resoudre(hote, port):
        appels_dns.append(hote)
        if hote == "interne.local":
            return [(None, None, None, None, ("10.0.0.5", 0))]
        return [(None, None, None, None, ("93.184.216.34", 0))]

    monkeypatch.setattr(rv.socket, "getaddrinfo", resoudre)
    client = _ClientDouble(
        [
            _ReponseDouble(
                302,
                "https://source.example/fiche",
                {"location": "http://interne.local/secret"},
            )
        ]
    )

    with pytest.raises(requests.RequestsError):
        rv.get_verifie(client, "https://source.example/fiche", timeout=5.0)

    # Un seul appel réseau : la cible non autorisée n'est jamais requêtée.
    assert len(client.appels) == 1


def test_trop_de_redirections_leve() -> None:
    reponses = [
        _ReponseDouble(302, f"https://source.example/{i}", {"location": f"/{i + 1}"})
        for i in range(rv.MAX_REDIRECTIONS + 2)
    ]
    client = _ClientDouble(reponses)

    with pytest.raises(requests.RequestsError):
        rv.get_verifie(client, "https://source.example/0", timeout=5.0)

    assert len(client.appels) == rv.MAX_REDIRECTIONS + 1


def test_une_redirection_sans_location_rend_la_reponse_telle_quelle() -> None:
    """Un 3xx bâclé, sans en-tête `Location`, n'a nulle part où aller : autant
    le rendre à l'appelant, qui le traitera comme n'importe quel HTTP hors
    200 (`SourceIndisponible`)."""
    client = _ClientDouble([_ReponseDouble(302, "https://source.example/fiche", {})])

    reponse = rv.get_verifie(client, "https://source.example/fiche", timeout=5.0)

    assert reponse.status_code == 302


def test_head_verifie_utilise_la_methode_head() -> None:
    client = _ClientDouble([_ReponseDouble(200, "https://source.example/x")])

    rv.head_verifie(client, "https://source.example/x", timeout=5.0)

    assert client.appels[0]["method"] == "HEAD"


def test_les_kwargs_traversent_jusqu_a_chaque_appel() -> None:
    """`params`, `timeout` : ce que les appelants passent aujourd'hui à
    `client.get(url, timeout=DELAI, **kwargs)` doit continuer d'arriver."""
    client = _ClientDouble([_ReponseDouble(200, "https://source.example/x")])

    rv.get_verifie(client, "https://source.example/x", timeout=5.0, params={"isin": "FR001"})

    assert client.appels[0]["params"] == {"isin": "FR001"}


def test_params_ne_repart_pas_sur_le_saut_suivant() -> None:
    """curl_cffi fusionne `params` dans la query-string de CHAQUE URL passée
    (`update_url_params`), y compris un `Location` déjà résolu : un vrai
    suivi automatique, lui, requête le `Location` tel quel. Le cas réel :
    justETF/Quantalys passent `params={"isin": ...}` sur la recherche, dont
    la redirection ne doit pas hériter."""
    client = _ClientDouble(
        [
            _ReponseDouble(
                302,
                "https://source.example/fiche?isin=X",
                {"location": "/recherche?q=X"},
            ),
            _ReponseDouble(200, "https://source.example/recherche?q=X"),
        ]
    )

    rv.get_verifie(
        client,
        "https://source.example/fiche?isin=X",
        timeout=5.0,
        params={"isin": "X"},
    )

    assert client.appels[0]["params"] == {"isin": "X"}
    # Le second saut ne porte plus `params` du tout : `timeout` continue
    # d'accompagner chaque appel, `params` seulement le premier.
    assert "params" not in client.appels[1]
    assert client.appels[1]["timeout"] == 5.0


def test_la_connexion_part_vers_l_ip_validee(monkeypatch) -> None:
    """Rebinding (C8) : le DNS rend une IP publique au contrôle puis une IP
    interne à la connexion. La résolution se fait UNE fois par saut et curl
    est épinglé sur l'IP validée (`CurlOpt.RESOLVE`)."""
    reponses = iter(["93.184.216.34", "127.0.0.1"])
    resolutions: list[str] = []

    def dns_changeant(hote, port):
        ip = next(reponses)
        resolutions.append(ip)
        return [(None, None, None, None, (ip, 0))]

    monkeypatch.setattr(rv.socket, "getaddrinfo", dns_changeant)
    client = _ClientDouble([_ReponseDouble(200, "https://source.example/fiche")])

    rv.get_verifie(client, "https://source.example/fiche", timeout=5.0)

    assert resolutions == ["93.184.216.34"]
    assert client.epingles == [["source.example:443:93.184.216.34"]]


def test_chaque_saut_est_epingle_sur_sa_propre_ip() -> None:
    client = _ClientDouble(
        [
            _ReponseDouble(302, "http://a.example/x", {"location": "https://b.example/y"}),
            _ReponseDouble(200, "https://b.example/y"),
        ]
    )
    rv.get_verifie(client, "http://a.example/x")
    assert client.epingles == [["a.example:80:93.184.216.34"], ["b.example:443:93.184.216.34"]]


def test_une_ipv6_est_epinglee_entre_crochets(monkeypatch) -> None:
    monkeypatch.setattr(
        rv.socket,
        "getaddrinfo",
        lambda hote, port: [(None, None, None, None, ("2606:4700:10::ac42:93f3", 0, 0, 0))],
    )
    client = _ClientDouble([_ReponseDouble(200, "https://v6.example/")])
    rv.get_verifie(client, "https://v6.example/")
    assert client.epingles == [["v6.example:443:[2606:4700:10::ac42:93f3]"]]


@pytest.mark.parametrize("location", ["file:///etc/passwd", "gopher://source.example:70/_x"])
def test_refuse_une_redirection_hors_http_au_saut_suivant(location) -> None:
    """Le second saut pose un `Location` hors http(s) : refusé avant tout
    appel, seul le premier saut est parti."""
    client = _ClientDouble(
        [
            _ReponseDouble(302, "https://source.example/a", {"location": "/b"}),
            _ReponseDouble(302, "https://source.example/b", {"location": location}),
        ]
    )

    with pytest.raises(requests.RequestsError, match="non autorisée"):
        rv.get_verifie(client, "https://source.example/a", timeout=5.0)

    assert [a["url"] for a in client.appels] == [
        "https://source.example/a",
        "https://source.example/b",
    ]


# --- delai_total : échéance murale sur tous les sauts (fix round 1, I1) ----


class _ServeurLent(BaseHTTPRequestHandler):
    """Retient chaque réponse 1 s, puis redirige vers le saut suivant."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *a) -> None:
        return None

    def do_GET(self) -> None:
        time.sleep(1)
        suivant = int(self.path.strip("/") or 0) + 1
        self.send_response(302)
        self.send_header("Location", f"/{suivant}")
        self.send_header("Content-Length", "0")
        self.end_headers()


def test_delai_total_coupe_une_chaine_de_redirections_lentes(monkeypatch) -> None:
    """5 redirections à 1 s chacune, `timeout` de 20 s par saut : sans
    échéance murale, 6 s ou plus. Avec `delai_total=2`, refus vers 2 s. Vrai
    curl, serveur local : l'hôte `lent.invalid` ne se résout que par
    l'épingle, la garde est remplacée par 127.0.0.1."""
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), _ServeurLent)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    monkeypatch.setattr(rv, "adresse_autorisee", lambda url: "127.0.0.1")
    try:
        debut = time.monotonic()
        with requests.Session() as client, pytest.raises(requests.RequestsError):
            rv.get_verifie(
                client, f"http://lent.invalid:{serveur.server_port}/0", timeout=20, delai_total=2
            )
        duree = time.monotonic() - debut
    finally:
        serveur.shutdown()
        serveur.server_close()
    assert 1.5 < duree < 3.0


def test_delai_total_borne_le_timeout_de_chaque_saut(monkeypatch) -> None:
    """Le timeout passé à curl ne dépasse jamais le temps restant."""
    client = _ClientDouble(
        [
            _ReponseDouble(302, "https://source.example/a", {"location": "/b"}),
            _ReponseDouble(200, "https://source.example/b"),
        ]
    )
    rv.get_verifie(client, "https://source.example/a", timeout=20, delai_total=5)
    assert all(0 < a["timeout"] <= 5 for a in client.appels)
    assert "delai_total" not in client.appels[0]
