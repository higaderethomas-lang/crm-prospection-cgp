"""Socle organisation : qui travaille où, et à quel titre."""

import uuid
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

STATUT_CONTRACTUEL = sa.Enum("independant", "salarie", name="statut_contractuel")
ROLE_GLOBAL = sa.Enum("admin_groupe", "responsable_reseau", name="role_global")
STATUT_CABINET = sa.Enum("actif", "inactif", name="statut_cabinet")
ROLE_CABINET = sa.Enum(
    "conseiller", "titulaire", "assistante", "responsable_conformite", name="role_cabinet"
)
# Fiche réglementaire du cabinet (migration 0138). La catégorie de courtier est
# celle de l'article L. 521-2 II du Code des assurances : a = exclusivité
# contractuelle, b = pas d'exclusivité sans analyse impartiale, c = analyse
# impartiale d'un nombre suffisant de contrats.
CATEGORIE_COURTIER = sa.Enum("a", "b", "c", name="categorie_courtier")
# Agréments détaillés (migration 0185).
CATEGORIE_ORIAS_ASSURANCE = sa.Enum("coa", "ma", "mia", name="categorie_orias_assurance")
ASSOCIATION_PROFESSIONNELLE = sa.Enum(
    "cncgp", "anacofi", "cncef", "compagnie_cgp_cif", "endya", "planete_csca", "autre",
    name="association_professionnelle",
)
# Legacy depuis la migration 0146 : le mode de rémunération que le DER
# annonce est une LISTE (`cabinet.modes_remuneration`, honoraires /
# commission / autre). Cet enum ne sert plus qu'à la colonne scalaire de
# repli, `combinaison` compris, qui n'y valait que la coche des deux
# premiers.
MODE_REMUNERATION_CABINET = sa.Enum(
    "honoraires", "commission", "combinaison", "autre",
    name="mode_remuneration_cabinet",
)


class Utilisateur(Base):
    __tablename__ = "utilisateur"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    mot_de_passe_hash: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Empreinte scrypt du mot de passe (app/auth.py). Nulle = compte "
            "sans mot de passe, la connexion est refusée."
        ),
    )
    doit_changer_mdp: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment=(
            "Mot de passe provisoire : seul le changement de mot de passe est "
            "ouvert tant qu'il est vrai."
        ),
    )
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False)
    prenom: Mapped[str] = mapped_column(sa.Text, nullable=False)
    statut_contractuel: Mapped[str] = mapped_column(STATUT_CONTRACTUEL, nullable=False)
    role_global: Mapped[str | None] = mapped_column(
        ROLE_GLOBAL,
        nullable=True,
        comment=(
            "Nul = pas de rôle au niveau groupe : le rôle se lit alors sur le "
            "rattachement à un cabinet."
        ),
    )
    actif: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.true()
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
    # En dernière position : ajoutée par la migration 0044 (add_column), donc
    # en fin de table côté base.
    telephone: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Téléphone professionnel du CGP : la signature des mails du process de vente et /moi. "
            "Nul = la signature omet la ligne."
        ),
    )
    # En dernière position : ajoutée par la migration 0056 (add_column), donc
    # en fin de table côté base.
    signature_mail: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Signature libre du CGP, posée telle quelle à la place de {signature} dans les mails du "
            "process de vente. Nulle = signature calculée « Prénom NOM / fonction - cabinet / "
            "téléphone »."
        ),
    )
    # En dernière position : ajoutée par la migration 0063 (add_column), donc
    # en fin de table côté base.
    signature_structuree: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Champs de la signature de mail du CGP : nom, titres, contacts, photo, logo, bloc "
            "distinction, mentions légales. Le SERVEUR en assemble le HTML "
            "(app/services/signature_html.py) et en dérive le repli texte : rien de tout ça n'est "
            "stocké, tout se recalcule. Nulle = pas de signature structurée, le CGP garde "
            "signature_mail ou la signature calculée."
        ),
    )
    # En dernière position : ajoutée par la migration 0168 (add_column), donc
    # en fin de table côté base.
    jetons_invalides_avant: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Coupure instantanée de session : posée à `datetime.now(UTC)` quand le Master pose un "
            "mot de passe provisoire. Un jeton dont l'`iat` lui est antérieur ou égal est refusé "
            "par `auth.utilisateur_courant` (401 `non_authentifie`), sans attendre son expiration "
            "(1 h). Nulle = aucune coupure, comportement inchangé."
        ),
    )


