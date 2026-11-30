"""Dossier réglementaire : les pièces de la conformité client (DER, lettre de
mission, rapport LCB-FT, bilan patrimonial signé), toutes rattachées à la
personne.

`dossier_reglementaire` est séparé de `fiche_patrimoniale` : cycles de vie
différents (le patrimoine se révise au fil de l'eau, l'entrée en relation
se fige à des jalons définis).

`document_genere` porte le cycle de vie réel : brouillon (contenu_html
librement édité) -> finalise (contenu figé, PDF rendu) -> envoye_signature
-> signe/refuse. `contenu_html` ne se recalcule jamais après finalisation,
même si les données source changent ensuite : le document signé doit être
exactement ce qui a été rédigé (valeur probante).

Les quatre pièces sont COMPOSÉES en code (DER, lettre de mission, rapport
LCB-FT, bilan) : il n'y a pas de référentiel de gabarits."""

import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

TYPE_DOCUMENT_REGLEMENTAIRE = sa.Enum(
    # Les pièces de la conformité client, toutes rattachées à la personne :
    # `der` = document d'entrée en relation, `lettre_mission`,
    # `rapport_lcb_ft` = le contrôle LCB-FT du client, `bilan_patrimonial` =
    # le bilan mis en page et signé.
    "der", "lettre_mission", "rapport_lcb_ft", "bilan_patrimonial",
    # `convention_rto` : la convention de réception-transmission d'ordres du CIF.
    "convention_rto",
    name="type_document_reglementaire",
)
STATUT_DOCUMENT_GENERE = sa.Enum(
    "brouillon", "finalise", "envoye_signature", "signe", "refuse",
    name="statut_document_genere",
)

COMMENTAIRE_DOSSIER_REGLEMENTAIRE = (
    "Nature de la mission, honoraires, filtrage LCB-FT. JSONB à forme fermée, même doctrine que "
    "`fiche_patrimoniale` : la forme réelle est portée par un type TS côté front."
)


class DossierReglementaire(Base):
    __tablename__ = "dossier_reglementaire"
    __table_args__ = {"comment": COMMENTAIRE_DOSSIER_REGLEMENTAIRE}

    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        primary_key=True,
    )
    donnees: Mapped[dict] = mapped_column(
        postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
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


COMMENTAIRE_DOCUMENT_GENERE = (
    "Journal d'audit des documents réglementaires générés. `contenu_html` ne se recalcule jamais "
    "après `finalise` : le document signé doit être exactement ce qui a été rédigé, même si les "
    "données source (fiche patrimoniale, dossier réglementaire) changent ensuite. Le PDF, une fois "
    "rendu, est servi par un endpoint authentifié (GET .../documents-reglementaires/{id}/pdf), "
    "jamais par un montage statique public : contrairement aux photos de profil, ce sont des "
    "documents financiers et LCB-FT nominatifs."
)


class DocumentGenere(Base):
    __tablename__ = "document_genere"
    __table_args__ = (
        sa.Index("ix_document_genere_personne_id", "personne_id"),
        # Un seul document actif par (personne, type) : volet base de la garde
        # applicative (`refuser_doublon_actif`), qui ne survit pas à deux POST
        # concurrents.
        sa.Index(
            "uq_document_genere_actif",
            "personne_id",
            "type",
            unique=True,
            postgresql_where=sa.text(
                "statut IN ('brouillon', 'finalise', 'envoye_signature')"
            ),
        ),
        {"comment": COMMENTAIRE_DOCUMENT_GENERE},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=False
    )
    type: Mapped[str] = mapped_column(
        TYPE_DOCUMENT_REGLEMENTAIRE, nullable=False
    )
    contenu_html: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default=""
    )
    statut: Mapped[str] = mapped_column(
        STATUT_DOCUMENT_GENERE, nullable=False, server_default="brouillon"
    )
    reference_signature_externe: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True
    )
    genere_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    genere_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    finalise_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    envoye_signature_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True,
        comment="Instant de l'envoi en signature (délai de 48 heures).",
    )
    signe_le: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    date_limite_signature: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "Échéance donnée au signataire, posée à l'envoi en signature. Passée et le document non "
            "signé, l'API le dit en retard et le conseiller relance. Nulle = aucune échéance "
            "annoncée : rien ne relance tout seul."
        ),
    )
    # Migration 0174 : un acte opposable se
    # trace au nom de qui l'a fait.
    signature_constatee_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Qui a constaté ou confirmé la signature à la main. NUL = le "
            "prestataire, ou un document signé avant cette colonne."
        ),
    )
    exemplaire_signe_depose_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Qui a déposé l'exemplaire signé (signature hors outil). NUL quand "
            "l'exemplaire vient du prestataire ou n'existe pas."
        ),
    )
    exemplaire_signe_depose_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Instant du dépôt de l'exemplaire signé par un utilisateur.",
    )


