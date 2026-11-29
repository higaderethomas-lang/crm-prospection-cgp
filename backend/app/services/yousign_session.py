"""Transport « session » vers Yousign : le compte WEB du cabinet, sans offre API.

Couvre la session, sa reprise, les refus 429, le masquage des secrets et le
paquet des documents signés. Un 5xx n'est jamais une session perdue, un 429
ou 5xx sur l'amorce ou `/me` lève une erreur de prestataire, mot de passe
accepté et `/me` lent = indéterminé, un 429 sur l'écran de connexion est
rejoué deux fois.

Pas de recherche d'ancre dans le PDF : les PDF de l'application n'en portent
aucune. L'adaptateur de l'application vit dans `signature_yousign.py`.

Les refus de connexion sont DISTINCTS (identifiants, double
authentification, compte Google, trop de tentatives, Yousign injoignable) et
l'erreur porte le code HTTP (`statut`), pour que l'écran dise quoi faire.

`_journalisable` masque aussi `secretKey`/`secret_key` (le webhook peut en
porter un).
"""

from __future__ import annotations

import io
import logging
import posixpath
import re
import threading
import time
import urllib.parse
import zipfile
from datetime import datetime

import httpx

logger = logging.getLogger("crm.signature")


class ErreurSignature(RuntimeError):
    """Échec d'appel à Yousign. Le message est ce que lit l'utilisateur,
    `detail` ce que lit le journal, `statut` le code HTTP de Yousign (None :
    pas de réponse)."""

    def __init__(self, message: str, *, detail: str = "", statut: int | None = None) -> None:
        super().__init__(message)
        self.detail = detail
        self.statut = statut


class SessionExpiree(ErreurSignature):
    """La session du compte n'est plus valable et n'a pas pu être reprise."""


class IdentifiantsRefuses(SessionExpiree):
    """Yousign refuse l'e-mail ou le mot de passe."""


class DoubleAuthentification(SessionExpiree):
    """Le compte exige un second facteur : l'application ne peut pas s'y connecter seule."""


class CompteSansMotDePasse(SessionExpiree):
    """Le compte se connecte par Google : il n'a pas de mot de passe Yousign."""


class TropDeTentatives(ErreurSignature):
    """Yousign limite les connexions ou les appels du compte (429 persistant)."""


class PrestataireInjoignable(ErreurSignature):
    """Réseau, DNS, délai : Yousign n'a pas répondu. Ce n'est pas un refus."""


# Les URL restent `yousign.app` alors que la marque est « Youtrust » depuis juillet 2026
# (même société, même plateforme). Ne pas « corriger » en youtrust.app : le domaine ne
# répond pas.
APP = "https://yousign.app"
API = "https://api.yousign.app"
_AUTH = "https://auth.yousign.app"

_ACCEPT_HTML = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
_ACCEPT_JSON = "application/json"
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_MOTIF_DECONNEXION = "/authentication/logout"


def _journalisable(texte: str) -> str:
    """Masque ce qui ressemble à un secret avant qu'une trace ne parte dans un journal.

    Le corps d'une réponse d'erreur du prestataire peut reprendre ce qu'on lui a envoyé,
    mot de passe compris. Une trace de box est lue par des humains et part parfois dans
    un ticket : on coupe ici, pas au moment de l'incident.
    """
    sans_mdp = re.sub(r'("?password"?\s*[:=]\s*)("[^"]*"|\S+)', r"\1[masque]", texte, flags=re.I)
    # Un cookie de session ou un jeton porteur repris dans un corps d'erreur (le
    # prestataire renvoie parfois ce qu'on lui a envoyé) n'a pas plus sa place dans un
    # journal qu'un mot de passe : on coupe les deux au même endroit.
    sans_jeton = re.sub(
        r'("?(?:cookie|set-cookie|authorization|access_token|token|secret[_-]?key|secret)"?\s*[:=]\s*)'
        r'("[^"]*"|\S+)',
        r"\1[masque]",
        sans_mdp,
        flags=re.I,
    )
    return sans_jeton[:400]


