"""Client minimal de l'API Mistral : OCR et lecture des pièces, extraction de
champs, transcription des rendez-vous.

FACULTATIF. Sans clé (ni en base, ni `MISTRAL_API_KEY` dans `.env`,
`app.services.cle_mistral`), `configure()` rend False : les routes de l'IA
répondent 409 `mistral_non_configure`, les pièces se lisent par la seule
règle locale quand leur type le permet, et le reste se saisit à la main.
Aucun test n'appelle Mistral en vrai.

Endpoint UE uniquement, et SEULS des endpoints sans état (`/v1/ocr`,
`/v1/chat/completions`, `/v1/audio/transcriptions`) : ce sont ceux couverts
par le Zero Data Retention. Ne jamais introduire ici les produits avec état
de Mistral (agents, libraries, batch) sans revoir le dossier RGPD. Avant
toute donnée client réelle : un contrat avec le fournisseur qui couvre le
traitement (DPA, ZDR).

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
from app.services.analyse_rdv.texte_pdf import extraire_texte_pdf
from app.services.lecture_pieces.ancrage import ancrer_au_texte
from app.services.lecture_pieces.avis_imposition import (
    CIBLES_AVIS,
    ChampsAvis,
    corriger_plafonds_du_modele,
    ecarter_la_tmi_non_imprimee,
    est_declaration_non_liquidee,
    lire_avis_imposition,
    propositions_avis,
)
from app.services.lecture_pieces.relecture_avis import ecarter_les_rubriques_confondues
from app.services.lecture_pieces.communs import (
    _PARENTHESE,
    sans_accents,
    valeur_apres_ancre,
)
from app.services.lecture_pieces.bulletin_salaire import (
    ChampsBulletinSalaire,
    lire_bulletin_salaire,
)
from app.services.lecture_pieces.etat_civil import (
    casse_nom_propre,
    decouper_prenoms,
)
from app.services.lecture_pieces.justificatif import (
    lire_justificatif,
    propositions_justificatif,
)
from app.services.lecture_pieces.kbis import ChampsKbis, lire_kbis
from app.services.lecture_pieces.liasse_tns import (
    ChampsLiasseTns,
    lire_liasse_tns,
    propositions_liasse_tns,
)
from app.services.lecture_pieces.statuts_societe import (
    ChampsStatuts,
    lire_statuts,
    propositions_statuts,
)
from app.services.lecture_pieces.livret_famille import (
    ChampsLivretFamille,
    lire_livret_famille,
    propositions_livret_famille,
)
from app.services.lecture_pieces.mrz import lire_mrz
from app.services.lecture_pieces.releve_placement import (
    CHAMP_PLACEMENTS,
    lire_releve_placement,
    resume_placement,
)
from app.services.lecture_pieces.tableau_amortissement import (
    CHAMP_CREDITS,
    lire_tableau_amortissement,
    resume_credit,
)
from app.services.lecture_pieces.taxe_fonciere import (
    ChampsTaxeFonciere,
    lire_taxe_fonciere,
)

# LE POINT D'ACCÈS EUROPÉEN : traitement garanti dans l'Union, tarif x1,1.
# `api.mistral.ai` est le point global, sans garantie de localisation, pour
# des pièces d'identité, des avis d'imposition et l'audio des rendez-vous.
MISTRAL_BASE_URL = "https://api.eu.mistral.ai"
# ÉPINGLÉS, JAMAIS EN ALIAS `-latest` : un alias suit la version suivante sans annonce, et la
# qualité de lecture comme le prix basculent chez tous les cabinets à la fois,
# sans déploiement. En changer est un geste daté, relu, mesuré. Garde :
# `tools/test_garde_modeles_epingles.py`.
MODELE_OCR = "mistral-ocr-4-1"
# Le modèle d'EXTRACTION (large, mesuré plus précis et moins cher que medium
# sur un banc de lecture).
MODELE_EXTRACTION = "mistral-large-2512"
# Transcription audio des rendez-vous. Voxtral
# Small ne marche PAS sur /v1/audio/transcriptions, seul voxtral-mini y
# répond ; ne pas re-tenter le grand modèle sur cet endpoint.
MODELE_TRANSCRIPTION = "voxtral-mini-2602"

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
    """La clé est-elle posée ? Lu par le routeur (409 sinon) et par le
    front via un futur booléen de configuration, jamais la clé."""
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
            # Borné aux deux bouts : une valeur négative faisait lever `time.sleep`.
            return max(0.0, min(float(headers.get("Retry-After", "")), _BACKOFF_PLAFOND))
        except (TypeError, ValueError):
            pass
    return random.uniform(0, min(_BACKOFF_BASE * (2**tentative), _BACKOFF_PLAFOND))


# Une référence d'image du markdown OCR : `![alt](fichier)`, ce que /v1/ocr rend pour une
# page-photo qu'il n'a pas su lire. Une ligne qui n'est qu'une adresse web, « Source: »
# devant ou non : l'OCR en invente sur une page qu'il prend pour une figure (vu sur un
# recto de CNI scanné).
_IMAGES_MARKDOWN = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LIGNES_ADRESSE_WEB = re.compile(
    r"^[ \t]*(?:source[ \t]*:[ \t]*)?https?://\S+[ \t]*$", re.IGNORECASE | re.MULTILINE
)


def texte_utile(texte_ocr: str | None) -> str:
    """Ce que l'OCR a vraiment LU : le markdown sans images ni lignes d'adresse web. Vide : aucune
    extraction ne part, elle ne pourrait qu'inventer."""
    return _LIGNES_ADRESSE_WEB.sub(" ", _IMAGES_MARKDOWN.sub(" ", texte_ocr or "")).strip()


def valeur_propre(valeur):
    """Une valeur extraite sans image du markdown OCR, récursive (vue en titulaire d'un RIB). Une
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
    réseau). Le routeur d'analyse audio en a besoin : un 400 de Voxtral
    est un enregistrement illisible (422 côté client), pas une panne."""

    def __init__(self, message: str, statut: int | None = None) -> None:
        super().__init__(message)
        self.statut = statut

    @property
    def status_code(self) -> int | None:
        """Le nom que lisent `cle_fournisseur` et les refus 400 des étages."""
        return self.statut


class SortieIllisible(ErreurMistral, ValueError):
    """Une sortie JSON restée illisible APRÈS sa seconde demande. Une `ValueError` aussi :
    le découpage relit alors le morceau en deux moitiés (`analyse_rdv.decoupage._lire`), et
    un appelant qui rattrapait l'`ErreurMistral` la rattrape encore."""


def _reponse_du_modele_en_erreur(corps) -> bool:
    """Un /chat dont le premier choix porte `finish_reason: error`, sans message, ou dont
    `choices` est vide : le modèle n'a pas répondu. Un corps sans `choices` (OCR,
    transcription) ne juge rien ici."""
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


