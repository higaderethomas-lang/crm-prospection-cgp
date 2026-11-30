"""IA du CRM et du KYC : analyse des rendez-vous et lecture des pièces client.

- `analyse_rdv` : une analyse IA d'un rendez-vous (transcript, résumé).
- `proposition_transcript` : les champs du bilan portés par la parole du
  client, à confirmer ou en conflit.
- `proposition_extraction` : les champs lus sur une pièce déposée, que le
  conseiller valide ou refuse.

La clé Mistral saisie dans Réglages vit dans `parametre_plateforme` (service
« mistral »), déjà en place : pas de colonne nouvelle.

Réversible : la descente retire les trois tables et leurs types énumérés.

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMMENTAIRE_ANALYSE_RDV = "Une analyse IA d'un rendez-vous : le transcript analysé (collé, extrait d'un PDF ou transcrit de l'audio par Voxtral), le résumé appendu au compte rendu. L'audio lui-même n'est pas conservé."
COMMENTAIRE_PROPOSITION_TRANSCRIPT = "Un champ du bilan patrimonial porté par la parole du client au rendez-vous. `champ` est la clé FicheData en dot-path (personne1.profession, impotRevenu, q1Risque...). L'IA écrit les champs vides et le trace ici ; un conflit avec une valeur en place ne s'écrit jamais seul, le CGP tranche."
COMMENTAIRE_PROPOSITION_EXTRACTION = "Champ extrait d'une pièce déposée (règle locale ou OCR Mistral). La lecture PROPOSE, le CGP VALIDE une à une : rien ne s'écrit sur personne sans un clic, sauf les champs que la bande de lecture automatique d'une pièce d'identité vérifie, posés dans une case vide. Une re-analyse remplace les propositions non traitées."

_CERTITUDE = postgresql.ENUM(
    "affirme", "approximatif", "suppose",
    name="certitude_proposition_transcript", create_type=False,
)
_STATUT_TRANSCRIPT = postgresql.ENUM(
    "applique", "a_confirmer", "conflit", "adoptee", "ecartee", "confirmee",
    name="statut_proposition_transcript", create_type=False,
)
_STATUT_EXTRACTION = postgresql.ENUM(
    "proposee", "acceptee", "refusee",
    name="statut_proposition_extraction", create_type=False,
)


def upgrade() -> None:
    lien = op.get_bind()
    _CERTITUDE.create(lien, checkfirst=True)
    _STATUT_TRANSCRIPT.create(lien, checkfirst=True)
    _STATUT_EXTRACTION.create(lien, checkfirst=True)

    op.create_table(
        "analyse_rdv",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("rendez_vous_id", sa.Uuid(), nullable=False, comment="Le rendez-vous analysé. CASCADE : un rendez-vous supprimé emporte ses analyses."),
        sa.Column("personne_id", sa.Uuid(), nullable=False, comment="Dénormalisé depuis l'opportunité du rendez-vous : le bilan cible et le périmètre se lisent par personne. CASCADE comme fiche_patrimoniale : une personne supprimée emporte ses analyses."),
        sa.Column("transcript", sa.Text(), nullable=False),
        sa.Column("resume", sa.Text(), nullable=True),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("cree_par", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["rendez_vous_id"], ["rendez_vous.id"], name=op.f("fk_analyse_rdv_rendez_vous_id_rendez_vous"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["personne_id"], ["personne.id"], name=op.f("fk_analyse_rdv_personne_id_personne"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cree_par"], ["utilisateur.id"], name=op.f("fk_analyse_rdv_cree_par_utilisateur")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analyse_rdv")),
        comment=COMMENTAIRE_ANALYSE_RDV,
    )
    op.create_index("ix_analyse_rdv_rendez_vous_id", "analyse_rdv", ["rendez_vous_id"], unique=False)

    op.create_table(
        "proposition_transcript",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("analyse_id", sa.Uuid(), nullable=False, comment="L'analyse d'origine. CASCADE : une analyse supprimée emporte ses propositions."),
        sa.Column("personne_id", sa.Uuid(), nullable=False, comment="Dénormalisé depuis l'analyse : la fiche liste par personne. CASCADE comme fiche_patrimoniale : une personne supprimée emporte ses propositions."),
        sa.Column("champ", sa.Text(), nullable=False),
        sa.Column("valeur", sa.Text(), nullable=False),
        sa.Column("citation", sa.Text(), nullable=True, comment="Le passage du transcript, mot pour mot : ce qui permet au CGP de trancher sans réécouter le rendez-vous."),
        sa.Column("certitude", _CERTITUDE, nullable=True),
        sa.Column("statut", _STATUT_TRANSCRIPT, server_default="a_confirmer", nullable=False),
        sa.Column("valeur_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment="La charge STRUCTURÉE d'une proposition qui ne s'écrit pas dans un champ du bilan : un bénéficiaire effectif entendu en rendez-vous, qui devient à la confirmation une personne physique du CRM et sa liaison, jamais une valeur JSONB. Nul sur une proposition scalaire, qui écrit `valeur` dans son champ. Même patron que `proposition_extraction.valeur_json` : `valeur` reste le texte que le conseiller LIT, la charge reste la donnée qu'on APPLIQUE."),
        sa.Column("valeur_actuelle", sa.Text(), nullable=True, comment="La valeur que le bilan portait au moment de l'analyse : posée sur les conflits seulement, pour que le CGP compare."),
        sa.Column("traite_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column("traite_par", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["analyse_id"], ["analyse_rdv.id"], name=op.f("fk_proposition_transcript_analyse_id_analyse_rdv"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["personne_id"], ["personne.id"], name=op.f("fk_proposition_transcript_personne_id_personne"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["traite_par"], ["utilisateur.id"], name=op.f("fk_proposition_transcript_traite_par_utilisateur")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposition_transcript")),
        comment=COMMENTAIRE_PROPOSITION_TRANSCRIPT,
    )
    op.create_index("ix_proposition_transcript_personne_id", "proposition_transcript", ["personne_id"], unique=False)

    op.create_table(
        "proposition_extraction",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("piece_id", sa.Uuid(), nullable=False, comment="La pièce analysée. CASCADE : une pièce purgée emporte ses propositions, une proposition sans pièce ne se vérifie plus."),
        sa.Column("personne_id", sa.Uuid(), nullable=False, comment="Dénormalisé depuis la pièce : la fiche liste par personne."),
        sa.Column("champ", sa.Text(), nullable=False, comment="Nom du champ extrait (nom, prenom, date_naissance, ville, code_postal, adresse, date_expiration, date_document) ou clé du bilan en dot-path (personne1.lieuNaissance, impotRevenu...)."),
        sa.Column("champ_cible", sa.Boolean(), server_default=sa.false(), nullable=False, comment="Vrai : l'acceptation écrit le champ sur la fiche. Faux : information seule, gardée pour l'histoire de la pièce (l'année des revenus d'un avis) et jamais servie au CGP."),
        sa.Column("valeur", sa.Text(), nullable=False),
        sa.Column("valeur_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment="Ligne à AJOUTER à un tableau de FicheData (placementsFinanciers, creditsEnCours, societes) à l'acceptation, ou morceaux de l'adresse lue {adresse, codePostal, ville} qui REMPLACENT l'adresse du domicile. Nul sur une proposition scalaire, qui écrit `valeur` dans un champ."),
        sa.Column("statut", _STATUT_EXTRACTION, server_default="proposee", nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("traite_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column("traite_par", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["piece_id"], ["piece_dossier.id"], name=op.f("fk_proposition_extraction_piece_id_piece_dossier"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["personne_id"], ["personne.id"], name=op.f("fk_proposition_extraction_personne_id_personne"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["traite_par"], ["utilisateur.id"], name=op.f("fk_proposition_extraction_traite_par_utilisateur")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposition_extraction")),
        comment=COMMENTAIRE_PROPOSITION_EXTRACTION,
    )
    op.create_index("ix_proposition_extraction_personne_id", "proposition_extraction", ["personne_id"], unique=False)
    op.create_index("ix_proposition_extraction_piece_id", "proposition_extraction", ["piece_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_proposition_extraction_piece_id", table_name="proposition_extraction")
    op.drop_index("ix_proposition_extraction_personne_id", table_name="proposition_extraction")
    op.drop_table("proposition_extraction")
    op.drop_index("ix_proposition_transcript_personne_id", table_name="proposition_transcript")
    op.drop_table("proposition_transcript")
    op.drop_index("ix_analyse_rdv_rendez_vous_id", table_name="analyse_rdv")
    op.drop_table("analyse_rdv")
    lien = op.get_bind()
    _STATUT_EXTRACTION.drop(lien, checkfirst=True)
    _STATUT_TRANSCRIPT.drop(lien, checkfirst=True)
    _CERTITUDE.drop(lien, checkfirst=True)
