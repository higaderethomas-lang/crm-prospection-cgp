"""Analyse IA d'un rendez-vous : transcript, résumé et propositions de champs
vers le bilan patrimonial.

L'IA écrit les champs vides du bilan et signale les autres. Chaque valeur
retenue laisse une ligne `proposition_transcript` : la pastille côté front,
la liste « à confirmer », les conflits à trancher.
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

CERTITUDE_PROPOSITION_TRANSCRIPT = sa.Enum(
    # Ce que vaut la parole : le client affirme, estime ou suppose. Une
    # estimation vaut mieux qu'un vide, mais pas un écrit.
    "affirme",
    "approximatif",
    "suppose",
    name="certitude_proposition_transcript",
)

STATUT_PROPOSITION_TRANSCRIPT = sa.Enum(
    # A la création : `applique` (champ vide écrit, parole affirmée),
    # `a_confirmer` (écrit quand même, certitude moindre : pastille front),
    # `conflit` (le bilan porte une autre valeur, rien n'est écrit).
    # Au traitement : `confirmee` (a_confirmer validé), `adoptee` (conflit
    # tranché en faveur de l'oral, la valeur est écrite), `ecartee`.
    "applique",
    "a_confirmer",
    "conflit",
    "adoptee",
    "ecartee",
    "confirmee",
    name="statut_proposition_transcript",
)

COMMENTAIRE_ANALYSE_RDV = (
    "Une analyse IA d'un rendez-vous : le transcript analysé (collé, extrait "
    "d'un PDF ou transcrit de l'audio par Voxtral), le résumé appendu au "
    "compte rendu. L'audio lui-même n'est pas conservé."
)

COMMENTAIRE_PROPOSITION_TRANSCRIPT = (
    "Un champ du bilan patrimonial porté par la parole du client au "
    "rendez-vous. `champ` est la clé FicheData en dot-path "
    "(personne1.profession, impotRevenu, q1Risque...). L'IA écrit les champs "
    "vides et le trace ici ; un conflit avec une valeur en place ne s'écrit "
    "jamais seul, le CGP tranche."
)


class AnalyseRdv(Base):
    __tablename__ = "analyse_rdv"
    __table_args__ = (
        sa.Index("ix_analyse_rdv_rendez_vous_id", "rendez_vous_id"),
        {"comment": COMMENTAIRE_ANALYSE_RDV},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    rendez_vous_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("rendez_vous.id", ondelete="CASCADE"),
        nullable=False,
        comment="Le rendez-vous analysé. CASCADE : un rendez-vous supprimé "
        "emporte ses analyses.",
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        comment="Dénormalisé depuis l'opportunité du rendez-vous : le bilan "
        "cible et le périmètre se lisent par personne. CASCADE comme "
        "fiche_patrimoniale : une personne supprimée emporte ses analyses.",
    )
    transcript: Mapped[str] = mapped_column(sa.Text, nullable=False)
    resume: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    cree_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    cree_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )


class PropositionTranscript(Base):
    __tablename__ = "proposition_transcript"
    __table_args__ = (
        sa.Index("ix_proposition_transcript_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_PROPOSITION_TRANSCRIPT},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    analyse_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("analyse_rdv.id", ondelete="CASCADE"),
        nullable=False,
        comment="L'analyse d'origine. CASCADE : une analyse supprimée emporte "
        "ses propositions.",
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        comment="Dénormalisé depuis l'analyse : la fiche liste par personne. "
        "CASCADE comme fiche_patrimoniale : une personne supprimée emporte "
        "ses propositions.",
    )
    champ: Mapped[str] = mapped_column(sa.Text, nullable=False)
    valeur: Mapped[str] = mapped_column(sa.Text, nullable=False)
    citation: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Le passage du transcript, mot pour mot : ce qui permet au "
        "CGP de trancher sans réécouter le rendez-vous.",
    )
    certitude: Mapped[str | None] = mapped_column(
        CERTITUDE_PROPOSITION_TRANSCRIPT, nullable=True
    )
    statut: Mapped[str] = mapped_column(
        STATUT_PROPOSITION_TRANSCRIPT,
        nullable=False,
        server_default="a_confirmer",
    )
    valeur_json: Mapped[dict | None] = mapped_column(
        JSONB(),
        nullable=True,
        comment=(
            "La charge STRUCTURÉE d'une proposition qui ne s'écrit pas dans "
            "un champ du bilan : un bénéficiaire effectif entendu en "
            "rendez-vous, qui devient à la confirmation une personne physique "
            "du CRM et sa liaison, jamais une valeur JSONB. Nul sur une "
            "proposition scalaire, qui écrit `valeur` dans son champ. Même "
            "patron que `proposition_extraction.valeur_json` : `valeur` reste "
            "le texte que le conseiller LIT, la charge reste la donnée qu'on "
            "APPLIQUE."
        ),
    )
    valeur_actuelle: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="La valeur que le bilan portait au moment de l'analyse : "
        "posée sur les conflits seulement, pour que le CGP compare.",
    )
    traite_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    traite_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
