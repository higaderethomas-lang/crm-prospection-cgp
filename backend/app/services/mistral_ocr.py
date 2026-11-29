"""Client minimal de l'API Mistral : OCR des pièces et extraction de champs.

FACULTATIF. Sans clé (`MISTRAL_API_KEY` vide, `app.services.cle_mistral`),
`configure()` rend False : la lecture des pièces du cabinet passe en saisie
manuelle et le geste « Vérifier par IA » se dit désactivé. Aucun test
n'appelle Mistral en vrai.

Endpoint UE uniquement, et SEULS des endpoints sans état (`/v1/ocr`,
`/v1/chat/completions`) : ce sont ceux couverts par le Zero Data Retention.
Ne jamais introduire ici les produits avec état de Mistral (agents,
libraries, batch) sans revoir le dossier RGPD. Avant toute donnée client
réelle : un contrat avec le fournisseur qui couvre le traitement (DPA, ZDR).

Mécanique réseau : débit lissé à l'échelle du process (évite le 429 plutôt
que le corriger), reprise sur statuts transitoires avec attente aléatoire
bornée (désynchronise les reprises), Retry-After du serveur prioritaire
quand il est présent.
"""

import base64
import hashlib
import json
import random
import re
import threading
import time

import httpx
import sqlalchemy as sa
from pydantic import BaseModel, ValidationError

from app.config import reglages
from app.journalisation import journaliser_evenement
from app.services import cle_mistral
from app.services.ia import couts, fabrique, journal, json_lu, memoire, plafond
from app.services.lecture_pieces.ancrage import ancrer_au_texte

# LE POINT D'ACCÈS EUROPÉEN : traitement garanti dans l'Union. `api.mistral.ai`
# est le point global, sans garantie de localisation, pour des pièces
# justificatives.
MISTRAL_BASE_URL = "https://api.eu.mistral.ai"
# ÉPINGLÉS, JAMAIS EN ALIAS `-latest` : un alias suit la version suivante sans
# annonce, et la qualité de lecture comme le prix basculent chez tous les
# cabinets à la fois, sans déploiement. En changer est un geste daté, relu,
# mesuré.
MODELE_OCR = "mistral-ocr-4-1"
# Le modèle d'EXTRACTION (large, mesuré plus précis que medium sur les pièces).
MODELE_EXTRACTION = "mistral-large-2512"

# Cap de contexte envoyé à l'extraction structurée (texte OCR) : généreux
# pour un document multi-pages, borné pour ne jamais sortir du contexte.
_LIMITE_TEXTE_EXTRACTION = 30000

# Statuts transitoires : la même requête peut réussir en la rejouant. Les
# 4xx client (400 payload, 401 clé, 422 schéma) n'y figurent PAS : rejouer
# ne changera rien, on remonte tout de suite.
_STATUTS_RETRY = frozenset({429, 500, 502, 503, 504, 529})
_BACKOFF_BASE = 2.0
_BACKOFF_PLAFOND = 30.0

# UN DÉLAI DE LECTURE DÉPASSÉ SE REJOUE UNE FOIS. La
# requête est partie et a été reçue : le service la traite et peut la facturer. Huit
# essais de deux minutes repayaient la même lecture et gelaient la requête un quart
# d'heure. Une reprise, puis `ErreurMistral`. Ce qui n'est jamais parti (connexion
# refusée, DNS) garde toutes ses reprises.
_REPRISES_MAX_DELAI_DE_LECTURE = 1

_verrou_debit = threading.Lock()
_dernier_appel_monotone = 0.0


def configure() -> bool:
    """La clé est-elle posée ? Lu par le routeur (lecture manuelle sinon) et
    servi au front en booléen (`ia_disponible`), jamais la clé."""
    return bool(cle_mistral.cle_active())