# PLAFOND DE SORTIE DE LA SECONDE DEMANDE, QUAND LA PREMIÈRE A ÉTÉ TRONQUÉE : sans
# `max_tokens`, Mistral Large coupe sa sortie à son défaut (8 192 jetons) ; redemander sans
# rien changer reproduit la même coupe.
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
        # (pré-remplissage de l'adéquation) répond vite ou pas du tout.
        # La clé lue ICI est celle que Mistral refusera ou non : c'est elle
        # qu'un 401 désigne, pas celle qui serait en base à ce moment-là.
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
        rend la `httpx.Response` . Le plafond du jour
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
                # UNE ERREUR DU MODÈLE N'EST PAS UNE RÉPONSE : un 200 `finish_reason: error`
                # ou sans choix se rejoue comme un 5xx.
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
        """Une ligne au journal du coût : jetons (chat), pages (OCR) ou
        secondes d'audio (transcription), lus sur la réponse."""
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
        CGP, jamais ne s'écrivent (la gate).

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

    def transcrire(self, audio: bytes, mime: str, nom: str = "audio") -> str:
        """Transcrit un fichier audio de RDV en texte (Voxtral, POST
        multipart /v1/audio/transcriptions).

        Endpoint sans état, même posture UE que l'OCR, mais couverture ZDR
        contractuelle de /v1/audio/transcriptions à valider avant toute
        vraie donnée client : même préalable bloquant que l'OCR (plan
        Scale + DPA + ZDR). On ne demande ni
        horodatage ni diarisation : seul le contenu importe. Facturé au
        temps audio, pas au token.

        UN AUDIO REDÉPOSÉ NE SE RETRANSCRIT PAS (porte de l'IA, `memoire`) :
        même modèle, mêmes octets, même texte.
        raccourci: mémoire en processus (128 entrées, perdue au redémarrage) ;
        upgrade : une table de lectures payées si les redépôts le justifient."""
        cle = memoire.cle("mistral-transcription", MODELE_TRANSCRIPTION, hashlib.sha256(audio).hexdigest())
        garde = memoire.LECTURES.lire(cle)
        if isinstance(garde, str):
            return garde
        corps = self._envoyer(
            "/v1/audio/transcriptions",
            lambda: self._client.post(
                "/v1/audio/transcriptions",
                data={"model": MODELE_TRANSCRIPTION},
                files={"file": (nom, audio, mime)},
            ),
            MODELE_TRANSCRIPTION,
        )
        texte = (corps.get("text") or "").strip()
        if texte:
            memoire.LECTURES.garder(cle, texte)
        return texte

    def extraire_conversation(
        self, transcript: str, systeme: str, *, garder: bool = False
    ) -> dict:
        """Extrait un objet JSON d'un transcript de RDV selon un prompt
        système métier.

        Jumeau conversationnel d'`extraire` : mode `json_object` avec le
        schéma décrit DANS le prompt, jamais le mode json_schema strict
        (il corrompt parfois les clés). Le déballage défensif
        du schéma recopié se fait chez l'appelant, qui connaît ses clés.
        Endpoint chat sans état, couvert par le même dossier RGPD que
        l'OCR.

        UNE SORTIE ILLISIBLE OU COUPÉE SE REDEMANDE UNE FOIS : le
        modèle voit sa sortie et le motif du refus ; coupée faute de place
        (`finish_reason: length`), le plafond de sortie est relevé. Encore
        illisible : `SortieIllisible`.

        `garder` : une LECTURE (l'analyse de rendez-vous) se garde dans la
        mémoire de la porte (modèle, consigne, morceau) et un redépôt ne la
        repaie pas ; une rédaction se redemande pour être réécrite, jamais
        gardée (défaut).
        raccourci: mémoire en processus (128 entrées, perdue au redémarrage) ;
        upgrade : une table de lectures payées si les redépôts le justifient."""
        texte = transcript[:_LIMITE_TEXTE_EXTRACTION]
        cle = memoire.cle("mistral-conversation", MODELE_EXTRACTION, systeme, texte)
        if garder and isinstance(garde := memoire.LECTURES.lire(cle), str):
            return json.loads(garde)
        requete = {
            "model": MODELE_EXTRACTION,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": systeme},
                {"role": "user", "content": texte},
            ],
        }
        brut = self._json_ou_seconde_demande(requete, self._post("/v1/chat/completions", requete))
        resultat = brut if isinstance(brut, dict) else {}
        if garder and resultat:
            memoire.LECTURES.garder(cle, json.dumps(resultat, ensure_ascii=False))
        return resultat

    def _json_ou_seconde_demande(self, requete: dict, corps: dict):
        """L'objet JSON de la réponse, redemandé UNE fois s'il est illisible ou coupé."""
        return self._lire_ou_redemander(requete, corps)[0]

    def _lire_ou_redemander(self, requete: dict, corps: dict) -> tuple[object, dict]:
        """(objet JSON lu, corps de la réponse lue) : la fabrique lit la fin de celle-ci.

        Les réparations sans risque d'abord (`json_lu.lire_json`) : une virgule pendante ne
        coûte pas un appel. La forme de l'erreur se journalise, lettres et chiffres masqués
        (`forme_de_l_erreur`)."""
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
            # Coupée à son tour : les réparations
            # de `lire_json` refermeraient un JSON tronqué, et sa fin manquerait en
            # silence ; `extraire_conversation(garder=True)` le garderait.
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

    Distincte d'une panne : réessayer ne changera rien tant que le
    préalable RGPD n'est pas signé (plan Scale + DPA + ZDR).
    Le routeur en fait un 409 qui dit quoi faire, jamais un 503
    « réessayez » qui ferait tourner le conseiller en rond.
    """


# ---------------------------------------------------------------------------
# Les deux types analysables d'origine : champs proposés au CGP.
# `CHAMPS_CIBLES` : ceux dont l'acceptation écrit sur `personne` ; les
# autres sont de l'information (la conformité des pièces les lira).
# ---------------------------------------------------------------------------


class ChampsPieceIdentite(BaseModel):
    nom: str | None = None
    prenom: str | None = None
    date_naissance: str | None = None
    date_expiration: str | None = None
    # Ajoutés ensuite : ils sont imprimés sur la
    # pièce, la fiche a leurs cases, rien ne les demandait.
    #
    # `lieu_naissance` ne peut venir QUE d'ici : la bande de lecture
    # automatique ne le porte pas, la norme ne le prévoit pas. Les trois
    # autres sont aussi lus par la bande, qui les vérifie et gagne.
    lieu_naissance: str | None = None
    numero_document: str | None = None
    nationalite: str | None = None
    type_document: str | None = None


class ChampsJustificatifDomicile(BaseModel):
    adresse: str | None = None
    ville: str | None = None
    code_postal: str | None = None
    date_document: str | None = None


SCHEMAS_PAR_TYPE: dict[str, type[BaseModel]] = {
    "piece_identite": ChampsPieceIdentite,
    "justificatif_domicile": ChampsJustificatifDomicile,
    "bulletin_salaire": ChampsBulletinSalaire,
    "taxe_fonciere": ChampsTaxeFonciere,
    "kbis": ChampsKbis,
    # L'avis d'imposition : son schéma vit dans
    # `lecture_pieces/avis_imposition.py`, avec la règle déterministe qui
    # le remplit sans réseau. Un seul schéma pour les deux chemins, donc
    # des clés identiques à fusionner.
    "avis_imposition": ChampsAvis,
    # Le livret de famille / acte de mariage : il est la SEULE
    # pièce du dossier qui porte le régime matrimonial, et il n'avait aucun
    # lecteur. Le régime commande la propriété des biens, donc le bilan,
    # donc les documents signés ; il se saisissait à la main.
    "livret_famille": ChampsLivretFamille,
    # Les STATUTS et la LIASSE FISCALE. Deux pièces du volet
    # patrimoine professionnel que le banc comptait sans lecteur : les
    # statuts disent ce que la société FAIT et à qui elle appartient, la
    # liasse dit ce que son dirigeant en TIRE - et pour un TNS, ce revenu
    # ne s'écrit nulle part ailleurs.
    "statuts_sci": ChampsStatuts,
    "bilan_tns": ChampsLiasseTns,
}

# Où l'acceptation d'une proposition ÉCRIT, par type de pièce. Deux
# destinations, et elles ne se confondent pas :
# - les COLONNES de `personne` pour l'identité (CNI, justificatif) ;
# - le BILAN patrimonial (JSONB `FicheData`) pour l'avis d'imposition,
#   dont tout le contenu est du bilan (revenus, charges, fiscalité).
# Le type de la pièce tranche, jamais le nom du champ seul : `ville` est
# une colonne de `personne` pour un justificatif et une clé de FicheData
# pour un avis.
CHAMPS_CIBLES = {"nom", "prenom", "date_naissance", "ville", "code_postal"}

# Le reste de l'état civil détaillé. Même mécanique : des
# dot-paths, donc des cases du BILAN, que le conseiller accepte d'un clic.
CHAMP_LIEU_NAISSANCE = "personne1.lieuNaissance"
CHAMP_TYPE_PIECE = "personne1.pieceIdentite"
CHAMP_NUM_PIECE = "personne1.numPiece"
CHAMP_NATIONALITE = "personne1.nationalite"

# Le TYPE de pièce, tel que la fiche l'écrit (champ libre, dont l'exemple
# affiché est « CNI / Passeport »). « autre » n'a pas d'entrée : un type que
# la bande ne nomme pas ne se propose pas.
LIBELLES_TYPE_PIECE: dict[str, str] = {
    "cni": "CNI",
    "passeport": "Passeport",
    "titre_sejour": "Titre de séjour",
}

# Le code pays de la bande (ISO 3166-1 alpha-3) rendu en ADJECTIF FÉMININ,
# celui qui s'accorde avec « nationalité » et que la fiche pose par défaut
# (« Française »).
#
# Liste FERMÉE, et c'est délibéré : un code absent ne se propose PAS.
# Proposer « FRA » dans une case dont l'exemple est « Française » ferait
# recopier le code dans un document réglementaire, et deviner l'adjectif
# d'un pays non listé serait une invention - la doctrine du module dit
# l'inverse (None = « je ne conclus pas »). La liste s'allonge quand un
# conseiller rencontre le cas.
NATIONALITES: dict[str, str] = {
    "FRA": "Française", "BEL": "Belge", "CHE": "Suisse",
    "LUX": "Luxembourgeoise", "MCO": "Monégasque", "ESP": "Espagnole",
    "PRT": "Portugaise", "ITA": "Italienne", "DEU": "Allemande",
    "GBR": "Britannique", "IRL": "Irlandaise", "NLD": "Néerlandaise",
    "POL": "Polonaise", "ROU": "Roumaine", "GRC": "Grecque",
    "MAR": "Marocaine", "DZA": "Algérienne", "TUN": "Tunisienne",
    "SEN": "Sénégalaise", "CIV": "Ivoirienne", "CMR": "Camerounaise",
    "MLI": "Malienne", "TUR": "Turque", "USA": "Américaine",
    "CAN": "Canadienne", "BRA": "Brésilienne", "CHN": "Chinoise",
    "IND": "Indienne", "RUS": "Russe", "UKR": "Ukrainienne",
}


def libelle_type_piece(code: str | None) -> str | None:
    """Le type de pièce en clair, ou None si la bande ne le nomme pas."""
    return LIBELLES_TYPE_PIECE.get(code or "")


def libelle_nationalite(code: str | None) -> str | None:
    """L'adjectif de nationalité, ou None pour un code non listé."""
    return NATIONALITES.get((code or "").upper())


# Ce que le MODÈLE rend quand il lit le type sur la zone imprimée : le titre du document, en
# capitales. La case de la fiche attend « CNI / Passeport », et « CARTE NATIONALE D'IDENTITE
# » y arrivait tel quel, en criant. La bande, elle, rend un code et passe par
# `LIBELLES_TYPE_PIECE` : c'est le même vocabulaire des deux côtés qu'on veut, pas deux
# façons d'écrire le même type.
_TITRES_TYPE_PIECE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("CNI", ("carte nationale d'identite", "carte d'identite", "cni")),
    ("Passeport", ("passeport", "passport")),
    ("Titre de séjour", ("titre de sejour", "carte de sejour", "carte de resident")),
)


def normaliser_type_piece(brut: str | None) -> str | None:
    """Le type lu en clair, ramené au vocabulaire de la fiche.

    None sur un libellé qu'on ne reconnaît pas : mieux vaut ne rien proposer
    qu'écrire dans la case du type une phrase qui n'en est pas un. La règle
    du module, la même partout.
    """
    if not brut:
        return None
    nu = sans_accents(brut).strip()
    for libelle, motifs in _TITRES_TYPE_PIECE:
        if any(motif in nu for motif in motifs):
            return libelle
    return None

# Bulletin et taxe foncière visent le bilan par dot-path, comme l'avis.
# `personne1` et pas `personne2` : rien sur un bulletin ne dit DE QUI il
# est dans un couple, et se tromper de déclarant fausserait les revenus du
# foyer. Le conseiller reclasse s'il le faut, c'est un clic ; deviner
# serait une erreur silencieuse.
CIBLES_BULLETIN = frozenset({
    "personne1.employeur",
    "personne1.profession",
    "personne1.revenuAnnuel",
})
CIBLES_TAXE_FONCIERE = frozenset({"taxeFonciere"})
# Le Kbis alimente le volet Patrimoine professionnel. PAS la valorisation :
# le capital social d'un Kbis n'est pas la valeur des parts du client, et
# les confondre gonflerait un patrimoine.
# Ces noms sont ceux de l'EXTRACTION, pas d'une clé du bilan : le patrimoine
# professionnel est une liste, et `routers/depot` recompose ces champs en UNE
# ligne de société à proposer. `activiteSociete` : le front porte la case
# (« activité : ce que l'entreprise fait, en clair »).
CIBLES_KBIS = frozenset({"nomSociete", "formeSociete", "activiteSociete"})

# Les statuts composent une ligne de société : nom, forme au sigle de la
# fiche, et objet social en guise d'activité. PAS la valorisation - le
# capital social n'est pas la valeur des parts, refus déjà posé par le Kbis.
CIBLES_STATUTS = frozenset({"nomSociete", "formeSociete", "activiteSociete"})

# La liasse ajoute les deux montants qui font le revenu d'un TNS, et les
# trois champs d'EXERCICE : millésime, chiffre d'affaires et
# résultat net, que `appliquer_societe` verse dans le dernier exercice
# clos du tableau positionnel du front (`CLES_EXERCICE`).
CIBLES_LIASSE_TNS = frozenset(
    {"nomSociete", "formeSociete", "remunerationDirigeantSociete",
     "dividendesPercusSociete", "exerciceSociete", "chiffreAffairesSociete",
     "resultatNetSociete"}
)

# L'état civil détaillé d'une pièce : les cases du bilan qu'elle remplit,
# en plus des colonnes de `personne`.
CIBLES_ETAT_CIVIL = frozenset({
    CHAMP_LIEU_NAISSANCE, CHAMP_TYPE_PIECE,
    CHAMP_NUM_PIECE, CHAMP_NATIONALITE,
})

# L'acte d'état civil alimente la SITUATION FAMILIALE du bilan. Deux cases
# seulement, et ce sont celles du Select de la fiche : la date et le lieu du
# mariage restent de l'information, le front n'a pas de case pour eux et on
# n'en crée pas (le front fait cahier des charges).
CIBLES_LIVRET_FAMILLE = frozenset({"regimeMatrimonial", "situationMatrimoniale"})

