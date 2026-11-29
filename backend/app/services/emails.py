"""Envoi des e-mails : l'interface et ses deux adaptateurs.

Le mail part DEPUIS la boîte Google du CGP qui a composé l'action : il figure
dans ses éléments envoyés, et le client lui répond directement. C'est pour ça
que `envoyer` prend un expéditeur : sans lui, on ne saurait pas de quelle boîte
parler.

Le mail part en **multipart/alternative** : le corps
texte tel qu'il a été figé, et sa version HTML dérivée à l'envoi
(`app/services/mail_html.py`). L'interface `EnvoyeurEmail` ne change pas :
ses appelants (cron, envoi immédiat) passent toujours UN corps, le
texte, seule chose qu'ils composent et seule chose qui vit en base.

Sans configuration Google sur l'installation, `NonBranche` laisse tout en
attente : le backlog partira tel quel au branchement, rien n'est perdu.
"""

import inspect
import logging
import uuid
from collections.abc import Sequence
from typing import Protocol

import httpx
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.emails import CompteGoogle
from app.models.organisation import Utilisateur
from app.rafraichir_google import REFUS_DEFINITIF
from app.services import gmail_auth, mail_html, templates_mails
from app.services.chiffrement import CleChiffrementAbsente, dechiffrer

logger = logging.getLogger(__name__)


class EnvoyeurEmail(Protocol):
    """Un adaptateur d'envoi : renvoie True si le mail est parti (la ligne
    passe `envoye`), False s'il n'a pas pu partir (elle reste `en_attente`,
    le prochain passage retentera).

    `expediteur_id` est le CGP depuis la boîte duquel envoyer, figé sur la
    ligne à la programmation. Nul : rien ne part."""

    def envoyer(
        self,
        expediteur_id: uuid.UUID | None,
        destinataire: str,
        sujet: str,
        corps: str,
    ) -> bool: ...


class NonBranche:
    """Aucune configuration Google sur cette installation. Tout reste en
    attente."""

    def envoyer(
        self,
        expediteur_id: uuid.UUID | None,
        destinataire: str,
        sujet: str,
        corps: str,
    ) -> bool:
        return False


# Le motif d'une remise. Un booléen ne dirait pas POURQUOI un mail
# n'est pas parti : le déclencheur retenterait chaque ligne d'une boîte
# révoquée ou au quota, une par une, à chaque passage. Une erreur réseau
# (transitoire) se distingue d'un refus d'envoi.
PARTI = "parti"
#: `invalid_grant` : le jeton est mort pour de bon (révocation, mot de passe).
REVOQUE = "revoque"
#: 429 ou quota d'envoi de la boîte : rien ne partira d'elle avant un moment.
LIMITE = "limite"
#: Refus définitif de CE message (4xx), ou boîte inutilisable chez nous.
REFUS = "refus"
#: Google n'a pas répondu (5xx, coupure, réponse illisible) : pas un refus.
RESEAU = "reseau"
#: Les motifs qui valent pour toute la boîte, pas pour un message : le
#: déclencheur saute les autres lignes de l'expéditeur pour le reste de la passe.
MOTIFS_QUI_COUPENT = frozenset({REVOQUE, LIMITE, RESEAU})


def _motif_du_refus_google(erreur: gmail_auth.ErreurGoogle) -> str:
    if REFUS_DEFINITIF in str(erreur):
        return REVOQUE
    if isinstance(erreur, gmail_auth.ErreurReseauGoogle):
        return RESEAU
    texte = str(erreur).lower()
    if erreur.statut == 429 or (
        erreur.statut == 403 and ("limit" in texte or "quota" in texte)
    ):
        return LIMITE
    return REFUS


def journaliser_echec(expediteur_id: uuid.UUID | None, motif: str) -> None:
    """L'événement `envoi_gmail_echoue`, sans pile : le motif dit déjà ce qui
    s'est passé. Une panne inattendue a sa pile sous `envoi_gmail_inattendu`."""
    logger.warning(
        "envoi_gmail_echoue",
        extra={
            "evenement": {
                "type": "envoi_gmail_echoue",
                "expediteur_id": str(expediteur_id),
                "motif": motif,
            }
        },
    )