# CE QUE LIT LE CONSEILLER QUAND LE PRESTATAIRE REFUSE. Le message partait
# brut à l'écran : « Le prestataire de signature a refusé l'appel (POST
# /signature_requests) : 429 {"message":"Too Many Requests"} ». Trois choses fausses à la
# fois pour un conseiller en gestion de patrimoine : c'est en anglais, ça nomme un verbe
# HTTP et un chemin d'API, et ça ne dit pas quoi faire. La phrase métier se décide ici,
# par code ; le corps brut part dans le journal et dans `ErreurSignature.detail`.
#
# LE NUMÉRO RESTE, ET C'EST VOULU : le conseiller le lit au support sans avoir à ouvrir
# un journal de box, et ce n'est pas de l'anglais.
_REFUS_PAR_CODE = {
    400: "Le prestataire de signature a refusé les informations envoyées.",
    403: "Le compte de signature du cabinet n'a pas les droits nécessaires pour cette "
    "opération.",
    404: "Le prestataire de signature ne trouve plus cette demande de signature.",
    409: "Le prestataire de signature a refusé l'opération : cette demande a déjà "
    "changé d'état de son côté.",
    413: "Le document dépasse la taille acceptée par le prestataire de signature.",
    422: "Le prestataire de signature a refusé les informations envoyées.",
    # Ce message n'est atteint QU'APRES les reprises automatiques (cf. `_REPRISES_429`) :
    # il dit donc « n'a pas cédé », pas « réessayez tout de suite ».
    429: "Le prestataire de signature limite le rythme des appels du compte du cabinet, "
    "et il n'a pas cédé après plusieurs tentatives. Réessayez dans quelques minutes.",
}
_REFUS_INDISPONIBLE = (
    "Le service du prestataire de signature est momentanément indisponible. "
    "Réessayez dans quelques minutes."
)
_REFUS_GENERIQUE = "Le prestataire de signature a refusé l'opération."


def _message_de_refus(code: int) -> str:
    """La phrase française qui va à l'écran, pour un code de refus du prestataire."""
    if code >= 500:
        return f"{_REFUS_INDISPONIBLE} (code {code})"
    return f"{_REFUS_PAR_CODE.get(code, _REFUS_GENERIQUE)} (code {code})"


# COMBIEN DE FOIS ON REJOUE UN 429, ET COMBIEN DE TEMPS ON ATTEND. Deux
# reprises, donc trois appels au plus. La borne vient de l'usage : cet appel est fait
# DANS une requête HTTP, derrière un conseiller qui vient de cliquer « Envoyer ». Une
# attente qui s'étire vaut un écran figé, donc un second clic - et un second clic sur un
# envoi est exactement ce qu'on ne veut pas.
_REPRISES_429 = 2
_ATTENTE_MAX_429 = 10.0  # secondes, plafond par reprise, `Retry-After` compris


def _attente_apres_429(reponse: httpx.Response, tentative: int) -> float:
    """Combien de temps attendre avant de rejouer un appel refusé en 429.

    `Retry-After` EST LA SEULE VALEUR QUI SAIT : le prestataire connaît sa fenêtre, nous
    non. Il s'écrit en secondes, ou en date HTTP - les deux formes sont admises par la
    norme, et un client qui n'en lit qu'une redemande trop tôt. À défaut, une attente qui
    double (1 s, 2 s).

    PLAFONNÉ, MÊME QUAND LE PRESTATAIRE DEMANDE PLUS. Un `Retry-After: 3600` bloquerait
    une requête HTTP une heure : au-delà du plafond, il vaut mieux rendre la main au
    conseiller avec un message qu'il comprend.
    """
    brut = (reponse.headers.get("retry-after") or "").strip()
    demande = None
    if brut:
        try:
            demande = float(brut)
        except ValueError:
            try:
                from email.utils import parsedate_to_datetime

                cible = parsedate_to_datetime(brut)
                maintenant = datetime.now(cible.tzinfo) if cible.tzinfo else datetime.now()
                demande = (cible - maintenant).total_seconds()
            except Exception:  # pragma: no cover - en-tete illisible : on garde le defaut
                demande = None
    if demande is None or demande < 0:
        demande = float(2**tentative)  # 1 s, puis 2 s
    return max(0.0, min(demande, _ATTENTE_MAX_429))