def _respecter_debit() -> None:
    """Espace minimal entre deux requêtes, tous threads du process.

    Le verrou ne protège QUE la lecture/écriture de l'horodatage, jamais
    l'attente : dormir verrou en main sérialisait tous
    les threads derrière le dormeur, un thread bloqué pour son tour
    bloquait aussi ceux qui n'avaient rien à attendre. On relit après
    chaque sieste : un autre thread a pu prendre le créneau entre-temps."""
    global _dernier_appel_monotone
    intervalle = reglages.mistral_intervalle_min_requetes_s
    while True:
        with _verrou_debit:
            reste = intervalle - (time.monotonic() - _dernier_appel_monotone)
            if reste <= 0:
                _dernier_appel_monotone = time.monotonic()
                return
        time.sleep(reste)


def _attente(headers, tentative: int) -> float:
    """Retry-After serveur s'il est présent et valide (borné : un
    Retry-After d'une journée bloquerait l'analyse synchrone), sinon full
    jitter borné (aléatoire dans [0, min(base * 2**tentative, plafond)])."""
    if headers is not None:
        try:
            # Borné aux deux bouts : une valeur négative ferait lever `time.sleep`.
            return max(0.0, min(float(headers.get("Retry-After", "")), _BACKOFF_PLAFOND))
        except (TypeError, ValueError):
            pass
    return random.uniform(0, min(_BACKOFF_BASE * (2**tentative), _BACKOFF_PLAFOND))


# Une référence d'image du markdown OCR : `![alt](fichier)`, ce que /v1/ocr rend pour une
# page-photo qu'il n'a pas su lire. Une ligne qui n'est qu'une adresse web, « Source: »
# devant ou non : l'OCR en invente sur une page qu'il prend pour une figure (un recto
# scanné, par exemple).
_IMAGES_MARKDOWN = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LIGNES_ADRESSE_WEB = re.compile(
    r"^[ \t]*(?:source[ \t]*:[ \t]*)?https?://\S+[ \t]*$", re.IGNORECASE | re.MULTILINE
)


def texte_utile(texte_ocr: str | None) -> str:
    """Ce que l'OCR a vraiment LU : le markdown sans images ni lignes d'adresse web. Vide : aucune
    extraction ne part, elle ne pourrait qu'inventer."""
    return _LIGNES_ADRESSE_WEB.sub(" ", _IMAGES_MARKDOWN.sub(" ", texte_ocr or "")).strip()


def valeur_propre(valeur):
    """Une valeur extraite sans image du markdown OCR, récursive (une image
    lue en titulaire d'un RIB, par exemple). Une
    chaîne qui n'était qu'une image devient None.
    raccourci: la règle de la puce de tête (`texte_lu_propre`) n'est pas portée ; upgrade
    si une valeur « - La Ciotat » remonte d'une pièce."""
    if isinstance(valeur, dict):
        return {cle: valeur_propre(v) for cle, v in valeur.items()}
    if isinstance(valeur, list):
        return [valeur_propre(v) for v in valeur]
    if not isinstance(valeur, str) or "![" not in valeur:
        return valeur
    propre = " ".join(_IMAGES_MARKDOWN.sub(" ", valeur).split())
    return propre or None


def _sans_titres(noeud):
    """Le schéma sans ses `title` de texte (le nom du champ, recopié par pydantic) ; une
    propriété nommée « title » reste (sa valeur est un objet)."""
    if isinstance(noeud, dict):
        return {
            k: _sans_titres(v) for k, v in noeud.items() if not (k == "title" and isinstance(v, str))
        }
    if isinstance(noeud, list):
        return [_sans_titres(v) for v in noeud]
    return noeud


def schema_de_la_consigne(schema: type[BaseModel] | dict) -> str:
    """LE SCHÉMA ALLÉGÉ DE LA CONSIGNE : JSON compact, sans les `title`
    que pydantic recopie du nom de chaque champ ; descriptions, types, énumérations et
    champs requis gardés. 16 à 21 % de jetons de moins, mêmes valeurs lues au banc."""
    brut = schema if isinstance(schema, dict) else schema.model_json_schema()
    return json.dumps(_sans_titres(brut), ensure_ascii=False, separators=(",", ":"))