CIBLES_PAR_TYPE: dict[str, frozenset[str]] = {
    "piece_identite": frozenset(CHAMPS_CIBLES | CIBLES_ETAT_CIVIL),
    "justificatif_domicile": frozenset(CHAMPS_CIBLES),
    "avis_imposition": CIBLES_AVIS,
    "bulletin_salaire": CIBLES_BULLETIN,
    "taxe_fonciere": CIBLES_TAXE_FONCIERE,
    "kbis": CIBLES_KBIS,
    "livret_famille": CIBLES_LIVRET_FAMILLE,
    "statuts_sci": CIBLES_STATUTS,
    "bilan_tns": CIBLES_LIASSE_TNS,
}

TYPES_VERS_LE_BILAN = frozenset(
    {
        "avis_imposition", "bulletin_salaire", "taxe_fonciere", "kbis",
        # Les statuts et la liasse alimentent le patrimoine PROFESSIONNEL,
        # qui est du bilan. Leurs champs cibles sont de toute façon
        # recomposés en UNE ligne de société par le routeur avant d'y
        # arriver : `vise_le_bilan` ne tranche que pour ce qui resterait.
        "statuts_sci", "bilan_tns",
        # Tout ce qu'un acte d'état civil apporte est de la situation
        # familiale, donc du bilan : aucune colonne de `personne` ne porte
        # le régime matrimonial.
        "livret_famille",
    }
)


def vise_le_bilan(type_piece: str, champ: str) -> bool:
    """L'acceptation de ce champ écrit-elle dans le BILAN, ou sur `personne` ?

    Le TYPE de la pièce tranche d'abord : `ville` est une
    colonne de `personne` pour un justificatif de domicile et une clé de
    `FicheData` pour un avis d'imposition, le nom du champ seul ne dirait
    pas où poser la valeur.

    Un champ en dot-path échappe à cette règle et vise le bilan quel que
    soit le type : il NOMME son chemin dans `FicheData`, il n'y
    a rien à deviner. C'est ce qui laisse une pièce d'identité poser son
    état civil dans les colonnes de `personne` et ses autres prénoms au
    bilan, sans faire de ce type un type « du bilan », qu'il n'est pas.
    """
    return type_piece in TYPES_VERS_LE_BILAN or "." in champ


# Types dont une RÈGLE déterministe tente la lecture AVANT tout appel au
# fournisseur (`services/lecture_pieces/`) : le déterministe d'abord, l'API
# seulement s'il ne conclut pas. Sur un banc de 39 documents, la règle seule
# en lit 21 sans aucune IA.
TYPES_LUS_PAR_LA_REGLE = frozenset(
    {
        "avis_imposition",
        "bulletin_salaire",
        "taxe_fonciere",
        "kbis",
        # La pièce d'identité : sa BANDE se lit en local, vérifiée par ses
        # clés de contrôle, et rend à elle seule le numéro, le type et la
        # nationalité. Sans elle ici, une CNI déposée sans clé Mistral
        # rendrait 409 alors que son numéro est lisible sans qu'un octet
        # sorte (sa cascade commence par le modèle pour le lieu de
        # naissance, que la bande ne porte pas). L'ordre de la cascade ne change pas quand la
        # clé est là, cf. `_analyser_piece_identite`.
        "piece_identite",
        # Le justificatif de domicile, pour le même motif : son adresse, sa
        # ville et son code postal se lisent sur la couche texte, sans qu'un
        # octet sorte. Sans lui ici, un dépôt sans clé Mistral ne
        # proposerait RIEN sur une pièce dont tout est lisible.
        "justificatif_domicile",
        # L'acte d'état civil : son régime se lit derrière un
        # libellé imprimé, en local.
        "livret_famille",
        # Les statuts et la liasse : les tournures d'un acte
        # notarié et les rubriques d'un bilan sont aussi figées que les
        # libellés d'un formulaire.
        "statuts_sci",
        "bilan_tns",
    }
)


# Les champs que la BANDE vérifie par ses clés de contrôle (`_champs_de_la_mrz`),
# une fois traduits vers leur case. Ce ne sont pas des lectures d'IA : une clé de contrôle
# fausse ne rend rien plutôt qu'une valeur approchée. C'est ce qui autorise leur écriture
# directe dans une case VIDE ; une case déjà remplie reste une proposition à trancher.
CHAMPS_VERIFIES_PAR_LA_BANDE = frozenset(
    {CHAMP_NUM_PIECE, CHAMP_TYPE_PIECE, CHAMP_NATIONALITE}
)


# Champ EXTRAIT -> champ VISÉ, pour les types dont l'extraction ne parle
# pas déjà le vocabulaire de `FicheData` (l'avis, lui, traduit chez lui).
# Un champ absent de la table reste proposé sous son nom métier : c'est de
# l'information pour le conseiller, elle n'écrit rien.
_TRADUCTIONS: dict[str, dict[str, str]] = {
    "piece_identite": {
        "lieu_naissance": CHAMP_LIEU_NAISSANCE,
        "numero_document": CHAMP_NUM_PIECE,
        "nationalite": CHAMP_NATIONALITE,
        "type_document": CHAMP_TYPE_PIECE,
    },
    "bulletin_salaire": {
        "employeur": "personne1.employeur",
        "emploi": "personne1.profession",
        # Le CUMUL annuel, jamais le net du mois : c'est la raison pour
        # laquelle le portail réclame le bulletin de décembre.
        "net_imposable_cumul_annuel": "personne1.revenuAnnuel",
    },
    "taxe_fonciere": {
        "montant_total": "taxeFonciere",
    },
    "kbis": {
        "denomination": "nomSociete",
        "forme_juridique": "formeSociete",
        # Lue par `lecture_pieces/kbis.py` ; la case existe à l'écran.
        "activite": "activiteSociete",
    },
}


def _traduire(type_piece: str, champs: dict[str, str]) -> dict[str, str]:
    table = _TRADUCTIONS.get(type_piece)
    if not table:
        return champs
    return {table.get(nom, nom): valeur for nom, valeur in champs.items()}


# Le champ du bulletin qui ne vise le revenu annuel qu'au bulletin de
# décembre. Ailleurs, il porte un cumul PARTIEL.
CHAMP_CUMUL_PARTIEL = "net_imposable_cumul_a_la_periode"


def _ajuster(type_piece: str, champs: dict[str, str]) -> dict[str, str]:
    """Ce qu'un champ extrait ne peut pas dire tout seul.

    **Le cumul d'un bulletin n'est ANNUEL qu'au bulletin de décembre** (c'est la raison pour
    laquelle le portail réclame le bulletin de décembre). Sans ce contrôle, un bulletin de
    juin proposait 26 200 EUR de revenu annuel à un salarié qui en gagne 52 400. Le
    conseiller n'a aucun moyen de voir l'erreur sur la fiche, et ce chiffre commande la
    capacité d'épargne et le taux d'endettement.

    Hors décembre - et hors période lue, car ne pas savoir n'est pas savoir
    que oui - le cumul reste proposé sous son propre nom, en information. Il
    n'écrit rien, le conseiller le lit et tranche.
    """
    if type_piece != "bulletin_salaire":
        return champs
    if (champs.get("periode") or "").strip().endswith("-12"):
        return champs
    cumul = champs.pop("net_imposable_cumul_annuel", None)
    if cumul:
        champs[CHAMP_CUMUL_PARTIEL] = cumul
    return champs


