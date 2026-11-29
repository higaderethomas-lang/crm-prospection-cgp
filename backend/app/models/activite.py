"""Activité : ce qui se passe sur une opportunité (rendez-vous, signature,
estimation du business potentiel)."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.crm import DOMAINE, ETAPE_OPPORTUNITE

TYPE_RENDEZ_VOUS = sa.Enum(
    "presentation",
    "bilan_patrimonial",
    "strategie",
    # R2 (stratégie et allocation) et Rsign (signature).
    "allocation",
    "signature",
    # Hors pipe : posés depuis la fiche, jamais par une action du pipe.
    "appel",
    "autre",
    name="type_rendez_vous",
)
STATUT_RENDEZ_VOUS = sa.Enum(
    "planifie",
    "honore",
    "reporte",
    "non_honore",
    # Prévu, puis plus lieu d'être : posé par la reprise d'un
    # prospect en pause sur la relance qu'elle referme. Ni un fait
    # constaté le jour dit (`honore`, `non_honore`) ni un déplacement qui a sa
    # ligne de remplacement (`reporte`).
    "annule",
    name="statut_rendez_vous",
)
MOTIF_NON_HONORE = sa.Enum(
    "sans_nouvelle",
    "prevenu_dernier_moment",
    "report_demande",
    "autre",
    name="motif_non_honore",
)


class RendezVous(Base):
    __tablename__ = "rendez_vous"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    opportunite_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("opportunite.id"), nullable=False
    )
    type: Mapped[str] = mapped_column(TYPE_RENDEZ_VOUS, nullable=False)
    # Le front ne saisit que des dates, jamais d'heure. Passer en timestamptz
    # le jour où un agenda horaire existera.
    date_prevue: Mapped[date] = mapped_column(sa.Date, nullable=False)
    date_realisee: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    statut: Mapped[str] = mapped_column(
        STATUT_RENDEZ_VOUS, nullable=False, server_default="planifie"
    )
    commentaire: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )
    # En dernière position : en fin de table côté base.
    motif_non_honore: Mapped[str | None] = mapped_column(
        MOTIF_NON_HONORE,
        nullable=True,
        comment="Motif du lapin, posé quand statut passe non_honore. Taxonomie interne.",
    )

    # En dernière position : en fin de table côté base. Optionnelle. Le
    # commentaire reprend celui du schéma : sans lui, `alembic check` voit
    # une dérive.
    heure_prevue: Mapped[time | None] = mapped_column(
        sa.Time,
        nullable=True,
        comment="Heure du rendez-vous, optionnelle.",
    )

    # En dernière position : en fin de table côté base. Nom personnalisé,
    # optionnel : remplace le libellé du type à l'affichage, posé par le
    # même PATCH que le compte rendu.
    titre: Mapped[str | None] = mapped_column(
        sa.String(120),
        nullable=True,
        comment="Nom personnalisé du rendez-vous, optionnel.",
    )

    # En dernière position. Le journal dit qui a planifié le rendez-vous
    # (l'assistante dans l'agenda du conseiller).
    auteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Qui a planifié le rendez-vous. NUL = un rendez-vous d'avant cette "
            "colonne, ou posé par un automatisme : jamais deviné."
        ),
    )

    __table_args__ = (sa.Index("ix_rendez_vous_opportunite_id", "opportunite_id"),)


COMMENTAIRE_INTERACTION = (
    "Journal de commentaires d'une personne, en ajout seul (le drawer lead ajoute, ne modifie ni ne "
    "supprime). Le deuxième appel n'écrase pas le premier : la file 'à rappeler' et l'audit "
    "d'activité restent calculables."
)


class Interaction(Base):
    __tablename__ = "interaction"
    __table_args__ = (
        sa.Index("ix_interaction_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_INTERACTION},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=False
    )
    date: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    texte: Mapped[str] = mapped_column(sa.Text, nullable=False)
    auteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


RESULTAT_APPEL = sa.Enum(
    "rdv",
    "a_relancer",
    "pas_interesse",
    "hors_cible",
    "opposition",
    "pas_de_reponse",
    "messagerie",
    "faux_numero",
    name="resultat_appel",
)

COMMENTAIRE_APPEL_LEAD = (
    "Journal d'appels d'un lead : un appel par ligne, le statut du lead en découle. `auteur_id` nul "
    "= appel reconstitué depuis l'ancien statut, sans auteur connu."
)


class AppelLead(Base):
    __tablename__ = "appel_lead"
    __table_args__ = (
        sa.Index("ix_appel_lead_personne_appele", "personne_id", sa.text("appele_le DESC")),
        sa.Index("ix_appel_lead_appele_le", "appele_le"),
        {"comment": COMMENTAIRE_APPEL_LEAD},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id", ondelete="CASCADE"), nullable=False
    )
    auteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    appele_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    resultat: Mapped[str] = mapped_column(RESULTAT_APPEL, nullable=False)
    decroche: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        comment="Dérivé du résultat (pas de réponse, messagerie, faux numéro = non).",
    )
    date_prevue: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Date visée du RDV ou de la relance, selon le résultat.",
    )
    commentaire: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )




COMMENTAIRE_ESTIMATION_BUSINESS = (
    "Ajout seul : jamais de mise à jour ni de suppression, d'où l'absence "
    "d'`updated_at`. Le potentiel business se reconfirme à chaque étape, avec "
    "révision possible à la baisse. Conserver la série permet de mesurer la "
    "fiabilité de prévision par étape et par conseiller, ce qu'un scalaire "
    "écrasé rendrait impossible."
)


class EstimationBusiness(Base):
    __tablename__ = "estimation_business"
    __table_args__ = {"comment": COMMENTAIRE_ESTIMATION_BUSINESS}

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    opportunite_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("opportunite.id", ondelete="CASCADE"), nullable=False
    )
    etape: Mapped[str] = mapped_column(
        ETAPE_OPPORTUNITE,
        nullable=False,
        comment="Etape à laquelle l'estimation a été faite.",
    )
    etape_precedente: Mapped[str | None] = mapped_column(
        ETAPE_OPPORTUNITE,
        nullable=True,
        comment=(
            "Nul quand c'est une révision de montant sans changement d'étape, "
            "renseigné quand c'est une transition. Fait de la table un journal de "
            "transitions : on obtient le temps passé par étape et le taux de "
            "passage sans rien coûter de plus."
        ),
    )
    montant_pu: Mapped[Decimal | None] = mapped_column(sa.Numeric(14, 2), nullable=True)
    montant_pp_annualise: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True
    )
    montant_ps: Mapped[Decimal | None] = mapped_column(sa.Numeric(14, 2), nullable=True)
    prime_annuelle_ht: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True
    )
    auteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


COMMENTAIRE_POTENTIEL = (
    "Lignes de business potentiel éditables (N par personne, une par domaine "
    "pressenti), saisies à la main par le conseiller. Etat courant seulement : "
    "l'historique des montants aux changements d'étape vit dans "
    "`estimation_business`, qui photographie les agrégats de ces lignes "
    "à chaque transition."
)


class Potentiel(Base):
    __tablename__ = "potentiel"
    __table_args__ = (
        sa.Index("ix_potentiel_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_POTENTIEL},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id", ondelete="CASCADE"), nullable=False
    )
    domaine: Mapped[str] = mapped_column(DOMAINE, nullable=False)
    assureur_pressenti: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Texte libre : l'assureur que le conseiller envisage."
    )
    produit_pressenti: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    montant_pu: Mapped[Decimal | None] = mapped_column(sa.Numeric(14, 2), nullable=True)
    montant_pp_annualise: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True
    )
    montant_ps: Mapped[Decimal | None] = mapped_column(sa.Numeric(14, 2), nullable=True)
    prime_annuelle_ht: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2),
        nullable=True,
        comment="Domaines non financiers (prévoyance, santé, emprunteur).",
    )
    commentaire: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    auteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )
