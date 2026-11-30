"""Extraction : transcript -> résultats validés, prêts à appliquer.

Cinq extracteurs injectables (l'IA prime ; les tests injectent des stubs,
zéro réseau). Chaque extracteur prend un morceau de transcript et rend le
dict brut du modèle ; ce module découpe, fusionne (cf. `decoupage`),
valide champ par champ (une valeur erronée n'invalide pas les autres),
annualise EN CODE et rejette toute valeur hors vocabulaire : l'extraction
ne corrompt jamais le bilan.
"""

import logging
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable

from pydantic import BaseModel, ValidationError

from app.services.analyse_rdv import prompts
from app.services.analyse_rdv.ancrage import (
    ancrer_ligne,
    citation_retrouvee,
    millions_ecrits,
    forme_texte,
    nombres_dits,
    sans_les_sommes_voulues,
    scalaire_dit,
)
from app.services.analyse_rdv.decoupage import (
    decouper,
    extraire_morceaux,
    fusionner_champs,
    fusionner_notes,
)
from app.services.texte.fausses_contradictions import sans_valeur
from app.services.texte.verif_nombres import assiette_du_texte, orphelins
from app.services.analyse_rdv.vocabulaires import (
    CHAMPS_EXPERIENCE,
    CHAMPS_LISTES_MULTI,
    CHAMPS_SCALAIRES,
    CHAMPS_SOCIETE_FICHE,
    CHAMPS_SOCIETE_LISTES,
    CONCOURS_DETTE as TYPES_CONCOURS,
    MOIS_PAR_AN,
    objectif_de_l_ecran,
    SUPPORTS_TRESORERIE as TYPES_TRESORERIE,
    TYPES_CREDIT,
    TYPES_IMMOBILIER,
    TYPES_PLACEMENT,
)

journal = logging.getLogger(__name__)

Extracteur = Callable[[str], dict]

_CERTITUDES = {"affirme", "approximatif", "suppose"}


@dataclass
class Extracteurs:
    """Les cinq appels du pipeline, injectables (tests : stubs sans réseau).

    `champs`, `patrimoine`, `questionnaire`, `connaissance` reçoivent un
    MORCEAU de transcript ; `resume` aussi (les puces des morceaux sont
    fusionnées et dédoublonnées ensuite).
    """

    champs: Extracteur
    patrimoine: Extracteur
    questionnaire: Extracteur
    connaissance: Extracteur
    resume: Extracteur


def extracteurs_mistral() -> Extracteurs:
    """Les extracteurs de production : chat Mistral (UE, sans état), un
    prompt par étape. Importe tard : le module doit se charger sans clé."""
    from app.services.mistral_ocr import ClientMistral

    client = ClientMistral()
    return Extracteurs(
        champs=lambda t: client.extraire_conversation(t, prompts.PROMPT_CHAMPS, garder=True),
        patrimoine=lambda t: client.extraire_conversation(t, prompts.PROMPT_PATRIMOINE, garder=True),
        questionnaire=lambda t: client.extraire_conversation(
            t, prompts.PROMPT_QUESTIONNAIRE, garder=True
        ),
        connaissance=lambda t: client.extraire_conversation(
            t, prompts.PROMPT_CONNAISSANCE, garder=True
        ),
        resume=lambda t: client.extraire_conversation(t, prompts.PROMPT_RESUME, garder=True),
    )


# --- Schéma du patrimoine (listes, tout optionnel) --------------------------


class PlacementAudio(BaseModel):
    type: str | None = None
    etablissement: str | None = None
    encours: float | None = None
    dateOuverture: str | None = None
    # La phrase du client qui porte la ligne et ses chiffres (`ancrage.ancrer_ligne`).
    citation: str | None = None


class BienAudio(BaseModel):
    type: str | None = None
    description: str | None = None
    valeur: float | None = None
    creditRestant: float | None = None
    loyerMensuel: float | None = None
    # Périodicité du loyer telle qu'entendue : l'annualisation (ici une
    # mensualisation) est faite en code, jamais par le modèle.
    periodicite: str | None = None
    citation: str | None = None


class CreditAudio(BaseModel):
    type: str | None = None
    capitalRestant: float | None = None
    mensualite: float | None = None
    periodicite: str | None = None
    echeanceFin: str | None = None
    citation: str | None = None


class SocieteAudio(BaseModel):
    """Une société que le client DÉTIENT, telle qu'un RDV la dit.

    Une LISTE : avec une seule par rendez-vous, un client qui dirige sa
    société ET détient une SCI n'en verrait qu'une entrer au bilan. Le front
    range les deux au même endroit (« Patrimoine professionnel », forme
    juridique « SAS, SARL, SCI… »).
    """

    nom: str | None = None
    forme: str | None = None
    valorisation: float | None = None
    # Pourcentage de détention : le front le stocke en texte libre.
    parts: str | float | None = None
    citation: str | None = None


class EnfantAudio(BaseModel):
    prenom: str | None = None
    anneeNaissance: str | int | None = None
    aCharge: bool | None = None
    citation: str | None = None


class ObservationsPatrimoine(BaseModel):
    placementsFinanciers: list[PlacementAudio] = []
    biensImmobiliers: list[BienAudio] = []
    creditsEnCours: list[CreditAudio] = []
    societes: list[SocieteAudio] = []
    enfants: list[EnfantAudio] = []


@dataclass
class ResultatExtraction:
    """Ce que le transcript a livré, validé et canonique."""

    # {champ dot-path: {"valeur", "certitude", "citation"}} : scalaires
    # (montants déjà annualisés et rendus en chaîne) et expériences (bool).
    champs: dict
    # {champ: [{"valeur", "certitude", "citation"}]} : choix multiples.
    listes: dict
    patrimoine: ObservationsPatrimoine
    connaissance: str
    resume: str
    # Lectures de passage que rien n'a pu lire (une par étape et par passage) : une
    # lecture partielle se dit, jamais un « rien dit » (`decoupage.MorceauxExtraits`).
    passages_perdus: int = 0


# --- Dépliage et canonisation des valeurs -----------------------------------


def _deplier(brute):
    """Sépare la valeur de ses métadonnées orales : (valeur, certitude,
    citation, périodicité). Accepte aussi la valeur nue (stub de test,
    modèle qui oublie l'enveloppe) plutôt que d'imposer un contrat unique.
    Certitude absente ou hors vocabulaire : `suppose`, jamais None (la plus
    prudente : a_confirmer, pastille front)."""
    if isinstance(brute, dict) and "valeur" in brute:
        certitude = brute.get("certitude")
        citation = brute.get("citation")
        periodicite = brute.get("periodicite")
        return (
            brute.get("valeur"),
            certitude if certitude in _CERTITUDES else "suppose",
            citation.strip() if isinstance(citation, str) and citation.strip() else None,
            periodicite if periodicite in ("mensuel", "annuel") else None,
        )
    return brute, "suppose", None, None


def _aplatir(brut: dict) -> dict:
    """Ramène à plat un bloc NICHÉ rendu à la place du dot-path demandé.

    Le prompt liste des clés `personne1.dateNaissance` ; le modèle répond
    parfois `{"personne1": {"dateNaissance": {...}}}` (constaté sur un RDV
    réel). Le tri par clé ne reconnaîtrait pas `personne1` et jetterait le
    BLOC ENTIER : état civil, situation professionnelle et revenu du client
    disparaîtraient du bilan sans une ligne dans les propositions.

    Un dict qui n'est PAS une enveloppe `{"valeur": ...}` est donc déplié
    d'un cran. Ce que le registre ne connaît toujours pas est jeté comme
    avant : aplatir ne relâche aucune validation.

    Appliqué AVANT la fusion des morceaux : deux blocs `personne1` fusionnés
    en l'état, le dernier morceau écraserait l'autre en entier.
    """
    plat: dict = {}
    for cle, valeur in (brut or {}).items():
        if isinstance(valeur, dict) and "valeur" not in valeur:
            for sous_cle, sous_valeur in valeur.items():
                plat[f"{cle}.{sous_cle}"] = sous_valeur
        else:
            plat[cle] = valeur
    return plat


def _en_nombre(valeur) -> float | None:
    """Nombre utilisable pour un montant, sinon None (un bool est un piège
    JSON : True est un int en Python, jamais un montant)."""
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, (int, float)):
        return float(valeur)
    if isinstance(valeur, str):
        try:
            return float(valeur.replace(" ", "").replace(",", "."))
        except ValueError:
            return None
    return None


def _montant_en_chaine(nombre: float) -> str:
    """Les montants de FicheData sont des CHAÎNES ; arrondi entier."""
    return str(int(round(nombre)))


def _nombre_en_texte(nombre: float) -> str:
    """Un nombre dit pour un champ TEXTE (nbParts, personnesACharge) se
    recopie sans perte : « 1,5 part » rend « 1.5 », jamais « 2 » ; un
    entier s'écrit sans `.0` (le front stocke des chaînes libres)."""
    if nombre == int(nombre):
        return str(int(nombre))
    return str(nombre)


