"""La fabrique du client des étages de lecture : Mistral seul.

Tout passe par Mistral, au point d'accès européen : une seule facture, une
seule doctrine de souveraineté. Un étage (ici, le rangement du dépôt groupé)
garde une forme d'appel en messages (`messages.create(...)`, réponse en blocs
`content`, `stop_reason`) : la fabrique la traduit vers
`/v1/chat/completions`, sans état.

Traduction :
- un bloc `document` (PDF en base64) passe d'abord par l'OCR de Mistral
  (`/v1/ocr`, mémoire des lectures comprise), son texte entre dans la consigne ;
- `output_config.format.json_schema` devient `json_object` avec le schéma dans
  la consigne, jamais le mode strict (il corrompt parfois les clés), un schéma
  recopié autour des valeurs se déballe, et la réponse se CONFORME au schéma
  (`conformer`) : `json_object` ne garantit pas la forme (un nombre là où une
  chaîne est attendue ferait un 500, une chaîne seule là où une liste l'est se
  lirait lettre par lettre, « false » vaudrait vrai) ;
- le texte d'un document lu se borne (`LIMITE_TEXTE_DOCUMENT`) ;
- `finish_reason` `stop` devient `end_turn`, toute autre fin `max_tokens` :
  une réponse qui ne s'est pas finie normalement ne se garde pas.

Le plafond du jour, le journal du coût et les reprises se posent au point
d'envoi de Mistral (`mistral_ocr.ClientMistral._envoyer`). Chaque étage garde
son `_client()`, que ses tests doublent : il appelle cette fabrique.
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from types import SimpleNamespace

from app.services.ia import json_lu, memoire

# Une réponse coupée ne se garde pas : la redemander peut aboutir.
_ARRETS_GARDES = frozenset({"end_turn"})
# Le texte OCR d'un document servi au modèle, en caractères : une notice de
# deux cents pages ne part pas entière (même borne d'esprit que
# `mistral_ocr._LIMITE_TEXTE_EXTRACTION`, doublée pour un long document).
LIMITE_TEXTE_DOCUMENT = 60_000


# LES APPELS D'UNE REQUÊTE QUE L'UTILISATEUR ATTEND SONT BORNÉS. Sans borne, le client
# rejoue plusieurs fois avec un délai de deux minutes : une panne du modèle gèlerait la
# requête. Dans le bloc, chaque envoi de `ClientMistral._envoyer` (fabrique
# comprise, elle y passe) fait UNE tentative, au délai min(par appel, reste de l'échéance) ;
# l'échéance passée, aucun appel ne part (`ErreurMistral`, une panne pour l'appelant).
_ECHEANCE: ContextVar[tuple[float, float] | None] = ContextVar("echeance_des_appels", default=None)
# Sous une seconde, aucune lecture n'aboutit : l'appel ne part pas.
_RESTE_MINIMAL_S = 1.0

# Les budgets (total, par appel), en secondes, des requêtes qui attendent le modèle.
# LA SECONDE DEMANDE PARTAGE LE BUDGET TOTAL : elle
# n'a pas d'enveloppe propre, elle part au délai min(par appel, reste de l'échéance), et
# ne part pas du tout quand le reste est sous `_RESTE_MINIMAL_S` (`ErreurMistral`, une
# panne pour l'appelant, rejouable).
# Lecture d'une pièce : un OCR, une extraction, une seconde demande au plus. 120 s par
# appel, le délai qu'avait chaque essai avant le bornage : l'OCR d'un PDF de 50 pages
# (plafond de `lecture_pieces`) ne doit pas tomber là où il passait. Un OCR qui prend ses
# 120 s laisse 30 s à l'extraction et à sa seconde demande ensemble ; une extraction qui
# en prend 29 ne laisse plus de quoi redemander, et la lecture échoue au lieu de geler la
# requête. Accepté : le cas cumule le PDF le plus long et une sortie à redemander.
BUDGET_LECTURE_DE_PIECE = (150.0, 120.0)
# OCR d'un fichier du dépôt groupé de la conformité : sa panne n'arrête pas le dépôt.
BUDGET_OCR_DE_RANGEMENT = (60.0, 45.0)
# Transcription d'un enregistrement de rendez-vous (25 Mo au plus, `analyse_rdv`) : un
# seul appel, long, que rejouer ferait repayer en entier. 120 s par essai coupaient déjà
# un enregistrement long, et le relançaient jusqu'à huit fois ; 300 s, une fois.
BUDGET_TRANSCRIPTION_AUDIO = (300.0, 300.0)


@contextmanager
def appels_bornes(total_s: float, par_appel_s: float) -> Iterator[None]:
    """Dans ce bloc, les appels au modèle tiennent tous dans `total_s` secondes, une
    tentative chacun, `par_appel_s` au plus."""
    jeton = _ECHEANCE.set((time.monotonic() + total_s, par_appel_s))
    try:
        yield
    finally:
        _ECHEANCE.reset(jeton)


def delai_borne() -> float | None:
    """Le délai de l'appel qui part dans `appels_bornes`, None hors du bloc (le client le
    borne encore par son propre délai). Lève `ErreurMistral` quand l'échéance est passée."""
    borne = _ECHEANCE.get()
    if borne is None:
        return None
    echeance, par_appel = borne
    reste = echeance - time.monotonic()
    if reste < _RESTE_MINIMAL_S:
        from app.services.mistral_ocr import ErreurMistral

        raise ErreurMistral("le temps accordé aux appels du modèle est écoulé")
    return min(par_appel, reste)


