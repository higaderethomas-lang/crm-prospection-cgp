"""Ranger une pièce déposée en groupe dans la conformité du cabinet : son type,
la personne ou le partenaire qu'elle vise (dépôt groupé : plusieurs fichiers
d'un coup).

La doctrine :

1. **Déterministe, toujours joué.** Le nom du fichier d'abord, puis les
   `LIGNES_TITRE` premières lignes du texte, dans l'ordre : le titre est en
   haut et l'emporte sur le corps. Aucune clé ni réseau.
2. **Le modèle, seulement si l'étage 1 n'a pas tranché** et si la clé Mistral
   est posée. Injoignable ou en erreur : l'étage 1 est rendu, sans lever.

**Jamais de pile ou face** : deux types sur le même niveau (le nom du fichier,
ou une même ligne du texte) = « je ne sais pas », les candidats remontent au
CGP. Seuls les codes exigés pour ce cabinet sont candidats.

Service pur : rien n'est écrit, la décision de déposer revient au routeur, et
aucune valeur n'est opposable avant la validation du CGP.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from app.services.conformite_cabinet.mappage import PIECES
from app.services.ia import fabrique as fabrique_ia
from app.services.mistral_ocr import MODELE_EXTRACTION as MODELE

journal = logging.getLogger(__name__)

# Le titre vit en tête.
LIGNES_TITRE = 40
# Le texte servi au modèle : la tête suffit à dire ce qu'est la pièce.
LIMITE_TEXTE_MODELE = 6_000
DELAI_SECONDES = 60.0

# Motifs par code de pièce, sur le texte sans accents en minuscules. Mots entiers : « information » n'est pas « formation ».
MOTIFS: tuple[tuple[str, str], ...] = (
    ("attestation_orias", r"\borias\b"),
    ("rc_pro", r"\b(?:responsabilite civile professionnelle|rc ?pro)\b"),
    ("kbis", r"\bk ?bis\b"),
    ("statuts", r"\bstatuts\b"),
    ("organigramme", r"\borganigramme\b"),
    ("casier_judiciaire", r"\b(?:casier judiciaire|bulletin n.? ?3)\b"),
    ("attestation_habilitation", r"\bhabilitation\b"),
    ("formation", r"\bformations?\b"),
    ("adhesion_association", r"\b(?:adhesion|association)\b"),
    ("garantie_financiere", r"\b(?:garantie financiere|non.maniement)\b"),
    ("classification_lcbft", r"\bclassification des risques\b"),
    ("procedures_internes", r"\bprocedures internes\b"),
    ("registre_reclamations", r"\breclamations?\b"),
    ("politique_conflits", r"\bconflits? d.interets?\b"),
    ("registre_rgpd", r"\b(?:rgpd|registre des traitements)\b"),
    ("conventions_partenaires", r"\bconvention (?:de courtage|de distribution)\b"),
    ("analyse_marche", r"\banalyse de marche\b"),
    ("programme_activite", r"\bprogramme d.activite\b"),
)
# Dans le texte, « ORIAS » et « association » figurent dans l'en-tête ou le
# pied de presque tout courrier de CGP (« ORIAS n° ... », « membre de
# l'association CNCEF ») : ils n'y font un titre que dans leur forme d'intitulé.
# Au nom du fichier, la forme courte vaut.
MOTIFS_DU_TEXTE: dict[str, str] = {
    "attestation_orias": r"\b(?:attestation|certificat) d.(?:immatriculation|inscription)\b"
    r"|\bregistre (?:unique )?des intermediaires\b",
    "adhesion_association": r"\b(?:attestation|certificat|bulletin) d.adhesion\b"
    r"|\badhesion a (?:une|l.) ?association\b",
}
_MOTIFS = tuple((code, re.compile(motif)) for code, motif in MOTIFS)
_MOTIFS_TEXTE = tuple(
    (code, re.compile(MOTIFS_DU_TEXTE.get(code, motif))) for code, motif in MOTIFS
)
# Ligne d'identifiants (en-tête, pied de lettre) : jamais un titre.
_IDENTIFIANTS = re.compile(r"\b(?:orias|siren|siret|rcs|tva)\b\D{0,25}\d{3}")
# RGPD art. 10 : un texte qui parle de casier ne part
# jamais au modèle, même quand l'étage 1 n'a pas tranché.
_CASIER = dict(_MOTIFS)["casier_judiciaire"]

LIBELLES = {p.code: p.libelle for p in PIECES}
PAR_PERSONNE = frozenset(p.code for p in PIECES if p.par_personne)
PAR_PARTENAIRE = frozenset(p.code for p in PIECES if p.par_partenaire)

NON_RECONNU = "Type de pièce non reconnu"
PERSONNE_ABSENTE = "Personne concernée non retrouvée"
PARTENAIRE_ABSENT = "Partenaire non retrouvé parmi les assureurs du cabinet"
TITRE_DIVERGENT = "Le titre du document indique : {}"


@dataclass
class Rangement:
    code: str | None
    utilisateur_id: uuid.UUID | None = None
    assureur_id: uuid.UUID | None = None
    certitude: str = "a_confirmer"  # "sure" | "a_confirmer"
    candidats: list[str] = field(default_factory=list)
    motif: str | None = None


def normaliser(valeur: str) -> str:
    """Minuscules, sans accents, apostrophes unifiées."""
    sans_accents = "".join(
        c for c in unicodedata.normalize("NFD", valeur) if unicodedata.category(c) != "Mn"
    )
    return sans_accents.lower().replace("’", "'").replace("ʼ", "'")


def _nom_lisible(nom_fichier: str) -> str:
    """« attestation_rc-pro.pdf » -> « attestation rc pro » : l'extension
    tombe, les séparateurs de nom de fichier deviennent des espaces."""
    base = re.sub(r"\.[a-z0-9]{2,4}$", "", normaliser(nom_fichier))
    return re.sub(r"\s+", " ", re.sub(r"[_.\-]+", " ", base)).strip()


def _codes_de(niveau: str) -> set[str]:
    """Les codes que porte un nom de fichier (formes courtes comprises)."""
    return {code for code, motif in _MOTIFS if motif.search(niveau)}


def _lire_tete(lignes: list[str]) -> tuple[set[str], dict[str, int]]:
    """Les codes du titre, et le nombre de lignes de la tête où chaque code
    revient. Le titre est la première ligne qui porte un motif ; un titre
    coupé sur deux lignes (« responsabilité civile / professionnelle ») se lit
    sur la ligne où il commence (recherche sur le texte joint, chaque code à sa
    première occurrence). Les lignes d'identifiants sont sautées."""
    lignes = [re.sub(r"\s+", " ", ligne).strip() for ligne in lignes]
    lignes = [ligne for ligne in lignes if ligne and not _IDENTIFIANTS.search(ligne)]
    debuts: list[int] = []
    joint = ""
    for ligne in lignes:
        debuts.append(len(joint))
        joint += ligne + " "
    premieres: dict[str, int] = {}
    comptes: dict[str, int] = {}
    for code, motif in _MOTIFS_TEXTE:
        trouve = motif.search(joint)
        if trouve:
            premieres[code] = max(i for i, d in enumerate(debuts) if d <= trouve.start())
            comptes[code] = max(1, sum(1 for ligne in lignes if motif.search(ligne)))
    if not premieres:
        return set(), comptes
    ligne_titre = min(premieres.values())
    return {code for code, ligne in premieres.items() if ligne == ligne_titre}, comptes