def _annualiser(genre: str, nombre: float, periodicite: str | None) -> float:
    """L'annualisation est faite ICI, en code : le modèle recopie le montant
    tel qu'il est dit et pose sa périodicité. Un montant dit au mois pour un
    champ annuel est multiplié par 12 ; un montant dit à l'année pour un
    champ mensuel est divisé par 12, arrondi entier."""
    if genre == "montant_annuel" and periodicite == "mensuel":
        return nombre * MOIS_PAR_AN
    if genre == "montant_mensuel" and periodicite == "annuel":
        return nombre / MOIS_PAR_AN
    return nombre


def _valider_scalaire(genre: str, vocabulaire, valeur, periodicite):
    """Valeur canonique du champ, ou None si elle est rejetée."""
    if genre == "vocabulaire":
        return valeur if isinstance(valeur, str) and valeur in vocabulaire else None
    if genre == "booleen":
        return valeur if isinstance(valeur, bool) else None
    if genre in ("montant", "montant_annuel", "montant_mensuel"):
        nombre = _en_nombre(valeur)
        if nombre is None:
            return None
        return _montant_en_chaine(_annualiser(genre, nombre, periodicite))
    # texte : une chaîne non vide ; un nombre dit est recopié en chaîne
    # sans perte (personnesACharge, nbParts).
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, (int, float)):
        return _nombre_en_texte(valeur)
    if isinstance(valeur, str) and valeur.strip() and not sans_valeur(valeur):
        # « Non précisé », « Inconnu » ne sont pas des valeurs
        # (`texte/fausses_contradictions.sans_valeur`).
        return valeur.strip()
    return None


def _citation_du_transcript(citation: str | None, transcript_plat: str) -> bool:
    """La citation figure-t-elle vraiment dans le transcript ?

    **C'est le contrôle déterministe qui ferme la porte à l'invention.** Le
    prompt exige un extrait MOT POUR MOT ; rien ne le vérifiait. Un chiffre
    sorti de nulle part arrive avec un passage sorti de nulle part, et les
    deux doivent tomber ensemble - sinon un patrimoine que personne n'a
    énoncé se retrouve sur un bilan que le client signe.

    LA PHRASE ENTIÈRE, PAS SEULEMENT SES 40 PREMIERS CARACTÈRES : une fin
    inventée derrière un début vrai passerait. Via
    `ancrage.citation_retrouvee` : une citation abrégée par « [...] »
    se retrouve morceau par morceau, les en-têtes de tour (« 00:13:37 NOM »)
    et les ligatures ne coupent plus une phrase.

    **Une citation ABSENTE ne fait rien rejeter** : le contrôle porte sur ce
    que le modèle affirme avoir lu, pas sur son silence. Sans cette borne,
    un extracteur de test ou un modèle qui omet le champ verrait toutes ses
    lectures jetées.
    """
    if not citation or not citation.strip():
        return True
    if not transcript_plat:
        return True
    if not forme_texte(citation):
        return True
    return citation_retrouvee(citation, transcript_plat)