COMMENTAIRE_SIGNATAIRE_DOCUMENT = (
    "Signataires attendus sur un document réglementaire, pour savoir qui a signé. Le document ne "
    "passe `signe` que lorsque TOUS ont signé : c'est la contre-signature, celle qui fait naître "
    "l'affaire. Une table plutôt qu'un compteur : un compteur ne dit pas qui manque, donc ne permet "
    "pas de le relancer."
)


class SignataireDocument(Base):
    __tablename__ = "signataire_document"
    __table_args__ = (
        sa.Index(
            "ix_signataire_document_document_genere_id", "document_genere_id"
        ),
        {"comment": COMMENTAIRE_SIGNATAIRE_DOCUMENT},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    document_genere_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("document_genere.id", ondelete="CASCADE"),
        nullable=False,
    )
    personne_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id"),
        nullable=True,
        comment=(
            "Signataire connu du CRM quand c'en est un (le client, son "
            "conjoint). Nul pour un tiers qui n'a pas de fiche."
        ),
    )
    ordre: Mapped[int] = mapped_column(
        sa.SmallInteger,
        nullable=False,
        server_default=sa.text("0"),
        comment=(
            "Rang de saisie, et rang d'affichage. Sans lui, deux signataires posés dans la même "
            "transaction partagent le même `created_at` et l'ordre de l'écran devient celui de "
            "leurs UUID : la liste danserait d'un rendu à l'autre sous les yeux du conseiller."
        ),
    )
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False)
    email: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    signe_le: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment="Date de SA signature. Nulle = il n'a pas encore signé.",
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


STATUT_ENVELOPPE_SIGNATURE = sa.Enum(
    "envoyee", "signee", "refusee", "annulee",
    name="statut_enveloppe_signature",
)


class EnveloppeSignature(Base):
    """Une enveloppe = une demande Yousign = un mail par signataire
    (migration 0133).

    STATUT STOCKE : un document annule redevient finalise et peut repartir
    dans une autre enveloppe, l'ancienne doit dire « annulee » par elle-meme.
    Il ne s'ecrit qu'aux quatre points du cycle (envoi, conclusion, refus,
    annulation). Les signataires restent PAR DOCUMENT
    (`signataire_document`) : c'est ce qui porte « pour chaque document, qui
    signe » ; l'enveloppe en rend l'union."""

    __tablename__ = "enveloppe_signature"
    __table_args__ = (
        sa.Index("ix_enveloppe_signature_personne_id", "personne_id"),
        sa.Index("ix_enveloppe_signature_reference", "reference_signature_externe"),
        {
            "comment": (
                "Une enveloppe = une demande Yousign = un mail par signataire. Statut stocke : un "
                "document annule repart ailleurs, l'enveloppe close doit le dire seule."
            )
        },
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id", ondelete="CASCADE"), nullable=False
    )
    nom: Mapped[str] = mapped_column(
        sa.String(120), nullable=False,
        comment="Ce que le signataire lit : le nom de la demande.",
    )
    expire_le: Mapped[date | None] = mapped_column(
        sa.Date, nullable=True,
        comment=(
            "Validite annoncee, recopiee en date_limite_signature sur "
            "chaque document. Nulle = aucune, rien ne se relance."
        ),
    )
    statut: Mapped[str] = mapped_column(
        STATUT_ENVELOPPE_SIGNATURE, nullable=False, server_default="envoyee"
    )
    reference_signature_externe: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True,
        comment=(
            "L'identifiant de la demande chez le prestataire : la cle du "
            "sens montant (webhook)."
        ),
    )
    envoyee_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    envoyee_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id", ondelete="SET NULL"), nullable=True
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

    documents: Mapped[list["EnveloppeDocument"]] = relationship(
        "EnveloppeDocument",
        order_by="EnveloppeDocument.ordre",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class EnveloppeDocument(Base):
    """Un document d'une enveloppe, a son rang. Pas d'unicite sur le
    document : un document annule figure legitimement dans une enveloppe
    annulee et une vivante ; l'exclusivite est portee par sa transition
    finalise -> envoye_signature, qu'une seule enveloppe gagne."""

    __tablename__ = "enveloppe_document"
    __table_args__ = (
        sa.Index("ix_enveloppe_document_document_genere_id", "document_genere_id"),
        {
            "comment": (
                "Les documents d'une enveloppe, dans l'ordre d'envoi. Pas "
                "d'index d'unicite sur le document : un document annule "
                "figure legitimement dans une enveloppe annulee et une "
                "vivante ; l'exclusivite est portee par sa transition "
                "finalise -> envoye."
            )
        },
    )

    enveloppe_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("enveloppe_signature.id", ondelete="CASCADE"),
        primary_key=True,
    )
    document_genere_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("document_genere.id", ondelete="CASCADE"),
        primary_key=True,
    )
    ordre: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)

    document: Mapped["DocumentGenere"] = relationship("DocumentGenere")


