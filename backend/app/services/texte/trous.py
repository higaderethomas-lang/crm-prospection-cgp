"""LE TROU D'UN DOCUMENT CLIENT, LU SUR SON TEXTE.

Sans cette lecture, des documents SIGNÉS peuvent porter « À compléter » ou un jeton de gabarit, et des zones
rédigées par le modèle s'imprimer avec « dont les enjeux restent à préciser ».
Rien d'autre ne lit le texte de ce qui sort.

DEUX LECTURES, JAMAIS UN REFUS (l'appelant dit le trou, il ne retient rien) :

- `trou_du_document` : le texte ENTIER d'un document qui sort (contenu d'un
  document finalisé, PDF signé). Étroite : les marques d'un gabarit et les
  phrases qui avouent un manque ;
- `trou_de_la_prose` : une zone RÉDIGÉE par le modèle. Elle ne garde que les
  tournures d'un modèle qui comble un vide (« aucune information », « en
  l'absence d'information ») et l'aveu du manque (« reste à préciser ») ; les
  marques de gabarit y sont déjà tenues par le VERIF.

FAMILLES RETENUES : « à compléter »,
gabarit non remplacé (`{{`, `None`, `NaN`, `undefined`), « reste à préciser »,
questionnaire incomplet. PAS « non renseigné » : l'application l'imprime à
dessein (cases vides du bilan), un trou du dossier
qui se dit n'est pas un trou du document. Pas non plus la tournure légale
« informations non communiquées par le client » (le devoir du client).

Rend `(mots, phrase)` : les mots du trou tels que le document les écrit, et la
phrase qui les porte ; None sans trou. Pur, sans base ni config ; `pypdfium2`
pour la couche texte d'un PDF.
"""

from __future__ import annotations

import html
import re

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'"})

# LES MARQUES DU GABARIT : « À compléter » à sa capitale, entre crochets ou
# parenthèses. La minuscule au fil d'une phrase (« une fiche à compléter ») n'en
# est pas une.
_A_COMPLETER = re.compile(
    r"\bÀ\s+compl[ée]ter\b|\bA\s+COMPL[EÉ]TER\b"
    r"|[\[(]\s*[àÀaA]\s+compl[ée]ter\b[^\])]*[\])]"
)
# LES PHRASES D'UN QUESTIONNAIRE QUI N'A PAS ÉTÉ MENÉ À SON TERME.
_QUESTIONNAIRE_INCOMPLET = re.compile(
    r"\bquestionnaire\s+incomplet\b|\bquestions?\s+(?:reste|restent)\s+sans\s+réponse\b",
    re.IGNORECASE,
)
# LA PHRASE QUI AVOUE LE MANQUE : « restent à préciser ». Pas la branche
# « n'est pas renseigné » : un document peut l'imprimer à dessein (« le profil
# de risque du Client n'est pas renseigné à son dossier »), comme « non
# renseigné ».
_AVEU_DU_MANQUE = re.compile(
    r"\brest(?:e|ent)\s+(?:encore\s+)?à\s+(?:préciser|compléter|renseigner)\b",
    re.IGNORECASE,
)
# LES RESTES D'UN GABARIT NON SUBSTITUÉ, à leur casse : « None » et « NaN »
# sortent d'un champ Python vide, « undefined » d'un champ JavaScript.
_GABARIT = re.compile(r"\{\{|\bundefined\b|\bNone\b|\bNaN\b")

#: (famille du trou, motif), dans l'ordre de la recherche.
_TROUS_DU_DOCUMENT: tuple[tuple[str, re.Pattern], ...] = (
    ("à compléter", _A_COMPLETER),
    ("questionnaire incomplet", _QUESTIONNAIRE_INCOMPLET),
    ("reste à préciser", _AVEU_DU_MANQUE),
    ("gabarit non remplacé", _GABARIT),
)

