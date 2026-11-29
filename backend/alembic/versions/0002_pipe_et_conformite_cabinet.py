"""Pipe commercial sur cinq étapes et conformité du cabinet.

- Étapes R2 et Rsign (`etape_opportunite`), types de rendez-vous `allocation`
  et `signature` (`type_rendez_vous`).
- Business potentiel saisi à la main (`potentiel`) et son journal par étape
  (`estimation_business`).
- Conformité du cabinet : assureurs partenaires (`assureur`), pièces
  justificatives (`piece_cabinet`), mail d'alerte d'échéance
  (`type_email_programme` : `alerte_conformite_cabinet`).
- Journal du coût de l'IA (`appel_ia`), lu par le plafond du jour.

Réversible : la descente replie R2 et Rsign sur R1 (et leurs rendez-vous sur
`strategie`), retire les mails d'alerte, puis recrée les types énumérés sans
les valeurs ajoutées.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COMMENTAIRE_ETAPE_AVANT = (
    "Libellés produit : R-1 Présentation, R0 Entrée en relation, "
    "R1 Découverte et bilan patrimonial."
)
_COMMENTAIRE_ETAPE_APRES = (
    "Libellés produit : R-1 Présentation, R0 Entrée en relation, "
    "R1 Découverte et bilan patrimonial, R2 Stratégie, Rsign Signature."
)
_UUID_NUL = "'00000000-0000-0000-0000-000000000000'::uuid"


def upgrade() -> None:
    # Les valeurs ajoutées à un type énuméré ne servent qu'après le commit de
    # leur ALTER TYPE : le bloc autocommit les isole.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE etape_opportunite ADD VALUE IF NOT EXISTS 'r2'")
        op.execute("ALTER TYPE etape_opportunite ADD VALUE IF NOT EXISTS 'r_sign'")
        op.execute("ALTER TYPE type_rendez_vous ADD VALUE IF NOT EXISTS 'allocation' AFTER 'strategie'")
        op.execute("ALTER TYPE type_rendez_vous ADD VALUE IF NOT EXISTS 'signature' AFTER 'allocation'")
        op.execute(
            "ALTER TYPE type_email_programme ADD VALUE IF NOT EXISTS 'alerte_conformite_cabinet'"
        )
    op.alter_column(
        "opportunite", "etape",
        existing_type=postgresql.ENUM(name="etape_opportunite", create_type=False),
        comment=_COMMENTAIRE_ETAPE_APRES,
        existing_comment=_COMMENTAIRE_ETAPE_AVANT,
        existing_nullable=False,
        existing_server_default=sa.text("'r_moins_1'::etape_opportunite"),
    )

    etape = postgresql.ENUM(name="etape_opportunite", create_type=False)
    domaine = postgresql.ENUM(name="domaine", create_type=False)

    op.create_table(
        "potentiel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("personne_id", sa.Uuid(), nullable=False),
        sa.Column("domaine", domaine, nullable=False),
        sa.Column("assureur_pressenti", sa.Text(), nullable=True, comment="Texte libre : l'assureur que le conseiller envisage."),
        sa.Column("produit_pressenti", sa.Text(), nullable=True),
        sa.Column("montant_pu", sa.Numeric(14, 2), nullable=True),
        sa.Column("montant_pp_annualise", sa.Numeric(14, 2), nullable=True),
        sa.Column("montant_ps", sa.Numeric(14, 2), nullable=True),
        sa.Column("prime_annuelle_ht", sa.Numeric(14, 2), nullable=True, comment="Domaines non financiers (prévoyance, santé, emprunteur)."),
        sa.Column("commentaire", sa.Text(), nullable=True),
        sa.Column("auteur_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["auteur_id"], ["utilisateur.id"], name=op.f("fk_potentiel_auteur_id_utilisateur")),
        sa.ForeignKeyConstraint(["personne_id"], ["personne.id"], name=op.f("fk_potentiel_personne_id_personne"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_potentiel")),
        comment=(
            "Lignes de business potentiel éditables (N par personne, une par domaine "
            "pressenti), saisies à la main par le conseiller. Etat courant seulement : "
            "l'historique des montants aux changements d'étape vit dans "
            "`estimation_business`, qui photographie les agrégats de ces lignes "
            "à chaque transition."
        ),
    )
    op.create_index("ix_potentiel_personne_id", "potentiel", ["personne_id"], unique=False)

    op.create_table(
        "estimation_business",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("opportunite_id", sa.Uuid(), nullable=False),
        sa.Column("etape", etape, nullable=False, comment="Etape à laquelle l'estimation a été faite."),
        sa.Column(
            "etape_precedente", etape, nullable=True,
            comment=(
                "Nul quand c'est une révision de montant sans changement d'étape, "
                "renseigné quand c'est une transition. Fait de la table un journal de "
                "transitions : on obtient le temps passé par étape et le taux de "
                "passage sans rien coûter de plus."
            ),
        ),
        sa.Column("montant_pu", sa.Numeric(14, 2), nullable=True),
        sa.Column("montant_pp_annualise", sa.Numeric(14, 2), nullable=True),
        sa.Column("montant_ps", sa.Numeric(14, 2), nullable=True),
        sa.Column("prime_annuelle_ht", sa.Numeric(14, 2), nullable=True),
        sa.Column("auteur_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["auteur_id"], ["utilisateur.id"], name=op.f("fk_estimation_business_auteur_id_utilisateur")),
        sa.ForeignKeyConstraint(["opportunite_id"], ["opportunite.id"], name=op.f("fk_estimation_business_opportunite_id_opportunite"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_estimation_business")),
        comment=(
            "Ajout seul : jamais de mise à jour ni de suppression, d'où l'absence "
            "d'`updated_at`. Le potentiel business se reconfirme à chaque étape, avec "
            "révision possible à la baisse. Conserver la série permet de mesurer la "
            "fiabilité de prévision par étape et par conseiller, ce qu'un scalaire "
            "écrasé rendrait impossible."
        ),
    )

    op.create_table(
        "assureur",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cabinet_id", sa.Uuid(), nullable=False),
        sa.Column("nom", sa.Text(), nullable=False),
        sa.Column("actif", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["cabinet_id"], ["cabinet.id"], name=op.f("fk_assureur_cabinet_id_cabinet"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assureur")),
        comment=(
            "Entreprise d'assurance avec laquelle un cabinet travaille : la liste "
            "du DER (catégories a et b) et les conventions partenaires de la "
            "conformité du cabinet. Une ligne par cabinet et par assureur."
        ),
    )
    op.create_index("ix_assureur_cabinet_id", "assureur", ["cabinet_id"], unique=False)

    etat_piece = postgresql.ENUM("lue", "validee", "archivee", name="etat_piece_cabinet")
    etat_piece.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "piece_cabinet",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cabinet_id", sa.Uuid(), nullable=False),
        sa.Column("type_piece", sa.Text(), nullable=False, comment="Code du mappage des pièces (texte libre côté base)."),
        sa.Column("utilisateur_id", sa.Uuid(), nullable=True, comment="Pièce par personne (formation, habilitation, casier)."),
        sa.Column("assureur_id", sa.Uuid(), nullable=True, comment="Convention partenaire."),
        sa.Column("etat", postgresql.ENUM(name="etat_piece_cabinet", create_type=False), nullable=False),
        sa.Column("fichier_cle", sa.Text(), nullable=False),
        sa.Column("nom_fichier", sa.Text(), nullable=False),
        sa.Column("mime", sa.Text(), nullable=False),
        sa.Column("taille_octets", sa.Integer(), nullable=False),
        sa.Column("depose_par", sa.Uuid(), nullable=True, comment="Nul : déposant inconnu (pièce reprise)."),
        sa.Column("depose_le", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("valeurs_lues", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment="Valeurs extraites du fichier, non opposables."),
        sa.Column("valeurs", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment="Valeurs validées par le CGP."),
        sa.Column("date_document", sa.Date(), nullable=True),
        sa.Column("date_expiration", sa.Date(), nullable=True),
        sa.Column("heures", sa.Numeric(6, 2), nullable=True),
        sa.Column("statuts_couverts", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False, comment="Formation : statuts couverts (coa, carte_t)."),
        sa.Column("valide_par", sa.Uuid(), nullable=True),
        sa.Column("valide_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archivee_le", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["assureur_id"], ["assureur.id"], name=op.f("fk_piece_cabinet_assureur_id_assureur"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cabinet_id"], ["cabinet.id"], name=op.f("fk_piece_cabinet_cabinet_id_cabinet"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["depose_par"], ["utilisateur.id"], name=op.f("fk_piece_cabinet_depose_par_utilisateur")),
        sa.ForeignKeyConstraint(["utilisateur_id"], ["utilisateur.id"], name=op.f("fk_piece_cabinet_utilisateur_id_utilisateur")),
        sa.ForeignKeyConstraint(["valide_par"], ["utilisateur.id"], name=op.f("fk_piece_cabinet_valide_par_utilisateur")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_piece_cabinet")),
        comment="Pièces justificatives de conformité du cabinet.",
    )
    op.create_index("ix_piece_cabinet_cabinet_id", "piece_cabinet", ["cabinet_id"], unique=False)
    op.create_index(
        "uq_piece_cabinet_validee",
        "piece_cabinet",
        [
            "cabinet_id",
            "type_piece",
            sa.text(f"coalesce(utilisateur_id, {_UUID_NUL})"),
            sa.text(f"coalesce(assureur_id, {_UUID_NUL})"),
        ],
        unique=True,
        postgresql_where=sa.text("etat = 'validee' AND type_piece <> 'formation'"),
    )

    op.create_table(
        "appel_ia",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("le", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="Moment de la réponse du fournisseur."),
        sa.Column("fournisseur", sa.Text(), nullable=False, comment="« mistral »."),
        sa.Column("modele", sa.Text(), nullable=False, comment="Identifiant épinglé du modèle."),
        sa.Column("appelant", sa.Text(), nullable=False, comment="`fichier:fonction` qui a demandé l'appel."),
        sa.Column("jetons_entree", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jetons_sortie", sa.Integer(), server_default="0", nullable=False),
        sa.Column("pages", sa.Integer(), server_default="0", nullable=False),
        sa.Column("secondes_audio", sa.Float(), server_default="0", nullable=False),
        sa.Column("cout_eur_ht", sa.Float(), nullable=True, comment="Estimation (app/services/ia/couts.py) ; nul si le modèle manque à la grille."),
        sa.Column("geste", sa.Boolean(), server_default=sa.false(), nullable=False, comment="Appel né du geste d'un utilisateur (il passe au-delà du plafond du jour)."),
        sa.Column("cabinet_id", sa.Uuid(), nullable=True, comment="Cabinet au plafond duquel l'appel compte ; nul : hors cabinet."),
        sa.Column("au_dela_du_plafond", sa.Boolean(), server_default=sa.false(), nullable=False, comment="Parti alors que le plafond du jour était atteint (geste seulement)."),
        sa.Column("utilisateur_id", sa.Uuid(), nullable=True, comment="Utilisateur dont la requête a payé l'appel. Nul : cron, portail public."),
        sa.ForeignKeyConstraint(["cabinet_id"], ["cabinet.id"], name=op.f("fk_appel_ia_cabinet_id_cabinet"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["utilisateur_id"], ["utilisateur.id"], name=op.f("fk_appel_ia_utilisateur_id_utilisateur"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appel_ia")),
        comment=(
            "Un appel payé à un modèle d'IA : fournisseur, modèle, appelant, "
            "compteurs et coût estimé. Lu par le plafond du jour "
            "(app/services/ia/plafond.py). Jamais un contenu."
        ),
    )
    op.create_index("ix_appel_ia_le_cabinet_id", "appel_ia", ["le", "cabinet_id"], unique=False)


def _recreer_enum(nom: str, valeurs: tuple[str, ...], colonnes: tuple[tuple[str, str, str | None], ...]) -> None:
    """Recrée le type `nom` sans les valeurs ajoutées : Postgres ne sait pas
    retirer une valeur d'un type énuméré. `colonnes` : (table, colonne,
    défaut à reposer)."""
    op.execute(f"ALTER TYPE {nom} RENAME TO {nom}_ancien")
    liste = ", ".join(f"'{v}'" for v in valeurs)
    op.execute(f"CREATE TYPE {nom} AS ENUM ({liste})")
    for table, colonne, defaut in colonnes:
        if defaut is not None:
            op.execute(f"ALTER TABLE {table} ALTER COLUMN {colonne} DROP DEFAULT")
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN {colonne} TYPE {nom} USING {colonne}::text::{nom}"
        )
        if defaut is not None:
            op.execute(f"ALTER TABLE {table} ALTER COLUMN {colonne} SET DEFAULT '{defaut}'::{nom}")
    op.execute(f"DROP TYPE {nom}_ancien")


def downgrade() -> None:
    op.drop_index("ix_appel_ia_le_cabinet_id", table_name="appel_ia")
    op.drop_table("appel_ia")
    op.drop_index("uq_piece_cabinet_validee", table_name="piece_cabinet")
    op.drop_index("ix_piece_cabinet_cabinet_id", table_name="piece_cabinet")
    op.drop_table("piece_cabinet")
    sa.Enum(name="etat_piece_cabinet").drop(op.get_bind(), checkfirst=True)
    op.drop_index("ix_assureur_cabinet_id", table_name="assureur")
    op.drop_table("assureur")
    op.drop_table("estimation_business")
    op.drop_index("ix_potentiel_personne_id", table_name="potentiel")
    op.drop_table("potentiel")

    # Les données qui portent les valeurs retirées se replient d'abord.
    op.execute("UPDATE opportunite SET etape = 'r1' WHERE etape IN ('r2', 'r_sign')")
    op.execute("UPDATE rendez_vous SET type = 'strategie' WHERE type IN ('allocation', 'signature')")
    op.execute("DELETE FROM email_programme WHERE type = 'alerte_conformite_cabinet'")

    op.alter_column(
        "opportunite", "etape",
        existing_type=postgresql.ENUM(name="etape_opportunite", create_type=False),
        comment=_COMMENTAIRE_ETAPE_AVANT,
        existing_comment=_COMMENTAIRE_ETAPE_APRES,
        existing_nullable=False,
    )
    _recreer_enum(
        "etape_opportunite", ("r_moins_1", "r0", "r1"),
        (("opportunite", "etape", "r_moins_1"),),
    )
    _recreer_enum(
        "type_rendez_vous", ("presentation", "bilan_patrimonial", "strategie", "appel", "autre"),
        (("rendez_vous", "type", None),),
    )
    _recreer_enum(
        "type_email_programme",
        (
            "confirmation_rdv", "rappel_veille", "relance_pieces", "relance_pieces_manuelle",
            "relance_apres_rdv", "mail_manuel", "relance_signature",
        ),
        (("email_programme", "type", None),),
    )