def _valider_champs(
    brut: dict,
    scalaires: dict[str, tuple] | None = None,
    listes_multi: dict[str, tuple] | None = None,
    transcript: str = "",
) -> tuple[dict, dict]:
    """Trie le dict fusionné en (scalaires+expériences, listes multi),
    validés. Un champ inconnu ou une valeur hors contrat est ignoré.

    Les deux registres sont des PARAMÈTRES : la fiche
    société a les siens (`CHAMPS_SOCIETE_FICHE`), et la validation est
    exactement la même - genres, annualisation, rejet hors vocabulaire. Les
    dupliquer aurait fait deux validations à tenir d'accord. Par défaut,
    ceux de la fiche physique.
    """
    scalaires = CHAMPS_SCALAIRES if scalaires is None else scalaires
    listes_multi = CHAMPS_LISTES_MULTI if listes_multi is None else listes_multi
    transcript_plat = forme_texte(transcript) if transcript else ""
    champs: dict = {}
    listes: dict = {}
    for cle, brute in brut.items():
        valeur, certitude, citation, periodicite = _deplier(brute)
        if valeur in (None, ""):
            continue
        if not _citation_du_transcript(citation, transcript_plat):
            # Le modèle affirme avoir lu un passage que le transcript ne
            # porte pas : la valeur et son passage tombent ensemble.
            journal.info(
                "analyse_rdv : %s écarté, citation absente du transcript (%r)",
                cle,
                (citation or "")[:80],
            )
            continue
        if cle in scalaires:
            genre, vocabulaire = scalaires[cle]
            # Le chiffre doit être DIT dans la phrase citée.
            dit = scalaire_dit(cle, genre, valeur, periodicite, citation)
            if dit is None:
                journal.info("analyse_rdv : %s écarté, chiffre absent de sa citation", cle)
                continue
            valeur, periodicite = dit
            canonique = _valider_scalaire(genre, vocabulaire, valeur, periodicite)
            if canonique is None:
                continue
            champs[cle] = {
                "valeur": canonique,
                "certitude": certitude,
                "citation": citation,
            }
        elif cle in CHAMPS_EXPERIENCE:
            # Une expérience ne se retire pas à l'oral : seul `true` compte.
            if valeur is True:
                champs[cle] = {
                    "valeur": True,
                    "certitude": certitude,
                    "citation": citation,
                }
        elif cle in listes_multi:
            vocabulaire = listes_multi[cle]
            if not isinstance(valeur, list):
                valeur = [valeur]
            if cle == "objectifs":
                # Une formulation proche d'un objectif de l'écran y est
                # ramenée, sinon elle tombe.
                valeur = [objectif_de_l_ecran(x) for x in valeur]
            retenues = []
            for x in valeur:
                if isinstance(x, str) and x in vocabulaire and x not in {
                    e["valeur"] for e in retenues
                }:
                    retenues.append({"valeur": x, "certitude": certitude, "citation": citation})
            if retenues:
                existantes = {e["valeur"] for e in listes.get(cle, [])}
                listes.setdefault(cle, []).extend(
                    e for e in retenues if e["valeur"] not in existantes
                )
    return champs, listes


# --- Déduplication du patrimoine (chevauchement des morceaux) ---------------


def sans_accents(texte: str) -> str:
    """Forme comparable d'un libellé : minuscules, sans accents, espaces
    compressés."""
    decompose = unicodedata.normalize("NFKD", texte)
    plat = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(plat.lower().split())


def _proche(a: str | None, b: str | None) -> bool:
    """Deux libellés se recoupent (l'un contenu dans l'autre), à la
    casse/accents près."""
    na, nb = (sans_accents(a) if a else ""), (sans_accents(b) if b else "")
    return bool(na and nb and (na in nb or nb in na))


# La transcription écorche les noms propres (« Fortuno » pour « Fortuneo »)
# et l'inclusion stricte de `_proche` ne rattrape pas une lettre manquante
# AU MILIEU du mot. En dessous du seuil, deux noms courts et distincts se
# ressemblent trop (BNP / BPN).
_SEUIL_TRANSCRIPTION = 0.88
_LONGUEUR_MINIMALE_TRANSCRIPTION = 5


def _proche_etablissement(a: str | None, b: str | None) -> bool:
    """`_proche`, plus la tolérance aux noms écorchés par la transcription.

    Réservé aux noms d'ÉTABLISSEMENT : sur des prénoms, le même seuil
    confondrait « Julien » et « Julie » (0.91), donc deux enfants."""
    if _proche(a, b):
        return True
    na, nb = (sans_accents(a) if a else ""), (sans_accents(b) if b else "")
    if min(len(na), len(nb)) < _LONGUEUR_MINIMALE_TRANSCRIPTION:
        return False
    return SequenceMatcher(None, na, nb).ratio() >= _SEUIL_TRANSCRIPTION


def _valeurs_contradictoires(
    description_a: str | None,
    valeur_a: float | None,
    description_b: str | None,
    valeur_b: float | None,
) -> bool:
    """Deux libellés de biens qui se RECOUPENT sans être le même, chiffrés
    différemment : deux biens, pas une répétition.

    Cas constaté : « un appartement étudiant à Ramonville à 76 000 » et
    « un autre à 86 000 » (dit « appartement étudiant ») n'entraient qu'une
    fois au bilan, le second disparaissait sans trace. L'inclusion de
    libellé suffisait à les confondre alors que leurs
    valeurs se contredisent.

    Le MÊME libellé garde son sens de correction (« 200 000, enfin plutôt
    250 000 » sur le studio de Rangueil) : une seule ligne. Et la règle ne
    vaut que pour l'immobilier, où le libellé désigne un LIEU ; un
    placement dont l'encours a bougé reste le même contrat (dupliquer un
    montant gonflerait le patrimoine).
    """
    if sans_accents(str(description_a or "")) == sans_accents(str(description_b or "")):
        return False
    return valeur_a is not None and valeur_b is not None and valeur_a != valeur_b