def code_au_nom(nom_fichier: str, codes_exiges: Iterable[str]) -> str | None:
    """Le code que le seul nom du fichier tranche parmi les exigés, ou `None`.
    Le routeur ne lance l'OCR du dépôt groupé que sur un nom qui range déjà la
    pièce hors casier."""
    tranche = _trancher(_codes_de(_nom_lisible(nom_fichier)), set(codes_exiges))
    return tranche.code if tranche is not None else None


def _trancher(trouves: set[str], exiges: set[str]) -> Rangement | None:
    """`None` : rien à ce niveau, on passe au suivant."""
    if not trouves:
        return None
    retenus = sorted(trouves & exiges)
    if len(retenus) == 1:
        return Rangement(code=retenus[0], certitude="sure")
    if len(retenus) > 1:
        libelles = ", ".join(LIBELLES[c] for c in retenus)
        return Rangement(code=None, candidats=retenus, motif=f"Plusieurs types possibles : {libelles}")
    libelles = ", ".join(LIBELLES[c] for c in sorted(trouves))
    return Rangement(code=None, motif=f"Pièce non demandée pour ce cabinet : {libelles}")


def _mots(texte: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normaliser(texte))


def _contient(mots: list[str], suite: list[str]) -> bool:
    """`suite` retrouvée d'un tenant, mots entiers."""
    n = len(suite)
    return n > 0 and any(mots[i : i + n] == suite for i in range(len(mots) - n + 1))


def _personne(
    sources: list[list[str]], personnes: Sequence[tuple[uuid.UUID, str, str]]
) -> tuple[uuid.UUID | None, bool]:
    """La personne visée et si elle est nommée. Le nom de famille désigne,
    le prénom ne fait que départager deux homonymes : « Julien » seul ne
    désigne ni MARTIN ni DUBOIS."""
    for mots in sources:
        par_nom = [p for p in personnes if _contient(mots, _mots(p[2]))]
        if len(par_nom) > 1:
            par_nom = [p for p in par_nom if _contient(mots, _mots(p[1]))]
        if len(par_nom) == 1:
            return par_nom[0][0], True
        if par_nom:
            return None, False
    # Une seule personne au cabinet : elle, mais à confirmer.
    if len(personnes) == 1:
        return personnes[0][0], False
    return None, False


def _partenaire(
    sources: list[list[str]], partenaires: Sequence[tuple[uuid.UUID, str]]
) -> uuid.UUID | None:
    """Le nom d'un assureur du cabinet retrouvé d'un tenant ; deux = aucun.
    Jamais de partenaire par défaut : une convention d'un assureur absent de
    la liste ne se pose pas sur le seul assureur du cabinet."""
    for mots in sources:
        trouves = [a for a in partenaires if _contient(mots, _mots(a[1]))]
        if len(trouves) == 1:
            return trouves[0][0]
        if trouves:
            return None
    return None


