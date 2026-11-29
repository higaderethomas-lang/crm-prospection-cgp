"""Notifications internes à un utilisateur (la cloche du bandeau)."""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        # Dédoublonnage par requête applicative (fenêtre de 25 jours des
        # alertes) : index non unique, car on renotifie après la fenêtre et
        # l'historique est conservé.
        sa.Index("ix_notification_utilisateur_cle", "utilisateur_id", "cle", "created_at"),
        {"comment": "Notifications internes à un utilisateur (cloche)."},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    utilisateur_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=False
    )
    cabinet_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("cabinet.id"), nullable=True
    )
    type: Mapped[str] = mapped_column(sa.Text, nullable=False)
    titre: Mapped[str] = mapped_column(sa.Text, nullable=False)
    corps: Mapped[str] = mapped_column(sa.Text, nullable=False)
    lien: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    cle: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )
    lue_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