def _fusionner_pareils(items: list, pareil) -> list:
    """Fusionne les doublons d'une liste (le chevauchement des morceaux
    répète un item). Quand deux items désignent la même chose, on garde le
    premier et on COMPLÈTE ses champs vides depuis le doublon (un morceau
    peut nommer l'établissement, l'autre chiffrer le montant)."""
    gardes: list = []
    for item in items:
        jumeau = next((g for g in gardes if pareil(g, item)), None)
        if jumeau is None:
            gardes.append(item)
            continue
        for champ in type(item).model_fields:
            if getattr(jumeau, champ) in (None, "") and getattr(item, champ) not in (None, ""):
                setattr(jumeau, champ, getattr(item, champ))
    return gardes


def _dedupliquer(obs: ObservationsPatrimoine) -> ObservationsPatrimoine:
    obs.placementsFinanciers = _fusionner_pareils(
        obs.placementsFinanciers,
        lambda a, b: a.model_dump() == b.model_dump()
        or (a.type == b.type and _proche_etablissement(a.etablissement, b.etablissement)),
    )
    obs.biensImmobiliers = _fusionner_pareils(
        obs.biensImmobiliers,
        lambda a, b: a.model_dump() == b.model_dump()
        or (
            a.type == b.type
            and _proche(a.description, b.description)
            and not _valeurs_contradictoires(
                a.description, a.valeur, b.description, b.valeur
            )
        ),
    )
    obs.creditsEnCours = _fusionner_pareils(
        obs.creditsEnCours,
        lambda a, b: a.model_dump() == b.model_dump() or a.type == b.type,
    )
    # Une société est identifiée par son NOM (égalité normalisée) : le
    # chevauchement des morceaux la répète, chaque mention complète la
    # précédente. Sans nom, on ne fusionne pas : deux sociétés anonymes ne
    # sont pas la même.
    obs.societes = _fusionner_pareils(
        obs.societes,
        lambda a, b: a.model_dump() == b.model_dump()
        or (bool(a.nom) and sans_accents(a.nom or "") == sans_accents(b.nom or "")),
    )
    # Un enfant est identifié par son prénom : le RDV le répète (« Léa »,
    # puis « ma fille Léa est née en 2015 ») et chaque mention complète la
    # précédente.
    obs.enfants = _fusionner_pareils(
        obs.enfants,
        lambda a, b: a.model_dump() == b.model_dump() or _proche(a.prenom, b.prenom),
    )
    return obs


def _normaliser_types(obs: ObservationsPatrimoine) -> ObservationsPatrimoine:
    """Un type hors vocabulaire devient « Autre » (jamais une valeur que le
    front ne connaît pas) ; absent, il reste vide."""
    for item, vocabulaire in (
        *((p, TYPES_PLACEMENT) for p in obs.placementsFinanciers),
        *((b, TYPES_IMMOBILIER) for b in obs.biensImmobiliers),
        *((c, TYPES_CREDIT) for c in obs.creditsEnCours),
    ):
        if item.type is not None and item.type not in vocabulaire:
            item.type = "Autre"
    return obs


# --- Les cinq extractions ---------------------------------------------------


def _lire_morceaux(morceaux: list[str], extracteur: Extracteur, perdus: list | None) -> list:
    """`extraire_morceaux`, et les passages perdus comptés dans `perdus`."""
    resultats = extraire_morceaux(morceaux, extracteur)
    if perdus is not None:
        perdus.extend(resultats.perdus)
    return resultats


def extraire_champs_et_questionnaire(
    transcript: str,
    extracteur_champs: Extracteur,
    extracteur_questionnaire: Extracteur,
    perdus: list | None = None,
) -> tuple[dict, dict]:
    """Champs factuels (prompt 1) + questionnaire (prompt 3), fusionnés puis
    validés ensemble : les deux alimentent les mêmes règles d'application."""
    morceaux = decouper(transcript)
    brut_champs = fusionner_champs(
        _aplatir(m or {}) for m in _lire_morceaux(morceaux, extracteur_champs, perdus)
    )
    brut_questionnaire = fusionner_champs(
        _aplatir(m or {}) for m in _lire_morceaux(morceaux, extracteur_questionnaire, perdus)
    )
    # Les deux prompts ont des clés disjointes ; en cas de recouvrement
    # inattendu, le questionnaire (plus spécifique) prime.
    return _valider_champs(
        {**brut_champs, **brut_questionnaire}, transcript=transcript
    )


