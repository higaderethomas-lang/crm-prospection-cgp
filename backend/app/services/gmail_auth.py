"""Ce que l'application dit à Google, et rien d'autre.

Brique pure : aucune base, aucun modèle, aucune session. Elle construit l'URL
d'autorisation, échange le code, rafraîchit le jeton, lit l'adresse du compte
et poste un message. Qui possède quel jeton appartient à l'appelant
(`app/routers/oauth_google.py`, `app/services/emails.py`).

LE DEVICE CODE FLOW N'EXISTE PAS CHEZ GOOGLE POUR GMAIL. Google ne l'autorise
que pour `email`, `openid`, `profile` et quelques scopes Drive et YouTube. La
redirection web est une contrainte, pas un choix de conception.

Le scope Gmail est `gmail.send` SEUL : envoyer, jamais lire. C'est un scope
SENSIBLE. Toute lecture de boîte (`gmail.readonly`, `gmail.modify`) est un
scope RESTREINT, qui déclencherait un audit de sécurité externe payé et à
refaire tous les douze mois. Ne jamais en ajouter par confort : ça change la
classe de coût du projet entier.

`calendar.events` reste du bon côté de cette
frontière : Google donne le calendrier en exemple de scope SENSIBLE, pas
restreint. Même classe que `gmail.send`, donc revue Google sans audit externe
payant, et aucune bascule de la classe de coût.
"""

import base64
import hashlib
from collections.abc import Sequence
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

URL_AUTORISATION = "https://accounts.google.com/o/oauth2/v2/auth"
URL_JETON = "https://oauth2.googleapis.com/token"
URL_USERINFO = "https://www.googleapis.com/oauth2/v3/userinfo"
URL_ENVOI = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

# `userinfo.email` donne l'adresse de la boîte branchée : le callback la
# compare à celle du compte qui la connecte et refuse une autre boîte
# (`autre_adresse`).
# `userinfo.profile` a été volontairement écarté : son nom ne nous sert à rien.
#
# `calendar.events` : créer l'invitation de rendez-vous et
# son Google Meet. La DÉCLARATION de ce scope se fait dans la console Google
# Cloud, hors du dépôt. Et il ne s'ajoute PAS rétroactivement aux
# jetons délivrés avant : chaque conseiller déjà connecté reconnecte sa boîte
# UNE FOIS dans les Réglages, sans quoi ses mails partent toujours mais son
# agenda répond 403 (`app/services/agenda_google.py`).
SCOPES = (
    "openid "
    "https://www.googleapis.com/auth/userinfo.email "
    "https://www.googleapis.com/auth/gmail.send "
    "https://www.googleapis.com/auth/calendar.events"
)

DELAI = 30


class ErreurGoogle(RuntimeError):
    """Google a refusé, ou sa réponse est inexploitable.

    `statut` porte le code HTTP quand il est connu : l'envoyeur
    (`app/services/emails.py`) en tire le motif d'un échec d'envoi, un quota
    (429) ne se traite pas comme une adresse refusée (400)."""

    def __init__(self, message: str, statut: int | None = None) -> None:
        super().__init__(message)
        self.statut = statut


class ErreurReseauGoogle(ErreurGoogle):
    """Google n'a PAS répondu : 5xx de passerelle, page HTML d'un proxy. Un
    échec, pas un refus : rien ne se conclut sur la boîte.

    Sous-classe : les appelants qui attrapent `ErreurGoogle` la voient
    toujours."""


def defi_pkce(verificateur: str) -> str:
    """Le `code_challenge` S256 de RFC 7636 (section 4.2) : SHA-256 du
    vérificateur, en base64url sans remplissage."""
    # utf-8 et non ascii : un cookie forgé non ASCII ne doit pas lever (500),
    # il doit seulement ne correspondre à rien. Identique pour un vrai
    # vérificateur, tout en ASCII.
    empreinte = hashlib.sha256(verificateur.encode()).digest()
    return base64.urlsafe_b64encode(empreinte).rstrip(b"=").decode("ascii")