def _etat_civil_decoupe(champs: dict[str, str]) -> dict[str, str]:
    """L'état civil d'une pièce d'identité, rangé comme la fiche l'attend
    (voir `lecture_pieces/etat_civil`).

    Ici et pas à l'acceptation : la gate veut que le conseiller
    lise EXACTEMENT ce qui sera écrit. Une découpe faite après son clic se
    ferait dans son dos.

    LE DÉCOUPAGE RESTE, LA PROPOSITION PART (aucun partenaire n'exige les deuxième et
    troisième prénoms). Les prénoms suivants sont toujours SÉPARÉS du prénom d'usage - sans
    quoi « Jean Pierre Marie » atterrirait entier dans la case prénom - mais ils ne sont plus
    proposés nulle part : la case qui les recevait n'existe plus.
    """
    resultat = dict(champs)
    nom = casse_nom_propre(champs.get("nom"))
    if nom:
        resultat["nom"] = nom
    usage, _autres = decouper_prenoms(champs.get("prenom"))
    if usage:
        resultat["prenom"] = usage
    return resultat


def analyser_piece(contenu: bytes, mime: str, type_piece: str) -> dict[str, str]:
    """Champs d'une pièce, prêts à devenir des propositions. Lève
    `KeyError` sur un type non analysable (gardé au routeur avant
    l'appel), `ErreurMistral` sur une panne."""
    schema = SCHEMAS_PAR_TYPE[type_piece]  # KeyError = type non analysable
    # Un seul point de sortie traduit, quel que soit le chemin : la règle
    # et l'IA rendent les mêmes clés, elles doivent viser les mêmes champs.
    # L'avis traduit chez lui (ses cibles demandent un traitement), il n'a
    # pas d'entrée dans `_TRADUCTIONS` : la traduction y est neutre.
    if type_piece == "avis_imposition":
        champs = _analyser_avis_imposition(contenu, mime)
    elif type_piece == "piece_identite":
        champs = _analyser_piece_identite(contenu, mime, schema)
    elif type_piece == "justificatif_domicile":
        champs = _analyser_justificatif(contenu, mime, schema)
    elif type_piece == "livret_famille":
        champs = _analyser_livret_famille(contenu, mime, schema)
    elif type_piece == "statuts_sci":
        champs = _analyser_par_traduction(
            contenu, mime, schema, lire_statuts, propositions_statuts
        )
    elif type_piece == "bilan_tns":
        champs = _analyser_par_traduction(
            contenu, mime, schema, lire_liasse_tns, propositions_liasse_tns
        )
    elif type_piece in TYPES_LUS_PAR_LA_REGLE:
        champs = _analyser_par_la_regle(contenu, mime, type_piece, schema)
    else:
        client = ClientMistral()
        texte = client.ocr(contenu, mime)
        champs = {
            nom: valeur.strip()
            for nom, valeur in _extraire_ancre(client, texte, schema).items()
            if isinstance(valeur, str) and valeur.strip()
        }
    champs = _traduire(type_piece, _ajuster(type_piece, champs))
    if type_piece == "piece_identite":
        champs = _etat_civil_decoupe(champs)
    return champs


def champs_de_la_bande(contenu: bytes, mime: str) -> dict[str, str]:
    """Ce que la BANDE de lecture automatique rend, et rien d'autre.

    Publique pour une raison précise : c'est la
    seule façon de savoir si une valeur d'état civil est VÉRIFIÉE.

    L'écriture d'office se décidait sur le NOM du champ
    (`CHAMPS_VERIFIES_PAR_LA_BANDE`). Or ces trois champs-là se remplissent
    par deux chemins : la bande, dont les clés de contrôle sont vérifiées, et
    le modèle, qui lit la zone imprimée et peut se tromper. Sur une pièce
    dont la bande ne décode pas - une photo de travers, un spécimen dont la
    bande est fabriquée - c'est la lecture du MODÈLE qui s'écrivait seule
    sur la fiche, sans clic. Exactement ce que la gate existe pour empêcher.

    Le nom du champ dit désormais ce qui a le DROIT de s'écrire d'office,
    cette fonction dit ce qui l'a MÉRITÉ ce jour-là. Les deux doivent
    répondre oui.

    Dict vide quand la bande ne se lit pas : aucune valeur n'est alors
    verifiée, et tout repasse par la gate.
    """
    if mime != "application/pdf":
        # La bande ne se lit que sur une couche texte. Sur une photo, l'OCR
        # peut la restituer, mais elle a alors traversé un modèle : ce n'est
        # plus une lecture vérifiée.
        return {}
    return _traduire("piece_identite", _champs_de_la_mrz(extraire_texte_pdf(contenu)))


def analyser_sans_reseau(
    contenu: bytes, mime: str, type_piece: str
) -> dict[str, str]:
    """Ce que la RÈGLE seule lit, sans qu'un octet sorte du serveur.

    C'est le chemin de l'analyse AU DÉPÔT, des deux côtés : le client qui
    dépose au portail attend la réponse de sa requête, le conseiller qui
    dépose depuis le Drive aussi. Une passe OCR (plusieurs dizaines de
    secondes avec les reprises) n'a pas sa place là ; elle repasse après la
    réponse (`analyser_en_fond`).

    Dict vide quand la règle ne conclut pas, ou que le type n'a pas de
    règle : jamais une exception, jamais un appel. Le dépôt ne doit rien
    savoir de la santé d'un fournisseur.

    **Pourquoi pas `analyser_piece`** : sa cascade repart vers Mistral dès
    que la règle ne conclut pas. Elle ne s'arrête donc que faute de clé ; avec
    une clé posée, un avis d'imposition scanné ferait patienter le client
    devant un aller-retour réseau, ce que l'analyse au dépôt doit éviter.
    """
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    if type_piece == "piece_identite":
        champs = _champs_de_la_mrz(texte)
        # Sans réseau, la bande est la SEULE source : son état civil comble
        # ce que personne d'autre ne lira (cf. `_etat_civil_de_la_bande`).
        for champ, valeur in _etat_civil_de_la_bande(texte).items():
            champs.setdefault(champ, valeur)
        # Le lieu de naissance n'est PAS dans la bande : lui seul se lit
        # sur la zone imprimée.
        lieu = _lieu_naissance_imprime(texte)
        if lieu:
            champs.setdefault("lieu_naissance", lieu)
    elif type_piece == "avis_imposition":
        champs = propositions_avis(lire_avis_imposition(texte))
    elif type_piece == "justificatif_domicile":
        # Son lecteur sert aussi aux verdicts de conformité ; ici, il remplit
        # les cases de la fiche (adresse, ville, code postal).
        champs = propositions_justificatif(lire_justificatif(texte))
    elif type_piece == "livret_famille":
        champs = propositions_livret_famille(lire_livret_famille(texte))
    elif type_piece == "statuts_sci":
        champs = propositions_statuts(lire_statuts(texte))
    elif type_piece == "bilan_tns":
        champs = propositions_liasse_tns(lire_liasse_tns(texte))
    elif type_piece in _LECTEURS:
        champs = _champs_non_vides(_LECTEURS[type_piece](texte))
    else:
        return {}
    if not champs:
        return {}
    champs = _traduire(type_piece, _ajuster(type_piece, champs))
    if type_piece == "piece_identite":
        champs = _etat_civil_decoupe(champs)
    return champs


