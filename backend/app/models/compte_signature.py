"""Le compte Yousign d'un cabinet : un par cabinet, partagé par ses CGP,
posé par le titulaire.
Identifiants et secret du webhook chiffrés (Fernet,
`app/services/chiffrement.py`) ; le jeton d'URL désigne le compte dans le
rappel de Yousign (`routers/signature.py`)."""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CompteSignature(Base):
    __tablename__ = "compte_signature"
    __table_args__ = (
        sa.UniqueConstraint("cabinet_id"),
        sa.UniqueConstraint("jeton_webhook"),
        sa.CheckConstraint("etat IN ('connecte', 'a_reconnecter')", name="etat_connu"),
        {
            "comment": (
                "Compte Yousign d'un cabinet : un par cabinet, posé par le titulaire, identifiants "
                "chiffrés."
            )
        },
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    cabinet_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("cabinet.id", ondelete="CASCADE"), nullable=False
    )
    email_chiffre: Mapped[bytes] = mapped_column(
        sa.LargeBinary, nullable=False,
        comment="E-mail du compte web Yousign, chiffré (Fernet, app/services/chiffrement.py).",
    )
    mot_de_passe_chiffre: Mapped[bytes] = mapped_column(
        sa.LargeBinary, nullable=False,
        comment="Mot de passe du compte web Yousign, chiffré (Fernet).",
    )
    workspace_id: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="Espace de travail Yousign où partent les demandes."
    )
    workspace_nom: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="Nom de cet espace, pour l'écran Réglages."
    )
    webhook_id: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True,
        comment="Notre abonnement webhook chez Yousign. Nul : perdu, à réenregistrer.",
    )
    webhook_secret_chiffre: Mapped[bytes | None] = mapped_column(
        sa.LargeBinary, nullable=True, comment="Secret HMAC de cet abonnement, chiffré (Fernet)."
    )
    jeton_webhook: Mapped[str] = mapped_column(
        sa.Text, nullable=False,
        comment="Segment non devinable de l'URL de rappel : désigne le compte.",
    )
    consentement_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False,
        comment="Quand le titulaire a autorisé l'application à agir avec ce compte.",
    )
    consentement_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id", ondelete="SET NULL"), nullable=True,
        comment="Qui a donné ce consentement (le titulaire).",
    )
    etat: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default="connecte",
        comment="connecte ou a_reconnecter (identifiants refusés, espace ou webhook perdus).",
    )
    message: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Dernier message d'état, en français, montré au cabinet."
    )
    dernier_controle_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False,
        comment="Dernier contrôle réel chez Yousign (enregistrement, test, refus).",
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )


class EvenementWebhookSignature(Base):
    __tablename__ = "evenement_webhook_signature"
    __table_args__ = (
        {
            "comment": (
                "Événements Yousign déjà reçus : un event_id vu une fois n'a plus d'effet."
            )
        },
    )

    # Clé (compte_id, event_id) : deux cabinets peuvent partager un espace
    # Yousign, le rappel reçu par l'un ne doit pas épuiser l'event_id de l'autre.
    compte_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("compte_signature.id", ondelete="CASCADE"), primary_key=True,
        comment="Compte dont l'URL a reçu l'événement.",
    )
    event_id: Mapped[str] = mapped_column(
        sa.Text, primary_key=True,
        comment="event_id Yousign, unique et constant d'une retentative à l'autre.",
    )
    recu_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"),
        comment="Première réception.",
    )
