"""Paramètres de la plateforme entière, hors de tout cabinet et de tout
utilisateur : une ligne par réglage (aujourd'hui `parametres_bilan`, les
surcharges centrales des hypothèses du bilan)."""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ParametrePlateforme(Base):
    __tablename__ = "parametre_plateforme"

    service: Mapped[str] = mapped_column(
        sa.Text,
        primary_key=True,
        comment="Nom du réglage (« parametres_bilan »).",
    )
    valeur_chiffree: Mapped[bytes | None] = mapped_column(
        sa.LargeBinary,
        nullable=True,
        comment=(
            "Secret chiffré (Fernet, app/services/chiffrement.py). Nul = "
            "supprimé par le Master : le service est coupé, sans repli sur "
            "l'environnement."
        ),
    )
    valeur_json: Mapped[dict | None] = mapped_column(
        postgresql.JSONB,
        nullable=True,
        comment=(
            "Valeur structurée non secrète d'un réglage de plateforme (ligne "
            "`parametres_bilan` : les surcharges centrales des hypothèses de "
            "calcul, appliquées à tous les cabinets). Nul = aucune surcharge."
        ),
    )
    pose_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, comment="Date de pose du secret."
    )
    erreur_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Dernier refus du secret par le service (test du Master ou 401 "
            "en usage réel). Nul = aucun refus depuis la pose."
        ),
    )




class AppelIA(Base):
    """Journal du coût de l'IA : une ligne par appel payé à un fournisseur.
    Des compteurs, jamais un contenu."""

    __tablename__ = "appel_ia"
    __table_args__ = (
        sa.Index("ix_appel_ia_le_cabinet_id", "le", "cabinet_id"),
        {
            "comment": (
                "Un appel payé à un modèle d'IA : fournisseur, modèle, appelant, "
                "compteurs et coût estimé. Lu par le plafond du jour "
                "(app/services/ia/plafond.py). Jamais un contenu."
            )
        },
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
        comment="Moment de la réponse du fournisseur.",
    )
    fournisseur: Mapped[str] = mapped_column(sa.Text, nullable=False, comment="« mistral ».")
    modele: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="Identifiant épinglé du modèle."
    )
    appelant: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="`fichier:fonction` qui a demandé l'appel."
    )
    jetons_entree: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    jetons_sortie: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    pages: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    secondes_audio: Mapped[float] = mapped_column(sa.Float, nullable=False, server_default="0")
    cout_eur_ht: Mapped[float | None] = mapped_column(
        sa.Float,
        nullable=True,
        comment="Estimation (app/services/ia/couts.py) ; nul si le modèle manque à la grille.",
    )
    geste: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment="Appel né du geste d'un utilisateur (il passe au-delà du plafond du jour).",
    )
    cabinet_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("cabinet.id", ondelete="SET NULL"),
        nullable=True,
        comment="Cabinet au plafond duquel l'appel compte ; nul : hors cabinet.",
    )
    au_dela_du_plafond: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment="Parti alors que le plafond du jour était atteint (geste seulement).",
    )
    utilisateur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment="Utilisateur dont la requête a payé l'appel. Nul : cron, portail public.",
    )
