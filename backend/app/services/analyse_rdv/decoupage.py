"""Découpage d'un transcript long en morceaux chevauchants + fusion.

Un RDV conseiller-client peut durer 45-60 min : un seul appel
LLM sur un très long contexte perd du signal ("lost in the middle"), et
une troncature jetterait la FIN du RDV, souvent le récapitulatif des
décisions. On découpe donc en fenêtres chevauchantes (le chevauchement
évite de couper une information à la frontière), on extrait morceau par
morceau, puis on FUSIONNE. Un transcript court passe en UN SEUL morceau.

Règle de fusion des scalaires : la DERNIÈRE valeur non vide l'emporte.
L'ordre des morceaux suit l'ordre du RDV : si le client se corrige en
cours d'entretien (« 200 000, enfin non, 250 000 »), la dernière
formulation prime. Les listes sont UNIONnées : chaque morceau peut en
révéler.
"""

from __future__ import annotations

import logging
from typing import Iterable

from app.services.texte.fausses_contradictions import sans_valeur

# `ErreurMistral` s'importe DANS la fonction, jamais en tête de module :
# `mistral_ocr` importe `analyse_rdv.texte_pdf`, donc le
# paquet `analyse_rdv`, donc ce fichier. L'import en tête refermait le
# cycle, et `import app.services.mistral_ocr` seul LEVAIT - la production
# n'en souffrait pas parce que `app.main` charge les routeurs dans un ordre
# qui passe par `analyse_rdv` en premier, mais tout module neuf qui aurait
# importé `mistral_ocr` d'abord aurait crashé au démarrage. Les deux autres
# appelants (`adequation.py`, `adequation_preremplissage.py`) importaient
# déjà de cette façon : ce fichier était le seul à ne pas le faire.

# En deçà de ce seuil : un seul morceau (RDV normal, 1 appel, comportement
# inchangé). Au-delà : découpage. Choisi large pour ne jamais découper un
# entretien court.
SEUIL_DECOUPAGE = 24000
# Taille cible d'un morceau (bien sous la limite de contexte du modèle : le
# but n'est pas la limite technique mais le recall).
TAILLE_MORCEAU = 16000
# Chevauchement entre deux morceaux : une info à cheval sur la frontière
# survit dans les deux. La fusion dédoublonne ce que le chevauchement répète.
CHEVAUCHEMENT = 2000
# Fenêtre de recherche d'une fin de phrase pour couper proprement (ne pas
# casser un mot, un montant ou une date au milieu).
_FENETRE_FRONTIERE = 800
_MARQUEURS_FIN = (". ", "? ", "! ", "\n")

# Morceaux traités de front. Un RDV de deux heures fait une dizaine de
# morceaux : en série, le conseiller attend plusieurs minutes. Borné bas :
# l'API est partagée avec l'OCR des pièces, et le client Mistral lisse
# déjà la cadence (anti-429).
MORCEAUX_EN_PARALLELE = 4


def _frontiere(texte: str, fin: int) -> int:
    """Recule `fin` jusqu'à une fin de phrase proche, pour ne pas couper au
    milieu d'un mot. À défaut de marqueur dans la fenêtre, coupe net."""
    debut_recherche = max(fin - _FENETRE_FRONTIERE, 0)
    segment = texte[debut_recherche:fin]
    pos = max((segment.rfind(m) for m in _MARQUEURS_FIN), default=-1)
    if pos == -1:
        return fin
    return debut_recherche + pos + 1


def decouper(transcript: str) -> list[str]:
    """Découpe un transcript long en morceaux chevauchants (sur fin de
    phrase). Rend `[transcript]` tel quel s'il tient sous `SEUIL_DECOUPAGE`."""
    t = transcript.strip()
    if len(t) <= SEUIL_DECOUPAGE:
        return [t] if t else []
    morceaux: list[str] = []
    debut = 0
    while debut < len(t):
        fin = min(debut + TAILLE_MORCEAU, len(t))
        if fin < len(t):
            fin = _frontiere(t, fin)
        morceaux.append(t[debut:fin])
        if fin >= len(t):
            break
        # Avance en gardant le chevauchement ; garantit une progression stricte.
        debut = max(fin - CHEVAUCHEMENT, debut + 1)
    return morceaux