class SessionYoutrust:
    """Une session ouverte sur le compte applicatif du cabinet, qui se reprend seule.

    Le cycle est : amorce côté prestataire (il pose son état et renvoie vers son
    fournisseur d'identité), identifiant, mot de passe, retour. Les cookies restent
    dans le client HTTP.

    UN VERROU, ET IL SERT. Le back sert plusieurs requêtes en parallèle ; sans lui, deux
    appels qui tombent en même temps sur une session expirée lanceraient deux
    reconnexions concurrentes, et le prestataire compte les tentatives.
    """

    def __init__(
        self,
        email: str,
        mot_de_passe: str,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        if not email or not mot_de_passe:
            raise ErreurSignature("Identifiants du compte Yousign absents.")
        self._email = email
        self._mot_de_passe = mot_de_passe
        self._client = client or httpx.Client(
            follow_redirects=False,
            timeout=httpx.Timeout(30.0, read=60.0),
            headers={"User-Agent": _UA, "Accept-Language": "fr-FR,fr;q=0.9"},
        )
        self._connectee = False
        self._verrou = threading.Lock()
        # GÉNÉRATION DE LA SESSION : incrémentée à chaque connexion réussie. C'est elle
        # qui permet à un thread de savoir qu'un AUTRE a déjà repris la session pendant
        # qu'il attendait le verrou, et donc de ne pas la reprendre une seconde fois
        # (cf. `_reprendre`). Sans ça, deux appels simultanés sur une session expirée
        # font deux connexions, et le prestataire compte les tentatives.
        self._generation = 0

    # ------------------------------------------------------------------ connexion

    def connecter(self) -> None:
        """Ouvre une session. Lève `SessionExpiree` (ou une sous-classe :
        `IdentifiantsRefuses`, `DoubleAuthentification`, `CompteSansMotDePasse`) si le
        compte refuse les identifiants, `TropDeTentatives` si Yousign limite les
        connexions, ou `PrestataireInjoignable` si Yousign ne répond pas."""
        with self._verrou:
            self._connecter_sans_verrou()

    def _assurer_connexion(self) -> int:
        """Garantit une session ouverte et rend sa génération, pour un appel à venir.

        Sous verrou de bout en bout : deux threads qui démarrent en même temps sur une
        session jamais ouverte ne doivent pas se connecter chacun de leur côté.
        """
        with self._verrou:
            if not self._connectee:
                self._connecter_sans_verrou()
            return self._generation

    def _reprendre(self, generation_vue: int) -> None:
        """Rouvre la session, SAUF si un autre appel l'a déjà rouverte entre-temps.

        Le test porte sur la génération, pas sur `_connectee` : entre le moment où un
        appel constate son 401 et celui où il obtient le verrou, un autre a pu
        reconnecter ET repartir. Reconnecter à nouveau serait une tentative de trop,
        payée chez le prestataire, pour une session déjà valide.
        """
        with self._verrou:
            if self._generation != generation_vue:
                return
            self._connecter_sans_verrou()

    def _connecter_sans_verrou(self) -> None:
        self._connectee = False
        # 1. Amorce CÔTÉ PRESTATAIRE. C'est lui qui fabrique l'état, le nonce et le
        #    défi PKCE, et qui pose son cookie : rejouer ça nous-mêmes ferait échouer
        #    l'échange du code au retour (constaté : on repart en déconnexion).
        #    `Accept: text/html` est obligatoire ; en JSON il répond 401 sans rien poser.
        retour = urllib.parse.quote(f"{APP}/auth/workspace/requests", safe="")
        reponse = self._suivre(
            f"{API}/authentication/login?redirectUrl={retour}",
            entetes={"Accept": _ACCEPT_HTML, "Referer": f"{APP}/"},
        )
        # UNE PANNE PENDANT L'AMORCE REMONTE SON CODE : on ne reposte pas les
        # identifiants à un prestataire en maintenance.
        self._refuser_si_panne(reponse)

        # L'ÉCRAN DE CONNEXION PEUT NE PAS APPARAÎTRE, et ce n'est pas une panne : quand
        # le fournisseur d'identité reconnaît déjà la session, la chaîne va directement
        # jusqu'à l'application. Exiger l'écran faisait échouer une connexion réussie.
        # On ne conclut donc jamais sur l'écran atteint : on conclut sur `/me`, plus bas.
        ecran_passe = False
        if "login/identifier" in str(reponse.url):
            etat = self._etat(str(reponse.url)) or self._etat_du_formulaire(reponse.text)
            if not etat:
                raise SessionExpiree(
                    "Écran de connexion du prestataire illisible (jeton d'état absent)."
                )
            # 2. Identifiant, puis 3. mot de passe. Deux écrans, deux états : le second
            #    arrive dans la redirection du premier.
            reponse = self._poster_ecran("identifier", etat, {"username": self._email})
            suite = reponse.headers.get("location", "")
            # UN COMPTE GOOGLE N'A PAS DE MOT DE PASSE YOUSIGN : l'écran identifiant
            # renvoie alors vers Google.
            if "google" in suite.lower():
                raise CompteSansMotDePasse(
                    "Ce compte Yousign se connecte avec Google, sans mot de passe."
                )
            etat = self._etat(suite) or etat
            reponse = self._poster_ecran(
                "password", etat, {"username": self._email, "password": self._mot_de_passe}
            )
            suite = reponse.headers.get("location", "")
            # UN SECOND FACTEUR ARRÊTE TOUT : personne ne saisira le code à la place du
            # titulaire.
            if "/u/mfa" in suite:
                raise DoubleAuthentification(
                    "La double authentification est active sur ce compte Yousign."
                )
            # 4. Retour : reprise de l'autorisation, échange du code, cookie de session.
            finale = self._suivre(suite, base_defaut=_racine(str(reponse.url)))
            # LE SECOND FACTEUR PEUT AUSSI N'APPARAÎTRE QU'APRÈS LA REPRISE DE
            # L'AUTORISATION, pas seulement sur la redirection immédiate de
            # l'écran mot de passe : les deux points d'apparition doivent être reconnus.
            if "/u/mfa" in str(finale.url):
                raise DoubleAuthentification(
                    "La double authentification est active sur ce compte Yousign."
                )
            ecran_passe = True

        # LA PREUVE, C'EST L'APPEL QUI SUIT, jamais le parcours qui précède. Une chaîne
        # de redirections qui s'est bien déroulée ne prouve pas une session utilisable :
        # l'échange du code peut échouer côté prestataire et finir sur une page de
        # déconnexion avec un 200 tout à fait honorable.
        #
        # TROIS ESSAIS, ET C'EST OBSERVÉ, PAS PRÉCAUTIONNEUX. Le tout premier appel qui
        # suit l'échange répond régulièrement « déconnecté » alors que la session est
        # bonne : les appels suivants passent, sans rien changer d'autre. Conclure sur
        # le premier ferait échouer une connexion réussie une fois sur deux, et la
        # relancer ferait compter des tentatives chez le prestataire pour rien. Les
        # identifiants faux, eux, sont déjà refusés plus haut par l'écran mot de passe.
        for essai in range(3):
            controle = self._appeler(
                "GET", "/me", json=None, fichiers=None, donnees=None, binaire=False
            )
            if controle.status_code == 200 and not self._session_perdue(controle):
                break
            if essai < 2:
                time.sleep(0.5)
        else:
            # UNE PANNE (5xx) N'EST PAS UN REFUS D'IDENTIFIANTS. Yousign
            # indisponible pendant les trois essais retombait sur le même
            # `SessionExpiree` qu'un compte refusé, et l'écran envoyait le titulaire
            # revérifier des identifiants pourtant corrects. Un 429 non plus.
            self._refuser_si_panne(controle)
            # L'ÉCRAN A PRIS LE MOT DE PASSE : c'est la
            # session qui tarde, pas les identifiants qui sont faux. Indéterminé,
            # jamais « vérifiez les identifiants ».
            if ecran_passe:
                raise PrestataireInjoignable(
                    "Yousign n'a pas encore confirmé la session du compte du cabinet.",
                    statut=controle.status_code,
                )
            raise SessionExpiree(
                "Yousign a refusé la connexion au compte du cabinet. Le titulaire du "
                "cabinet doit vérifier les accès Yousign dans Réglages."
            )
        self._connectee = True
        self._generation += 1
        # SANS L'ADRESSE. L'en-tete de ce module
        # promet que les identifiants du compte de signature ne sont jamais journalises :
        # cette ligne en ecrivait la moitie dans `app.log` a chaque ouverture de session,
        # et un journal part en piece jointe de ticket. Le fait interessant, c'est QUE la
        # session s'ouvre, pas SOUS QUEL compte - il n'y en a qu'un par cabinet.
        logger.info("Signature : session ouverte sur le compte du cabinet.")

    @staticmethod
    def _refuser_si_panne(reponse: httpx.Response) -> None:
        """Un 429 ou un 5xx pendant la connexion est une erreur de PRESTATAIRE,
        jamais une session expirée : seul un refus de l'écran mot de passe dit
        quelque chose des identifiants."""
        if reponse.status_code == 429:
            raise TropDeTentatives(
                "Yousign bloque temporairement les connexions de ce compte après "
                "trop de tentatives. Réessayez dans quelques minutes.",
                statut=429,
            )
        if reponse.status_code >= 500:
            raise PrestataireInjoignable(
                "Yousign ne répond pas pendant la connexion.",
                statut=reponse.status_code,
            )

    def _poster_ecran(self, ecran: str, etat: str, champs: dict) -> httpx.Response:
        """Un écran de connexion, rejoué après un refus de RYTHME.

        Un 429 sur l'écran est un refus AVANT traitement, comme sur l'API : rien
        n'a été vérifié, le rejouer ne compte pas une tentative d'identifiants de
        plus. Sans cette reprise, un envoi qui devait rouvrir la session au moment
        où Yousign limitait les ouvertures échouait, et le conseiller renvoyait à
        la main (constaté en production).
        """
        for tentative in range(_REPRISES_429 + 1):
            reponse = self._poster_ecran_une_fois(ecran, etat, champs)
            if reponse.status_code != 429 or tentative == _REPRISES_429:
                break
            attente = _attente_apres_429(reponse, tentative)
            logger.warning(
                "Signature : Yousign limite les ouvertures de session (429 sur "
                "l'écran %s), reprise dans %.1f s (essai %s sur %s).",
                ecran, attente, tentative + 1, _REPRISES_429,
            )
            time.sleep(attente)
        # UNE PANNE (5xx) N'EST PAS UN REFUS D'IDENTIFIANTS. Yousign en
        # panne sur l'écran identifiant ou mot de passe retombait dans le
        # `IdentifiantsRefuses` du dessous, et l'écran affichait « identifiants refusés »
        # pour une panne du prestataire.
        self._refuser_si_panne(reponse)
        if reponse.status_code not in (302, 303):
            raise IdentifiantsRefuses(
                "Yousign refuse cet e-mail ou ce mot de passe "
                f"({'identifiant' if ecran == 'identifier' else 'mot de passe'})."
            )
        return reponse

    def _poster_ecran_une_fois(self, ecran: str, etat: str, champs: dict) -> httpx.Response:
        url = f"{_AUTH}/u/login/{ecran}"
        try:
            reponse = self._client.post(
                url,
                params={"state": etat},
                data={
                    "state": etat,
                    "action": "default",
                    "js-available": "true",
                    "webauthn-available": "false",
                    "webauthn-platform-available": "false",
                    "is-brave": "false",
                    **champs,
                },
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": _ACCEPT_HTML,
                    "Origin": _AUTH,
                    "Referer": f"{url}?state={etat}",
                },
            )
        except httpx.HTTPError as erreur:
            raise PrestataireInjoignable(
                f"Yousign injoignable pendant la connexion ({type(erreur).__name__})."
            ) from erreur
        return reponse

    def _suivre(
        self, url: str, *, entetes: dict | None = None, base_defaut: str = API, sauts: int = 10
    ) -> httpx.Response:
        """Suit une chaîne de redirections à la main (le client est en `follow_redirects=False`).

        À la main parce que la chaîne traverse trois hôtes et que les `Location`
        relatives doivent être résolues contre le BON : laisser httpx suivre marche
        aussi, mais on perd la trace du saut qui a échoué, et c'est précisément ce
        qu'on veut lire quand une connexion casse.
        """
        base = base_defaut
        for _ in range(sauts):
            absolue = url if url.startswith("http") else urllib.parse.urljoin(base, url)
            try:
                reponse = self._client.get(absolue, headers=entetes or {"Accept": _ACCEPT_HTML})
            except httpx.HTTPError as erreur:
                # RÉSEAU COUPÉ PENDANT LA CONNEXION : c'est une indisponibilité, pas un
                # refus. Laisser remonter l'exception d'httpx la ferait sortir en 500
                # jusqu'à l'écran, là où `verifier_acces` doit rendre « indéterminé » -
                # et un cabinet irait ressaisir un mot de passe parfaitement correct.
                raise PrestataireInjoignable(
                    f"Yousign injoignable pendant la connexion ({type(erreur).__name__})."
                ) from erreur
            if reponse.status_code not in (301, 302, 303, 307, 308):
                return reponse
            url = reponse.headers.get("location", "")
            if not url:
                return reponse
            base = _racine(absolue)
        raise SessionExpiree("Trop de redirections chez le prestataire pendant la connexion.")

    @staticmethod
    def _etat(url: str) -> str | None:
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        valeurs = params.get("state")
        return valeurs[0] if valeurs else None

    @staticmethod
    def _etat_du_formulaire(html: str) -> str | None:
        trouve = re.search(r'name="state"\s+value="([^"]+)"', html or "")
        return trouve.group(1) if trouve else None

    # ------------------------------------------------------------------- appels

    def demander(
        self,
        methode: str,
        chemin: str,
        *,
        json: dict | None = None,
        fichiers: dict | None = None,
        donnees: dict | None = None,
        attendu: tuple[int, ...] = (200, 201, 204),
        binaire: bool = False,
    ) -> httpx.Response:
        """Un appel authentifié, avec UNE reprise de session et jusqu'à deux reprises 429.

        REPRISE DE SESSION : UNE seule, volontairement. Si la session refuse deux fois de
        suite, c'est le compte qui pose problème, pas la session, et boucler ferait
        compter des tentatives de connexion chez le prestataire jusqu'au blocage.

        REPRISE APRÈS 429 : le prestataire limite le rythme des appels du compte, et
        abandonner au premier refus laissait le conseiller relancer à la main un envoi
        qui n'avait rien d'invalide. On temporise et on rejoue, `Retry-After` d'abord.

        POURQUOI C'EST SÛR DE REJOUER, ET SEULEMENT ICI. Un 429 est un refus AVANT
        traitement : rien n'a été créé chez le prestataire, donc rejouer ne peut pas
        fabriquer une seconde demande de signature pour le même document. Un échec
        RÉSEAU, lui, ne dit pas si l'appel est passé : il n'est pas rejoué, et il ne doit
        pas l'être (`_appeler` le relève tel quel).

        Un 5xx n'est jamais une session perdue : Yousign est en panne, pas notre
        session (`_session_perdue`).
        """
        generation = self._assurer_connexion()

        for tentative in range(_REPRISES_429 + 1):
            reponse = self._appeler(
                methode, chemin, json=json, fichiers=fichiers, donnees=donnees, binaire=binaire
            )
            if self._session_perdue(reponse):
                logger.info("Signature : session expirée chez le prestataire, reconnexion.")
                self._reprendre(generation)
                reponse = self._appeler(
                    methode, chemin, json=json, fichiers=fichiers, donnees=donnees, binaire=binaire
                )
                if self._session_perdue(reponse):
                    raise SessionExpiree(
                        "La session du compte Yousign du cabinet ne peut pas être "
                        "rouverte. Le titulaire du cabinet doit vérifier les accès "
                        "Yousign dans Réglages."
                    )
            if reponse.status_code != 429 or tentative == _REPRISES_429:
                break
            attente = _attente_apres_429(reponse, tentative)
            logger.warning(
                "Signature : le prestataire limite le rythme (429 sur %s %s), reprise "
                "dans %.1f s (essai %s sur %s).",
                methode, chemin, attente, tentative + 1, _REPRISES_429,
            )
            time.sleep(attente)

        if reponse.status_code not in attendu:
            # Le technique dans le journal et dans `detail` ; l'écran ne voit que la
            # phrase métier. `detail` sert aussi au code qui RECONNAIT un refus precis
            # (`signers_without_phone_number`) pour le traduire en geste.
            detail = (
                f"{methode} {chemin} -> {reponse.status_code} "
                f"{_journalisable(reponse.text) if not binaire else '[binaire]'}"
            )
            logger.warning("Signature : appel refusé par Yousign. %s", detail)
            classe = TropDeTentatives if reponse.status_code == 429 else ErreurSignature
            raise classe(
                _message_de_refus(reponse.status_code),
                detail=detail,
                statut=reponse.status_code,
            )
        return reponse

    def _appeler(
        self,
        methode: str,
        chemin: str,
        *,
        json: dict | None,
        fichiers: dict | None,
        donnees: dict | None,
        binaire: bool,
    ) -> httpx.Response:
        entetes = {
            # `Origin` EST OBLIGATOIRE. Sans lui l'API ne rend pas 401 : elle rend une
            # redirection vers la déconnexion, ce qui ressemble à des identifiants
            # invalides et envoie chercher le défaut au mauvais endroit.
            "Origin": APP,
            "Referer": f"{APP}/",
            "Accept": "application/pdf, application/zip, */*" if binaire else _ACCEPT_JSON,
        }
        try:
            return self._client.request(
                methode,
                f"{API}/{chemin.lstrip('/')}",
                json=json,
                files=fichiers,
                data=donnees,
                headers=entetes,
            )
        except httpx.HTTPError as erreur:  # réseau, DNS, TLS, délai dépassé
            raise PrestataireInjoignable(
                f"Yousign injoignable ({type(erreur).__name__})."
            ) from erreur

    @staticmethod
    def _session_perdue(reponse: httpx.Response) -> bool:
        if reponse.status_code >= 500:
            # UNE PANNE DE YOUSIGN N'EST PAS UNE SESSION PERDUE : sa page de
            # maintenance, en HTML, porte un lien
            # de déconnexion ; la prendre pour une session expirée faisait se
            # reconnecter le connecteur à chaque appel (2 861 fois en neuf heures),
            # et Yousign compte les tentatives.
            return False
        if reponse.status_code == 401:
            return True
        if reponse.status_code in (301, 302, 303, 307, 308):
            return _MOTIF_DECONNEXION in reponse.headers.get("location", "")
        # Le cas qui trompe : 200, mais le corps est la page HTML de déconnexion.
        type_contenu = reponse.headers.get("content-type", "")
        return "text/html" in type_contenu and _MOTIF_DECONNEXION in reponse.text[:600]

    def fermer(self) -> None:
        self._client.close()
        self._connectee = False