class EnvoyeurGmail:
    """Envoie par l'API Gmail, depuis la boîte du CGP expéditeur.

    Ne lève jamais et n'écrit jamais en base : le déclencheur
    (`app/envoyer_emails.py`) commite lui-même autour de chaque appel, une
    écriture ici s'intercalerait dans sa transaction. `remettre` rend le motif
    (`PARTI`, `REVOQUE`, `LIMITE`, `REFUS`, `RESEAU`), `envoyer` le booléen
    des appelants d'avant (envoi immédiat, relance de signature).
    """

    def __init__(self, session: SessionSql) -> None:
        self._session = session

    def envoyer(
        self,
        expediteur_id: uuid.UUID | None,
        destinataire: str,
        sujet: str,
        corps: str,
    ) -> bool:
        motif = self.remettre(expediteur_id, destinataire, sujet, corps)
        if motif != PARTI:
            journaliser_echec(expediteur_id, motif)
        return motif == PARTI

    def remettre(
        self,
        expediteur_id: uuid.UUID | None,
        destinataire: str,
        sujet: str,
        corps: str,
        pieces_jointes: Sequence[tuple[str, bytes, str]] = (),
    ) -> str:
        if expediteur_id is None:
            return REFUS
        try:
            # raccourci: la lecture du compte rouvre une transaction qui
            # reste ouverte pendant les appels réseau (jusqu'à 60 s). Sans
            # effet à ce volume : c'est un SELECT, il ne bloque pas le SKIP
            # LOCKED du déclencheur. Upgrade si le volume monte : lire le
            # compte et rollback avant les appels réseau.
            compte = self._session.get(CompteGoogle, expediteur_id)
            if compte is None or not compte.refresh_token:
                return REFUS
            # Garde de l'interrupteur : connecter une boîte ne suffit pas, il
            # faut avoir activé les envois. On sort AVANT de déchiffrer et d'appeler
            # Google : rien ne doit pouvoir partir par accident. La ligne
            # reste en attente sans être consommée.
            if compte.envois_actifs_depuis is None:
                return REFUS
            # dechiffrer lève (ValueError, CleChiffrementAbsente) plutôt que
            # de rendre None sur un jeton illisible : la cause est chez nous
            # (clé tournée), pas chez Google, c'est un refus connu.
            try:
                refresh_token = dechiffrer(compte.refresh_token)
            except (CleChiffrementAbsente, ValueError):
                return REFUS
            jetons = gmail_auth.rafraichir_jeton(
                reglages.google_client_id,
                reglages.google_client_secret,
                refresh_token,
            )
            # Le mail part en deux représentations du même message :
            # le corps texte figé à la programmation, et sa version HTML
            # dérivée ici, au moment de l'envoi. Rien n'est stocké en HTML :
            # un seul corps à maintenir, et les corps déjà en file passent
            # en HTML sans migration de données.
            #
            # La signature riche de l'expéditeur se substitue à sa
            # version texte dans la partie HTML, et seulement quand les deux
            # disent la même chose (cf. `corps_html`).
            signature = templates_mails.signature_resolue(
                self._session, self._session.get(Utilisateur, expediteur_id)
            )
            # `{signature}` est substituée ICI, au dernier moment :
            # ni la file ni la modale ne portent le
            # texte de la signature, seulement sa variable. Une signature
            # corrigée aux Réglages part donc dans les mails DÉJÀ en file.
            corps = corps.replace("{signature}", signature.texte)
            gmail_auth.envoyer_message(
                jetons["access_token"],
                destinataire,
                sujet,
                corps,
                mail_html.corps_html(corps, signature.texte, signature.html),
                # Le .ics d'une confirmation de rendez-vous
                # (`emails_programmes.invitation_jointe`) ; sans pièce, l'appel
                # reste celui d'avant.
                **({"pieces_jointes": pieces_jointes} if pieces_jointes else {}),
            )
        except gmail_auth.ErreurGoogle as erreur:
            return _motif_du_refus_google(erreur)
        except httpx.HTTPError:
            # Google n'a pas répondu (coupure, délai) : pas un refus.
            return RESEAU
        except Exception:
            # Panne inattendue (base, bug) : sa pile au journal, et la boîte
            # traitée comme injoignable pour cette passe, la ligne reste en
            # attente. Le rollback n'est pas une écriture : sans lui la
            # session resterait en PendingRollbackError et le `finally` du
            # déclencheur (app/envoyer_emails.py) casserait quand même en
            # tentant sa propre écriture, remplaçant cette exception-ci par
            # la sienne.
            logger.exception(
                "envoi_gmail_inattendu",
                extra={
                    "evenement": {
                        "type": "envoi_gmail_inattendu",
                        "expediteur_id": str(expediteur_id),
                    }
                },
            )
            self._session.rollback()
            return RESEAU
        return PARTI