# TROISIÈME NIVEAU : un morceau au moins aussi long, encore illisible après sa relance
# parce que la SORTIE du modèle est invalide (JSON coupé, schéma non respecté : une
# `ValueError`), se relit en deux moitiés. `SortieIllisible` y va sans relance : la
# seconde demande du client a déjà eu lieu. Un morceau dense rend une réponse trop longue ;
# deux moitiés en rendent deux qui tiennent. En deçà, redécouper ne lirait rien de plus.
TAILLE_MIN_REDECOUPE = 4000

_journal = logging.getLogger(__name__)


class MorceauxExtraits(list):
    """Les résultats des passages lus, dans l'ordre (une liste comme une autre), et
    `perdus` : les rangs des passages que rien n'a pu lire, ni la relance ni la relecture
    en moitiés. Leur place est `None`. Un passage manquant n'est jamais un « rien dit »."""

    def __init__(self, resultats=(), perdus=()):
        super().__init__(resultats)
        self.perdus: list[int] = list(perdus)


def _avec_une_relance(extraire, morceau, rang: int):
    """`extraire(morceau)`, relancé UNE fois s'il échoue ; la seconde erreur remonte.
    Le client du modèle rejoue déjà les pannes de transport : ce qui arrive ici est le
    plus souvent une réponse mal formée, et le modèle n'est pas déterministe.

    `SortieIllisible` remonte tout de suite, vers les moitiés : elle vient APRÈS la seconde
    demande du client, deux appels déjà payés. Relancer le même morceau en payait deux de
    plus pour la même réponse trop longue, soit huit appels au plus avec les moitiés."""
    from app.services.mistral_ocr import ErreurMistral, SortieIllisible

    try:
        return extraire(morceau)
    except (ErreurMistral, SortieIllisible):
        # Une panne du fournisseur a déjà été rejouée par `_envoyer`, une sortie
        # illisible déjà redemandée : relancer doublerait l'attente ou la facture.
        raise
    except Exception:  # noqa: BLE001 - toute panne de l'extracteur mérite sa relance
        pass
    _journal.warning("analyse_rdv : morceau %d non lu, relance", rang + 1)
    return extraire(morceau)


