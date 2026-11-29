"""Le miroir local du registre national des gels, et les correspondances
trouvées (LCB-FT).

POURQUOI UN MIROIR ET NON UN APPEL À LA VOLÉE. Trois raisons, et la première
est réglementaire :

1. **La vigilance est CONSTANTE**, pas ponctuelle : il faut
   re-cribler le portefeuille quand la liste bouge. Personne ne rappellerait
   l'API pour un client d'il y a six mois.
2. **La preuve.** Il faut pouvoir dire ce que la liste disait le jour du
   contrôle.
3. **La panne.** Une indisponibilité du Trésor ne doit pas bloquer une saisie.

Le registre est PUBLIC (Licence Ouverte 2.0) et le stocker est licite ; la
base légale de son traitement chez nous est l'obligation de vigilance
(art. L561-2 CMF). Le traitement doit figurer au registre des
traitements.
"""

import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class GelAvoirsRegistre(Base):
    """Une ligne du registre, telle que le Trésor la publie.

    La clé primaire est SON identifiant à lui (`IdRegistre`), pas un UUID de
    chez nous : le miroir se remplace en entier à chaque publication, et un
    identifiant qui changerait à chaque import ne servirait à rien.
    """

    __tablename__ = "gel_avoirs_registre"
    __table_args__ = {
        "comment": (
            "Miroir local du registre national des gels (DG Trésor). "
            "Remplacé en entier à chaque publication : une personne retirée "
            "de la liste ne doit plus se rapprocher."
        )
    }

    id_registre: Mapped[int] = mapped_column(
        sa.Integer,
        primary_key=True,
        autoincrement=False,
        comment="`IdRegistre` du Trésor, stable d'une publication à l'autre.",
    )
    nature: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="« Personne physique », « Personne morale » ou « Navire ».",
    )
    nom: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="Le nom tel que publié, non normalisé."
    )
    date_naissance: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "Nulle quand le registre n'en publie pas, ou n'en publie qu'une partielle. Une date "
            "partielle ne se complète JAMAIS, elle écarterait ensuite un vrai gel."
        ),
    )
    detail: Mapped[dict] = mapped_column(
        JSONB(),
        nullable=False,
        comment=(
            "Le registre entier tel que publié (motifs, fondement juridique, "
            "alias, nationalité...). Conservé pour l'écran qui montre au "
            "conseiller CE QU'IL LÈVE : une correspondance sans son motif ne "
            "se lève pas en connaissance de cause."
        ),
    )


class GelAvoirsNom(Base):
    """Une forme normalisée sous laquelle un registre se rapproche.

    Table fille, et c'est elle que le criblage interroge : le rapprochement
    est une égalité de chaîne sur un index, jamais un balayage des 6 578
    lignes par personne criblée.
    """

    __tablename__ = "gel_avoirs_nom"
    __table_args__ = (
        # L'index qui porte tout le criblage.
        sa.Index("ix_gel_avoirs_nom_normalise", "nom_normalise"),
        sa.CheckConstraint(
            "source IN ('nom', 'alias')", name="source_connue"
        ),
        {
            "comment": (
                "Formes normalisées d'un registre : nom seul, nom complet dans les deux ordres, "
                "alias."
            )
        },
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    id_registre: Mapped[int] = mapped_column(
        sa.Integer,
        sa.ForeignKey("gel_avoirs_registre.id_registre", ondelete="CASCADE"),
        nullable=False,
    )
    nom_normalise: Mapped[str] = mapped_column(sa.Text, nullable=False)
    source: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment=(
            "« nom » ou « alias ». Un alias qui se rapproche n'a pas la même "
            "force qu'un nom officiel, et le conseiller qui lève doit le "
            "savoir."
        ),
    )


