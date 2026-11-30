"""Mappage pièce x agrément (tableau récapitulatif des pièces de conformité).

Module pur : aucune lecture en base, il prend un `Cabinet` déjà chargé. Le
mappage vit ici en données (la table `PIECES`), pas en conditions éparses :
ajouter une pièce, c'est ajouter une ligne.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.models.organisation import Cabinet

# CIF, COA et carte T ; pas d'IOBSP, que les CGP de l'application ne détiennent
# pas. La carte T est portée par la structure qui habilite le cabinet : le
# cabinet fournit l'attestation d'habilitation et la formation immobilière.
# L'ordre compte : une pièce commune se range sous le premier agrément exigeant.
AGREMENTS = ("cif", "coa", "carte_t")

# Date de la grille réglementaire qui fonde les seuils ci-dessous.
SEUILS_DATES = "2026-10-29"

# RC pro : (par sinistre, par an) en euros, CIF puis IAS (COA). Carte T :
# portée par la structure qui habilite, aucune RC pro propre au cabinet.
SEUILS_RC_PRO: dict[str, tuple[int, int]] = {
    "cif": (150_000, 300_000),
    "coa": (1_500_000, 2_000_000),
}
# Garantie financière IAS, si le cabinet encaisse des fonds. Le CIF ne peut
# pas en détenir : aucun montant, seule l'attestation de non-maniement.
SEUILS_GARANTIE = {"coa": 115_000}
# Heures de formation par personne et par année civile.
HEURES_FORMATION = {"cif": 7, "coa": 15, "carte_t": 14}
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


# Exigences du CIF et de la COA : le socle et la RC pro sont communs aux deux ;
# un cabinet carte T seule (improbable) ne doit que l'habilitation et la
# formation.
_CIF_OU_COA = {"cif": _toujours, "coa": _toujours}

PIECES: tuple[PieceExigee, ...] = (
    PieceExigee("attestation_orias", "Attestation ORIAS de l'année", _CIF_OU_COA, "annuelle"),
    PieceExigee("rc_pro", "Attestation RC pro", _CIF_OU_COA, "annuelle"),
    PieceExigee(
        "programme_activite", "Programme d'activité CIF", {"cif": _toujours}, "permanente"
    ),
    # Un CIF ne reçoit pas de fonds : l'attestation de non-maniement est
    # toujours exigée de lui ; la COA ne la doit que si elle encaisse.
    PieceExigee(
        "garantie_financiere",
        "Garantie financière ou attestation de non-maniement de fonds",
        {"cif": _toujours, "coa": _si_encaisse},
        "annuelle",
    ),
    # Une seule pièce, quelle que soit l'association (CIF ou COA).
    PieceExigee("adhesion_association", "Adhésion association agréée", _CIF_OU_COA, "annuelle"),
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
        {"cif": _toujours, "coa": _toujours, "carte_t": _toujours},
        "annuelle",
        par_personne=True,
    ),
    PieceExigee(
        "analyse_marche",
        "Traçabilité de l'analyse de marché",
        {"coa": _si_categorie_c},
        "annuelle",
    ),
    PieceExigee("classification_lcbft", "Classification des risques LCB-FT", _CIF_OU_COA, "annuelle"),
    PieceExigee(
        "procedures_internes", "Procédures internes (kit de l'association)", _CIF_OU_COA, "annuelle"
    ),
    PieceExigee(
        "registre_reclamations", "Registre et procédure des réclamations", _CIF_OU_COA, "permanente"
    ),
    PieceExigee(
        "politique_conflits", "Politique et registre des conflits d'intérêts", _CIF_OU_COA, "annuelle"
    ),
    PieceExigee("registre_rgpd", "Registre RGPD et mentions d'information", _CIF_OU_COA, "annuelle"),
    PieceExigee(
        "conventions_partenaires",
        "Conventions partenaires (assureurs, plateformes, prêteurs, promoteurs)",
        _CIF_OU_COA,
        "permanente",
        par_partenaire=True,
    ),
    # Socle commun, hors tableau par agrément.
    PieceExigee("kbis", "Kbis de moins de 3 mois", _CIF_OU_COA, "expiration", socle_note=True),
    PieceExigee("statuts", "Statuts", _CIF_OU_COA, "permanente", socle_note=True),
    PieceExigee("organigramme", "Organigramme", _CIF_OU_COA, "permanente", socle_note=True),
    PieceExigee(
        "casier_judiciaire",
        "Casier judiciaire des dirigeants et des personnes en contact client",
        _CIF_OU_COA,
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
    agréments détenus (au moins deux familles : CIF et COA n'en font qu'une,
    un cabinet CIF + COA voit donc l'ORIAS sous CIF), sinon le premier
    agrément exigeant dans l'ordre `AGREMENTS`. Sans agrément exigeant hors
    socle : ValueError."""
    if piece is not None and piece.socle_note:
        return "socle"
    exigeants = [a for a in AGREMENTS if a in agrements_exigeants]
    if not exigeants:
        raise ValueError("bloc_de : aucun agrément exigeant pour une pièce hors socle commun")
    familles = {"cif" if a == "coa" else a for a in detenus}
    if len(familles) >= 2 and all(a in exigeants for a in detenus):
        return "socle"
    return exigeants[0]
