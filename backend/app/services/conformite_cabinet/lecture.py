"""Lecture OCR Mistral des pièces de conformité du cabinet, par type de pièce.

Service pur : la porte de l'IA (plafond du jour, journal, `cabinet_courant`)
est déjà dans `ClientMistral._envoyer`; le plafond par cabinet
(`plafond.noter_cabinet`) est posé par l'appelant API avant `lire`.
Les valeurs lues se PROPOSENT au CGP, jamais ne s'écrivent sans sa
validation. Laisse remonter `mistral_ocr.ErreurMistral`.
"""

import re
import unicodedata
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.services.conformite_cabinet.mappage import PIECES
from app.services.mistral_ocr import ClientMistral, _extraire_ancre, configure
from app.services.securite_fichiers import texte_pdf_borne


class LuRcPro(BaseModel):
    assureur: str | None = None
    numero_police: str | None = None
    montant_sinistre: float | None = None
    montant_annee: float | None = None
    date_debut: str | None = None
    date_fin: str | None = None
    statuts_couverts: list[str] | None = None


class LuOrias(BaseModel):
    numero_orias: str | None = None
    categories: list[str] | None = None
    date_fin: str | None = None


class LuFormation(BaseModel):
    nom_personne: str | None = None
    heures: float | None = None
    date_formation: str | None = None
    organisme: str | None = None
    intitule: str | None = None
    statuts_couverts: list[str] | None = None


class LuAdhesion(BaseModel):
    association: str | None = None
    numero_adherent: str | None = None
    date_fin: str | None = None


class LuHabilitation(BaseModel):
    """Attestation d'habilitation, qui porte la carte T."""

    nom_personne: str | None = None
    numero_carte: str | None = None
    date_fin: str | None = None


class LuGarantie(BaseModel):
    garant: str | None = None
    montant: float | None = None
    date_fin: str | None = None
    non_maniement: bool | None = None


class LuKbis(BaseModel):
    denomination: str | None = None
    siren: str | None = None
    date_document: str | None = None


class LuDocumentDate(BaseModel):
    # Sans consigne, « Dernière revue : 15/01/2026 » et
    # « Registre arrêté au 31/10/2026 » étaient lus en date de fin (périmé).
    intitule: str | None = None
    date_document: str | None = Field(
        None,
        description="Date d'établissement, de mise à jour, de dernière revue "
        "ou d'arrêté du document.",
    )
    date_fin: str | None = Field(
        None,
        description="Date de fin de validité seulement si le document l'écrit "
        "explicitement (valable jusqu'au, expire le), sinon null.",
    )


SCHEMAS: dict[str, type[BaseModel]] = {
    "attestation_orias": LuOrias,
    "rc_pro": LuRcPro,
    "formation": LuFormation,
    "adhesion_association": LuAdhesion,
    "attestation_habilitation": LuHabilitation,
    "garantie_financiere": LuGarantie,
    "kbis": LuKbis,
}

CODES_PIECES = frozenset(p.code for p in PIECES)

# Motif (mots entiers, libellé sans accent en minuscules) -> code de statut,
# None = libellé reconnu puis ignoré. Ni CIF ni IOBSP ici : AMF/CIF et crédit/IOBSP se lisent pour être écartés, et le
# crédit passe AVANT la carte T (« crédit immobilier » n'est pas la carte T).
# Mots entiers : « spécifique » ne contient pas « cif », « Elias » pas « ias ».
_MOTS_STATUT: tuple[tuple[re.Pattern[str], str | None], ...] = tuple(
    (re.compile(motif), code)
    for motif, code in (
        (r"\b(dda|ias|coa|assurances?)\b", "coa"),
        (r"\b(amf|cif)\b", None),
        (r"\b(credit\w*|iobsp)\b", None),
        (r"\b(hoguet|carte[ _]t|immobilier\w*)\b", "carte_t"),
    )
)


@dataclass
class Lecture:
    valeurs: dict
    mode: str  # "ocr" | "manuel"


def _sans_accent(libelle: str) -> str:
    decompose = unicodedata.normalize("NFD", str(libelle).lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _normaliser_statuts(libelles: list[str] | None) -> list[str] | None:
    """Codes de statut reconnus, dans l'ordre de lecture. Aucun libellé
    reconnu sur une entrée non vide : None (« non lu » pour le CGP, pas
    une liste vide qui dirait « aucun statut »)."""
    if libelles is None:
        return None
    codes: list[str] = []
    for libelle in libelles:
        bas = _sans_accent(libelle)
        for motif, code in _MOTS_STATUT:
            if motif.search(bas):
                if code is not None and code not in codes:
                    codes.append(code)
                break
    if libelles and not codes:
        return None
    return codes


def lire(contenu: bytes, mime: str, code: str) -> Lecture:
    """Couche texte du PDF d'abord, OCR si elle est vide, puis extraction."""
    if code not in CODES_PIECES:
        raise ValueError(f"pièce inconnue : {code}")
    if not configure():
        return Lecture({}, "manuel")
    texte = texte_pdf_borne(contenu) if mime == "application/pdf" else ""
    if not texte.strip():
        texte = ClientMistral().ocr(contenu, mime)
    return lire_depuis_texte(texte, code)


def lire_depuis_texte(texte: str, code: str) -> Lecture:
    """Extraction sur un texte déjà obtenu (dépôt groupé : le texte lu pour
    ranger la pièce ne repasse pas par l'OCR). Texte vide ou clé absente :
    lecture manuelle."""
    if code not in CODES_PIECES:
        raise ValueError(f"pièce inconnue : {code}")
    if not configure() or not texte.strip():
        return Lecture({}, "manuel")
    schema = SCHEMAS.get(code, LuDocumentDate)
    # ANCRÉE AU TEXTE LU : une `date_fin` inventée (RC pro, ORIAS, garantie)
    # nourrirait le calendrier des échéances ; absente du texte, elle est
    # retirée (`mistral_ocr._extraire_ancre`).
    valeurs = schema.model_validate(_extraire_ancre(ClientMistral(), texte, schema)).model_dump()
    if "statuts_couverts" in valeurs:
        valeurs["statuts_couverts"] = _normaliser_statuts(valeurs["statuts_couverts"])
        # Le modèle laisse parfois les statuts vides alors que l'intitulé
        # les nomme (« Formation continue IAS », « Transaction immobilière »).
        if valeurs["statuts_couverts"] is None and valeurs.get("intitule"):
            valeurs["statuts_couverts"] = _normaliser_statuts([valeurs["intitule"]])
    return Lecture(valeurs, "ocr")