class Reseau(Base):
    __tablename__ = "reseau"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    responsable_id: Mapped[uuid.UUID | None] = mapped_column(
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


class Cabinet(Base):
    __tablename__ = "cabinet"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False)
    reseau_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("reseau.id"),
        nullable=False,
        comment=(
            "Non nul : à la création d'un cabinet, on choisit son responsable réseau."
        ),
    )
    titulaire_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    statut: Mapped[str] = mapped_column(
        STATUT_CABINET, nullable=False, server_default="actif"
    )
    agrement_coa: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    agrement_carte_t: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    categorie_orias_assurance: Mapped[str | None] = mapped_column(
        CATEGORIE_ORIAS_ASSURANCE, nullable=True
    )
    association: Mapped[str | None] = mapped_column(
        ASSOCIATION_PROFESSIONNELLE, nullable=True
    )
    agrements_declares_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    # Statut CIF (migration 0005) : conseiller en investissements financiers.
    agrement_cif: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false(),
        comment="Le cabinet est CIF. Sans agrément COA, il ne reçoit aucun fonds de ses clients.",
    )
    association_cif: Mapped[str | None] = mapped_column(
        ASSOCIATION_PROFESSIONNELLE, nullable=True,
        comment="L'association professionnelle agréée du CIF (cncef, cncgp, anacofi, compagnie_cgp_cif, autre).",
    )
    numero_adherent_cif: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Le numéro d'adhérent à l'association du CIF."
    )
    conseil_cif_independant: Mapped[bool | None] = mapped_column(
        sa.Boolean, nullable=True,
        comment="Le conseil en investissement est-il fourni sur base indépendante ? Nul tant que non déclaré.",
    )
    conditions_mission_cif: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
        comment="Conditions de la mission CIF : mode_remuneration (honoraires, commissions, mixte), honoraires_montant, duree_mois, suivi_periodique.",
    )
    rto_remuneration: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True,
        comment="Rémunération de la réception-transmission d'ordres : aucune ou honoraires.",
    )
    rto_bareme: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"),
        comment="Barème d'honoraires RTO : liste de {libelle, montant}.",
    )
    statuts_modifies_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True,
        comment="Dernier changement d'un statut (CIF, COA, carte T, association, indépendance).",
    )
    evaluation_periodique_souscrite: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    assureurs_plus_33_pct: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"),
        comment="Catégorie c : assureurs pesant plus de 33 % du chiffre d'affaires.",
    )
    # Identité juridique et RCP. Toutes nullables :
    # un cabinet se crée avec son nom et son réseau, l'administrateur ou le cabinet
    # complètent ensuite. Texte libre, aucune validation de format : le SIREN
    # comme l'ORIAS arrivent d'un document papier, un refus de saisie sur un
    # format inattendu bloquerait l'onboarding sans rien garantir.
    forme_juridique: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    siren: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    adresse: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    telephone: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    email: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Adresse de contact de la structure (accueil, secrétariat). Sans "
            "rapport avec `utilisateur.email`, qui sert à l'authentification."
        ),
    )
    code_orias: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    numero_cncef: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    rcp_assureur: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Assureur de la responsabilité civile professionnelle du cabinet, "
            "distinct des assureurs dont le cabinet distribue les contrats."
        ),
    )
    rcp_numero_police: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    rcp_date_expiration: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    # La RC pro en tableau, comme un DER l'imprime (migration
    # 0142) : plafonds par sinistre et par année, période de
    # garantie (début ici, fin dans `rcp_date_expiration`). Facultatifs.
    rcp_montant_sinistre: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2),
        nullable=True,
        comment="Plafond de garantie RC pro par sinistre, en euros.",
    )
    rcp_montant_annee: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2),
        nullable=True,
        comment="Plafond de garantie RC pro par année d'assurance, en euros.",
    )
    rcp_date_debut: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment="Début de la période de garantie RC pro ; la fin est rcp_date_expiration.",
    )
    date_adhesion: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment="Entrée du cabinet dans le réseau, distincte de `created_at`.",
    )
    # Mentions obligatoires du DER et de la lettre de mission. L'ORIAS, la RCP et
    # l'adresse sont portés par les colonnes ci-dessus (code_orias, rcp_assureur,
    # rcp_numero_police, adresse).
    rcs: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    mediateur_nom: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    # Les hypothèses de calcul du bilan patrimonial, surchargées par ce
    # cabinet (bloc 9, migration 0114). Nul = les défauts du produit
    # (`services/parametres_bilan.py`), qui restent la référence : on ne
    # recopie pas un jeu complet de valeurs en base, sinon un défaut corrigé
    # dans le code ne rattraperait plus les cabinets déjà créés.
    parametres_bilan: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True
    )
    parametres_lcbft: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
        comment="Seuils LCB-FT surchargés par la conformité de ce cabinet "
        "(services/seuils_lcbft.py). Nul = les défauts du produit.",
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
    # En dernière position : ajoutée par la migration 0097 (add_column), donc
    # en fin de table côté base.
    nom_commercial: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Nom sous lequel le cabinet se présente à ses clients, quand il "
            "diffère de sa raison sociale (`nom`, générée NOM-PRENOM-COURTAGE "
            "à la création). Nul = le cabinet n'en a pas, tout affiche la "
            "raison sociale. Une DONNÉE, pas une mise en forme : la casse et "
            "la présentation restent à l'affichage."
        ),
    )
    # Ce que le document d'entrée en relation exige de plus (migration 0138).
    # Tout nullable sauf
    # les deux à défaut : un cabinet se crée avec son nom, son titulaire
    # complète, et `services/fiche_cabinet.py` dit ce qui manque. Texte libre
    # comme l'identité au-dessus, mêmes raisons.
    capital_social: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True
    )
    code_naf: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    site_internet: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    categorie_courtier: Mapped[str | None] = mapped_column(
        CATEGORIE_COURTIER, nullable=True
    )
    niveau_conseil: Mapped[int | None] = mapped_column(
        sa.SmallInteger, nullable=True
    )
    # Vide = aucun lien capitalistique > 10 % avec un assureur : le DER imprime
    # alors la phrase négative. Renseigné = la liste, imprimée telle quelle.
    liens_financiers: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    encaisse_des_fonds: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    garantie_financiere_assureur: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True
    )
    garantie_financiere_numero: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True
    )
    # Legacy depuis la migration 0146 : un cabinet a PLUSIEURS modes de
    # rémunération, portés par
    # `modes_remuneration`. Cette colonne n'est plus écrite ; elle reste lue
    # en repli (`services/fiche_cabinet.modes_remuneration`) tant qu'un
    # cabinet n'a pas rouvert sa fiche.
    mode_remuneration: Mapped[str] = mapped_column(
        MODE_REMUNERATION_CABINET, nullable=False, server_default="commission"
    )
    # Rémunération du CABINET vue par le DER (honoraires, commission, autre).
    modes_remuneration: Mapped[list | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Les modes de rémunération retenus, parmi honoraires / commission "
            "/ autre. Nul = repli sur mode_remuneration."
        ),
    )
    remuneration_precision: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True
    )
    # Les sur-commissions (migration 0146) : une phrase obligatoire pour
    # préciser dans le DER que le cabinet touche des sur-commissions. Le texte
    # est un PARAMÈTRE : nul = le défaut du produit, même doctrine que
    # `parametres_bilan`.
    percoit_sur_commissions: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment=(
            "Le cabinet perçoit-il des sur-commissions ? Coché, le DER porte "
            "la mention réglementaire."
        ),
    )
    mention_sur_commissions: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "La mention imprimée par le DER. Nul = le texte par défaut du "
            "produit (services/fiche_cabinet.MENTION_SUR_COMMISSIONS)."
        ),
    )
    reclamation_adresse: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    reclamation_email: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    reclamation_responsable: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True
    )
    reclamation_procedure_url: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True
    )
    mediateur_adresse: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    mediateur_email: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    mediateur_site: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    rgpd_responsable: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    rgpd_dpo: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    __table_args__ = (
        sa.CheckConstraint(
            "niveau_conseil BETWEEN 1 AND 3", name="ck_cabinet_niveau_conseil"
        ),
    )


