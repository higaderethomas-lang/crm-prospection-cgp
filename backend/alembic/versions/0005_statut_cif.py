"""Statut CIF du cabinet : agrément, association, conditions de la mission,
rémunération de la réception-transmission d'ordres (RTO).

- `cabinet` gagne `agrement_cif`, `association_cif`, `numero_adherent_cif`,
  `conseil_cif_independant`, `conditions_mission_cif`, `rto_remuneration`,
  `rto_bareme` et `statuts_modifies_le`.
- Le type énuméré `type_document_reglementaire` gagne `convention_rto`.

Réversible : la descente retire les colonnes ; PostgreSQL ne sait pas retirer
une valeur d'un type énuméré, `convention_rto` y reste (sans effet).

Revision ID: 0005
Revises: 0004
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ASSOCIATION = postgresql.ENUM(name="association_professionnelle", create_type=False)


def upgrade() -> None:
    # Une valeur ajoutée à un type énuméré ne sert qu'après le commit de son
    # ALTER TYPE : le bloc autocommit l'isole.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE type_document_reglementaire ADD VALUE IF NOT EXISTS 'convention_rto'")
    op.add_column("cabinet", sa.Column(
        "agrement_cif", sa.Boolean(), server_default=sa.false(), nullable=False,
        comment="Le cabinet est CIF. Sans agrément COA, il ne reçoit aucun fonds de ses clients."))
    op.add_column("cabinet", sa.Column(
        "association_cif", _ASSOCIATION, nullable=True,
        comment="L'association professionnelle agréée du CIF (cncef, cncgp, anacofi, compagnie_cgp_cif, autre)."))
    op.add_column("cabinet", sa.Column(
        "numero_adherent_cif", sa.Text(), nullable=True,
        comment="Le numéro d'adhérent à l'association du CIF."))
    op.add_column("cabinet", sa.Column(
        "conseil_cif_independant", sa.Boolean(), nullable=True,
        comment="Le conseil en investissement est-il fourni sur base indépendante ? Nul tant que non déclaré."))
    op.add_column("cabinet", sa.Column(
        "conditions_mission_cif", postgresql.JSONB(astext_type=sa.Text()), nullable=True,
        comment="Conditions de la mission CIF : mode_remuneration (honoraires, commissions, mixte), honoraires_montant, duree_mois, suivi_periodique."))
    op.add_column("cabinet", sa.Column(
        "rto_remuneration", sa.Text(), nullable=True,
        comment="Rémunération de la réception-transmission d'ordres : aucune ou honoraires."))
    op.add_column("cabinet", sa.Column(
        "rto_bareme", postgresql.JSONB(astext_type=sa.Text()),
        server_default=sa.text("'[]'::jsonb"), nullable=False,
        comment="Barème d'honoraires RTO : liste de {libelle, montant}."))
    op.add_column("cabinet", sa.Column(
        "statuts_modifies_le", sa.DateTime(timezone=True), nullable=True,
        comment="Dernier changement d'un statut (CIF, COA, carte T, association, indépendance)."))


def downgrade() -> None:
    for colonne in (
        "statuts_modifies_le", "rto_bareme", "rto_remuneration", "conditions_mission_cif",
        "conseil_cif_independant", "numero_adherent_cif", "association_cif", "agrement_cif",
    ):
        op.drop_column("cabinet", colonne)
