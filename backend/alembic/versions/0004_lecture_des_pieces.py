"""Verdicts tirés de la lecture des pièces : ce que la lecture a lu.

- `piece_dossier.lecture_json` : ce que la lecture DÉTERMINISTE (locale, sans
  IA) a lu sur la pièce, pour l'audit d'un verdict bloquant et pour les
  échéances lues (pièce d'identité qui expire, avis qui tient lieu de
  justificatif de domicile).

Réversible : la descente retire la colonne.

Revision ID: 0004
Revises: 0003
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMMENTAIRE_LECTURE_JSON = (
    "Ce que la lecture DÉTERMINISTE (locale, sans IA, "
    "app/services/lecture_pieces/) a lu sur la pièce : état civil de la "
    "MRZ, ou titulaire / adresse / date d'un justificatif. Sert l'audit "
    "d'un verdict bloquant. Nul : pièce jamais contrôlée, ou lecture qui "
    "n'a pas abouti (photo, PDF scanné, clé de contrôle fausse) - dans "
    "ce cas aucun verdict n'est rendu sur le contenu."
)


def upgrade() -> None:
    op.add_column(
        "piece_dossier",
        sa.Column(
            "lecture_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment=COMMENTAIRE_LECTURE_JSON,
        ),
    )


def downgrade() -> None:
    op.drop_column("piece_dossier", "lecture_json")