COMMENTAIRE_UTILISATEUR_CABINET = (
    "Rattachement N-N. Une assistante peut être rattachée à plusieurs cabinets (back-office "
    "mutualisé). Toute règle de visibilité s'écrit donc au pluriel, 'les cabinets auxquels "
    "l'utilisateur est rattaché', jamais 'son cabinet'."
)


class UtilisateurCabinet(Base):
    __tablename__ = "utilisateur_cabinet"
    __table_args__ = {"comment": COMMENTAIRE_UTILISATEUR_CABINET}

    utilisateur_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), primary_key=True
    )
    cabinet_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("cabinet.id"), primary_key=True
    )
    role: Mapped[str] = mapped_column(ROLE_CABINET, nullable=False)
    # Cumuls (migration 0152) : le rôle principal reste
    # unique par cabinet, les fonctions en plus sont des drapeaux.
    # `operationnel` ne vaut que pour un titulaire : il produit et reçoit des
    # clients. `responsable_conformite` se cumule à tout rôle sauf lui-même.
    operationnel: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        default=False,
        comment="Titulaire qui produit : reçoit des clients, compte dans les statistiques par conseiller.",
    )
    responsable_conformite: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        default=False,
        comment="Cumul du rôle de responsable de conformité sur ce rattachement.",
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def porte_la_conformite() -> sa.ColumnElement[bool]:
    """Le rattachement porte la conformité : le rôle dédié OU son cumul
    booléen. L'unique lecture des deux formes : un périmètre qui ne lirait que
    le rôle laisserait un conseiller qui cumule sans rien voir du cabinet."""
    return sa.or_(
        UtilisateurCabinet.role == "responsable_conformite",
        UtilisateurCabinet.responsable_conformite.is_(True),
    )


COMMENTAIRE_ROLE_PERSONNALISE = (
    "Définition déclarative d'un rôle du groupe. Elle DÉCRIT un rôle (nom, rôle de base, portée, "
    "autorisations par domaine) mais ne pilote aucune garde : les accès effectifs restent "
    "role_global et role_cabinet."
)


class RolePersonnalise(Base):
    __tablename__ = "role_personnalise"
    __table_args__ = {"comment": COMMENTAIRE_ROLE_PERSONNALISE}

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    # Le rôle existant dont celui-ci part : c'est LUI qui s'applique quand le
    # rôle personnalisé est donné à quelqu'un (les sept clés de rôle).
    role_base: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # Ce que le rôle voit : ses_clients < cabinet < reseau < groupe.
    portee: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # {domaine: {"lecture": bool, "ecriture": bool}}, domaines de droits.
    # Déclaratif : validé à l'écriture, jamais interprété par l'auth.
    autorisations: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )
