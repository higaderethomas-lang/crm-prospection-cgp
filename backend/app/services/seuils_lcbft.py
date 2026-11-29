"""Les seuils du moteur LCB-FT, réglables par la conformité du cabinet, parce
qu'ils évoluent.

Les défauts vivent ici, le cabinet ne stocke que ses SURCHARGES (`cabinet.parametres_lcbft`), de sorte qu'un défaut
recalibré dans le code rattrape les cabinets qui ne l'ont pas changé. La valeur
est validée à l'écriture, jamais au moment de s'en servir.

Ne sont PAS réglables : PPE et non-résident (« dès le premier euro »), le
remboursement d'avance (dès le premier euro) et le rachat précoce. Ce sont des
règles, pas des seuils.

Aucune règle du contrôle LCB-FT CLIENT ne lit encore ces montants. Le réglage
est gardé pour la conformité du cabinet, prêt pour le jour où un montant entre
dans le contrôle client (`du_cabinet`)."""

from dataclasses import dataclass, fields, replace
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

BORNE_MAX = 100_000_000


@dataclass(frozen=True)
class Seuils:
    #: Versement en une fois ou cumulé sur douze mois glissants.
    versement: int = 150_000
    #: Versement d'un client sans revenu d'activité.
    versement_sans_revenu: int = 30_000
    #: Retrait ou rachat qui déclenche la vigilance (formulaire RLAB 2).
    retrait: int = 50_000
    #: Retrait ou rachat qui exige un justificatif.
    retrait_justificatif: int = 150_000
    #: Avance sur contrat.
    avance: int = 150_000
    #: Remboursement d'avance qui exige un justificatif.
    remboursement_justificatif: int = 75_000


PAR_DEFAUT = Seuils()
CLES = tuple(f.name for f in fields(Seuils))

#: Ce que l'écran de réglage dit de chaque seuil (en euros), dans l'ordre du
#: formulaire RLAB 2.
LIBELLES: dict[str, str] = {
    "versement": "Versement, en une fois ou sur douze mois (€)",
    "versement_sans_revenu": "Versement d'un client sans revenu d'activité (€)",
    "retrait": "Retrait ou rachat qui déclenche la vigilance (€)",
    "retrait_justificatif": "Retrait ou rachat qui exige un justificatif (€)",
    "avance": "Avance sur contrat (€)",
    "remboursement_justificatif": "Remboursement d'avance qui exige un justificatif (€)",
}


def pour_ecran(surcharges: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Les seuils tels qu'un écran de réglage les liste : valeur effective,
    défaut du produit et bornes."""
    effectifs = fusionner(surcharges)
    return [
        {
            "cle": cle,
            "libelle": LIBELLES[cle],
            "valeur": getattr(effectifs, cle),
            "defaut": getattr(PAR_DEFAUT, cle),
            "min": 1,
            "max": BORNE_MAX,
        }
        for cle in CLES
    ]


class SeuilInvalide(ValueError):
    def __init__(self, motifs: dict[str, str]) -> None:
        super().__init__("Seuil invalide.")
        self.motifs = motifs


def euros(montant: int) -> str:
    """150000 devient « 150 000 € », la forme des libellés du moteur."""
    return f"{montant:,}".replace(",", " ") + " €"


def valider_surcharges(brut: dict[str, Any]) -> dict[str, int | None]:
    """Les surcharges retenues ; `None` efface la surcharge (retour au défaut)."""
    motifs: dict[str, str] = {}
    retenues: dict[str, int | None] = {}
    for cle, valeur in brut.items():
        if cle not in CLES:
            motifs[cle] = "Seuil inconnu."
        elif valeur is None:
            retenues[cle] = None
        elif isinstance(valeur, bool) or not isinstance(valeur, int | float) or valeur != int(valeur):
            motifs[cle] = "Un montant entier en euros est attendu."
        elif not 0 < int(valeur) <= BORNE_MAX:
            motifs[cle] = f"Le seuil doit être compris entre 1 et {BORNE_MAX}."
        else:
            retenues[cle] = int(valeur)
    if motifs:
        raise SeuilInvalide(motifs)
    return retenues


def fusionner(surcharges: dict[str, Any] | None) -> Seuils:
    """Les défauts, surchargés. Une clé inconnue ou une valeur illisible est
    ignorée : un JSONB abîmé ne doit jamais rendre le moteur muet."""
    valeurs: dict[str, int] = {}
    for cle, valeur in (surcharges or {}).items():
        if cle in CLES and isinstance(valeur, int | float) and not isinstance(valeur, bool) and valeur > 0:
            valeurs[cle] = int(valeur)
    return replace(PAR_DEFAUT, **valeurs)


def du_cabinet(session: SessionSql, cabinet_id: Any) -> Seuils:
    from app.models.organisation import Cabinet

    if cabinet_id is None:
        return PAR_DEFAUT
    surcharges = session.execute(
        sa.select(Cabinet.parametres_lcbft).where(Cabinet.id == cabinet_id)
    ).scalar_one_or_none()
    return fusionner(surcharges)
