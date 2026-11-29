"""File des mails automatiques de rendez-vous.

Écrite aux actions du pipe (`app/services/emails_programmes.py`), lue par le
déclencheur d'envoi (`app/envoyer_emails.py`). Les mails sont RENDUS à la
programmation (destinataire, sujet, corps figés) : le déclencheur n'a aucune
logique métier, il envoie ce qui est échu et marque le statut.
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

TYPE_EMAIL_PROGRAMME = sa.Enum(
    # Programmés par le pipe : confirmation et rappel de rendez-vous, relance
    # automatique des pièces du lien de dépôt.
    "confirmation_rdv", "rappel_veille", "relance_pieces",
    # Proposés au conseiller, posés d'un clic avec une échéance immédiate.
    "relance_pieces_manuelle", "relance_apres_rdv",
    # Jamais programmés : la ligne naît `envoye`, le mail est déjà parti.
    "mail_manuel", "relance_signature",
    # Alertes d'échéance de la conformité du cabinet, adressées à un
    # utilisateur (pas à un client) : `personne_id` nul.
    "alerte_conformite_cabinet",
    name="type_email_programme",
)
STATUT_EMAIL_PROGRAMME = sa.Enum(
    "en_attente", "envoye", "annule", name="statut_email_programme"
)

COMMENTAIRE_EMAIL_PROGRAMME = (
    "File des mails automatiques de rendez-vous. Écrite aux actions du pipe, lue par "
    "app/envoyer_emails.py (cron). Aucun envoi tant que l'adaptateur Gmail n'est pas branché."
)


class EmailProgramme(Base):
    __tablename__ = "email_programme"
    __table_args__ = (
        # La requête du déclencheur : les lignes en_attente échues.
        sa.Index("ix_email_programme_statut_envoyer_le", "statut", "envoyer_le"),
        sa.Index("ix_email_programme_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_EMAIL_PROGRAMME},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=True
    )
    rendez_vous_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("rendez_vous.id", ondelete="SET NULL"),
        nullable=True,
        comment="Rendez-vous confirmé ou rappelé. SET NULL : la trace du "
        "mail survit à une éventuelle suppression du rendez-vous.",
    )
    type: Mapped[str] = mapped_column(TYPE_EMAIL_PROGRAMME, nullable=False)
    destinataire: Mapped[str] = mapped_column(sa.Text, nullable=False)
    sujet: Mapped[str] = mapped_column(sa.Text, nullable=False)
    corps: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        # Le commentaire SQL reste celui de la création (0035) : il parle de
        # templates provisoires, devenus les textes actés du processus de
        # vente (app/services/mails_rdv.py). Pas de migration
        # pour un commentaire : le code fait foi.
        comment="Rendu figé à la programmation (templates app/services/mails_rdv.py).",
    )
    envoyer_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        comment="Confirmation : maintenant. Rappel : veille du rendez-vous à 9h Europe/Paris.",
    )
    statut: Mapped[str] = mapped_column(
        STATUT_EMAIL_PROGRAMME, nullable=False, server_default="en_attente"
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    # En dernière position : ajoutée par la migration 0041 (add_column), donc
    # en fin de table côté base.
    expediteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id"),
        nullable=True,
        comment="CGP DEPUIS LA BOÎTE DUQUEL le mail part, figé à la "
        "programmation comme le corps. Nul sur les lignes antérieures au "
        "branchement Gmail et quand l'action n'a pas d'auteur : sans "
        "expéditeur, rien ne part, la ligne reste en attente.",
    )
    # Ajoutée par la migration 0056, donc derrière `expediteur_id` en base.
    envoye_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Quand le mail est PARTI, posé par le déclencheur avec le "
        "statut `envoye`. À distinguer d'`envoyer_le`, qui est l'échéance : "
        "un backlog part longtemps après. Nul tant que rien n'est parti.",
    )
    # Ajoutée par la migration 0194 (`app/services/invitation_ics.py`).
    ics_sequence: Mapped[int | None] = mapped_column(
        sa.BigInteger,
        nullable=True,
        comment="SEQUENCE du fichier .ics joint : posée à l'envoi d'une "
        "confirmation, ou au report sur le rappel qui doit en porter "
        "un. Nul = aucun .ics.",
    )
    # Ajoutées par la migration 0194 : l'événement d'un mail parti avant
    # l'opportunité (promotion d'un lead), adopté à sa création
    # (`agenda_opportunite.adopter`).
    evenement_agenda_id: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Événement Google posé par ce mail quand la personne n'avait "
        "pas d'opportunité en cours, en attente d'adoption. Effacé à "
        "l'adoption.",
    )
    evenement_agenda_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Début de l'événement en attente d'adoption.",
    )


COMMENTAIRE_TEMPLATE_MAIL = (
    "Modèles de mails RÉÉCRITS par un CGP. Une ligne n'existe que si la clé est personnalisée : "
    "absente, le texte du code fait foi (app/services/mails_rdv.py). Les défauts ne sont JAMAIS "
    "recopiés ici : ils suivent le PROCESS DE VENTE sans migration."
)


class TemplateMail(Base):
    __tablename__ = "template_mail"
    __table_args__ = (
        sa.UniqueConstraint(
            "utilisateur_id", "cle", name="uq_template_mail_utilisateur_cle"
        ),
        {"comment": COMMENTAIRE_TEMPLATE_MAIL},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    utilisateur_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="CASCADE"),
        nullable=False,
        comment="Le CGP dont c'est le modèle. NON NUL : la personnalisation "
        "est personnelle, il n'y a pas de modèle de cabinet.",
    )
    cle: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Le mail visé : étape du pipe (r_moins_1, r0, r1) ou "
        "type (rappel_veille). En texte et non en type énuméré : "
        "la liste vit dans le code (app/services/templates_mails.py), comme "
        "les défauts.",
    )
    objet: Mapped[str] = mapped_column(sa.Text, nullable=False)
    corps: Mapped[str] = mapped_column(sa.Text, nullable=False)
    maj_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    maj_par: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id"),
        nullable=False,
        comment="Auteur du dernier enregistrement.",
    )


COMMENTAIRE_IMAGE_SIGNATURE = (
    "Images de la signature de mail d'un CGP : photo du conseiller, logo. Le contenu vit sur disque "
    "(bucket `signatures`) ; cette ligne porte le mime et l'extension de la clé de stockage, et son "
    "id EST l'URL publique de l'image (GET /api/v1/images-signature/{id}) : non devinable, elle "
    "part dans les mails et s'ouvre depuis n'importe quelle boîte."
)


class ImageSignature(Base):
    __tablename__ = "image_signature"
    __table_args__ = ({"comment": COMMENTAIRE_IMAGE_SIGNATURE},)

    # `gen_random_uuid()` est un UUID v4 : 122 bits d'aléa, non devinable.
    # C'est LA garde de la route publique qui sert l'image, comme le jeton
    # l'est pour le portail de dépôt.
    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    utilisateur_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="CASCADE"),
        nullable=False,
        comment="Le CGP qui a déposé l'image. Sert le périmètre du dépôt, "
        "jamais la lecture : l'image est publique par construction, un "
        "client mail ne s'authentifie pas.",
    )
    mime: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Type NORMALISÉ, déduit des octets d'en-tête "
        "(app/services/securite_fichiers.py), jamais celui déclaré par le "
        "navigateur. C'est lui qui est servi en Content-Type.",
    )
    extension: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment="Extension de la clé Storage (« .png »), déduite des mêmes "
        "octets. Stockée parce que la clé s'en compose : sans elle, la "
        "lecture ne saurait pas quel objet demander.",
    )
    taille_octets: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    cree_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


COMMENTAIRE_COMPTE_GOOGLE = (
    "Boîte Google connectée d'un CGP, pour envoyer DEPUIS sa boîte (scope "
    "gmail.send seul : envoyer, jamais lire). Une ligne par utilisateur. Le "
    "refresh token est chiffré (Fernet, app/services/chiffrement.py, clé "
    "CLE_CHIFFREMENT_SECRETS du .env) : un dump de cette base ne donne rien "
    "d'exploitable."
)


class CompteGoogle(Base):
    __tablename__ = "compte_google"
    __table_args__ = (
        # La résolution du retour de Google se fait par égalité stricte sur
        # cette colonne : c'est elle qui porte l'identité de l'initiateur.
        sa.Index(
            "uq_compte_google_state",
            "state",
            unique=True,
            postgresql_where=sa.text("state IS NOT NULL"),
        ),
        {"comment": COMMENTAIRE_COMPTE_GOOGLE},
    )

    utilisateur_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), primary_key=True
    )
    refresh_token: Mapped[bytes | None] = mapped_column(
        sa.LargeBinary,
        nullable=True,
        comment="Chiffré (app/services/chiffrement.py). Nul = boîte non "
        "connectée ou connexion révoquée. Google ne le fait PAS tourner : "
        "la réponse de rafraîchissement n'en contient pas de nouveau.",
    )
    adresse: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Adresse de la boîte connectée, purement informative : "
        "permet au CGP de vérifier qu'il a branché la bonne.",
    )
    state: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="State OAuth de la connexion en cours, à USAGE UNIQUE : "
        "consommé dès qu'il est validé. Un state qui resterait valable "
        "laisserait quiconque le récupère (historique, journal d'accès, "
        "en-tête Referer) écraser le jeton par le sien.",
    )
    state_cree_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Émission du state. Au-delà de VALIDITE_STATE "
        "(app/routers/oauth_google.py), le retour est refusé.",
    )
    connecte_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Dernière autorisation réussie.",
    )
    rafraichi_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Dernier rafraîchissement réussi (app/rafraichir_google.py). "
        "Le refresh token meurt après six mois sans usage.",
    )
    envois_actifs_depuis: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Instant d'activation des envois par le CGP. Nul = boîte connectée mais rien ne "
                "part. Deux gardes s'appuient dessus : EnvoyeurGmail refuse tant qu'il est nul, et "
                "le déclencheur écarte les lignes dont l'échéance lui est antérieure. Remis à nul à "
                "la déconnexion, sinon une reconnexion relâcherait tout l'arriéré.",
    )