def extraire_patrimoine(
    transcript: str, extracteur: Extracteur, perdus: list | None = None
) -> ObservationsPatrimoine:
    """Patrimoine détaillé (listes). Robuste : un item invalide n'invalide
    pas le reste. Les morceaux sont CONCATÉNÉS puis dédoublonnés (le
    chevauchement fait réapparaître un même avoir d'un morceau à l'autre).

    Chaque ligne est ANCRÉE à sa phrase avant la déduplication : un chiffre que la phrase du
    client ne dit pas tombe (`ancrage.ancrer_ligne`), une somme qu'il veut garder ou placer
    n'est pas un avoir (`ancrage.sans_les_sommes_voulues`)."""
    transcript_plat = forme_texte(transcript)
    obs = ObservationsPatrimoine()
    for resultat in _lire_morceaux(decouper(transcript), extracteur, perdus):
        brut = resultat or {}
        for cle, cls in (
            ("placementsFinanciers", PlacementAudio),
            ("biensImmobiliers", BienAudio),
            ("creditsEnCours", CreditAudio),
            ("societes", SocieteAudio),
            ("enfants", EnfantAudio),
        ):
            for element in brut.get(cle) or []:
                try:
                    item = cls.model_validate(element)
                except ValidationError:
                    continue
                ancrer_ligne(item, transcript_plat)
                getattr(obs, cle).append(item)
    obs.placementsFinanciers = sans_les_sommes_voulues(obs.placementsFinanciers)
    return _normaliser_types(_dedupliquer(obs))


def _aplatir_notes(valeur) -> str:
    """Aplatit la réponse du modèle en puces texte, quelle que soit sa forme
    (chaîne, liste, objet imbriqué)."""
    if isinstance(valeur, str):
        return valeur.strip()
    if isinstance(valeur, list):
        return "\n".join(
            f"- {str(x).strip().lstrip('-').strip()}" for x in valeur if str(x).strip()
        )
    if isinstance(valeur, dict):
        return "\n".join(p for p in (_aplatir_notes(v) for v in valeur.values()) if p)
    return ""


def extraire_connaissance(
    transcript: str, extracteur: Extracteur, perdus: list | None = None
) -> str:
    """Notes qualitatives rangées par rubrique : « Titre rubrique »
    suivi de ses puces. Une rubrique vide n'apparaît pas."""
    morceaux = _lire_morceaux(decouper(transcript), extracteur, perdus)
    sections: list[str] = []
    for cle, titre in prompts.RUBRIQUES_CONNAISSANCE:
        blocs = [
            texte
            for morceau in morceaux
            if (texte := _aplatir_notes((morceau or {}).get(cle)))
        ]
        puces = fusionner_notes(blocs)
        if puces:
            sections.append(f"{titre}\n{puces}")
    return "\n\n".join(sections)


def _puces_sans_nombre_invente(bloc: str, assiette, millions_dits: set[float]) -> str:
    """Les puces dont chaque nombre vient du transcript.

    S'appuie sur le VERIF des nombres (`texte/verif_nombres`). Cas constaté : « 300
    millions » de chiffre d'affaires résumé en « 300 000 € ». Le million compte : le
    VERIF lit « 300 millions » comme 300, la puce doit aussi porter 300 000 000."""
    gardees = []
    for puce in bloc.splitlines():
        if orphelins(puce, assiette) or (millions_ecrits(puce) - millions_dits):
            journal.info("analyse_rdv : puce du résumé écartée, nombre sans source")
            continue
        gardees.append(puce)
    return "\n".join(gardees)


def extraire_resume(
    transcript: str, extracteur: Extracteur, perdus: list | None = None
) -> str:
    """Puces factuelles du compte rendu. Sur un RDV long, chaque morceau
    livre les siennes ; la fusion dédoublonne ce que le chevauchement
    répète. Une puce dont un nombre n'est pas dans le transcript tombe."""
    assiette = assiette_du_texte(transcript)
    # À l'oral, un horizon se dit sans le mot (« la retraite dans 8 ans ») : toute
    # durée du transcript peut devenir l'« Horizon : 8 ans » d'une puce.
    assiette.horizons |= assiette.durees
    millions_dits = nombres_dits(transcript)
    blocs = [
        _puces_sans_nombre_invente(
            _aplatir_notes((morceau or {}).get("puces")), assiette, millions_dits
        )
        for morceau in _lire_morceaux(decouper(transcript), extracteur, perdus)
    ]
    return fusionner_notes(b for b in blocs if b)