def remettre(
    envoyeur: EnvoyeurEmail,
    expediteur_id: uuid.UUID | None,
    destinataire: str,
    sujet: str,
    corps: str,
    pieces_jointes: Sequence[tuple[str, bytes, str]] = (),
) -> str:
    """Le motif de remise de n'importe quel adaptateur : celui qui le sait le
    dit (`EnvoyeurGmail.remettre`), celui qui ne rend qu'un booléen
    (`NonBranche`, doublures de test) se lit `PARTI` ou `REFUS`, ce qui ne
    coupe rien : le comportement d'avant.

    Les pièces jointes (le .ics d'une confirmation) ne vont qu'à
    l'adaptateur qui les accepte (paramètre `pieces_jointes`) : les autres
    remettent le mail sans elles, une pièce n'est jamais une raison de ne
    pas envoyer."""
    remise = getattr(envoyeur, "remettre", None)
    geste = remise if remise is not None else envoyeur.envoyer
    options = (
        {"pieces_jointes": pieces_jointes}
        if pieces_jointes and "pieces_jointes" in inspect.signature(geste).parameters
        else {}
    )
    if remise is not None:
        return remise(expediteur_id, destinataire, sujet, corps, **options)
    return (
        PARTI
        if envoyeur.envoyer(expediteur_id, destinataire, sujet, corps, **options)
        else REFUS
    )


def installation_configuree() -> bool:
    """L'installation a-t-elle de quoi envoyer ? Identifiants de l'application
    Google ET clé de déchiffrement des refresh tokens : sans l'un des trois,
    aucun mail ne peut partir de nulle part.

    Extrait de `envoyeur_configure` pour que l'envoi immédiat rende
    son 503 `google_non_configure` sur la MÊME condition que l'adaptateur
    qu'il appelle : deux copies de ce test finiraient par diverger, et le
    front verrait un 502 « panne Gmail » là où il n'y a qu'un `.env`
    incomplet."""
    return bool(
        reglages.google_client_id
        and reglages.google_client_secret
        and reglages.cle_chiffrement_secrets
    )


def envoyeur_configure(session: SessionSql) -> EnvoyeurEmail:
    """L'adaptateur en service : Gmail si l'installation est configurée, sinon
    rien ne part."""
    if not installation_configuree():
        return NonBranche()
    return EnvoyeurGmail(session)


def exiger_envoi_immediat_possible(
    session: SessionSql, utilisateur_id: uuid.UUID
) -> CompteGoogle:
    """Les deux refus qui précèdent tout envoi immédiat, dans cet ordre :
    tout ce qui se vérifie sans sortir du serveur passe avant l'appel réseau.

    Ils ne se confondent pas, parce que le front en fait deux écrans
    différents : 503 `google_non_configure`, c'est un `.env` de serveur et le
    CGP n'y peut rien ; 409 `boite_non_connectee`, c'est actionnable par lui
    dans les Réglages.

    Extrait de `routers/mails.py` : la relance de signature
    part par le même chemin et doit rendre exactement les mêmes
    refus, à la lettre près."""
    # Import local : `app.erreurs` ne dépend de rien, mais ce module est
    # importé par le déclencheur cron, qui n'a pas de couche HTTP.
    from app.erreurs import ErreurApi

    if not installation_configuree():
        # Le message peut finir sous les yeux d'un utilisateur : il ne nomme
        # aucune variable d'environnement.
        raise ErreurApi(
            "google_non_configure",
            "L'envoi d'e-mails depuis votre boîte n'est pas configuré sur "
            "cette installation.",
            503,
        )
    compte = session.get(CompteGoogle, utilisateur_id)
    if compte is None or not compte.refresh_token:
        raise ErreurApi(
            "boite_non_connectee",
            "Votre boîte Gmail n'est pas connectée. Connectez-la dans les "
            "Réglages pour envoyer vos mails depuis votre adresse.",
            409,
        )
    return compte