# Les types dont la lecture rend une LIGNE de tableau et non des champs
# scalaires : quatre relevés qui décrivent chacun un
# contrat de plus du patrimoine financier.
TYPES_VERS_UNE_LIGNE: dict[str, str] = {
    "releve_assurance_vie": CHAMP_PLACEMENTS,
    "releve_scpi": CHAMP_PLACEMENTS,
    "epargne_salariale": CHAMP_PLACEMENTS,
    "releve_retraite": CHAMP_PLACEMENTS,
    # Ces deux-là n'ont demandé aucun lecteur neuf : le relevé de PEA /
    # compte-titres et le relevé de compte de dépôt décrivent eux aussi UNE
    # ligne de patrimoine financier, et le Select du front porte déjà leurs
    # libellés (« PEA », « Compte-titres », « Compte de dépôt / courant »).
    # Le montant pour lequel ils existent (la valorisation du portefeuille,
    # le solde de clôture) se lit derrière un libellé imprimé.
    "releve_compte_titres": CHAMP_PLACEMENTS,
    "releve_bancaire": CHAMP_PLACEMENTS,
    "tableau_amortissement": CHAMP_CREDITS,
}


def lire_ligne_de_tableau(
    contenu: bytes, mime: str, type_piece: str
) -> tuple[str, str, dict] | None:
    """(champ visé, résumé lisible, ligne) pour un type qui alimente un
    tableau du bilan, ou None si la règle ne conclut pas.

    Déterministe SEUL pour l'instant : ces relevés ont des mises en page
    très variées, et une ligne de patrimoine fausse coûte plus cher qu'une
    ligne absente. L'IA les lira quand un schéma par famille aura été posé.
    """
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    champ = TYPES_VERS_UNE_LIGNE[type_piece]
    if champ == CHAMP_CREDITS:
        credit = lire_tableau_amortissement(texte)
        if credit is None:
            return None
        return champ, resume_credit(credit), credit.model_dump()
    ligne = lire_releve_placement(texte)
    if ligne is None:
        return None
    return champ, resume_placement(ligne), ligne.model_dump()


_LECTEURS: dict[str, object] = {
    "bulletin_salaire": lire_bulletin_salaire,
    "taxe_fonciere": lire_taxe_fonciere,
    "kbis": lire_kbis,
}


def _champs_de_la_mrz(texte: str) -> dict[str, str]:
    """Ce que la bande de lecture automatique apporte à l'état civil.

    TROIS champs seulement, et c'est le coeur du choix : ceux que la
    bande VÉRIFIE par ses clés de contrôle et que la lecture de la zone
    imprimée rend mal. Un numéro de pièce est alphanumérique, sans mot pour
    le rattraper : un O lu 0 ou un I lu 1 passe inaperçu jusqu'au jour où
    un document réglementaire porte un numéro faux.

    Elle ne rend PAS le nom ni les prénoms, alors qu'elle les porte : une
    bande TRANSLITTÈRE, « LEFEVRE » n'y dira jamais « Lefèvre ». La zone
    imprimée, elle, a les accents. Les écraser perdrait les accents.

    **Les DATES, elles, y sont**, car le motif de l'exclusion ne les
    concerne pas : une date est faite de chiffres,
    aucune translittération ne l'abîme, et la bande la vérifie par sa propre
    clé de contrôle. Sans elles, un dépôt de CNI sans clé Mistral ne
    proposerait rien de l'état civil (banc de mesure : 4 cases remplies sur
    30). Elles restent des PROPOSITIONS - `CHAMPS_VERIFIES_PAR_LA_BANDE` ne
    les accueille pas, aucune date ne s'écrit sans le clic du CGP.

    Elle ne rend pas non plus le lieu de naissance : la norme ne le prévoit
    pas, il n'est nulle part dans la bande.
    """
    lue = lire_mrz(texte)
    if lue is None:
        return {}
    champs = {
        "numero_document": lue.numero_document,
        "type_document": libelle_type_piece(lue.type_document),
        "nationalite": libelle_nationalite(lue.nationalite),
        "date_naissance": lue.date_naissance,
        "date_expiration": lue.date_expiration,
    }
    return {nom: valeur for nom, valeur in champs.items() if valeur}


# Les libellés imprimés sur une pièce d'identité (CNI, passeport, titre de
# séjour), pour que le moteur d'ancres ne rende jamais le libellé d'à côté.
_LIBELLES_IDENTITE = [
    "nom", "nom d'usage", "prenom(s)", "prenoms", "prenom", "surname",
    "given names", "date de naissance", "date of birth",
    "lieu de naissance", "place of birth", "ne(e) le", "sexe", "taille",
    "nationalite", "no du titre", "no du passeport", "passport no",
    "n. du document", "numero du document", "categorie", "autorite",
    "authority", "delivree le", "delivre le", "date de delivrance",
    "expire le", "date d'expiration",
]

# La ligne de naissance d'une CNI : « Né(e) le 30.03.1990 ». Le lieu est la
# ligne en « à » qui la SUIT (« à BORDEAUX (33) ») - c'est la mise en page
# de la carte, le libellé « Lieu de naissance » n'y est pas imprimé.
_NE_LE = re.compile(r"^ne\(?e?\)?\s+le\b")
_A_VILLE = re.compile(r"^\s*[aà]\s+(\S.*)$", re.IGNORECASE)


def _lieu_naissance_imprime(texte: str) -> str | None:
    """Le lieu de naissance lu sur la ZONE IMPRIMÉE, en local.

    C'est le seul champ d'état civil que la bande ne portera jamais (la
    norme ne le prévoit pas) : sans clé Mistral, il restait vide sur toute
    pièce déposée alors que la carte l'imprime derrière un libellé. Le département ou le pays entre
    parenthèses appartient au libellé du lieu, pas à la case de la fiche
    (« LYON (69) », « PORTO (Portugal) »).

    Proposition seulement, comme tout ce qui ne vient pas de la bande :
    rien ne s'écrit sans le clic du conseiller.
    """
    # L'ancre BILINGUE d'abord : sur « Lieu de naissance / Place of
    # birth », l'ancre courte laisserait le séparateur « / » en guise de
    # valeur - le moteur écarte l'ancre courte quand une plus longue
    # commence au même endroit, c'est son mécanisme prévu pour cela.
    valeur = valeur_apres_ancre(
        texte,
        ["lieu de naissance / place of birth", "lieu de naissance"],
        libelles=_LIBELLES_IDENTITE,
    )
    if valeur and valeur.lstrip().startswith("/"):
        # Un lieu ne commence jamais par « / » : c'est la suite d'un
        # libellé bilingue que la mise en page a coupé en deux lignes
        # (« LIEU DE NAISSANCE / PLACE OF » puis « BIRTH », couche texte
        # d'un passeport en colonnes). On ne conclut pas : l'abstention
        # est saine, une valeur approchée ne l'est pas.
        valeur = None
    if not valeur:
        lignes = texte.splitlines()
        for i, ligne in enumerate(lignes):
            if not _NE_LE.match(sans_accents(ligne).strip()):
                continue
            for suivante in lignes[i + 1: i + 3]:
                trouve = _A_VILLE.match(suivante)
                if trouve:
                    valeur = trouve.group(1)
                    break
            break
    if not valeur:
        return None
    valeur = _PARENTHESE.sub("", valeur).strip(" ,;-")
    return casse_nom_propre(valeur)


def _etat_civil_de_la_bande(texte: str) -> dict[str, str]:
    """Le nom et les prénoms que porte la bande, POUR COMBLER seulement.

    Ils sont volontairement absents de `_champs_de_la_mrz` : la bande
    TRANSLITTÈRE, et sa lecture ne doit jamais écraser celle de la zone
    imprimée, qui a les accents. Mais quand rien d'autre n'a lu la pièce -
    c'est le cas de TOUT dépôt sans clé Mistral, donc le cas courant
    aujourd'hui - une CNI ne proposait ni nom ni prénom, et le conseiller
    les ressaisissait sous ses yeux depuis un document parfaitement lu
    (banc de mesure : 6 cases remplies sur 30).

    Ces deux champs restent des PROPOSITIONS : ils ne sont pas dans
    `CHAMPS_VERIFIES_PAR_LA_BANDE`, donc rien ne s'écrit sans le clic du
    conseiller, qui voit la valeur avant de la valider. `_etat_civil_decoupe`
    leur rend ensuite la casse d'un nom propre (« MERCIER » -> « Mercier »)
    et ne garde que le prénom d'usage.
    """
    lue = lire_mrz(texte)
    if lue is None:
        return {}
    champs = {"nom": lue.nom, "prenom": lue.prenoms}
    return {nom: valeur for nom, valeur in champs.items() if valeur}


