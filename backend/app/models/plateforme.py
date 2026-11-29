"""Paramètres de la plateforme entière, hors de tout cabinet et de tout
utilisateur : une ligne par réglage (aujourd'hui `parametres_bilan`, les
surcharges centrales des hypothèses du bilan)."""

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