class ErreurMistral(Exception):
    """Panne ou refus de l'API après épuisement des tentatives. Le routeur
    en fait un 503 : la pièce n'a pas bougé, le geste est rejouable.

    `statut` : code HTTP du refus quand il y en a un (None sur une panne
    réseau)."""

    def __init__(self, message: str, statut: int | None = None) -> None:
        super().__init__(message)
        self.statut = statut

    @property
    def status_code(self) -> int | None:
        """Le nom que lisent `cle_fournisseur` et les refus 400 des étages."""
        return self.statut


class SortieIllisible(ErreurMistral, ValueError):
    """Une sortie JSON restée illisible APRÈS sa seconde demande. Une `ValueError`
    aussi : un appelant qui rattrapait l'`ErreurMistral` la rattrape encore."""


def _reponse_du_modele_en_erreur(corps) -> bool:
    """Un /chat dont le premier choix porte `finish_reason: error`, sans message, ou dont
    `choices` est vide : le modèle n'a pas répondu. Un corps sans `choices` (OCR) ne
    juge rien ici."""
    if not isinstance(corps, dict) or "choices" not in corps:
        return False
    choix = corps["choices"]
    if not isinstance(choix, list) or not choix:
        return True
    premier = choix[0]
    return (
        not isinstance(premier, dict)
        or premier.get("finish_reason") == "error"
        or not isinstance(premier.get("message"), dict)
    )


# PLAFOND DE SORTIE DE LA SECONDE DEMANDE, QUAND LA PREMIÈRE A ÉTÉ TRONQUÉE : sans `max_tokens`, Mistral Large coupe sa sortie à
# son défaut (8 192 jetons) ; redemander sans rien changer reproduit la même coupe.
_PLAFOND_SORTIE_RELANCE_TRONQUEE = 24000


