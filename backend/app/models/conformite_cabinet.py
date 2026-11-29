"""Conformité du cabinet : pièces justificatives et assureurs partenaires.

Une pièce naît `lue` (valeurs extraites, rien d'opposable), devient `validee`
au geste du CGP (règle : aucune valeur lue ne s'écrit sans validation), puis
`archivee` quand une plus récente la remplace.

Les assureurs sont un référentiel minimal, propre à chaque cabinet : la liste
des entreprises d'assurance avec lesquelles il travaille. Elle sert la ligne
« conventions partenaires » de la checklist et la liste que le DER imprime en
catégorie a et b. Aucune gamme, aucun contrat n'y est attaché.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ETAT_PIECE_CABINET = sa.Enum("lue", "validee", "archivee", name="etat_piece_cabinet")

_UUID_NUL = "'00000000-0000-0000-0000-000000000000'::uuid"


class Assureur(Base):
    __tablename__ = "assureur"
    __table_args__ = (
        sa.Index("ix_assureur_cabinet_id", "cabinet_id"),
        {
            "comment": (
                "Entreprise d'assurance avec laquelle un cabinet travaille : la liste "
                "du DER (catégories a et b) et les conventions partenaires de la "
                "conformité du cabinet. Une ligne par cabinet et par assureur."
            )
        },
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    cabinet_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("cabinet.id", ondelete="CASCADE"), nullable=False
    )
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False)
    actif: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.true()
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )


class PieceCabinet(Base):
    __tablename__ = "piece_cabinet"
    __table_args__ = (
        sa.Index("ix_piece_cabinet_cabinet_id", "cabinet_id"),
        # Une seule pièce validée par (cabinet, type, personne, assureur) pour
        # les types non cumulatifs ; la formation s'additionne (plusieurs
        # attestations par personne et par année).
        # coalesce : un NULL ne s'égale pas à un NULL dans un index unique.
        sa.Index(
            "uq_piece_cabinet_validee",
            "cabinet_id",
            "type_piece",
            sa.text(f"coalesce(utilisateur_id, {_UUID_NUL})"),
            sa.text(f"coalesce(assureur_id, {_UUID_NUL})"),
            unique=True,
            postgresql_where=sa.text("etat = 'validee' AND type_piece <> 'formation'"),
        ),
        {"comment": "Pièces justificatives de conformité du cabinet."},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    cabinet_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("cabinet.id", ondelete="CASCADE"), nullable=False
    )
    type_piece: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="Code du mappage des pièces (texte libre côté base)."
    )
    utilisateur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True,
        comment="Pièce par personne (formation, habilitation, casier).",
    )
    assureur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("assureur.id", ondelete="SET NULL"), nullable=True,
        comment="Convention partenaire.",
    )
    etat: Mapped[str] = mapped_column(ETAT_PIECE_CABINET, nullable=False)
    fichier_cle: Mapped[str] = mapped_column(sa.Text, nullable=False)
    nom_fichier: Mapped[str] = mapped_column(sa.Text, nullable=False)
    mime: Mapped[str] = mapped_column(sa.Text, nullable=False)
    taille_octets: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    depose_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True,
        comment="Nul : déposant inconnu (pièce reprise).",
    )
    depose_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )
    valeurs_lues: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"),
        comment="Valeurs extraites du fichier, non opposables.",
    )
    valeurs: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"),
        comment="Valeurs validées par le CGP.",
    )
    date_document: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    date_expiration: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    heures: Mapped[Decimal | None] = mapped_column(sa.Numeric(6, 2), nullable=True)
    statuts_couverts: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"),
        comment="Formation : statuts couverts (coa, carte_t).",
    )
    valide_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    valide_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    archivee_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