def extraire_tout(transcript: str, extracteurs: Extracteurs) -> ResultatExtraction:
    """Le pipeline complet d'extraction, sans effet de bord."""
    perdus: list = []
    champs, listes = extraire_champs_et_questionnaire(
        transcript, extracteurs.champs, extracteurs.questionnaire, perdus
    )
    return ResultatExtraction(
        champs=champs,
        listes=listes,
        patrimoine=extraire_patrimoine(transcript, extracteurs.patrimoine, perdus),
        connaissance=extraire_connaissance(transcript, extracteurs.connaissance, perdus),
        resume=extraire_resume(transcript, extracteurs.resume, perdus),
        passages_perdus=len(perdus),
    )


# --- L'extraction d'une fiche PERSONNE MORALE -------------------------------
#
# Second pipeline, disjoint du premier : un extracteur propre à la personne
# morale. Il partage tout ce qui
# est mécanique - découpage, fusion des morceaux, dépliage des enveloppes,
# validation par genre, rejet hors vocabulaire - et ne change que ce qui est
# métier : les champs, les prompts, les listes.
#
# DEUX APPELS AU MODÈLE, contre cinq pour une physique. Ni questionnaire
# investisseur (il est par contrat et par personne), ni connaissance client
# rangée par rubriques de particulier : le résumé, lui, reste celui de tout
# le monde, et le portrait se réutilise tel quel.


class TresorerieAudio(BaseModel):
    """Une ligne du tableau de trésorerie (bloc 04), telle qu'un RDV la dit."""

    support: str | None = None
    etablissement: str | None = None
    montant: float | None = None
    rendement: str | float | None = None
    echeance: str | None = None


class DetteAudio(BaseModel):
    """Un concours financier (bloc 05). Le crédit-bail en fait partie : il
    n'apparaît pas au passif du bilan en normes françaises, et un dirigeant
    qui dit « je n'ai pas de dette » peut porter des loyers restant à
    courir."""

    concours: str | None = None
    etablissement: str | None = None
    crd: float | None = None
    taux: str | float | None = None
    echeance: str | None = None
    mensualite: float | None = None


class BeneficiaireAudio(BaseModel):
    """Une personne physique qui DÉTIENT la société (bloc 07).

    Elle ne devient JAMAIS une fiche par l'analyse : un bénéficiaire effectif
    est une personne du CRM, reliée par table, avec sa pièce d'identité et
    son feuillet assureur. L'analyse ne fait que le PROPOSER, le conseiller
    tranche.
    """

    nom: str | None = None
    prenom: str | None = None
    dateNaissance: str | None = None
    lieuNaissance: str | None = None
    partDetenue: str | float | None = None


class ObservationsSociete(BaseModel):
    tresorerie: list[TresorerieAudio] = []
    dettes: list[DetteAudio] = []
    beneficiaires: list[BeneficiaireAudio] = []


@dataclass
class ExtracteursSociete:
    """Les quatre appels du pipeline société, injectables (tests : stubs sans
    réseau). `resume` est celui de tout le monde : un compte rendu de
    rendez-vous se résume pareil, qu'on ait en face une personne ou une
    entreprise. `connaissance` a son cadrage à elle : ce qui
    contraint le placement de la trésorerie d'une entreprise n'est pas ce
    qui contraint le patrimoine d'un particulier."""

    champs: Extracteur
    tableaux: Extracteur
    connaissance: Extracteur
    resume: Extracteur


def extracteurs_societe_mistral() -> ExtracteursSociete:
    """Les extracteurs société de production. Importe tard, comme son
    jumeau : le module doit se charger sans clé."""
    from app.services.mistral_ocr import ClientMistral

    client = ClientMistral()
    return ExtracteursSociete(
        champs=lambda t: client.extraire_conversation(
            t, prompts.PROMPT_SOCIETE_CHAMPS, garder=True
        ),
        tableaux=lambda t: client.extraire_conversation(
            t, prompts.PROMPT_SOCIETE_TABLEAUX, garder=True
        ),
        connaissance=lambda t: client.extraire_conversation(
            t, prompts.PROMPT_SOCIETE_CONNAISSANCE, garder=True
        ),
        resume=lambda t: client.extraire_conversation(t, prompts.PROMPT_RESUME, garder=True),
    )