# --- Étage 2 ----------------------------------------------------------------

CONSIGNE = """Tu ranges une pièce de conformité d'un cabinet de gestion de \
patrimoine. Dis de quelle pièce il s'agit, parmi exactement ces codes :
{codes}

Rends {{"code": "<un des codes>"}}, ou {{"code": null}} si le document n'est \
clairement aucune de ces pièces ou si tu hésites entre deux.

Nom du fichier : {nom_fichier}

--- DOCUMENT ---
{texte}
--- FIN DU DOCUMENT ---
"""


def configure() -> bool:
    return fabrique_ia.configure()


def _client():
    """Isolé ici pour que les tests le doublent : aucun test n'appelle Mistral."""
    return fabrique_ia.client_modele(timeout=DELAI_SECONDES, max_retries=1)


def _interroger_modele(nom_fichier: str, texte: str, exiges: list[str]) -> str | None:
    """Le code choisi par le modèle parmi `exiges`, ou `None`. Ne lève jamais :
    l'étage 2 est un supplément (clé refusée comprise, le dépôt groupé ne
    doit pas tomber pour un fichier)."""
    schema = {
        "type": "object",
        "properties": {"code": {"anyOf": [{"type": "string", "enum": exiges}, {"type": "null"}]}},
        "required": ["code"],
        "additionalProperties": False,
    }
    codes = "\n".join(f"- {c} : {LIBELLES[c]}" for c in exiges)
    try:
        reponse = _client().messages.create(
            model=MODELE,
            max_tokens=200,
            output_config={"format": {"type": "json_schema", "schema": schema}},
            messages=[
                {
                    "role": "user",
                    "content": CONSIGNE.format(
                        codes=codes, nom_fichier=nom_fichier, texte=texte[:LIMITE_TEXTE_MODELE]
                    ),
                }
            ],
        )
        if getattr(reponse, "stop_reason", None) != "end_turn":
            return None
        brut = "".join(b.text for b in reponse.content if getattr(b, "type", None) == "text")
        code = json.loads(brut).get("code")
    except Exception:  # noqa: BLE001 - étage facultatif, l'étage 1 fait foi
        journal.warning("rangement : le modèle n'a pas servi", exc_info=True)
        return None
    return code if code in exiges else None


def ranger(
    nom_fichier: str,
    texte: str,
    codes_exiges: Iterable[str],
    personnes: Sequence[tuple[uuid.UUID, str, str]],
    partenaires: Sequence[tuple[uuid.UUID, str]],
) -> Rangement:
    """Le type de la pièce et sa cible. `personnes` : `(id, prénom, nom)` des
    personnes du cabinet ; `partenaires` : `(id, nom)` des assureurs du
    cabinet (`evaluation._partenaires`). N'écrit rien."""
    exiges = set(codes_exiges)
    nom = _nom_lisible(nom_fichier)
    lignes = [normaliser(ligne) for ligne in texte.splitlines()[:LIGNES_TITRE]]

    titre, comptes = _lire_tete(lignes)
    par_nom = _trancher(_codes_de(nom), exiges)
    par_titre = _trancher(titre, exiges)
    resultat = par_nom or par_titre or Rangement(code=None, motif=NON_RECONNU)
    if resultat is par_nom and resultat.code and par_titre and par_titre.code not in (
        None, resultat.code,
    ):
        # Le nom du fichier et le titre se contredisent : le nom l'emporte,
        # mais le CGP relit.
        resultat.certitude = "a_confirmer"
        resultat.motif = TITRE_DIVERGENT.format(LIBELLES[par_titre.code])
    elif resultat is par_titre and resultat.code and any(
        n >= comptes[resultat.code]
        for c, n in comptes.items()
        if c != resultat.code and c in exiges
    ):
        # Titre isolé contre un autre type au moins aussi présent : signal faible.
        resultat.certitude = "a_confirmer"

    non_demandee = resultat.code is None and (resultat.motif or "").startswith("Pièce non demandée")
    if (
        resultat.code is None
        and not non_demandee
        and exiges
        and texte.strip()
        and configure()
        and not _CASIER.search(normaliser(texte))
    ):
        choisi = _interroger_modele(nom_fichier, texte, sorted(exiges))
        if choisi is not None:
            # Ce que la machine devine se relit : jamais « sûr ».
            resultat = Rangement(code=choisi, certitude="a_confirmer")

    if resultat.code is None:
        return resultat

    sources = [_mots(nom), _mots(texte)]
    if resultat.code in PAR_PERSONNE:
        resultat.utilisateur_id, nommee = _personne(sources, personnes)
        if not nommee:
            resultat.certitude = "a_confirmer"
        if resultat.utilisateur_id is None:
            resultat.motif = PERSONNE_ABSENTE
    elif resultat.code in PAR_PARTENAIRE:
        resultat.assureur_id = _partenaire(sources, partenaires)
        if resultat.assureur_id is None:
            resultat.certitude = "a_confirmer"
            resultat.motif = PARTENAIRE_ABSENT
    return resultat
