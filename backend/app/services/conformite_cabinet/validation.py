"""Validation d'une pièce de conformité par le CGP : le seul geste qui rend une
valeur lue opposable (règle : aucune valeur lue ne s'écrit sans validation).

Une pièce `lue` devient `validee` ; la `validee` précédente de même clé
(cabinet, type, personne, assureur) passe `archivee`, sauf la formation qui
s'additionne. Les valeurs validées alimentent la fiche cabinet (`rcp_*`,
`code_orias`, `numero_cncef`, `siren`), que le DER lit déjà.
"""

import re
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import sqlalchemy as sa
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.conformite_cabinet import PieceCabinet
from app.models.organisation import ASSOCIATION_PROFESSIONNELLE, Cabinet, Utilisateur
from app.services import registre_orias
from app.services.conformite_cabinet.mappage import AGREMENTS, PIECES

# Champs de `valeurs` qui doivent être des nombres : les seuils légaux les
# comparent (`controles_legaux`), une chaîne ferait planter toute l'évaluation.
CHAMPS_NUMERIQUES = ("montant_sinistre", "montant_annee", "montant", "heures")

_ASSOCIATIONS = tuple(ASSOCIATION_PROFESSIONNELLE.enums)
ASSOCIATIONS_CIF = frozenset({"cncef", "cncgp", "anacofi", "compagnie_cgp_cif", "autre"})


class CorpsValidation(BaseModel):
    valeurs: dict[str, Any]
    date_document: date | None = None
    date_expiration: date | None = None
    heures: Decimal | None = Field(default=None, ge=0, max_digits=6, decimal_places=2)
    # Formation : statuts que l'attestation couvre (pas d'IOBSP).
    statuts_couverts: list[Literal["cif", "coa", "carte_t"]] | None = None


def _nombre(brut: Any) -> int | float | None:
    """Nombre, ou None pour un champ vide ; ValueError si ce n'en est pas un.
    Chaîne acceptée « 1 500 000 » / « 1500000,50 » (saisie française)."""
    if brut is None or brut == "":
        return None
    if isinstance(brut, bool):
        raise ValueError
    if isinstance(brut, (int, float)):
        if brut != brut or brut in (float("inf"), float("-inf")):
            raise ValueError
        return brut
    if isinstance(brut, Decimal):
        return float(brut)
    if isinstance(brut, str):
        propre = re.sub(r"[\s  ]", "", brut).replace(",", ".")
        try:
            valeur = float(propre)
        except ValueError:
            raise ValueError from None
        if valeur != valeur or valeur in (float("inf"), float("-inf")):
            raise ValueError
        return int(valeur) if valeur.is_integer() else valeur
    raise ValueError


def normaliser_valeurs(valeurs: dict[str, Any]) -> dict[str, Any]:
    """Copie de `valeurs` dont les champs numériques sont des nombres ; 422
    `champs_invalides` nommant les champs qui n'en sont pas."""
    sortie = dict(valeurs)
    refus: dict[str, str] = {}
    for cle in CHAMPS_NUMERIQUES:
        if cle not in sortie:
            continue
        try:
            sortie[cle] = _nombre(sortie[cle])
        except ValueError:
            refus[f"valeurs.{cle}"] = "un nombre est attendu"
    if refus:
        raise ErreurApi(
            "champs_invalides", "Valeur numérique attendue.", 422, refus
        )
    return sortie


def normaliser_valeurs_tolerant(valeurs: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Jumeau sans 422 de `normaliser_valeurs`, pour l'évaluation des pièces
    déjà validées : un champ numérique illisible vaut absent, et ses clés
    sont rendues pour que l'évaluation le dise (une chaîne stockée ne fait
    pas planter toute l'évaluation)."""
    sortie = dict(valeurs)
    illisibles: list[str] = []
    for cle in CHAMPS_NUMERIQUES:
        if cle not in sortie:
            continue
        try:
            sortie[cle] = _nombre(sortie[cle])
        except ValueError:
            sortie[cle] = None
            illisibles.append(cle)
    return sortie, illisibles


def lire_date(brut: Any) -> date | None:
    if not brut:
        return None
    if isinstance(brut, date):
        return brut
    try:
        return date.fromisoformat(str(brut)[:10])
    except ValueError:
        return None


def _decimal(brut: Any) -> Decimal | None:
    if brut is None:
        return None
    try:
        return Decimal(str(brut))
    except InvalidOperation:
        return None


def plus_mois(jour: date, mois: int) -> date:
    """`jour` + `mois` mois (négatif pour reculer), jour clampé au dernier jour
    du mois d'arrivée (29 février + 12 mois = 28 février)."""
    rang = jour.year * 12 + (jour.month - 1) + mois
    annee, mois_arrivee = divmod(rang, 12)
    for j in (jour.day, 30, 29, 28):
        try:
            return date(annee, mois_arrivee + 1, j)
        except ValueError:
            continue
    raise AssertionError("inatteignable")


def _sans_accent(texte: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texte.lower()) if not unicodedata.combining(c)
    )


def association_de(libelle: Any) -> str | None:
    """Code d'association reconnu dans un libellé lu (« CNCEF Assurance »), sinon None."""
    if not libelle:
        return None
    bas = re.sub(r"[^a-z0-9]+", "_", _sans_accent(str(libelle))).strip("_")
    for code in _ASSOCIATIONS:
        if code != "autre" and code in bas:
            return code
    return None


def _ecrire_fiche(cabinet: Cabinet, piece: PieceCabinet, valeurs: dict[str, Any]) -> None:
    """Reporte les valeurs validées sur la fiche cabinet."""
    code = piece.type_piece
    if code == "rc_pro":
        # Les six champs suivent la pièce validée, sans repli sur l'ancienne fiche.
        cabinet.rcp_assureur = valeurs.get("assureur")
        cabinet.rcp_numero_police = valeurs.get("numero_police")
        cabinet.rcp_montant_sinistre = _decimal(valeurs.get("montant_sinistre"))
        cabinet.rcp_montant_annee = _decimal(valeurs.get("montant_annee"))
        cabinet.rcp_date_debut = lire_date(valeurs.get("date_debut"))
        cabinet.rcp_date_expiration = piece.date_expiration
    elif code == "attestation_orias":
        cabinet.code_orias = valeurs.get("numero_orias") or cabinet.code_orias
    elif code == "adhesion_association":
        # Une seule pièce, lue pour l'association du cabinet, CIF ou COA.
        association = association_de(valeurs.get("association"))
        # Fiche COA, sauf pour un cabinet CIF seul (sans COA, repli COA si aucun agrément).
        if cabinet.agrement_coa or not cabinet.agrement_cif:
            cabinet.numero_cncef = valeurs.get("numero_adherent") or cabinet.numero_cncef
            if association is not None:
                cabinet.association = association
        if cabinet.agrement_cif:
            # Seules les associations admises au CIF (contrainte de la fiche) :
            # le numéro d'une autre association (Endya...) n'est pas un n° d'adhérent CIF.
            if association is None or association in ASSOCIATIONS_CIF:
                cabinet.numero_adherent_cif = (
                    valeurs.get("numero_adherent") or cabinet.numero_adherent_cif
                )
            if association in ASSOCIATIONS_CIF:
                cabinet.association_cif = association
    elif code == "kbis":
        if not cabinet.siren and valeurs.get("siren"):
            cabinet.siren = str(valeurs["siren"])


def _statuts_de(corps: CorpsValidation, valeurs: dict[str, Any]) -> list[str]:
    """Statuts couverts : le corps prime, sinon la valeur lue validée."""
    if corps.statuts_couverts is not None:
        return list(corps.statuts_couverts)
    return [s for s in (valeurs.get("statuts_couverts") or []) if s in AGREMENTS]


def valider(
    session: SessionSql,
    cabinet: Cabinet,
    piece: PieceCabinet,
    corps: CorpsValidation,
    utilisateur: Utilisateur,
    aujourdhui: date,
) -> None:
    """Passe la pièce `lue` en `validee`, archive la précédente, écrit la fiche.
    409 si la pièce n'est pas `lue` ; 422 `champs_invalides` sur une valeur
    numérique non numérique ou une pièce à échéance sans `date_expiration`.
    Ne commit pas : l'appelant tranche."""
    if piece.etat != "lue":
        raise ErreurApi(
            "etat_invalide", "Seule une pièce lue (brouillon) peut être validée.", 409
        )
    valeurs = normaliser_valeurs(corps.valeurs)
    # La lecture du registre n'est jamais saisie : seul le serveur la range.
    valeurs.pop("registre_orias", None)
    definition = next(p for p in PIECES if p.code == piece.type_piece)
    date_expiration = corps.date_expiration
    if definition.echeance == "expiration" and date_expiration is None:
        # Kbis et casier : « moins de 3 mois » se juge AU DÉPÔT
        # (`controles_legaux`) ; la pièce se rafraîchit ensuite chaque année
        # (règle à confirmer par le cabinet).
        if corps.date_document is None:
            raise ErreurApi(
                "champs_invalides",
                "Une date d'expiration ou une date de document est requise pour cette pièce.",
                422,
                {"date_expiration": "requise"},
            )
        date_expiration = plus_mois(corps.date_document, 12)

    if piece.type_piece == "formation" and not _statuts_de(corps, valeurs):
        # Une attestation sans statut ne compterait pour aucun agrément.
        raise ErreurApi(
            "champs_invalides",
            "Cochez au moins un statut couvert.",
            422,
            {"statuts_couverts": "Cochez au moins un statut couvert"},
        )

    if piece.type_piece == "attestation_orias":
        # Le numéro vérifié au registre public, au geste : un cabinet
        # radié ou sans COA ne reste plus conforme sur la foi de son papier.
        # Un ORIAS muet ne range rien et ne bloque pas la validation.
        lu = registre_orias.lecture_au_registre(valeurs.get("numero_orias") or cabinet.code_orias)
        if lu is not None:
            valeurs["registre_orias"] = lu

    maintenant = datetime.now(timezone.utc)
    if piece.type_piece != "formation":
        precedentes = session.execute(
            sa.select(PieceCabinet).where(
                PieceCabinet.cabinet_id == cabinet.id,
                PieceCabinet.type_piece == piece.type_piece,
                PieceCabinet.etat == "validee",
                PieceCabinet.id != piece.id,
                PieceCabinet.utilisateur_id.is_not_distinct_from(piece.utilisateur_id),
                PieceCabinet.assureur_id.is_not_distinct_from(piece.assureur_id),
            )
        ).scalars().all()
        for ancienne in precedentes:
            ancienne.etat = "archivee"
            ancienne.archivee_le = maintenant
        # L'index unique des validées interdit deux lignes à la fois.
        session.flush()

    piece.valeurs = valeurs
    piece.date_document = corps.date_document
    piece.date_expiration = date_expiration
    heures = corps.heures if corps.heures is not None else _decimal(valeurs.get("heures"))
    piece.heures = heures
    piece.statuts_couverts = _statuts_de(corps, valeurs)
    piece.etat = "validee"
    piece.valide_par = utilisateur.id
    piece.valide_le = maintenant

    _ecrire_fiche(cabinet, piece, valeurs)
    session.flush()