def _racine(url: str) -> str:
    morceaux = urllib.parse.urlparse(url)
    return f"{morceaux.scheme}://{morceaux.netloc}"


def _eclater_le_paquet(
    paquet: bytes, noms: list[str], annexes: list[str], id_externe: str
) -> list[tuple[str, bytes]]:
    """Le zip du prestataire, rendu document par document sous les noms déposés.

    Les annexes sont retirées AVANT tout appariement : une annexe renommée par le
    prestataire ne doit jamais partir sous le nom d'un document à signer. Appariement
    par nom d'entrée ensuite (c'est ce que fait cette API : mêmes noms, même ordre que
    le dépôt), et seulement si les noms de base ne sont pas ambigus (deux entrées ne
    partagent jamais le même nom) ; à défaut, par ordre, mais seulement quand les
    comptes coïncident (ambiguïté ou pas : un compte qui ne colle pas est un pari trop
    risqué, un mauvais contenu partirait sous un nom réglementaire) ; sinon, dernier
    repli sous les noms du prestataire, et le journal le dit dans tous les cas. Un zip
    illisible est une panne du prestataire, remontée telle quelle.

    UN PAQUET SANS AUCUN PDF LÈVE, il ne rend pas une liste vide. Une liste
    vide se lit « rien n'est signé » partout en aval, et c'est EXACTEMENT ce silence qui
    a laissé, chez un cabinet, onze demandes signées sans un seul document dans sa GED :
    aucun échec nulle part, ni log, ni récapitulatif, ni écran. Un paquet arrivé mais
    inexploitable est une panne, et elle doit se voir.

    Les entrées de service d'un zip fait sous macOS (`__MACOSX/._document.pdf`) sont
    écartées : leur nom de base se termine bien par « .pdf » et elles passeraient donc le
    filtre, pour repartir sous le nom d'un document réglementaire.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(paquet)) as archive:
            entrees = [
                (posixpath.basename(info.filename), archive.read(info.filename))
                for info in archive.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".pdf")
                and not info.filename.startswith("__MACOSX/")
                and not posixpath.basename(info.filename).startswith("._")
            ]
    except (zipfile.BadZipFile, OSError) as erreur:
        raise ErreurSignature(
            f"Le paquet des documents signés de la demande {id_externe} est illisible."
        ) from erreur
    entrees = [(nom, contenu) for nom, contenu in entrees if nom not in annexes]
    if not entrees:
        raise ErreurSignature(
            f"Le paquet des documents signés de la demande {id_externe} ne contient "
            "aucun PDF exploitable."
        )
    par_nom: dict[str, bytes] = {}
    for nom, contenu in entrees:
        par_nom.setdefault(nom, contenu)
    sans_ambiguite = len(par_nom) == len(entrees)
    if sans_ambiguite and noms and all(nom in par_nom for nom in noms):
        return [(nom, par_nom[nom]) for nom in noms]
    if noms and len(entrees) == len(noms):
        logger.warning(
            "Signature : entrées du paquet appariées par ordre aux documents déposés (demande %s).",
            id_externe,
        )
        return [(nom, contenu) for nom, (_, contenu) in zip(noms, entrees)]
    logger.warning(
        "Signature : paquet de la demande %s rendu sous les noms du prestataire (%d PDF, %d attendus).",
        id_externe, len(entrees), len(noms),
    )
    return entrees
