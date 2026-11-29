"""Verdicts de conformité rendus sur une pièce déposée.

Table d'ÉTAT, pas de journal : les verdicts d'une pièce sont remplacés à
chaque recalcul (`services/conformite_pieces.analyser_et_controler`). Rien
n'y est modifié à la main, tout s'y recalcule à partir de la pièce et de la
fiche.

`code` est la clé de tout : c'est l'identité STABLE de la règle
(`cni_expiree`, `piece_tiers`...). `texte_cgp` et `texte_client` ne sont
que de l'affichage et se réécrivent librement. Le piège à ne pas
reproduire est exactement là : des alertes qui s'écartent par comparaison
de TEXTE EXACT, si bien que reformuler un libellé ressuscite en production toutes les alertes déjà écartées.
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

COMMENTAIRE_VERDICT_PIECE = (
    "Verdict de conformité rendu sur une pièce déposée. Table d'ÉTAT : les verdicts d'une pièce "
    "sont REMPLACÉS à chaque recalcul, jamais accumulés. Le référentiel des règles vit dans le code "
    "(app/services/conformite_pieces.py), comme la checklist de conformité d'étape : seul l'état "
    "calculé vit ici."
)


class VerdictPiece(Base):
    __tablename__ = "verdict_piece"
    __table_args__ = (
        sa.Index("ix_verdict_piece_piece_id", "piece_id"),
        sa.Index("ix_verdict_piece_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_VERDICT_PIECE},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    piece_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("piece_dossier.id", ondelete="CASCADE"),
        nullable=False,
        comment="La pièce contrôlée. CASCADE : une pièce purgée emporte ses "
        "verdicts, un verdict sans pièce ne se vérifie plus (même règle que "
        "proposition_extraction).",
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id"),
        nullable=False,
        comment="Dénormalisé depuis la pièce : la fiche et les compteurs de "
        "dossiers à revoir lisent par personne, sans passer par les pièces.",
    )
    code: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Identité STABLE de la règle (cni_expiree, "
        "cni_expire_bientot, justificatif_trop_vieux, piece_tiers, "
        "identite_divergente, adresse_divergente, date_illisible, "
        "type_inattendu). Texte et non type énuméré : la liste des règles "
        "évolue avec le code (app/services/conformite_pieces.py), pas par "
        "migration - même choix que conformite_etape.document.",
    )
    gravite: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="bloquant | avertissement | information. Bloquant refuse la "
        "pièce, avertissement appelle l'arbitrage du CGP, information ne "
        "demande rien.",
    )
    texte_cgp: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Ce que lit le conseiller. Affichage seul : jamais un "
        "identifiant, jamais comparé pour écarter un verdict.",
    )
    texte_client: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="La phrase adressée au CLIENT, à la deuxième personne. NUL "
        "quand rien ne se redemande : une divergence de données (prénom, "
        "adresse) s'arbitre au cabinet, on ne fait pas arbitrer le client.",
    )
    champ: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Champ de la fiche à trancher pour éteindre le verdict "
        "(nom, prenom, date_naissance, ville, code_postal, "
        "date_expiration, date_document). Nul quand il n'y en a pas.",
    )
    calcule_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