@dataclass
class ResultatExtractionSociete:
    """Ce que le transcript d'un rendez-vous de société a livré, validé."""

    # {champ: {"valeur", "certitude", "citation"}} : les scalaires des blocs
    # 03 à 06, déjà canoniques (montants en chaînes, vocabulaires vérifiés).
    champs: dict
    # {champ: [{"valeur", ...}]} : `objectifsContrat`, seul choix multiple.
    listes: dict
    observations: ObservationsSociete
    connaissance: str
    resume: str
    passages_perdus: int = 0


def extraire_champs_societe(
    transcript: str, extracteur: Extracteur, perdus: list | None = None
) -> tuple[dict, dict]:
    """Les scalaires et les objectifs de la fiche société (prompt 1 société).

    MÊME validation que la fiche physique, sur d'AUTRES registres : c'est
    tout l'intérêt d'avoir paramétré `_valider_champs`.
    """
    brut = fusionner_champs(
        _aplatir(m or {})
        for m in _lire_morceaux(decouper(transcript), extracteur, perdus)
    )
    return _valider_champs(
        brut, CHAMPS_SOCIETE_FICHE, CHAMPS_SOCIETE_LISTES, transcript=transcript
    )


def _normaliser_types_societe(obs: ObservationsSociete) -> ObservationsSociete:
    """Un support ou un concours hors liste retombe sur « Autre » plutôt
    que d'être jeté : la ligne porte un montant et un établissement, et
    « Autre » est justement la case du référentiel prévue pour ça."""
    for ligne in obs.tresorerie:
        if ligne.support not in TYPES_TRESORERIE:
            ligne.support = "Autre"
    for ligne in obs.dettes:
        if ligne.concours not in TYPES_CONCOURS:
            ligne.concours = "Autre"
    return obs


def _dedupliquer_societe(obs: ObservationsSociete) -> ObservationsSociete:
    """Le chevauchement des morceaux fait réapparaître une même ligne d'un
    morceau à l'autre. On dédoublonne sur ce qui IDENTIFIE la ligne : le
    support et son établissement, le concours et son établissement, le nom
    et le prénom d'un bénéficiaire. Deux comptes courants dans deux banques
    restent deux lignes."""
    obs.tresorerie = _fusionner_pareils(
        obs.tresorerie,
        lambda a, b: a.support == b.support
        and _proche_etablissement(a.etablissement, b.etablissement),
    )
    obs.dettes = _fusionner_pareils(
        obs.dettes,
        lambda a, b: a.concours == b.concours
        and _proche_etablissement(a.etablissement, b.etablissement),
    )
    obs.beneficiaires = _fusionner_pareils(
        obs.beneficiaires,
        lambda a, b: _proche(a.nom, b.nom) and _proche(a.prenom, b.prenom),
    )
    return obs


def extraire_observations_societe(
    transcript: str, extracteur: Extracteur, perdus: list | None = None
) -> ObservationsSociete:
    """Trésorerie, dettes et bénéficiaires effectifs (prompt 2 société).
    Robuste : une ligne invalide n'invalide pas le reste."""
    obs = ObservationsSociete()
    for resultat in _lire_morceaux(decouper(transcript), extracteur, perdus):
        brut = resultat or {}
        for cle, cls in (
            ("tresorerie", TresorerieAudio),
            ("dettes", DetteAudio),
            ("beneficiaires", BeneficiaireAudio),
        ):
            for element in brut.get(cle) or []:
                try:
                    item = cls.model_validate(element)
                except ValidationError:
                    continue
                getattr(obs, cle).append(item)
    return _normaliser_types_societe(_dedupliquer_societe(obs))


def extraire_tout_societe(
    transcript: str, extracteurs: ExtracteursSociete
) -> ResultatExtractionSociete:
    """Le pipeline complet d'une fiche société, sans effet de bord."""
    perdus: list = []
    champs, listes = extraire_champs_societe(transcript, extracteurs.champs, perdus)
    return ResultatExtractionSociete(
        champs=champs,
        listes=listes,
        observations=extraire_observations_societe(
            transcript, extracteurs.tableaux, perdus
        ),
        # Le MÊME découpage en rubriques que la fiche physique : ce sont les
        # sept titres que le conseiller lit, et son écran ne sait afficher
        # que ceux-là. Seul le cadrage du prompt change.
        connaissance=extraire_connaissance(transcript, extracteurs.connaissance, perdus),
        resume=extraire_resume(transcript, extracteurs.resume, perdus),
        passages_perdus=len(perdus),
    )
