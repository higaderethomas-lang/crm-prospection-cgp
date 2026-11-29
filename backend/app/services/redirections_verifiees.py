"""Redirections HTTP revalidées pour les requêtes sortantes vers une URL
tierce (garde SSRF).

`curl_cffi.requests.Session.get()`/`.head()` suivent par défaut jusqu'à 30
redirections sans jamais revalider la cible (`allow_redirects=True` par
défaut, contrairement à httpx qui l'exige explicitement). Le téléchargement
des photos de l'import de leads (`services/stockage_photos.py`) suit une URL
fournie par le fichier : une simple réponse 3xx suffirait à faire suivre au
serveur une requête vers une cible interne (réseau Docker `api`<->`caddy`,
service de métadonnées cloud `169.254.169.254`, `localhost`), jusqu'à 30
sauts, sans aucune vérification d'IP privée.

Liste blanche `is_global` plutôt qu'une liste noire, et connexion épinglée
sur l'IP validée (`CURLOPT_RESOLVE`), sans seconde résolution DNS entre le
contrôle et la connexion.

Le comportement pour une redirection légitime reste identique à un suivi
automatique, et seule une cible non autorisée s'arrête ici.
`get_verifie`/`head_verifie` rendent la même réponse qu'un
`allow_redirects=True` non protégé, `.url` reflétant la destination réelle.

Hypothèse : aucun proxy sortant (variables `http(s)_proxy` absentes du
conteneur `api`) ; avec un proxy, l'IP imposée porterait sur lui et non sur
la cible.
"""

import ipaddress
import socket
import time
from urllib.parse import urljoin, urlparse

from curl_cffi import requests
from curl_cffi.const import CurlOpt

MAX_REDIRECTIONS = 5
_REDIRECTIONS = (301, 302, 303, 307, 308)
# `is_global` accepte ces deux préfixes, qui embarquent une IPv4 quelconque
# (127.0.0.1, 10.x) : NAT64 et l'ancienne forme IPv4-compatible.
_PREFIXES_REFUSES = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("::/96"))


def adresse_autorisee(url: str) -> str | None:
    """L'IP à laquelle se connecter pour `url`, ou None si refusée : schéma
    http(s), hôte résolu, et TOUTES les adresses résolues globales
    (`is_global` : liste blanche ; une liste noire laisserait passer
    100.64.0.0/10). Refusés en plus, que `is_global`
    dit globaux : multicast (224.0.0.1), NAT64 et IPv4-compatible. Une seule résolution : c'est
    cette IP que `_suivre` impose à curl, pas une seconde résolution.
    Hôte non ASCII (IDN) refusé : curl le convertit en punycode, l'épingle
    posée sur le nom Unicode ne s'appliquerait pas et curl résoudrait seul
    (mesuré). Sans effet de bord hors la requête DNS."""
    try:
        morceaux = urlparse(url)
        if (
            morceaux.scheme not in ("http", "https")
            or not morceaux.hostname
            or not morceaux.hostname.isascii()
        ):
            return None
        adresses = [
            ipaddress.ip_address(info[4][0]) for info in socket.getaddrinfo(morceaux.hostname, None)
        ]
    except (ValueError, UnicodeError, socket.gaierror, OSError):
        return None
    if not adresses or not all(
        ip.is_global and not ip.is_multicast and not any(ip in n for n in _PREFIXES_REFUSES)
        for ip in adresses
    ):
        return None
    return str(adresses[0])


def url_autorisee(url: str) -> bool:
    return adresse_autorisee(url) is not None


def _epingler(client: requests.Session, url: str, ip: str) -> None:
    """Impose à curl l'IP validée pour l'hôte et le port de `url`
    (`CURLOPT_RESOLVE`) : sans elle, curl résout à nouveau et un DNS qui
    change entre-temps (rebinding) l'enverrait ailleurs. Le certificat TLS
    reste vérifié contre le NOM. Réglage de session : les appelants
    requêtent en série, un seul saut à la fois."""
    morceaux = urlparse(url)
    port = morceaux.port or (443 if morceaux.scheme == "https" else 80)
    cible = f"[{ip}]" if ":" in ip else ip
    client.curl_options = {
        **client.curl_options,
        CurlOpt.RESOLVE: [f"{morceaux.hostname}:{port}:{cible}"],
    }


def _suivre(
    client: requests.Session,
    methode: str,
    url: str,
    delai_total: float | None = None,
    **kwargs,
) -> requests.Response:
    # `getattr(client, methode)` plutôt que `client.request(method=...)` :
    # les tests des cinq collecteurs monkeypatchent `Session.get`/`.head`
    # directement (double le plus simple pour un client de bibliothèque
    # tierce), et `.get()`/`.head()` ne font qu'appeler `.request()` en
    # interne (curl_cffi, `requests/session.py`) - même comportement, mais
    # sans casser leurs doubles existants.
    appel = getattr(client, methode)
    # `params` ne repart QUE sur le premier saut :
    # curl_cffi fusionne `params` dans la query-string de CHAQUE URL passée
    # (`requests/utils.py::update_url_params`), y compris celle d'un
    # `Location` déjà résolu - un vrai suivi automatique, lui, requête le
    # `Location` tel quel, sans réinjecter les paramètres de la requête
    # d'origine. Sans cette garde, les `params` fuiteraient dans la
    # query-string de la cible du second saut, un écart de comportement par
    # rapport au suivi non protégé.
    # `delai_total` : échéance murale sur tous les sauts,
    # pour un appelant synchrone (import de leads). Vérifiée avant chaque
    # saut, et le timeout curl du saut ne dépasse jamais le temps restant.
    echeance = None if delai_total is None else time.monotonic() + delai_total
    for indice in range(MAX_REDIRECTIONS + 1):
        if echeance is not None and time.monotonic() >= echeance:
            raise requests.RequestsError(f"délai total dépassé : {url}")
        ip = adresse_autorisee(url)
        if ip is None:
            raise requests.RequestsError(f"redirection vers une cible non autorisée : {url}")
        _epingler(client, url, ip)
        appel_kwargs = kwargs if indice == 0 else {k: v for k, v in kwargs.items() if k != "params"}
        if echeance is not None:
            restant = echeance - time.monotonic()
            if restant <= 0:
                raise requests.RequestsError(f"délai total dépassé : {url}")
            timeout = appel_kwargs.get("timeout")
            appel_kwargs = {
                **appel_kwargs,
                "timeout": restant if timeout is None else min(timeout, restant),
            }
        reponse = appel(url, allow_redirects=False, **appel_kwargs)
        destination = (
            reponse.headers.get("location") if reponse.status_code in _REDIRECTIONS else None
        )
        if not destination:
            return reponse
        url = urljoin(str(reponse.url) or url, destination)
    raise requests.RequestsError(f"trop de redirections : {url}")


def get_verifie(client: requests.Session, url: str, **kwargs) -> requests.Response:
    return _suivre(client, "get", url, **kwargs)


def head_verifie(client: requests.Session, url: str, **kwargs) -> requests.Response:
    return _suivre(client, "head", url, **kwargs)