TYPE_PIECE_DOSSIER = sa.Enum(
    "piece_identite", "justificatif_domicile", "rib", "avis_imposition", "autre",
    name="type_piece_dossier",
)

COMMENTAIRE_PIECE_DOSSIER = (
    "Pièce justificative déposée au dossier d'une personne. Distincte de `document_genere` : "
    "celui-ci est produit par nous depuis un gabarit, celle-ci est fournie par le client. Rien de "
    "commun sauf le dossier qui les rassemble. Enum fermé et non texte libre : une liste libre "
    "produirait autant de libellés que de conseillers et rendrait tout comptage faux. Étendre par "
    "migration."
)


class PieceDossier(Base):
    __tablename__ = "piece_dossier"
    __table_args__ = (
        sa.Index("ix_piece_dossier_personne_id", "personne_id"),
        # La dédup du portail verrouillée en base : deux POST
        # simultanés du même contenu passent tous deux le SELECT de garde,
        # l'index tranche et le second sort en « déjà reçue ». Partiel :
        # l'historique sans sha256 et les supprimées ne bloquent rien.
        sa.Index(
            "uq_piece_dossier_personne_sha256",
            "personne_id",
            "sha256",
            unique=True,
            postgresql_where=sa.text(
                "sha256 IS NOT NULL AND supprime_le IS NULL"
            ),
        ),
        {"comment": COMMENTAIRE_PIECE_DOSSIER},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=False
    )
    type: Mapped[str] = mapped_column(TYPE_PIECE_DOSSIER, nullable=False)
    nom_fichier: Mapped[str] = mapped_column(sa.Text, nullable=False)
    chemin_stockage: Mapped[str] = mapped_column(sa.Text, nullable=False)
    taille_octets: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    mime: Mapped[str] = mapped_column(sa.Text, nullable=False)
    televerse_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    televerse_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    # Portail de dépôt client (migration 0039). `type` reste
    # l'enum CGP historique ; `type_piece` porte l'id du référentiel des 22
    # pièces (app/services/pieces_depot.py), plus fin et optionnel.
    deposee_par_client: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment="Vrai : arrivée par le portail de dépôt, jamais retouché ensuite. Faux : déposée "
                "par le CGP.",
    )
    type_piece: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Un des 22 ids du référentiel de pièces. Nul = non typée : les pièces historiques "
                "du CGP restent valides.",
    )
    controle_capture: Mapped[dict | None] = mapped_column(
        postgresql.JSONB, nullable=True,
        comment="Checklist de validation d'une capture d'écran : {coches: "
        "[nom_client, numero_compte, date, heure, numero_contrat], par, le}.",
    )
    sha256: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Empreinte du contenu, posée par le portail pour dédupliquer par personne. Nulle "
                "sur l'existant.",
    )
    # Socle de conformité des pièces : la lecture (migration 0004) et la
    # date du contrôle.
    lecture_json: Mapped[dict | None] = mapped_column(
        postgresql.JSONB,
        nullable=True,
        comment="Ce que la lecture DÉTERMINISTE (locale, sans IA, "
        "app/services/lecture_pieces/) a lu sur la pièce : état civil de la "
        "MRZ, ou titulaire / adresse / date d'un justificatif. Sert l'audit "
        "d'un verdict bloquant. Nul : pièce jamais contrôlée, ou lecture qui "
        "n'a pas abouti (photo, PDF scanné, clé de contrôle fausse) - dans "
        "ce cas aucun verdict n'est rendu sur le contenu.",
    )
    analyse_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Date du dernier contrôle de conformité. Nul = jamais "
        "contrôlée, ce qui n'est PAS la même chose que « aucun verdict ».",
    )
    # Soft delete, doctrine du repo : une pièce retirée d'un dossier opposable
    # ne disparaît pas de l'histoire.
    supprime_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
