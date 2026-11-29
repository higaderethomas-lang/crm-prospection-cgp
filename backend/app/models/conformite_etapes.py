"""Conformité du parcours de vente : la checklist cochée par
le CGP au fil des étapes, et la preuve des passages forcés.

Le référentiel des documents exigés par étape est du code
(`app/services/conformite_etapes.py`) : ces tables ne portent que l'état."""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ConformiteEtape(Base):
    __tablename__ = "conformite_etape"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    opportunite_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("opportunite.id", ondelete="CASCADE"),
        nullable=False,
        comment=(
            "L'opportunité qui porte la checklist (l'étape vit sur elle). CASCADE : une opportunité "
            "supprimée emporte ses cases."
        ),
    )
    etape: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment=(
            "Étape du parcours dont le rendez-vous appelle ces signatures "
            "(r0, r1, r2). Texte et non le type énuméré etape_opportunite : "
            "r_moins_1 et r_sign n'exigent rien, la liste valide vit avec le "
            "référentiel des documents (app/services/conformite_etapes.py)."
        ),
    )
    document: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment=(
            "Libellé du document, tel que le PROCESS DE VENTE le nomme "
            "(référentiel : app/services/conformite_etapes.py)."
        ),
    )
    fait: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment=(
            "Coché par le CGP. Décocher remet fait_le et fait_par à blanc : "
            "la case redevient vierge, pas d'historique de cases."
        ),
    )
    fait_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    fait_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )

    __table_args__ = (
        sa.UniqueConstraint(
            "opportunite_id",
            "etape",
            "document",
            name="uq_conformite_etape_opportunite_etape_document",
        ),
        {
            "comment": (
                "Checklist de conformité du parcours de vente : une ligne par case cochée ou "
                "décochée. Seul l'état vit ici, le référentiel des documents exigés par étape est "
                "du code."
            )
        },
    )


class DerogationConformite(Base):
    """Table en LECTURE SEULE : plus aucun code n'écrit
    de dérogation (le geste de forçage n'existe plus). Les lignes
    existantes restent servies par la fiche, le journal et le marqueur
    de carte.

    Le commentaire SQL de la table décrit encore l'écriture d'origine : le
    corriger demanderait une migration pour une phrase, et l'histoire de la
    donnée est justement ce que cette table conserve."""

    __tablename__ = "derogation_conformite"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    opportunite_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("opportunite.id", ondelete="CASCADE"),
        nullable=False,
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        comment=(
            "Dénormalisé depuis l'opportunité : la fiche et le journal "
            "lisent par personne, et la trace survit à la clôture de "
            "l'opportunité tant que la personne existe."
        ),
    )
    etape_cible: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment=(
            "L'étape atteinte en forçant. Texte, même motif que "
            "conformite_etape.etape."
        ),
    )
    documents_manquants: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        comment=(
            "Libellés des documents non cochés au moment du forçage, liste "
            "JSON. JSONB et non text[] : le repo range déjà ses listes de "
            "libellés en JSONB (personne.objectifs) et la liste ressort "
            "telle quelle dans l'API sans conversion."
        ),
    )
    force_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id"),
        nullable=True,
        comment=(
            "Le CGP qui a cliqué « je force et j'assume ». Nullable comme "
            "les autres FK d'auteur du repo : la trace survit à la "
            "suppression du compte."
        ),
    )
    force_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_derogation_conformite_opportunite_id", "opportunite_id"),
        sa.Index("ix_derogation_conformite_personne_id", "personne_id"),
        {
            "comment": (
                "Preuve d'un passage d'étape forcé malgré un parcours réglementaire incomplet. "
                "Écrite par le PATCH d'étape quand forcer_conformite est vrai, jamais modifiée ni "
                "supprimée par l'API."
            )
        },
    )
