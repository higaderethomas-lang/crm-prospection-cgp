"""Mappage pièce x agrément (tableau récapitulatif des pièces de conformité).

Module pur : aucune lecture en base, il prend un `Cabinet` déjà chargé. Le
mappage vit ici en données (la table `PIECES`), pas en conditions éparses :
ajouter une pièce, c'est ajouter une ligne.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.models.organisation import Cabinet

# Ni CIF ni IOBSP : les CGP de l'application ne détiennent ni l'un ni
# l'autre. La carte T est portée par la structure qui habilite le cabinet :
# le cabinet fournit l'attestation d'habilitation et la formation immobilière.
AGREMENTS = ("coa", "carte_t")

# Date de la grille réglementaire qui fonde les seuils ci-dessous.
SEUILS_DATES = "2026-10-29"

# RC pro IAS (COA) : (par sinistre, par an) en euros. Carte T : portée par
# la structure qui habilite, aucune RC pro propre au cabinet.
SEUILS_RC_PRO: dict[str, tuple[int, int]] = {"coa": (1_500_000, 2_000_000)}
# Garantie financière IAS, si le cabinet encaisse des fonds.
SEUILS_GARANTIE = {"coa": 115_000}
# Heures de formation par personne et par année civile.
HEURES_FORMATION = {"coa": 15, "carte_t": 14}
# Carte T : 14 h dans l'année OU 42 h sur les trois dernières années civiles.
HEURES_CARTE_T_TRIENNAL = 42

Condition = Callable[[Cabinet], bool]


def _toujours(_cabinet: Cabinet) -> bool:
    return True


def _si_encaisse(cabinet: Cabinet) -> bool:
    return bool(cabinet.encaisse_des_fonds)


def _si_categorie_c(cabinet: Cabinet) -> bool:
    return cabinet.categorie_courtier == "c"


@dataclass(frozen=True)
class PieceExigee:
    code: str
    libelle: str
    # agrément -> condition d'exigence ; un agrément absent n'exige pas la pièce.
    exigee_par: dict[str, Condition]
    # "expiration" | "annuelle" | "permanente"
    echeance: str
    par_personne: bool = False
    par_partenaire: bool = False
    # Toutes les pièces passent par la lecture (spec) : "présence" décrit le contrôle légal.
    lisible: bool = True
    # Pièce du socle commun, hors tableau par agrément.
    socle_note: bool = False


# Exigences de la COA seule : le socle et la RC pro sont des exigences de la
# COA ; un cabinet carte T seule (improbable) ne doit que l'habilitation et
# la formation.
_COA = {"coa": _toujours}

PIECES: tuple[PieceExigee, ...] = (
    PieceExigee("attestation_orias", "Attestation ORIAS de l'année", _COA, "annuelle"),
    PieceExigee("rc_pro", "Attestation RC pro", _COA, "annuelle"),
    PieceExigee(
        "garantie_financiere",
        "Garantie financière ou attestation de non-maniement de fonds",
        {"coa": _si_encaisse},
        "annuelle",
    ),
    PieceExigee("adhesion_association", "Adhésion association agréée", _COA, "annuelle"),
    PieceExigee(
        "attestation_habilitation",
        "Attestation d'habilitation (carte T)",
        {"carte_t": _toujours},
        "annuelle",
        par_personne=True,
    ),
    PieceExigee(
        "formation",
        "Attestations de formation, par personne",
        {"coa": _toujours, "carte_t": _toujours},
        "annuelle",
        par_personne=True,
    ),
    PieceExigee(
        "analyse_marche",
        "Traçabilité de l'analyse de marché",
        {"coa": _si_categorie_c},
        "annuelle",
    ),
    PieceExigee("classification_lcbft", "Classification des risques LCB-FT", _COA, "annuelle"),
    PieceExigee(
        "procedures_internes", "Procédures internes (kit de l'association)", _COA, "annuelle"
    ),
    PieceExigee(
        "registre_reclamations", "Registre et procédure des réclamations", _COA, "permanente"
    ),
    PieceExigee(
        "politique_conflits", "Politique et registre des conflits d'intérêts", _COA, "annuelle"
    ),
    PieceExigee("registre_rgpd", "Registre RGPD et mentions d'information", _COA, "annuelle"),
    PieceExigee(
        "conventions_partenaires",
        "Conventions partenaires (assureurs, plateformes, prêteurs, promoteurs)",
        _COA,
        "permanente",
        par_partenaire=True,
    ),
    # Socle commun, hors tableau par agrément.
    PieceExigee("kbis", "Kbis de moins de 3 mois", _COA, "expiration", socle_note=True),
    PieceExigee("statuts", "Statuts", _COA, "permanente", socle_note=True),
    PieceExigee("organigramme", "Organigramme", _COA, "permanente", socle_note=True),
    PieceExigee(
        "casier_judiciaire",
        "Casier judiciaire des dirigeants et des personnes en contact client",
        _COA,
        "expiration",
        par_personne=True,
        socle_note=True,
    ),
)


def agrements_detenus(cabinet: Cabinet) -> list[str]:
    """Agréments déclarés par le cabinet, dans l'ordre de `AGREMENTS`."""
    return [a for a in AGREMENTS if getattr(cabinet, f"agrement_{a}", False)]


def pieces_exigees(cabinet: Cabinet) -> list[tuple[PieceExigee, list[str]]]:
    """Chaque pièce exigée, avec les agréments détenus qui l'exigent."""
    detenus = agrements_detenus(cabinet)
    resultat = []
    for piece in PIECES:
        exigeants = [a for a in detenus if a in piece.exigee_par and piece.exigee_par[a](cabinet)]
        if exigeants:
            resultat.append((piece, exigeants))
    return resultat


def bloc_de(
    agrements_exigeants: list[str], detenus: list[str], piece: PieceExigee | None = None
) -> str:
    """`"socle"` pour une pièce du socle commun (exigée par la COA seule,
    elle reste au socle) ou exigée par tous les
    agréments détenus (au moins deux), sinon le premier agrément exigeant
    dans l'ordre `AGREMENTS`. Sans agrément exigeant hors socle : ValueError."""
    if piece is not None and piece.socle_note:
        return "socle"
    exigeants = [a for a in AGREMENTS if a in agrements_exigeants]
    if not exigeants:
        raise ValueError("bloc_de : aucun agrément exigeant pour une pièce hors socle commun")
    if len(detenus) >= 2 and all(a in exigeants for a in detenus):
        return "socle"
    return exigeants[0]