def construire_url_autorisation(
    client_id: str, redirect_uri: str, state: str, code_challenge: str
) -> str:
    """URL vers laquelle envoyer le CGP pour qu'il autorise sa boîte.

    `access_type=offline` et `prompt=consent` ne sont pas décoratifs : sans le
    premier Google ne délivre jamais de refresh token, et sans le second une
    RÉ-autorisation du même compte n'en délivre pas non plus. Les deux
    échouent en silence, avec un access token valable une heure qui donne
    l'illusion que la connexion a marché.

    `code_challenge` : PKCE S256, le vérificateur ne
    quitte jamais le navigateur du CGP avant l'échange.
    """
    return f"{URL_AUTORISATION}?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )


def _json_ou_erreur(reponse: httpx.Response) -> dict:
    """Le JSON de la réponse, ou ErreurGoogle si la réponse n'en est pas (page
    d'erreur HTML sur un 502)."""
    try:
        return reponse.json()
    except ValueError as erreur:
        raise ErreurReseauGoogle(
            f"Réponse Google invalide (statut {reponse.status_code}).",
            reponse.status_code,
        ) from erreur


def _exiger_access_token(donnees: dict, statut: int | None = None) -> None:
    if "access_token" not in donnees:
        raise ErreurGoogle(
            f"Google a refusé : {donnees.get('error', '')} "
            f"{donnees.get('error_description', '')}".strip(),
            statut,
        )


def echanger_code(
    client_id: str, client_secret: str, code: str, redirect_uri: str, code_verifier: str
) -> dict:
    """Échange le code reçu sur l'URI de redirection contre les jetons.

    `redirect_uri` doit être exactement celle déclarée dans la console Google :
    la comparaison s'y fait caractère par caractère, port compris.
    """
    donnees = _json_ou_erreur(
        httpx.post(
            URL_JETON,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
            timeout=DELAI,
        )
    )
    _exiger_access_token(donnees)
    if not donnees.get("refresh_token"):
        raise ErreurGoogle(
            "Autorisation sans refresh token : la connexion expirerait dans "
            "l'heure. Cas courant d'une boîte déjà connectée ; vérifier "
            "access_type=offline et prompt=consent dans l'URL d'autorisation."
        )
    return donnees


def rafraichir_jeton(client_id: str, client_secret: str, refresh_token: str) -> dict:
    """Échange le refresh token contre un access token frais.

    Contrairement à Microsoft, Google ne fait PAS tourner le refresh token : la
    réponse n'en contient pas de nouveau, celui d'origine reste valable et
    reste à conserver. Il meurt en revanche sur révocation, changement de mot
    de passe, ou six mois sans usage.

    Le statut accompagne le refus : un 5xx du serveur de jetons
    n'est pas un refus, un 429 est un quota (cf. `services/emails.py`).
    """
    reponse = httpx.post(
        URL_JETON,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=DELAI,
    )
    donnees = _json_ou_erreur(reponse)
    if "access_token" not in donnees and reponse.status_code >= 500:
        raise ErreurReseauGoogle(
            f"Serveur de jetons Google sans réponse (statut {reponse.status_code}).",
            reponse.status_code,
        )
    _exiger_access_token(donnees, reponse.status_code)
    return donnees


def adresse_du_compte(access_token: str) -> str:
    """Adresse de la boîte connectée, vérifiée par Google (`email_verified`).
    Contrôle d'autorisation : le callback la compare à
    celle du compte et refuse une autre boîte. En cas d'échec, ou d'adresse
    non vérifiée, on rend une chaîne vide, que le callback refuse : aucun
    jeton n'est rangé sans adresse attribuable."""
    try:
        reponse = httpx.get(
            URL_USERINFO,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=DELAI,
        )
        if reponse.status_code != 200:
            return ""
        donnees = reponse.json()
        return donnees.get("email", "") if donnees.get("email_verified") is True else ""
    except (httpx.HTTPError, ValueError):
        return ""