def _contenu_et_coupure(corps: dict) -> tuple[str, bool]:
    """(texte du premier choix, coupé par `max_tokens` ?). Un corps hors contrat est
    une panne du fournisseur, contenue."""
    try:
        choix = corps["choices"][0]
        contenu = choix["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ErreurMistral("réponse d'extraction illisible") from exc
    return (contenu if isinstance(contenu, str) else ""), choix.get("finish_reason") == "length"


class ClientMistral:
    """Un client par appel de route : aucun état partagé hors throttle."""

    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        *,
        timeout: float | None = None,
        tentatives: int | None = None,
    ) -> None:
        # `transport` : injecté par les tests (httpx.MockTransport), jamais
        # en production. `timeout` et `tentatives` : un étage interactif
        # répond vite ou pas du tout.
        # La clé lue ICI est celle que Mistral refusera ou non : c'est elle
        # qu'un 401 désigne.
        self._cle = cle_mistral.cle_active()
        self._tentatives = max(1, tentatives or reglages.mistral_max_tentatives)
        self._timeout = timeout or reglages.mistral_timeout_s
        self._client = httpx.Client(
            base_url=MISTRAL_BASE_URL,
            headers={"Authorization": f"Bearer {self._cle}"},
            timeout=self._timeout,
            transport=transport,
        )

    def _envoyer(self, chemin: str, faire_requete, modele: str) -> dict:
        """Boucle throttle + retry commune aux POST JSON et multipart : le
        point d'envoi unique de Mistral (porte de l'IA, `app/services/ia/`).

        `faire_requete` : callable sans argument qui envoie la requête et
        rend la `httpx.Response`. Le plafond du jour
        se vérifie avant le premier essai ; atteint, il rend une panne
        passagère (503 rejouable chez l'appelant), sans requête."""
        try:
            au_dela = plafond.verifier()
        except plafond.PlafondDuJourAtteint as exc:
            raise ErreurMistral(str(exc)) from exc
        tentatives = self._tentatives
        delai = fabrique.delai_borne()  # dans `appels_bornes` : une tentative, délai court
        if delai is not None:
            tentatives = 1
            # Le budget ne rallonge jamais le délai propre d'un étage plus court.
            self._client.timeout = httpx.Timeout(min(delai, self._timeout))
        derniere_exc: Exception | None = None
        delais_de_lecture = 0
        for tentative in range(tentatives):
            _respecter_debit()
            derniere = tentative == tentatives - 1
            debut = time.monotonic()
            try:
                reponse = faire_requete()
            except httpx.TransportError as exc:
                self._journaliser_echec(modele, debut, tentative, type(exc).__name__)
                derniere_exc = exc
                if isinstance(exc, httpx.ReadTimeout):
                    delais_de_lecture += 1
                if derniere or delais_de_lecture > _REPRISES_MAX_DELAI_DE_LECTURE:
                    raise ErreurMistral(str(exc)) from exc
                time.sleep(_attente(None, tentative))
                continue
            if reponse.status_code >= 400:
                self._journaliser_echec(modele, debut, tentative, f"HTTP {reponse.status_code}")
            if reponse.status_code in _STATUTS_RETRY and not derniere:
                time.sleep(_attente(reponse.headers, tentative))
                continue
            try:
                reponse.raise_for_status()
            except httpx.HTTPStatusError as exc:
                if reponse.status_code == 401:
                    try:
                        if self._cle is not None:
                            cle_mistral.signaler_cle_refusee(self._cle)
                    except sa.exc.SQLAlchemyError:
                        # Marquer la clé est accessoire : l'erreur Mistral fait foi,
                        # une base injoignable ne doit pas la masquer.
                        pass
                raise ErreurMistral(
                    f"HTTP {reponse.status_code} sur {chemin}",
                    statut=reponse.status_code,
                ) from exc
            try:
                corps = reponse.json()
            except ValueError as exc:
                # Un 200 non-JSON (proxy, page HTML) est une panne du
                # fournisseur, pas un bug de l'API.
                raise ErreurMistral("réponse non JSON") from exc
            self._journaliser(modele, corps, au_dela)
            if _reponse_du_modele_en_erreur(corps):
                # UNE ERREUR DU MODÈLE N'EST PAS UNE RÉPONSE : un 200 `finish_reason: error` ou sans choix se rejoue comme un 5xx.
                derniere_exc = ErreurMistral("réponse du modèle en erreur")
                self._journaliser_echec(modele, debut, tentative, "reponse_du_modele_en_erreur")
                if derniere:
                    raise derniere_exc
                time.sleep(_attente(reponse.headers, tentative))
                continue
            return corps
        raise ErreurMistral(str(derniere_exc))

    @staticmethod
    def _journaliser_echec(modele: str, debut: float, tentative: int, erreur: str) -> None:
        """UN ÉCHEC D'ENVOI SE DIT : le code HTTP quand il y en a un, sinon le nom de
        l'exception. Jamais un contenu. Une ligne par essai manqué, rejoué ou non."""
        journaliser_evenement(
            "appel_ia_echec",
            modele=modele,
            appelant=journal.appelant(),
            erreur=erreur,
            duree_ms=int((time.monotonic() - debut) * 1000),
            tentative=tentative + 1,
        )

    @staticmethod
    def _journaliser(modele: str, corps: object, au_dela: bool) -> None:
        """Une ligne au journal du coût : jetons (chat) ou pages (OCR), lus
        sur la réponse."""
        corps = corps if isinstance(corps, dict) else {}
        usage = corps.get("usage") if isinstance(corps.get("usage"), dict) else {}
        info = corps.get("usage_info") if isinstance(corps.get("usage_info"), dict) else {}
        pages = info.get("pages_processed")
        if pages is None and isinstance(corps.get("pages"), list):
            pages = len(corps["pages"])
        entree = int(usage.get("prompt_tokens") or 0)
        sortie = int(usage.get("completion_tokens") or 0)
        secondes = float(usage.get("prompt_audio_seconds") or 0.0)
        journal.enregistrer(
            journal.Appel(
                fournisseur="mistral",
                modele=modele,
                appelant=journal.appelant(),
                jetons_entree=entree,
                jetons_sortie=sortie,
                pages=int(pages or 0),
                secondes_audio=secondes,
                cout_eur_ht=couts.cout_eur_ht(
                    modele, entree=entree, sortie=sortie, pages=int(pages or 0), secondes=secondes
                ),
                geste=plafond.en_geste(),
                au_dela_du_plafond=au_dela,
                cabinet_id=plafond.cabinet_courant(),
                utilisateur_id=plafond.utilisateur_courant(),
            )
        )

    def _post(self, chemin: str, payload: dict) -> dict:
        return self._envoyer(
            chemin, lambda: self._client.post(chemin, json=payload), str(payload.get("model"))
        )

    def ocr(self, contenu: bytes, mime: str) -> str:
        """Texte markdown d'un document (data-url base64, aucun octet ne
        transite ailleurs que vers l'endpoint UE)."""
        # Le même document relu ne repaie pas (porte de l'IA, `memoire`).
        cle = memoire.cle("mistral-ocr", MODELE_OCR, mime, hashlib.sha256(contenu).hexdigest())
        garde = memoire.LECTURES.lire(cle)
        if isinstance(garde, str):
            return garde
        data_url = f"data:{mime};base64,{base64.b64encode(contenu).decode()}"
        corps = self._post(
            "/v1/ocr",
            {
                "model": MODELE_OCR,
                "document": {"type": "document_url", "document_url": data_url},
            },
        )
        texte = "\n\n".join(
            page.get("markdown", "") for page in corps.get("pages", [])
        )
        memoire.LECTURES.garder(cle, texte)
        return texte

    def extraire(self, texte: str, schema: type[BaseModel]) -> dict:
        """Extraction structurée du texte OCR. Les valeurs se PROPOSENT au
        CGP, jamais ne s'écrivent sans sa validation.

        `json_object` + schéma dans le prompt, et PAS le mode json_schema
        strict : le mode strict corrompt parfois les
        clés (le modèle recopie le schéma autour des valeurs) et rendrait
        des propositions silencieusement vides. `json_lu.deballer`
        rattrape le cas où il le fait quand même.

        OCR MUET : un texte qui n'est qu'images et adresses web ne part pas au modèle, qui ne
        pourrait qu'inventer ; `{}` rendu, aucune proposition.

        UNE SORTIE ILLISIBLE SE RÉPARE PUIS SE REDEMANDE UNE FOIS
        (`_json_ou_seconde_demande`) ; encore illisible, `SortieIllisible`."""
        if not texte_utile(texte):
            journaliser_evenement("lecture_ocr_muette", schema=schema.__name__)
            return {}
        requete = {
            "model": MODELE_EXTRACTION,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Extrais les champs demandés de ce document, en "
                        "un objet JSON conforme à ce schéma (les clés du "
                        "schéma, rien d'autre) :\n"
                        + schema_de_la_consigne(schema)
                        + "\nUne valeur absente ou illisible vaut null, "
                        "jamais une supposition. Les dates au format "
                        "AAAA-MM-JJ.\n\n"
                        + texte[:_LIMITE_TEXTE_EXTRACTION]
                    ),
                }
            ],
            "response_format": {"type": "json_object"},
        }
        brut = self._json_ou_seconde_demande(requete, self._post("/v1/chat/completions", requete))
        try:
            brut = valeur_propre(json_lu.deballer(brut, set(schema.model_fields)))
            return schema.model_validate(brut).model_dump()
        except ValidationError as exc:
            # Réponse hors contrat : panne du fournisseur, contenue.
            raise ErreurMistral("réponse d'extraction illisible") from exc

    def _json_ou_seconde_demande(self, requete: dict, corps: dict):
        """L'objet JSON de la réponse, redemandé UNE fois s'il est illisible ou coupé."""
        return self._lire_ou_redemander(requete, corps)[0]

    def _lire_ou_redemander(self, requete: dict, corps: dict) -> tuple[object, dict]:
        """(objet JSON lu, corps de la réponse lue) : la fabrique lit la fin de celle-ci.

        Les réparations sans risque d'abord (`json_lu.lire_json`) : une virgule pendante ne coûte pas un appel. La forme
        de l'erreur se journalise, lettres et chiffres masqués (`forme_de_l_erreur`)."""
        contenu, tronquee = _contenu_et_coupure(corps)
        try:
            if not tronquee:
                return json_lu.lire_json(contenu), corps
        except json.JSONDecodeError as exc:
            motif = f"Ta réponse n'est pas un JSON valide ({exc.msg}, ligne {exc.lineno})."
            journaliser_evenement(
                "sortie_json_redemandee",
                modele=requete.get("model"),
                motif=exc.msg,
                ligne=exc.lineno,
                forme=json_lu.forme_de_l_erreur(contenu, exc.pos),
            )
        if tronquee:
            motif = "Ta réponse précédente a été coupée avant la fin (trop longue)."
            journaliser_evenement(
                "sortie_json_redemandee", modele=requete.get("model"), motif="coupée"
            )
        relance = {
            **requete,
            "temperature": 0,
            "messages": [
                *requete["messages"],
                {"role": "assistant", "content": contenu},
                {
                    "role": "user",
                    "content": motif + " Rends l'objet JSON complet et valide, rien d'autre.",
                },
            ],
        }
        if tronquee:
            relance["max_tokens"] = max(
                requete.get("max_tokens") or 0, _PLAFOND_SORTIE_RELANCE_TRONQUEE
            )
        corps = self._post("/v1/chat/completions", relance)
        seconde, encore_coupee = _contenu_et_coupure(corps)
        if encore_coupee:
            # Coupée à son tour : les réparations de `lire_json` refermeraient un
            # JSON tronqué, et sa fin manquerait en silence.
            journaliser_evenement(
                "sortie_json_illisible", modele=requete.get("model"), motif="coupée"
            )
            raise SortieIllisible("réponse d'extraction coupée")
        try:
            return json_lu.lire_json(seconde), corps
        except json.JSONDecodeError as exc:
            journaliser_evenement(
                "sortie_json_illisible",
                modele=requete.get("model"),
                motif=exc.msg,
                ligne=exc.lineno,
                forme=json_lu.forme_de_l_erreur(seconde, exc.pos),
            )
            raise SortieIllisible("réponse d'extraction illisible") from exc