# CE QU'UN MODÈLE ÉCRIT QUAND IL N'A RIEN À DIRE : une prose qui ne fait que
# constater l'absence de faits.
# « Aucun élément ne s'oppose à l'opération » est une conclusion, pas un vide :
# la tournure « aucun(e) » ne compte que suivie de ce sur quoi rien n'est su.
_TOURNURES_DE_VIDE = re.compile(
    r"\baucune?\s+(?:information|élément|donnée|précision)s?\s+"
    r"(?:sur|quant|concernant|relati|disponible|communiqu|fourni|transmis)"
    r"|\ben\s+l'\s*absence\s+d'\s*(?:information|élément|donnée|précision)s?\b"
    r"|\bpas\s+(?:encore\s+)?(?:d'|de\s+)\s*(?:information|élément|donnée|précision)s?\s+"
    r"(?:sur|quant|concernant|relati)",
    re.IGNORECASE,
)

_TROUS_DE_LA_PROSE: tuple[tuple[str, re.Pattern], ...] = (
    ("reste à préciser", _AVEU_DU_MANQUE),
    ("aucune information", _TOURNURES_DE_VIDE),
)

_FIN_DE_PHRASE = re.compile(r"(?<=[.!?])\s+")
_FIN_DE_PHRASE_OU_LIGNE = re.compile(r"(?<=[.!?])\s+|\n+")

# Le contenu d'un document est du HTML : sa feuille de style (accolades CSS) et
# ses scripts ne sont pas du texte lu par le client.
_STYLE_OU_SCRIPT = re.compile(r"<(style|script)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_BLOC = re.compile(r"<\s*(?:br|/p|/div|/li|/tr|/h[1-6]|/td|/th)\b[^>]*>", re.IGNORECASE)
_BALISE = re.compile(r"<[^>]+>")


def _premier(texte: str, motifs, decoupe: re.Pattern) -> tuple[str, str] | None:
    for phrase in decoupe.split(texte.translate(_APOSTROPHES)):
        for _famille, motif in motifs:
            if trouve := motif.search(phrase):
                mots = " ".join(trouve.group(0).strip(" :()[]").split())
                return mots, " ".join(phrase.split())
    return None


def trou_du_document(texte: str | None) -> tuple[str, str] | None:
    """`(mots, phrase)` du premier trou du texte ENTIER d'un document, ou None.
    Ligne à ligne : la couche texte d'un PDF met chaque case sur sa ligne."""
    return _premier(texte or "", _TROUS_DU_DOCUMENT, _FIN_DE_PHRASE_OU_LIGNE)


def trou_de_la_prose(texte: str | None) -> tuple[str, str] | None:
    """`(mots, phrase)` de la première tournure de vide ou du premier aveu de
    manque d'une zone RÉDIGÉE, ou None."""
    return _premier(texte or "", _TROUS_DE_LA_PROSE, _FIN_DE_PHRASE)


def texte_du_html(contenu: str | None) -> str:
    """Le texte d'un contenu HTML de document : sans style ni script, une ligne
    par bloc, entités décodées."""
    sans_style = _STYLE_OU_SCRIPT.sub(" ", contenu or "")
    return html.unescape(_BALISE.sub(" ", _BLOC.sub("\n", sans_style)))


#: Les pages lues au plus d'un PDF : un trou se cherche, il ne s'inventorie pas.
PAGES_MAX = 60


def texte_du_pdf(pdf: bytes | None) -> str:
    """La couche texte d'un PDF (`PAGES_MAX` pages au plus) ; "" pour un scan,
    un fichier illisible ou chiffré. Ne lève jamais.

    À appeler hors du process de l'API pour un PDF venu de l'extérieur : pdfium
    décompresse les flux pour lire (`securite_fichiers.texte_pdf_borne`)."""
    if not pdf or not bytes(pdf[:5]).startswith(b"%PDF"):
        return ""
    try:
        import pypdfium2

        document = pypdfium2.PdfDocument(pdf)
        try:
            pages = []
            for index in range(min(len(document), PAGES_MAX)):
                page = document[index]
                textpage = page.get_textpage()
                pages.append(textpage.get_text_range())
                textpage.close()
                page.close()
            return "\n".join(pages)
        finally:
            document.close()
    except Exception:
        return ""