def _moities(morceau: str) -> list[str]:
    """Le morceau en deux moitiés chevauchantes, coupées sur une fin de phrase."""
    chevauchement = min(CHEVAUCHEMENT, len(morceau) // 8)
    milieu = _frontiere(morceau, len(morceau) // 2 + chevauchement // 2)
    return [morceau[:milieu], morceau[max(milieu - chevauchement, 0):]]


def _lire(extraire, morceau: str, rang: int) -> list[tuple[object, bool]]:
    """[(résultat, perdu)] d'un morceau : lecture, relance, puis moitiés. Lève l'erreur
    quand RIEN n'a pu être lu du morceau : l'appelant décide."""
    try:
        return [(_avec_une_relance(extraire, morceau, rang), False)]
    except ValueError:
        if len(morceau) < TAILLE_MIN_REDECOUPE:
            raise
        _journal.warning("analyse_rdv : morceau %d illisible, relu en deux moitiés", rang + 1)
        lectures: list[tuple[object, bool]] = []
        erreur: Exception | None = None
        for moitie in _moities(morceau):
            try:
                lectures.append((extraire(moitie), False))
            except Exception as exc:  # noqa: BLE001 - une moitié perdue ne perd pas l'autre
                erreur = exc
                lectures.append((None, True))
        if erreur is not None and all(perdu for _, perdu in lectures):
            raise erreur
        return lectures


def extraire_morceaux(morceaux: list[str], extraire) -> MorceauxExtraits:
    """Applique `extraire` à chaque morceau, plusieurs de front, DANS L'ORDRE.

    L'ordre du rendez-vous porte du sens (une valeur corrigée en fin
    d'entretien prime sur celle du début) : la parallélisation ne doit
    jamais le perdre.

    UN MORCEAU EN ÉCHEC N'EST PAS PERDU EN SILENCE. Trois niveaux :
    relancé une fois ; relu en deux moitiés si la réponse reste invalide et le morceau
    long (`TAILLE_MIN_REDECOUPE`) ; ce qui reste illisible rend `None` à sa place et son
    rang entre dans `perdus` (l'appelant le dit au conseiller). Un entretien d'un SEUL
    morceau dont rien n'a pu être lu fait remonter l'erreur. Si AUCUN morceau ne réussit
    et que Mistral est en cause, c'est une panne du fournisseur, pas un RDV creux :
    l'ErreurMistral est relevée (503 rejouable, jamais un 200 vide).
    """

    def _assembler(lectures) -> MorceauxExtraits:
        return MorceauxExtraits(
            (resultat for resultat, _ in lectures),
            (rang for rang, (_, perdu) in enumerate(lectures) if perdu),
        )

    if len(morceaux) <= 1:
        return _assembler([lu for i, m in enumerate(morceaux) for lu in _lire(extraire, m, i)])

    import contextvars
    from concurrent.futures import ThreadPoolExecutor

    from app.services.mistral_ocr import ErreurMistral

    pannes_mistral: list[ErreurMistral] = []

    def _sur(rang_morceau):
        rang, morceau = rang_morceau
        try:
            return _lire(extraire, morceau, rang)
        except ErreurMistral as exc:
            pannes_mistral.append(exc)
        except Exception:  # noqa: BLE001 - un morceau perdu ne perd pas l'entretien
            pass
        _journal.warning(
            "analyse_rdv : morceau %d sur %d non lu après relance, lecture partielle",
            rang + 1, len(morceaux),
        )
        return [(None, True)]

    # Un fil du pool ne reçoit pas le contexte de la requête : sans sa copie,
    # le geste du conseiller s'y perdrait et le plafond du jour de l'IA couperait
    # son analyse. Une copie par
    # morceau : un même contexte ne s'ouvre pas dans deux fils à la fois.
    contextes = [contextvars.copy_context() for _ in morceaux]
    with ThreadPoolExecutor(max_workers=MORCEAUX_EN_PARALLELE) as pool:
        # map préserve l'ordre d'entrée
        par_morceau = list(
            pool.map(lambda contexte, rm: contexte.run(_sur, rm), contextes, enumerate(morceaux))
        )
    lectures = [lu for lu_morceau in par_morceau for lu in lu_morceau]
    if pannes_mistral and all(perdu for _, perdu in lectures):
        raise pannes_mistral[0]
    return _assembler(lectures)


def _valeur_depliee(brute):
    """La valeur utile d'une entrée : le contenu de l'enveloppe
    {"valeur": ..., "certitude": ..., ...} si c'en est une, sinon l'entrée
    elle-même (stub de test, modèle qui oublie l'enveloppe)."""
    if isinstance(brute, dict) and "valeur" in brute:
        return brute["valeur"]
    return brute


def fusionner_champs(extraits: Iterable[dict]) -> dict:
    """Fusionne des dicts d'extraction (un par morceau) en un seul.

    La décision se prend sur la valeur DÉPLIÉE (les extracteurs enveloppent
    en {"valeur": ...}), jamais sur l'enveloppe : une enveloppe est toujours
    un dict non vide, elle écraserait tout.
    - Scalaire : la DERNIÈRE valeur non vide gagne (corrections en cours de
      RDV) ; un morceau tardif sans info ({"valeur": null}, « Non précisé »)
      n'écrase rien.
    - Liste : union en préservant l'ordre (chaque morceau peut révéler un
      élément) ; l'enveloppe conservée est celle du dernier morceau.
    Robuste aux `None`/dicts vides (morceau sans info).
    """
    sortie: dict = {}
    for d in extraits:
        for cle, brute in (d or {}).items():
            valeur = _valeur_depliee(brute)
            if isinstance(valeur, list):
                existante = _valeur_depliee(sortie.get(cle))
                base = list(existante) if isinstance(existante, list) else []
                for x in valeur:
                    if x not in base:
                        base.append(x)
                if isinstance(brute, dict) and "valeur" in brute:
                    sortie[cle] = {**brute, "valeur": base}
                else:
                    sortie[cle] = base
            elif not sans_valeur(valeur):
                # « NON PRÉCISÉ » N'EST PAS UNE VALEUR : sinon le dernier morceau,
                # qui n'en savait rien, effacerait ce qu'un morceau précédent avait
                # entendu.
                sortie[cle] = brute
    return sortie


def fusionner_notes(blocs: Iterable[str]) -> str:
    """Concatène des blocs de notes (un par morceau) en dédoublonnant les
    puces : le chevauchement fait répéter certaines puces d'un morceau à
    l'autre, on ne garde qu'une occurrence par ligne (comparaison
    insensible à la casse et au tiret de puce), dans l'ordre d'apparition."""
    lignes: list[str] = []
    vues: set[str] = set()
    for bloc in blocs:
        for ligne in (bloc or "").splitlines():
            propre = ligne.strip()
            cle = propre.lstrip("-").strip().lower()
            if propre and cle and cle not in vues:
                vues.add(cle)
                lignes.append(propre)
    return "\n".join(lignes)