def _texte_du_contenu(client, contenu) -> tuple[str, int, int]:
    """(texte servi au modèle, documents lus, documents muets). Un document muet n'a rendu
    à l'OCR que des images et des adresses web (`mistral_ocr.texte_utile`)."""
    from app.services.mistral_ocr import texte_utile

    if isinstance(contenu, str):
        return contenu, 0, 0
    morceaux: list[str] = []
    documents = muets = 0
    for bloc in contenu or []:
        if bloc.get("type") == "text":
            morceaux.append(bloc.get("text", ""))
        elif bloc.get("type") == "document":
            source = bloc.get("source") or {}
            octets = base64.b64decode(source.get("data", ""))
            texte = client.ocr(octets, source.get("media_type", "application/pdf"))
            documents += 1
            muets += not texte_utile(texte)
            texte = texte[:LIMITE_TEXTE_DOCUMENT]
            morceaux.append(f"--- DOCUMENT ---\n{texte}\n--- FIN DU DOCUMENT ---")
    return "\n\n".join(morceaux), documents, muets


def _types(schema: dict) -> list[str]:
    brut = schema.get("type")
    return [brut] if isinstance(brut, str) else list(brut or [])


def conformer(valeur: object, schema: object) -> object:
    """La valeur ramenée au schéma JSON : ce qui ne s'y ramène pas vaut `None`
    (un objet perd ses clés illisibles, une liste ses éléments illisibles).
    Une chaîne seule là où une liste est attendue devient une liste d'un
    élément ; un nombre là où une chaîne l'est, sa chaîne ; « true » et
    « false » des booléens ; une valeur hors énumération, `None`."""
    if not isinstance(schema, dict):
        return valeur
    if valeur is None:
        return None
    if "anyOf" in schema:
        for alternative in schema["anyOf"]:
            if isinstance(alternative, dict) and _types(alternative) == ["null"]:
                continue
            rendu = conformer(valeur, alternative)
            if rendu is not None:
                return rendu
        return None
    types = _types(schema)
    if "enum" in schema:
        return valeur if valeur in schema["enum"] else None
    if "object" in types or "properties" in schema:
        if not isinstance(valeur, dict):
            return None
        proprietes = schema.get("properties") or {}
        return {
            cle: conformer(sous, proprietes[cle]) if cle in proprietes else sous
            for cle, sous in valeur.items()
        }
    if "array" in types:
        elements = valeur if isinstance(valeur, list) else [valeur]
        rendus = [conformer(e, schema.get("items")) for e in elements]
        return [r for r in rendus if r is not None]
    if isinstance(valeur, bool):
        return valeur if "boolean" in types or not types else None
    if isinstance(valeur, (int, float)):
        if "number" in types or "integer" in types or not types:
            return valeur
        return str(valeur) if "string" in types else None
    if isinstance(valeur, str):
        if "string" in types or not types:
            return valeur
        if "boolean" in types and valeur.strip().lower() in ("true", "false"):
            return valeur.strip().lower() == "true"
        if "number" in types or "integer" in types:
            try:
                return float(valeur.replace("\u00a0", "").replace(" ", "").replace(",", "."))
            except ValueError:
                return None
        return None
    return None


