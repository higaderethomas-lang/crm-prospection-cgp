"""Lien de dépôt de pièces remis au client final.

Le client n'a pas de compte : lui en créer un pour déposer trois pièces
serait un mot de passe de plus à perdre et une surface d'authentification de
plus à défendre. Il reçoit un lien qui ouvre SA page de dépôt, valable un
temps limité. Le lien porte sur une personne (prospect ou client), pas sur
un dossier.

Règles de sécurité, portées par `app/services/lien_depot.py` :

- jeton tiré au sort (`secrets`), court et lisible
  (`k7m2-p9x4-t3rb-w6dq`, 76 bits) : non devinable ;
- résolu par empreinte SHA-256, jamais par balayage : la colonne ne
  connaît donc ni longueur ni format, et d'anciens jetons longs
  s'ouvrent jusqu'à leur expiration sans rien migrer ;
- le clair est AUSSI stocké chiffré (Fernet, migration 0045) : la fiche
  l'affiche tant que le lien vit, les mails le réutilisent ; sans la clé
  de chiffrement serveur, la colonne est illisible ;
- un seul lien vivant par personne ; échéance glissante de 30 jours
  (prolongée à chaque usage), il se ferme aussi par
  révocation.

Trois causes de mort, lisibles séparément sans colonne de cause :
expiration (`expire_le` dépassé ; `revoque_le` nul), révocation
(`revoque_le` posé par le geste du CGP), remplacement (`revoque_le` posé
par la création du lien suivant : un lien plus récent existe pour la
personne).
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

COMMENTAIRE_LIEN_DEPOT = (
    "Lien de dépôt de pièces remis au client final. Le jeton est résolu par empreinte (SHA-256, "
    "jeton_empreinte) et stocké chiffré (jeton_chiffre, Fernet : relisible par la fiche et les "
    "mails tant que le lien vit). Un seul lien vivant par personne : le renouveler révoque le "
    "précédent."
)


class LienDepot(Base):
    __tablename__ = "lien_depot"
    __table_args__ = (
        sa.Index("ix_lien_depot_personne_id", "personne_id"),
        sa.UniqueConstraint("jeton_empreinte", name="uq_lien_depot_jeton_empreinte"),
        {"comment": COMMENTAIRE_LIEN_DEPOT},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=False
    )
    jeton_empreinte: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="SHA-256 hexadécimal du jeton clair. Résolution par égalité "
        "stricte sur cette colonne, jamais de balayage.",
    )
    jeton_chiffre: Mapped[bytes | None] = mapped_column(
        sa.LargeBinary,
        nullable=True,
        comment="Jeton clair chiffré (Fernet, app/services/chiffrement.py) : relu par la fiche et "
                "les mails tant que le lien vit. Nul : clé de chiffrement absente à la création "
                "(lien valable mais non relisible).",
    )
    cree_par: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id"),
        nullable=False,
        comment="CGP à l'origine du lien : geste de la fiche, ou avancée d'étape qui compose un "
                "mail.",
    )
    cree_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    expire_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Échéance glissante : 30 jours après le dernier usage (ouverture du portail, mail "
                "qui réutilise le lien). Jamais nul sur un lien vivant.",
    )
    ouvert_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Première ouverture par le client ; les suivantes ne "
        "redatent rien.",
    )
    revoque_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Posé par le geste du CGP ou par la création du lien "
        "suivant (remplacement).",
    )
    # Rate limiting du portail : un compteur
    # par jeton EN BASE (il survit au redémarrage du process, contrairement
    # à la garde par IP en mémoire). Fenêtre fixe d'une heure.
    fenetre_debut: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Début de la fenêtre courante du compteur de requêtes (rate limiting). Nul tant que "
                "le lien n'a jamais été appelé.",
    )
    fenetre_requetes: Mapped[int] = mapped_column(
        sa.Integer,
        nullable=False,
        server_default=sa.text("0"),
        comment="Requêtes reçues dans la fenêtre courante (rate limiting).",
    )


COMMENTAIRE_SOUMISSION_DEPOT = (
    "Soumission du formulaire public du portail : coordonnées. Historique conservé : la dernière "
    "soumission fait foi, aucune n'est réécrite."
)


class SoumissionDepot(Base):
    """Une soumission du formulaire public.

    Les coordonnées non vides sont AUSSI écrites sur `personne` (le client
    fait foi) : cette table est la trace, `personne` l'état
    courant.
    """

    __tablename__ = "soumission_depot"
    __table_args__ = (
        sa.Index("ix_soumission_depot_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_SOUMISSION_DEPOT},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=False
    )
    lien_depot_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("lien_depot.id", ondelete="SET NULL"),
        nullable=True,
        comment="Lien par lequel la soumission est arrivée. SET NULL : la "
        "trace survit au lien.",
    )
    coordonnees: Mapped[dict] = mapped_column(
        postgresql.JSONB,
        nullable=False,
        server_default=sa.text("'{}'::jsonb"),
        comment="Ce que le client a posé dans le bloc coordonnées, tel "
        "quel (email, telephone, ville, code_postal).",
    )
    soumis_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )




STATUT_PROPOSITION_EXTRACTION = sa.Enum(
    "proposee", "acceptee", "refusee", name="statut_proposition_extraction"
)

COMMENTAIRE_PROPOSITION_EXTRACTION = (
    "Champ extrait d'une pièce déposée (règle locale ou OCR Mistral). La "
    "lecture PROPOSE, le CGP VALIDE une à une : rien ne s'écrit sur personne "
    "sans un clic, sauf les champs que la bande de lecture automatique d'une "
    "pièce d'identité vérifie, posés dans une case vide. Une re-analyse "
    "remplace les propositions non traitées."
)


class PropositionExtraction(Base):
    __tablename__ = "proposition_extraction"
    __table_args__ = (
        sa.Index("ix_proposition_extraction_personne_id", "personne_id"),
        sa.Index("ix_proposition_extraction_piece_id", "piece_id"),
        {"comment": COMMENTAIRE_PROPOSITION_EXTRACTION},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    piece_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("piece_dossier.id", ondelete="CASCADE"),
        nullable=False,
        comment="La pièce analysée. CASCADE : une pièce purgée emporte ses "
        "propositions, une proposition sans pièce ne se vérifie plus.",
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        comment="Dénormalisé depuis la pièce : la fiche liste par personne.",
    )
    champ: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Nom du champ extrait (nom, prenom, date_naissance, ville, "
        "code_postal, adresse, date_expiration, date_document) ou clé du "
        "bilan en dot-path (personne1.lieuNaissance, impotRevenu...).",
    )
    champ_cible: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment="Vrai : l'acceptation écrit le champ sur la fiche. Faux : "
        "information seule, gardée pour l'histoire de la pièce (l'année des "
        "revenus d'un avis) et jamais servie au CGP.",
    )
    valeur: Mapped[str] = mapped_column(sa.Text, nullable=False)
    valeur_json: Mapped[dict | None] = mapped_column(
        postgresql.JSONB(),
        nullable=True,
        comment=(
            "Ligne à AJOUTER à un tableau de FicheData (placementsFinanciers, "
            "creditsEnCours, societes) à l'acceptation, ou morceaux de "
            "l'adresse lue {adresse, codePostal, ville} qui REMPLACENT "
            "l'adresse du domicile. Nul sur une proposition scalaire, qui "
            "écrit `valeur` dans un champ."
        ),
    )
    statut: Mapped[str] = mapped_column(
        STATUT_PROPOSITION_EXTRACTION, nullable=False, server_default="proposee"
    )
    cree_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    traite_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    traite_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