class GelAvoirsImport(Base):
    """Le journal des rafraîchissements. C'est LUI que le criblage lit pour
    savoir s'il sait quelque chose.

    `importe_le` et non `publication_le` pour mesurer la péremption : le
    Trésor peut ne rien publier pendant plusieurs jours sans que notre miroir
    soit en retard. Confondre les deux ferait crier « périmé » sur un miroir
    parfaitement à jour d'une liste qui n'a pas bougé.
    """

    __tablename__ = "gel_avoirs_import"
    __table_args__ = {
        "comment": "Un rafraîchissement réussi du miroir du registre des gels."
    }

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    publication_le: Mapped[date] = mapped_column(
        sa.Date,
        nullable=False,
        comment="La date que le Trésor estampille sur sa publication.",
    )
    importe_le: Mapped[date] = mapped_column(
        sa.Date,
        nullable=False,
        comment=(
            "Le jour où NOUS l'avons chargée. En jours et non en instants : "
            "la péremption se compte en jours, une heure n'y ajoute rien."
        ),
    )
    nb_registres: Mapped[int] = mapped_column(sa.Integer, nullable=False)


class CriblageCorrespondance(Base):
    """Une correspondance entre une personne du CRM et une ligne du registre.

    **COPIÉE, JAMAIS POINTÉE.** `id_registre` n'est PAS une clé étrangère, et
    c'est délibéré : le miroir se remplace en entier à chaque publication, et
    une personne retirée de la liste emporterait la preuve de ce qu'on avait
    trouvé. Or cette ligne est exactement cela : la trace de ce que le
    registre disait, le jour du contrôle. Même doctrine que le résultat figé
    d'un questionnaire, et pour la même raison.

    **ELLE N'EST JAMAIS UN REFUS.** Les homonymes sont garantis sur les noms
    courants et plus d'un quart du registre n'a pas de date exploitable pour
    les départager : un humain la lève ou la retient, avec un motif écrit.
    """

    __tablename__ = "criblage_correspondance"
    __table_args__ = (
        # Une seule ligne par personne et par registre : le portefeuille est
        # re-criblé à chaque publication, et sans cette contrainte le
        # conseiller relèverait les mêmes homonymes tous les jours.
        sa.UniqueConstraint(
            "personne_id", "id_registre", name="uq_criblage_personne_registre"
        ),
        # Les trois états d'une correspondance. `a_lever` est le seul que le
        # moteur LCB-FT lit comme un empêchement : `levee` et `retenue` ont
        # été statués par un humain.
        sa.CheckConstraint(
            "statut IN ('a_lever', 'levee', 'retenue')",
            name="statut_connu",
        ),
        # Un statut posé par un humain porte son motif : une levée sans motif
        # ne se relit pas, et c'est elle qu'un contrôleur viendra lire.
        sa.CheckConstraint(
            "(statut = 'a_lever') OR (motif IS NOT NULL)",
            name="statue_a_son_motif",
        ),
        {
            "comment": (
                "Correspondance trouvée entre une personne du CRM et le "
                "registre des gels. Jamais un refus : elle se lève ou se "
                "retient, par un humain."
            )
        },
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    id_registre: Mapped[int] = mapped_column(
        sa.Integer,
        nullable=False,
        comment=(
            "L'`IdRegistre` du Trésor. PAS une clé étrangère : le miroir se "
            "remplace, la preuve reste."
        ),
    )
    nom_registre: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Le nom du registre, COPIÉ le jour de la trouvaille.",
    )
    source: Mapped[str] = mapped_column(
        sa.Text, nullable=False, comment="« nom » ou « alias »."
    )
    trouve_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    publication_le: Mapped[date] = mapped_column(
        sa.Date,
        nullable=False,
        comment="La publication du registre où elle a été trouvée.",
    )
    statut: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default=sa.text("'a_lever'")
    )
    statue_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Qui a levé ou retenu. SET NULL : le départ d'un conseiller "
            "n'efface pas la décision, qui reste opposable."
        ),
    )
    statue_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    motif: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Pourquoi. Exigé dès que le statut n'est plus « à lever ».",
    )