def _analyser_piece_identite(
    contenu: bytes, mime: str, schema: type[BaseModel]
) -> dict[str, str]:
    """La zone imprimée par le modèle, la bande par-dessus.

    L'ordre est l'inverse des autres types (la règle d'abord et l'IA
    seulement si elle n'a pas conclu), et c'est voulu : ici la règle ne
    PEUT PAS conclure sur tout. Le lieu de naissance n'est pas dans la
    bande. S'arrêter à une bande qui « conclut » perdrait ce champ
    sur toute pièce dont la bande se lit.

    La bande passe donc en second mais gagne sur ses trois champs vérifiés
    (cf. `_champs_de_la_mrz`).

    **Sans clé, la bande seule** : elle ne demande ni réseau
    ni clé, et rend déjà le numéro de pièce, son type et la nationalité.
    Lever ici parce que Mistral n'est pas configuré, c'était refuser une
    lecture qui n'a jamais eu besoin de lui (même correction que pour l'avis
    d'imposition). On ne lève que
    si la bande elle-même ne conclut pas.
    """
    texte_local = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    if not configure():
        bande = _champs_de_la_mrz(texte_local)
        if bande:
            return bande
        raise OcrNonConfigure(
            "La bande de lecture de cette pièce ne se lit pas : son analyse "
            "demande l'OCR, qui n'est pas configuré (clé Mistral absente)."
        )

    client = ClientMistral()
    texte = client.ocr(contenu, mime)
    champs = {
        nom: valeur.strip()
        for nom, valeur in _extraire_ancre(client, texte, schema).items()
        if isinstance(valeur, str) and valeur.strip()
    }
    # Le type lu sur la zone imprimée est un TITRE de document : il se ramène
    # au vocabulaire de la fiche, ou ne se propose pas.
    titre = normaliser_type_piece(champs.get("type_document"))
    if titre:
        champs["type_document"] = titre
    else:
        champs.pop("type_document", None)
    # La couche texte d'abord quand il y en a une : un PDF natif porte sa
    # bande intacte, là où l'OCR d'une photo peut l'abîmer.
    source_bande = texte_local if _champs_de_la_mrz(texte_local) else texte
    champs.update(_champs_de_la_mrz(source_bande))
    # Le nom et les prénoms de la bande ne COMBLENT que les trous : la zone
    # imprimée, elle, a les accents (« Lefèvre »), la bande translittère
    # (« LEFEVRE »). Écraser la lecture du modèle perdrait les
    # accents ; ne rien mettre quand le modèle n'a rien rendu ferait
    # ressaisir. `setdefault` est exactement la frontière entre les deux.
    for champ, valeur in _etat_civil_de_la_bande(source_bande).items():
        champs.setdefault(champ, valeur)
    return champs


def _analyser_justificatif(
    contenu: bytes, mime: str, schema: type[BaseModel]
) -> dict[str, str]:
    """La cascade du justificatif de domicile : la RÈGLE d'abord.

    Il ne peut pas passer par `_analyser_par_la_regle` : son lecteur rend
    une dataclass et non un schéma pydantic, et ses noms de champs se
    traduisent (`propositions_justificatif`). La doctrine, elle, est la
    même que partout - couche texte lue en local, OCR seulement si elle ne
    conclut pas, et la règle relit le markdown de l'OCR AVANT le modèle.

    Ce que ça change : une facture ou une quittance téléchargée chez son
    fournisseur - le cas courant - se lit sans qu'un octet sorte du
    serveur, et sans clé il propose quand même.
    """
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    champs = propositions_justificatif(lire_justificatif(texte))
    if champs:
        return champs

    if not configure():
        raise OcrNonConfigure(
            "Ce document n'a pas de couche texte lisible : son analyse "
            "demande l'OCR, qui n'est pas configuré (clé Mistral absente)."
        )

    client = ClientMistral()
    texte_ocr = client.ocr(contenu, mime)
    champs = propositions_justificatif(lire_justificatif(texte_ocr))
    lu_par_ia = schema.model_validate(_extraire_ancre(client, texte_ocr, schema))
    for champ, valeur in _champs_non_vides(lu_par_ia).items():
        champs.setdefault(champ, valeur)
    return champs


def _analyser_livret_famille(
    contenu: bytes, mime: str, schema: type[BaseModel]
) -> dict[str, str]:
    """La cascade de l'acte d'état civil : la RÈGLE d'abord.

    Même forme que le justificatif, et pour la même raison : le lecteur rend
    une dataclass et ses noms se traduisent vers les clés de `FicheData`.

    L'IA ne complète QUE ce que la règle n'a pas lu, et son schéma contraint
    le régime aux quatre valeurs du Select. Un régime hors liste s'afficherait
    vide sur la fiche : le conseiller croirait avoir saisi.
    """
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    champs = propositions_livret_famille(lire_livret_famille(texte))
    if champs:
        return champs

    if not configure():
        raise OcrNonConfigure(
            "Cet acte n'a pas de couche texte lisible : son analyse demande "
            "l'OCR, qui n'est pas configuré (clé Mistral absente)."
        )

    client = ClientMistral()
    texte_ocr = client.ocr(contenu, mime)
    champs = propositions_livret_famille(lire_livret_famille(texte_ocr))
    lu_par_ia = schema.model_validate(_extraire_ancre(client, texte_ocr, schema))
    # Le régime rendu par le modèle repasse par la règle de normalisation :
    # sans elle, une formulation libre (« communauté légale ») atteindrait le
    # Select, qui l'afficherait vide.
    depuis_ia = propositions_livret_famille(
        lire_livret_famille(
            "\n".join(
                f"{libelle} {valeur}"
                for libelle, valeur in (
                    ("Acte de mariage", ""),
                    ("Regime matrimonial", lu_par_ia.regime_matrimonial or ""),
                    ("Date du mariage", lu_par_ia.date_mariage or ""),
                    ("Lieu du mariage", lu_par_ia.lieu_mariage or ""),
                )
            )
        )
    )
    for champ, valeur in depuis_ia.items():
        champs.setdefault(champ, valeur)
    return champs


def _analyser_par_traduction(
    contenu: bytes,
    mime: str,
    schema: type[BaseModel],
    lecteur,
    traduire,
) -> dict[str, str]:
    """La cascade des lecteurs qui rendent une dataclass et TRADUISENT.

    Des types la partagent (statuts, liasse fiscale ; le justificatif et l'acte d'état civil
    ont chacun la leur, avec leurs commentaires propres). Ils
    ne peuvent pas passer par `_analyser_par_la_regle`, qui suppose un schéma pydantic dont
    les noms de champs sont déjà ceux des propositions.

    La doctrine ne change pas d'un iota : couche texte lue en local, OCR
    seulement si elle ne conclut pas, la règle relit le markdown de l'OCR
    AVANT le modèle, et le modèle ne comble que les trous.
    """
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    champs = traduire(lecteur(texte))
    if champs:
        return champs

    if not configure():
        raise OcrNonConfigure(
            "Ce document n'a pas de couche texte lisible : son analyse "
            "demande l'OCR, qui n'est pas configuré (clé Mistral absente)."
        )

    client = ClientMistral()
    texte_ocr = client.ocr(contenu, mime)
    champs = traduire(lecteur(texte_ocr))
    lu_par_ia = schema.model_validate(_extraire_ancre(client, texte_ocr, schema))
    for champ, valeur in _champs_non_vides(lu_par_ia).items():
        champs.setdefault(champ, valeur)
    return champs


def _analyser_par_la_regle(
    contenu: bytes, mime: str, type_piece: str, schema: type[BaseModel]
) -> dict[str, str]:
    """Cascade générique : la RÈGLE d'abord, l'IA seulement après.

    Même doctrine que l'avis, appliquée à tous les types qui
    ont un lecteur :

    1. Couche texte du PDF, lue par la règle, EN LOCAL. Elle conclut : on
       s'arrête là. Aucun octet ne sort, aucun appel n'est facturé.
    2. Elle ne conclut pas (scan, photo, mise en page inconnue) : l'OCR
       rend le markdown, et **la règle le relit d'abord**. Sur un chiffre,
       une regex ancrée sur un libellé imprimé bat un modèle qui recopie.
    3. L'IA COMPLÈTE ce qui manque encore, elle n'écrase jamais ce que la
       règle a lu.
    """
    lecteur = _LECTEURS[type_piece]
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    lu = lecteur(texte)
    if lu is not None:
        return _champs_non_vides(lu)

    if not configure():
        raise OcrNonConfigure(
            "Ce document n'a pas de couche texte lisible : son analyse "
            "demande l'OCR, qui n'est pas configuré (clé Mistral absente)."
        )

    client = ClientMistral()
    texte_ocr = client.ocr(contenu, mime)
    champs = _champs_non_vides(lecteur(texte_ocr))
    lu_par_ia = schema.model_validate(_extraire_ancre(client, texte_ocr, schema))
    for champ, valeur in _champs_non_vides(lu_par_ia).items():
        champs.setdefault(champ, valeur)
    return champs


def _champs_non_vides(lu: BaseModel | None) -> dict[str, str]:
    """Les champs renseignés d'une lecture, en texte. Un champ nul n'a pas
    été lu : il ne se propose pas."""
    if lu is None:
        return {}
    return {
        nom: valeur.strip()
        for nom, valeur in lu.model_dump().items()
        if isinstance(valeur, str) and valeur.strip()
    }


def _analyser_avis_imposition(contenu: bytes, mime: str) -> dict[str, str]:
    """La cascade de l'avis : la RÈGLE d'abord, l'IA seulement après.

    1. Couche texte du PDF (pdfplumber, local) lue par la règle. Elle
       conclut : on s'arrête là. **Aucun octet ne sort du serveur, aucun
       appel n'est facturé.** Un avis natif d'impots.gouv.fr - le cas
       courant, c'est le fichier que le client télécharge - passe par ici.
    2. Elle ne conclut pas (PDF scanné sans couche texte, photo de l'avis,
       pièce qui n'est pas un avis) : l'OCR Mistral rend le markdown, et
       la règle le relit d'abord. Elle lit les tableaux markdown, et sur
       un chiffre elle est plus sûre qu'un modèle.
    3. L'IA COMPLÈTE ce qui manque encore, elle n'écrase jamais ce que la
       règle a lu : entre une regex ancrée sur un libellé et un modèle qui
       recopie, c'est la regex qui a raison.
    """
    texte = extraire_texte_pdf(contenu) if mime == "application/pdf" else ""
    avis = lire_avis_imposition(texte)
    if avis is not None:
        return propositions_avis(avis)
    # Une déclaration non liquidée n'est pas un avis : rien ne
    # s'y lit comme tel, ni par la règle ni par un OCR payant suivi du modèle.
    if est_declaration_non_liquidee(texte):
        return {}

    # Sans clé, la cascade s'arrête ICI et n'envoie rien. Le
    # routeur laisse passer ce type sans clé parce que l'étape 1 est locale ;
    # si elle ne conclut pas, poursuivre construirait un client porteur d'un
    # `Bearer None` et **enverrait quand même la pièce du client** à Mistral
    # pour se faire refuser en 401. La donnée serait sortie, ce que le
    # préalable RGPD interdit précisément (plan Scale + DPA + ZDR).
    if not configure():
        raise OcrNonConfigure(
            "Cet avis n'a pas de couche texte lisible : son analyse demande "
            "l'OCR, qui n'est pas configuré (clé Mistral absente)."
        )

    client = ClientMistral()
    texte_ocr = client.ocr(contenu, mime)
    if est_declaration_non_liquidee(texte_ocr):
        return {}
    lu_par_regle = lire_avis_imposition(texte_ocr)
    lu_par_ia = ChampsAvis.model_validate(_extraire_ancre(client, texte_ocr, ChampsAvis))
    # Le plafond du modèle confronté au tableau DGFiP, puis l'avis fusionné
    # confronté à lui-même : une rubrique lue sur la ligne d'une autre tombe.
    corriges = corriger_plafonds_du_modele(lu_par_ia, texte_ocr)
    avis = _fusion_regle_puis_modele(lu_par_regle, lu_par_ia)
    corriges += ecarter_les_rubriques_confondues(avis, texte_ocr)
    # Une TMI que le texte n'imprime pas n'a pas été lue.
    corriges += ecarter_la_tmi_non_imprimee(avis, texte_ocr)
    if corriges:
        # Les noms des champs, jamais leurs valeurs (donnée client).
        journaliser_evenement("lecture_avis_corrigee", champs=sorted(set(corriges)))
    return propositions_avis(avis)


def _fusion_regle_puis_modele(regle: ChampsAvis | None, ia: ChampsAvis) -> ChampsAvis:
    """L'avis de la règle, dont chaque champ vide est comblé par le modèle :
    la règle gagne champ par champ, le modèle ne comble que les trous.
    Les déclarants se fusionnent eux aussi champ par champ.

    La fusion se fait sur l'AVIS, plus sur les propositions : c'est l'avis
    entier que `ecarter_les_rubriques_confondues` confronte à lui-même."""
    if regle is None:
        return ia
    def combler(par_regle: dict, par_ia: dict) -> dict:
        fusion = {}
        for nom in par_regle.keys() | par_ia.keys():
            valeur, autre = par_regle.get(nom), par_ia.get(nom)
            if isinstance(valeur, dict) or isinstance(autre, dict):
                fusion[nom] = combler(valeur or {}, autre or {})
            else:
                fusion[nom] = valeur if valeur not in (None, "") else autre
        return fusion

    return ChampsAvis.model_validate(combler(regle.model_dump(), ia.model_dump()))


def _extraire_ancre(client: "ClientMistral", texte: str, schema: type[BaseModel]) -> dict:
    """La lecture du MODÈLE, ancrée au texte qu'il a lu.

    Un montant ou une date que ce texte ne porte pas est retiré : une case
    vide se voit et se saisit, une valeur inventée ne se voit pas. Chaque
    refus part au journal structuré avec le schéma, le champ et le motif,
    jamais la valeur (donnée client). Le texte comparé est celui que le
    modèle a reçu, borné comme dans `ClientMistral.extraire`.

    Ne touche ni aux noms, ni aux adresses, ni aux identifiants : la règle
    est dans `lecture_pieces.ancrage`. La bande MRZ, appliquée APRÈS par
    `_analyser_piece_identite`, garde sa primauté.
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