def envoyer_message(
    access_token: str,
    destinataire: str,
    sujet: str,
    corps: str,
    corps_html: str | None = None,
    pieces_jointes: Sequence[tuple[str, bytes, str]] = (),
) -> None:
    """Poste un message sur l'API Gmail, DEPUIS la boîte du porteur du
    jeton. Lève ErreurGoogle si Google ne l'a pas accepté.

    Aucun en-tête `From` : Gmail pose lui-même l'adresse du compte
    authentifié. En poser un qui ne serait pas exactement cette adresse ferait
    refuser le message ; le laisser à Gmail supprime le cas d'erreur.

    `corps_html` fourni (signature riche) : le message part
    en **multipart/alternative**, partie texte PUIS partie HTML. L'ordre est
    la règle RFC 2046 et il n'est pas décoratif : la dernière partie est la
    représentation préférée, un client qui sait lire le HTML l'affiche, les
    autres lisent le texte. Sans `corps_html`, le message reste exactement ce
    qu'il était : `text/plain` seul.

    L'encodage est laissé à `EmailMessage` : il choisit lui-même utf-8 et un
    encodage de transfert qui passe (quoted-printable ou base64) pour les
    accents du corps, et l'encoded-word RFC 2047 pour un sujet accentué.
    Poser l'un des deux à la main casse l'autre.

    `pieces_jointes` (le .ics de la confirmation de rendez-vous,
    `app/services/invitation_ics.py`) : des `(nom, contenu, type MIME)`. Le
    message devient alors multipart/mixed : le corps (texte, ou texte et
    HTML en alternative) d'abord, chaque pièce ensuite, encodée en base64
    par `EmailMessage`. Sans pièce, rien ne change.
    """
    message = EmailMessage()
    message["To"] = destinataire
    message["Subject"] = sujet
    message.set_content(corps)
    if corps_html:
        message.add_alternative(corps_html, subtype="html")
    for nom, contenu, type_mime in pieces_jointes:
        principal, _, secondaire = type_mime.partition("/")
        # Un texte joint dit son jeu de caractères : un .ics porte les accents
        # du sujet, qu'un agenda lirait sinon en latin-1.
        message.add_attachment(
            contenu,
            maintype=principal,
            subtype=secondaire,
            filename=nom,
            params={"charset": "utf-8"} if principal == "text" else None,
        )
    brut = base64.urlsafe_b64encode(message.as_bytes()).decode()

    reponse = httpx.post(
        URL_ENVOI,
        headers={"Authorization": f"Bearer {access_token}"},
        json={"raw": brut},
        timeout=DELAI,
    )
    # Un 5xx est l'infra ou Gmail à terre, jamais une décision sur CE message.
    # Le détail d'un refus est repris :
    # c'est lui qui distingue un quota (403 dailyLimitExceeded) d'une adresse.
    if reponse.status_code >= 500:
        raise ErreurReseauGoogle(
            f"Gmail n'a pas répondu (statut {reponse.status_code}), pas un refus.",
            reponse.status_code,
        )
    if reponse.status_code != 200:
        raise ErreurGoogle(
            f"Gmail a refusé le message (statut {reponse.status_code}) : "
            f"{_detail(reponse)}",
            reponse.status_code,
        )


def _detail(reponse: httpx.Response) -> str:
    """Message et raisons d'un refus Gmail (`error.message`,
    `error.errors[].reason`), ou le début du corps brut s'il n'est pas du
    JSON. Jamais le jeton : il n'est pas dans la réponse."""
    try:
        erreur = reponse.json().get("error")
    except (ValueError, AttributeError):
        return reponse.text[:200]
    if not isinstance(erreur, dict):
        return str(erreur)[:200]
    raisons = [
        str(e.get("reason")) for e in erreur.get("errors") or [] if isinstance(e, dict)
    ]
    return " ".join([str(erreur.get("message") or ""), *raisons]).strip()[:200]


def revoquer_jeton(refresh_token: str) -> None:
    """Révocation du refresh token chez Google (déconnexion de la boîte).
    Lève sur échec : l'appelant décide (best-effort côté routeur)."""
    reponse = httpx.post(
        "https://oauth2.googleapis.com/revoke",
        data={"token": refresh_token},
        timeout=15,
    )
    reponse.raise_for_status()