class OcrNonConfigure(ErreurMistral):
    """La pièce exige l'OCR et la clé n'est pas posée.

    Distincte d'une panne : réessayer ne changera rien tant que la clé
    n'est pas posée. Le routeur en fait un 409 qui dit quoi faire, jamais un 503
    « réessayez » qui ferait tourner le conseiller en rond.
    """


def _extraire_ancre(client: "ClientMistral", texte: str, schema: type[BaseModel]) -> dict:
    """La lecture du MODÈLE, ancrée au texte qu'il a lu.

    Un montant ou une date que ce texte ne porte pas est retiré : une case
    vide se voit et se saisit, une valeur inventée ne se voit pas. Chaque
    refus part au journal structuré avec le schéma, le champ et le motif,
    jamais la valeur (donnée client). Le texte comparé est celui que le
    modèle a reçu, borné comme dans `ClientMistral.extraire`.

    Ne touche ni aux noms, ni aux adresses, ni aux identifiants : la règle
    est dans `lecture_pieces.ancrage`.
    """
    lu, refus = ancrer_au_texte(
        client.extraire(texte, schema), texte[:_LIMITE_TEXTE_EXTRACTION], schema
    )
    for un_refus in refus:
        journaliser_evenement(
            "lecture_valeur_refusee",
            schema=schema.__name__,
            champ=un_refus.chemin,
            motif=un_refus.motif,
        )
    return lu