class _Messages:
    def __init__(self, *, timeout: float, tentatives: int, memoriser: bool) -> None:
        self._timeout = timeout
        self._tentatives = tentatives
        self._memoriser = memoriser

    def create(self, **demande):
        from app.services.mistral_ocr import (
            MODELE_EXTRACTION,
            ClientMistral,
            SortieIllisible,
            schema_de_la_consigne,
        )

        cle = memoire.cle("mistral-chat", demande) if self._memoriser else None
        if cle is not None:
            gardee = memoire.LECTURES.lire(cle)
            if gardee is not None:
                return gardee
        client = ClientMistral(timeout=self._timeout, tentatives=self._tentatives)
        schema = (
            ((demande.get("output_config") or {}).get("format") or {}).get("schema")
        )
        messages = []
        systeme = demande.get("system")
        if schema is not None:
            consigne_json = (
                "Réponds par un seul objet JSON conforme à ce schéma (ses clés, "
                "rien d'autre) :\n" + schema_de_la_consigne(schema)
            )
            systeme = f"{systeme}\n\n{consigne_json}" if systeme else consigne_json
        if systeme:
            messages.append({"role": "system", "content": systeme})
        documents = muets = 0
        for message in demande.get("messages") or []:
            texte, lus, sans_texte = _texte_du_contenu(client, message.get("content"))
            documents, muets = documents + lus, muets + sans_texte
            messages.append({"role": message["role"], "content": texte})
        if schema is not None and documents and muets == documents:
            # OCR MUET : sur des images seules, toute extraction ne peut qu'inventer. Rien ne part au
            # modèle ; l'étage lit une réponse vide (« le modèle n'a pas servi », jamais
            # « le document ne le dit pas »), et rien ne se garde.
            from app.services.mistral_ocr import journaliser_evenement

            journaliser_evenement("lecture_ocr_muette", documents=documents)
            return SimpleNamespace(
                stop_reason="end_turn", content=[SimpleNamespace(type="text", text="")]
            )
        charge = {
            "model": MODELE_EXTRACTION,
            "temperature": demande.get("temperature", 0),
            "max_tokens": demande.get("max_tokens"),
            "messages": messages,
        }
        if schema is not None:
            charge["response_format"] = {"type": "json_object"}
        corps = client._post("/v1/chat/completions", charge)
        choix = (corps.get("choices") or [{}])[0]
        texte = (choix.get("message") or {}).get("content") or ""
        vide = False
        if schema is not None:
            # SEUL UN JSON LISIBLE SE GARDE : gardée en mémoire, une sortie illisible
            # serait resservie jusqu'au redémarrage.
            # Réparations sans risque, puis la seconde demande de `mistral_ocr` (sortie
            # montrée au modèle avec le motif ; coupée, plafond de sortie relevé).
            try:
                lu, corps = client._lire_ou_redemander(charge, corps)
            except SortieIllisible:
                # Une fin anormale et sans texte pour l'étage : il retombe sur sa règle (un
                # texte brut relu chez lui échapperait au déballage et au schéma), rien ne
                # se garde.
                return SimpleNamespace(
                    stop_reason="max_tokens", content=[SimpleNamespace(type="text", text="")]
                )
            choix = corps["choices"][0]
            cles = set((schema.get("properties") or {}).keys())
            brut = conformer(json_lu.deballer(lu, cles), schema)
            texte = json.dumps(brut if brut is not None else {}, ensure_ascii=False)
            # UNE LECTURE VIDE NE SE GARDE PAS :
            # un objet vide, ou une réponse que le schéma ne reconnaît pas (rendue
            # « {} »), est servi en fin normale ; gardé, il serait resservi jusqu'au
            # redémarrage à la place d'une lecture qui aboutirait.
            vide = brut is None or brut == {}
        reponse = SimpleNamespace(
            stop_reason="end_turn" if choix.get("finish_reason") == "stop" else "max_tokens",
            content=[SimpleNamespace(type="text", text=texte)],
        )
        if cle is not None and reponse.stop_reason in _ARRETS_GARDES and not vide:
            memoire.LECTURES.garder(cle, reponse)
        return reponse


class ClientModele:
    def __init__(self, *, timeout: float, tentatives: int, memoriser: bool) -> None:
        self.messages = _Messages(timeout=timeout, tentatives=tentatives, memoriser=memoriser)


def client_modele(*, timeout: float, max_retries: int, memoriser: bool = False) -> ClientModele:
    """`memoriser` : pour une lecture de document seulement (`memoire`).
    `max_retries` : reprises après le premier essai, comme avant."""
    return ClientModele(timeout=timeout, tentatives=max_retries + 1, memoriser=memoriser)


def configure() -> bool:
    """La clé de Mistral est-elle posée ? Absente, chaque étage est sauté."""
    from app.services import mistral_ocr

    return mistral_ocr.configure()
