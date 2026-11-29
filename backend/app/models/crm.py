"""Noyau CRM : la personne et les projets qu'elle porte."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.services.noms import nom_famille, prenom_affiche

STATUT_PERSONNE = sa.Enum("lead", "prospect", "client", name="statut_personne")
ORIGINE_PERSONNE = sa.Enum(
    # Lead appelé à froid (phoning) ; libellé « Cold call ».
    "cold_call",
    "reseau_personnel",
    "recommandation",
    "apporteur",
    "linkedin",
    "evenement",
    "autre",
    name="origine_personne",
)
# Déclaré dans l'ordre du funnel : le tri serveur suit l'ordre naturel du
# type énuméré.
STATUT_LEAD = sa.Enum(
    "nouveau",
    "injoignable",
    "a_rappeler",
    "rdv_pris",
    "pas_interesse",
    "hors_cible",
    "opposition",
    name="statut_lead",
)
PROFIL_LEAD = sa.Enum("dirigeant", "salarie", name="profil_lead")
STATUT_OPPORTUNITE = sa.Enum(
    # `en_pause` (migration 0078) : sortie du pipe qui n'est pas une perte,
    # le prospect attend sa date de relance. Même mécanique que `perdue`
    # partout : tout le produit filtre sur `en_cours`.
    "en_cours", "signee", "perdue", "en_pause", name="statut_opportunite"
)
MOTIF_PERTE = sa.Enum("pas_interesse", "hors_cible", "autre", name="motif_perte")
# Le choix réel du client entre les deux supports de remise proposés par le
# DER (procédure IAS, migration 0153).
SUPPORT_COMMUNICATION = sa.Enum(
    "papier", "electronique", name="support_communication"
)
# Partagé entre opportunite, potentiel et affaire.
DOMAINE = sa.Enum(
    "epargne",
    "retraite",
    "prevoyance",
    "immobilier",
    "sante",
    "emprunteur",
    name="domaine",
)
# Les trois étapes du pipe de prospection : avant le premier rendez-vous,
# entrée en relation, découverte (bilan).
ETAPE_OPPORTUNITE = sa.Enum(
    "r_moins_1", "r0", "r1", "r2", "r_sign", name="etape_opportunite"
)


class ImportLot(Base):
    __tablename__ = "import_lot"
    __table_args__ = {
        "comment": (
            "Lot d'import CSV de leads : la trace du geste d'import (qui, quand, combien, quelle "
            "origine)."
        )
    }

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    cabinet_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("cabinet.id"), nullable=False
    )
    origine: Mapped[str] = mapped_column(
        ORIGINE_PERSONNE,
        nullable=False,
        comment="Une origine unique par lot, appliquée à toutes ses lignes.",
    )
    nb_lignes: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    auteur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


COMMENTAIRE_FOYER = (
    "Le foyer qui réunit plusieurs personnes. Il porte une donnée propre, le bilan patrimonial de "
    "référence, et `personne.foyer_id` est une FK vers cette table."
)


class Foyer(Base):
    __tablename__ = "foyer"
    __table_args__ = {"comment": COMMENTAIRE_FOYER}

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    bilan_personne_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        # `use_alter` : les deux tables se pointent l'une l'autre (personne
        # porte son foyer, le foyer porte le membre au bilan de référence).
        # Sans lui, SQLAlchemy ne sait pas ordonner la création des tables et
        # lève une dépendance circulaire.
        sa.ForeignKey(
            "personne.id", ondelete="SET NULL", use_alter=True,
            name="fk_foyer_bilan_personne_id",
        ),
        nullable=True,
        comment=(
            "Membre dont la fiche patrimoniale porte le bilan du foyer : patrimoine, revenus, "
            "charges, fiscalité et objectifs. L'état civil, le questionnaire investisseur, les "
            "affaires et la conformité restent par personne. Nul = personne n'a tranché : la "
            "référence se DÉDUIT alors des bilans en présence (le seul rempli, ou le membre le plus "
            "ancien si aucun ne l'est), et seule l'ambiguïté de deux bilans remplis se stocke ici. "
            "`SET NULL` à la suppression du membre : le foyer survit à son départ, la déduction "
            "reprend la main."
        ),
    )
    premier_membre_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey(
            "personne.id", ondelete="SET NULL", use_alter=True,
            name="fk_foyer_premier_membre_id",
        ),
        nullable=True,
        comment=(
            "Membre qui vient en premier dans l'affichage du foyer (titre, onglets d'état civil, "
            "Base client). Posé à la formation du foyer : la personne DEPUIS LAQUELLE on crée le "
            "conjoint ou rattache un contact. Nul = l'ordre retombe sur l'ancienneté des membres "
            "(`created_at`, puis `id`). Ne change pas `bilan_personne_id`, qui désigne le porteur "
            "du bilan et reste l'ordre d'interprétation des clés positionnelles. `SET NULL` à la "
            "suppression du membre."
        ),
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


class Personne(Base):
    __tablename__ = "personne"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    cabinet_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("cabinet.id"),
        nullable=False,
        comment=(
            "Cabinet de rattachement de la donnée : c'est lui qui porte la visibilité."
        ),
    )
    conseiller_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    statut: Mapped[str] = mapped_column(
        STATUT_PERSONNE, nullable=False, server_default="lead"
    )
    # 0106 : physique ou MORALE. Une morale est une société - elle porte ses
    # affaires, ses ordres et sa conformité comme n'importe quelle personne,
    # mais n'a ni état civil, ni foyer, ni questionnaire de particulier.
    nature: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        server_default="physique",
        comment=(
            "« physique » ou « morale ». Physique par défaut."
        ),
    )
    dirigeant_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment=(
            "Sur une personne MORALE : la personne physique qui la "
            "dirige. Nul sur une physique. SET NULL et non CASCADE : "
            "supprimer un dirigeant ne doit pas emporter la société, qui "
            "porte des contrats et une conformité qui lui sont propres."
        ),
    )
    societe_origine_id: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "L'identifiant de la ligne de société dans l'audit du dirigeant "
            "dont cette morale est née : il évite d'en créer deux fois une "
            "pour la même ligne."
        ),
    )
    civilite: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    nom: Mapped[str] = mapped_column(sa.Text, nullable=False)
    prenom: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    date_naissance: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "Anniversaires clients : éditée depuis le drawer lead et la fiche, importée en colonne "
            "optionnelle, lue par GET /crm/anniversaires-du-jour."
        ),
    )
    email: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    telephone: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    ville: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    code_postal: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    # Ajoutée par la migration 0070 (add_column), donc en fin de table côté
    # base. Ligne de VOIE seule : la ville et le code postal ont les leurs.
    adresse: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        # Texte identique à celui que la 0072 pose : alembic check compare
        # les deux au caractère près (précédent f551a0b sur la 0052).
        comment=(
            "Adresse postale de la personne, ligne de voie SEULE : « 12 rue de la Bourse ». La "
            "ville et le code postal ont leurs propres colonnes. Ecrite par le portail de depot (le "
            "client fait foi), par le miroir de la fiche patrimoniale (pose sans jamais ecraser) et "
            "par la saisie CRM. Nulle = adresse inconnue."
        ),
    )
    profession: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    titre_poste: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    entreprise: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    photo_url: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Copie que nous servons (jamais l'URL LinkedIn brute : elle est "
            "signée et expire). Téléchargée à l'import, voir "
            "app/services/stockage_photos.py."
        ),
    )
    notes_objectifs: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Saisi à la création manuelle d'un prospect (AddProspectModal).",
    )
    # Pièces choisies par le CGP (migration 0147) : le conseiller choisit les
    # pièces qu'il demande à son client, et un ajout se voit aussitôt sur le
    # lien du client. Sur la personne et non sur le lien : un lien se
    # renouvelle et se révoque, le choix doit survivre aux deux.
    pieces_demandees: Mapped[list[str] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Ids du référentiel (app/services/pieces_depot.py) choisis par le "
            "CGP pour CETTE personne - source du portail, des relances et du "
            "bloc de la fiche (relances_pieces.attendues_manquantes), à la "
            "place du calcul par étape du pipe dès que posé. Nul = pas encore "
            "personnalisé : le calcul historique par étape (ou les requises "
            "hors pipe) continue de s'appliquer, rien ne change pour un "
            "dossier jamais ouvert sur ce geste."
        ),
    )
    objectifs: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=sa.text("'[]'::jsonb"),
        comment=(
            "Vestige : ne rien y lire, ne rien y écrire. Elle n'a jamais été écrite par un écran. "
            "Le référentiel que le conseiller remplit est l'onglet Objectifs du bilan "
            "(fiche_patrimoniale.donnees.objectifs), clé commune du foyer, et c'est de là que "
            "profil.objectifs se lit. Conservée et non supprimée : une colonne qui disparaît est "
            "irréversible en production."
        ),
    )
    signataire_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Sur une personne MORALE : qui signe pour elle. Une COLONNE et non une case sur la "
            "ligne de bénéficiaire effectif, parce que le signataire peut être le DIRIGEANT, qui "
            "n'est pas forcément bénéficiaire effectif (le dirigeant n'est pas forcément le "
            "décisionnaire). Un seul par construction. SET NULL : perdre le signataire n'emporte "
            "pas la société."
        ),
    )
    # --- Les montants du bilan recopiés ici (bloc 9.5, migration 0115) ---
    #
    # Ils rendent la base client filtrable sans relire un JSONB par ligne.
    # NULS = « pas dit », jamais zéro : un foyer sans liquidités déclarées
    # est une fiche à compléter, pas un foyer sans argent. Tenus par
    # `services/bilan_denormalise.py`, rafraîchis par le seul chemin
    # d'écriture du bilan.
    bilan_liquidites: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True, index=True
    )
    bilan_precaution_affectee: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True, index=True
    )
    bilan_charges_courantes: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True
    )
    bilan_precaution_cible_manuelle: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True
    )
    origine: Mapped[str | None] = mapped_column(ORIGINE_PERSONNE, nullable=True)
    import_lot_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("import_lot.id"),
        nullable=True,
        comment="Nul hors import : création manuelle ou prospect direct.",
    )
    statut_lead: Mapped[str | None] = mapped_column(
        STATUT_LEAD,
        nullable=True,
        comment=(
            "Ne vaut que tant que la personne est un lead. `hors_cible` et "
            "`opposition` sont les deux statuts terminaux : les poser archive "
            "le lead (règle appliquée par l'API). `injoignable` couvre "
            "l'ancien répondeur et l'ancien faux numéro ; le détail de chaque "
            "appel vit dans `appel_lead`."
        ),
    )
    archive: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        server_default=sa.false(),
        comment=(
            "Axe indépendant de `statut_lead` : un lead archivé garde son statut "
            "d'appel, sinon le funnel d'appel n'est plus calculable. Le badge "
            "d'onglet exclut les archivés, le KPI de page les inclut."
        ),
    )
    date_relance: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "File à rappeler : date de relance visée, posée avec le statut a_rappeler, sans "
            "obligation."
        ),
    )
    statut_lead_depuis: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Dernier changement de statut_lead (badge d'âge du lead). updated_at ne convient pas : "
            "il bouge à chaque édition de fiche."
        ),
    )
    # Migration 0212 : fiche lead (profil et entreprise).
    profil_lead: Mapped[str | None] = mapped_column(
        PROFIL_LEAD,
        nullable=True,
        comment="Dirigeant ou salarié : change les champs entreprise affichés.",
    )
    entreprise_ville: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    entreprise_forme: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Forme juridique (SAS, SARL...)."
    )
    entreprise_siren: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    entreprise_naf: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    entreprise_effectif: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    entreprise_activite: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Activité de l'entreprise ; « Secteur » pour un lead salarié.",
    )
    entreprise_ca: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True, comment="Chiffre d'affaires, en euros."
    )
    entreprise_resultat: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2), nullable=True, comment="Résultat net, en euros."
    )
    # Migration 0217 : le reste de la fiche lead. Effectif et activité de la société commerciale sont
    # `entreprise_effectif` / `entreprise_activite`.
    annee_naissance: Mapped[int | None] = mapped_column(
        sa.SmallInteger,
        nullable=True,
        comment="Année de naissance quand la date complète manque (import de leads).",
    )
    entreprise_exercice: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Exercice des comptes du CA et du résultat de la holding / société.",
    )
    entreprise_region: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Région de la holding / société."
    )
    entreprise_autres: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Autres sociétés du dirigeant (texte libre de l'import)."
    )
    societe_op_nom: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Société commerciale (opérationnelle) quand elle diffère de la holding.",
    )
    societe_op_siren: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="SIREN de la société commerciale."
    )
    societe_op_ca: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(14, 2),
        nullable=True,
        comment="Chiffre d'affaires de la société commerciale, en euros.",
    )
    commentaire_import: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Commentaire porté par la ligne du fichier d'import."
    )
    source_donnees: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Source des données du lead (RGPD), telle que le fichier la nomme.",
    )
    base_legale: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, comment="Base légale du traitement du lead (RGPD)."
    )
    date_collecte: Mapped[date | None] = mapped_column(
        sa.Date, nullable=True, comment="Date de collecte des données du lead (RGPD)."
    )
    date_purge: Mapped[date | None] = mapped_column(
        sa.Date, nullable=True, comment="Date de purge prévue des données du lead (RGPD)."
    )
    # En dernière position : ajouté par la migration 0032 (add_column), donc
    # en fin de table côté base (déclaré ici avant les horodatages pour rester
    # lisible ; l'ordre SQL réel est celui de la migration).
    dernier_rapport_annuel_le: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "Date du dernier rapport annuel de conformité remis au client (un rapport par client et "
            "par an). Nul = jamais remis. « À jour » (moins d'un an révolu) est calculé à la "
            "lecture, jamais stocké."
        ),
    )
    # Migration 0153 (procédure IAS).
    support_communication: Mapped[str | None] = mapped_column(
        SUPPORT_COMMUNICATION,
        nullable=True,
        comment=(
            "Le choix RÉEL du client entre papier et support durable électronique, posé une fois "
            "recueilli. Nul = jamais demandé : le DER (`der._section_communication`) ne coche alors "
            "ni l'un ni l'autre et le dit en toutes lettres, plutôt que d'imprimer un choix "
            "électronique jamais fait."
        ),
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
    # En dernière position : ajouté par la migration 0031 (add_column), donc
    # en fin de table côté base.
    foyer_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("foyer.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Identifiant de foyer partagé entre les membres, FK vers `foyer`. Nul = célibataire au "
            "sens du compteur de foyers. Posé et retiré manuellement par l'API (rattacher / "
            "détacher), jamais déduit."
        ),
    )

    # Migration 0216 (gestion des leads).
    conseiller_precedent_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Le conseiller qui tenait le lead avant son passage au pot commun "
            "(« Dernier conseiller »). Nul tant que le lead n'y est jamais allé."
        ),
    )
    info_donnee_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Premier contact où l'origine des données et le droit d'opposition "
            "ont été indiqués au lead (RGPD, art. 14). Nul = jamais indiqué."
        ),
    )

    # Migration 0223 (la suppression archive).
    archivee_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Fiche supprimée par le conseiller alors qu'elle portait des traces opposables : elle "
            "sort de toutes les listes et répond 404, ses traces restent (conservation cinq ans, "
            "CA). Nul = fiche active. Distinct de `archive` (onglet des leads). raccourci: ni "
            "désarchivage ni purge automatique à cinq ans."
        ),
    )
    archivee_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment="L'utilisateur qui a supprimé (archivé) la fiche.",
    )

    # Filtre de toutes les listes du produit ; foyer_id pour le compteur de
    # foyers et les membres d'un même foyer (migration 0031).
    __table_args__ = (
        sa.Index("ix_personne_cabinet_id_statut", "cabinet_id", "statut"),
        sa.Index("ix_personne_foyer_id", "foyer_id"),
    )


def _format_du_nom(personne: Personne, *, seulement_modifies: bool) -> None:
    """« Prénom NOM », sans que le CGP corrige
    la casse. Un seul point pour toutes les routes d'écriture (fiche, lead,
    import, conjoint, bilan, portail). Physique seulement : la raison
    sociale d'une morale reste telle que saisie (nature absente avant
    l'insertion = défaut serveur, physique). À la modification, seul un nom
    ou prénom ÉCRIT est formé : les noms déjà en base ne changent pas,
    l'affichage les forme."""
    if personne.nature == "morale":
        return
    etat = sa.inspect(personne)
    for champ, former in (("nom", nom_famille), ("prenom", prenom_affiche)):
        valeur = getattr(personne, champ)
        if valeur is None:
            continue
        if seulement_modifies and not etat.attrs[champ].history.has_changes():
            continue
        setattr(personne, champ, former(valeur))


@sa.event.listens_for(Personne, "before_insert")
def _format_du_nom_a_la_creation(_mapper, _connexion, personne: Personne) -> None:
    _format_du_nom(personne, seulement_modifies=False)


@sa.event.listens_for(Personne, "before_update")
def _format_du_nom_a_la_modification(_mapper, _connexion, personne: Personne) -> None:
    _format_du_nom(personne, seulement_modifies=True)


COMMENTAIRE_OPPORTUNITE = (
    "raccourci: l'étape est portée par l'opportunité et non par la personne, "
    "parce qu'un prospect porte plusieurs projets simultanés (épargne et "
    "retraite pour la même personne). Décision à confirmer à la réception du "
    "code front, corrigible tant que les tables sont vides."
)

COMMENTAIRE_ETAPE = (
    "Libellés produit : R-1 Présentation, R0 Entrée en relation, "
    "R1 Découverte et bilan patrimonial, R2 Stratégie, Rsign Signature."
)


class Opportunite(Base):
    __tablename__ = "opportunite"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id"), nullable=False
    )
    conseiller_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("utilisateur.id"), nullable=True
    )
    domaine: Mapped[str | None] = mapped_column(
        DOMAINE,
        nullable=True,
        comment=(
            "Nul pour l'opportunité implicite créée à la promotion en prospect "
            "(V0 : une carte kanban par personne, le domaine n'est pas encore "
            "connu). Redevient obligatoire le jour où la carte passe à la "
            "maille projet."
        ),
    )
    etape: Mapped[str] = mapped_column(
        ETAPE_OPPORTUNITE,
        nullable=False,
        server_default="r_moins_1",
        comment=COMMENTAIRE_ETAPE,
    )
    statut: Mapped[str] = mapped_column(
        STATUT_OPPORTUNITE,
        nullable=False,
        server_default="en_cours",
        comment=(
            "Etat terminal du projet. Sans lui, le kanban accumule des cartes "
            "mortes indéfiniment et aucun taux de transformation n'est calculable."
        ),
    )
    motif_perte: Mapped[str | None] = mapped_column(
        MOTIF_PERTE,
        nullable=True,
        comment=(
            "Motif de perte : pas_interesse, hors_cible (refusé au-delà de R0 par l'API), autre."
        ),
    )
    assureur_pressenti: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    date_prochain_rdv: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "Scalaire affiché sur la carte kanban, écrasé à chaque changement "
            "d'étape (sémantique du front). L'historique des rendez-vous vit "
            "dans `rendez_vous`, que l'API alimente en parallèle."
        ),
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
    # En dernière position : ajoutée par la migration 0034 (add_column), donc
    # en fin de table côté base. Ecrasée avec date_prochain_rdv, même
    # sémantique de scalaire d'affichage. Le commentaire reprend
    # celui de la migration : sans lui, `alembic check` voit une dérive.
    heure_prochain_rdv: Mapped[time | None] = mapped_column(
        sa.Time,
        nullable=True,
        comment=(
            "Heure du prochain rendez-vous, optionnelle, écrasée avec "
            "date_prochain_rdv (même sémantique de scalaire d'affichage)."
        ),
    )
    # Ajoutées par la migration 0052 (add_column), donc en fin de table côté
    # base, comme heure_prochain_rdv ci-dessus. Les commentaires reprennent
    # ceux de la migration : sans eux, `alembic check` voit une dérive.
    # CHECK definitive/report posé par la migration seule : texte, pas de
    # type énuméré.
    issue_perte: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Issue de la perte : definitive ou report. Texte sous CHECK et non type énuméré. Nul "
            "sur les pertes antérieures au champ."
        ),
    )
    commentaire_perte: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Commentaire libre de la perte, obligatoire au PATCH perte. Nul sur les pertes "
            "antérieures au champ."
        ),
    )
    # Ajoutée par la migration 0078 (add_column), donc en fin de table côté
    # base. Le commentaire reprend celui de la migration : sans lui,
    # `alembic check` voit une dérive.
    date_relance: Mapped[date | None] = mapped_column(
        sa.Date,
        nullable=True,
        comment=(
            "Date de reprise d'une opportunité en pause, obligatoire à la mise en pause. Posée par "
            "la mise en pause, effacée par la reprise. A ne pas confondre avec "
            "personne.date_relance, qui est la file de rappel du funnel d'appel. Nulle hors pause."
        ),
    )
    # Ajoutées par la migration 0194 (add_column), donc en fin de table côté
    # base. L'événement Google Agenda du prochain rendez-vous
    # (`app/services/agenda_opportunite.py`).
    evenement_agenda_id: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Événement Google Agenda du prochain rendez-vous, posé par l'invitation. Nul = aucun "
            "événement suivi."
        ),
    )
    evenement_agenda_utilisateur_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Créateur de l'événement : sa boîte porte l'événement, son "
            "jeton seul le corrige ou le supprime."
        ),
    )
    evenement_agenda_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Début de l'événement tel que l'application l'a écrit ou relu : dit s'il est à venir et "
            "à quel rendez-vous il appartient."
        ),
    )
    agenda_modifie_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Dernier geste de l'application sur l'événement, comparé au `updated` de Google par la "
            "relecture des agendas."
        ),
    )
    # Migration 0202 : lieu ou visio du prochain rendez-vous, posés par
    # l'invitation (`agenda_opportunite.inviter`), lus par « Mes rendez-vous »
    # du tableau de bord. Même sémantique de scalaire que heure_prochain_rdv.
    lieu_prochain_rdv: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment="Adresse du prochain rendez-vous, posée par l'invitation. Nulle = inconnue.",
    )
    visio_prochain_rdv: Mapped[bool | None] = mapped_column(
        sa.Boolean,
        nullable=True,
        comment="Le prochain rendez-vous est en visio (invitation avec Meet). Nul = inconnu.",
    )

    __table_args__ = (
        sa.Index("ix_opportunite_personne_id", "personne_id"),
        # Kanban.
        sa.Index("ix_opportunite_conseiller_id_etape", "conseiller_id", "etape"),
        # Raccourci : V0, une carte kanban par personne, donc une seule
        # opportunité en cours par personne. A supprimer à la maille projet.
        sa.Index(
            "uq_opportunite_personne_en_cours",
            "personne_id",
            unique=True,
            postgresql_where=sa.text("statut = 'en_cours'"),
        ),
        {"comment": COMMENTAIRE_OPPORTUNITE},
    )


COMMENTAIRE_FICHE_PATRIMONIALE = (
    "Bilan patrimonial (état civil, patrimoine, fiscalité, objectifs, questionnaires investisseur, "
    "ESG, notes) : JSONB à forme fermée. Forme spécifiée par le type TS FicheData du front."
)


class FichePatrimoniale(Base):
    __tablename__ = "fiche_patrimoniale"
    __table_args__ = {"comment": COMMENTAIRE_FICHE_PATRIMONIALE}

    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("personne.id", ondelete="CASCADE"), primary_key=True
    )
    donnees: Mapped[dict] = mapped_column(
        JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
    )
    # L'archive de la séparation du foyer, écrite par
    # `bilan_foyer.archiver_avant_foyer` seulement.
    bilan_avant_foyer: Mapped[dict | None] = mapped_column(
        JSONB(),
        nullable=True,
        comment=(
            "Le bilan que portait cette ligne avant la séparation de son foyer, quand la personne "
            "n'en était pas le porteur : `donnees` y est recopié tel quel avant d'être remplacé par "
            "le bilan issu du foyer. Lu par `GET .../fiche-patrimoniale?avant_foyer=true`. Nul = "
            "jamais archivé."
        ),
    )
    bilan_avant_foyer_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment="Date de l'archivage de `bilan_avant_foyer` (la séparation).",
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    # `clock_timestamp()` et non `now()` : avec le verrou optimiste, cette
    # colonne est le jeton de concurrence du bilan.
    # `now()` rend l'horodatage de la TRANSACTION : deux écritures faites dans
    # la même transaction portent la même valeur, et un écran périmé passerait
    # le verrou. Aucune migration : c'est l'`UPDATE` émis qui change, pas le
    # schéma (le défaut serveur, lui, ne sert qu'à l'insertion).
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.clock_timestamp(),
    )


class QuestionnaireEnvoi(Base):
    """UN envoi de questionnaire, et son résultat FIGÉ.

    L'accès aux questions est séparé du résultat, qui est figé et non
    modifiable. On crée autant de questionnaires que voulu, on en supprime,
    et l'historique des questionnaires remplis est conservé.

    CE QUE CETTE TABLE CHANGE. Jusqu'ici un client ne pouvait avoir qu'UN
    état d'envoi (trois colonnes de date sur `personne`) et ses
    réponses vivaient dans le JSONB de sa fiche, modifiables par le
    conseiller. Il n'y avait donc ni seconde passe, ni historique, ni
    résultat opposable : un questionnaire réglementaire que le conseiller
    peut réécrire n'est plus une déclaration du client.

    LE JSONB DE LA FICHE RESTE LU pour tout ce qui a été rempli avant ce
    jour. Rien n'est réécrit, rien n'est perdu : les deux magasins
    coexistent, celui-ci porte ce qui est envoyé à partir de maintenant.

    UNE LIGNE VALIDÉE NE SE MODIFIE PLUS. Ni par l'API, ni par l'écran : le
    seul chemin pour corriger une réponse est un NOUVEL envoi. C'est aussi
    pourquoi elle ne se supprime pas - elle est la preuve de ce que le client
    a déclaré, à une date.
    """

    __tablename__ = "questionnaire_envoi"
    __table_args__ = (
        # L'historique se lit par personne, du plus récent au plus ancien :
        # c'est la seule lecture de cette table côté conseiller, et elle ne
        # doit pas balayer.
        sa.Index(
            "ix_questionnaire_envoi_personne_id",
            "personne_id",
            sa.text("demande_le DESC"),
        ),
        sa.CheckConstraint(
            "famille = 'client'", name="ck_questionnaire_envoi_famille"
        ),
        # Validé sans réponses serait un résultat vide opposable au client.
        sa.CheckConstraint(
            "(valide_le IS NULL) OR (reponses IS NOT NULL)",
            name="ck_questionnaire_envoi_valide_a_ses_reponses",
        ),
        # Un niveau RETENU différent du calculé porte son motif : un
        # écart au calcul s'explique et se conserve.
        sa.CheckConstraint(
            "(niveau_retenu IS NULL) OR (retenu_motif IS NOT NULL)",
            name="ck_questionnaire_envoi_retenu_a_son_motif",
        ),
        {
            "comment": (
                "Un envoi de questionnaire et son résultat figé. Autant de lignes qu'on veut par "
                "personne et par modèle : une seconde passe ne remplace pas la première, elle "
                "s'ajoute."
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
    )
    famille: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment=(
            "« client » (Connaissance & Expérience, préférences de durabilité) ou « produit » "
            "(Risque & Capacité, par enveloppe) : deux conversations différentes, l'une avec la "
            "personne, l'autre devant un contrat."
        ),
    )
    modele: Mapped[str] = mapped_column(
        sa.Text,
        nullable=False,
        comment=(
            "Le questionnaire servi : « connaissance », « esg », « risque ». PAS de contrainte "
            "CHECK, et c'est délibéré : la liste pourra s'allonger sans migration. Le service "
            "valide contre le référentiel, qui fait foi."
        ),
    )
    demande_le: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        comment="Instant où le conseiller a généré cet envoi.",
    )
    demande_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Le conseiller qui l'a généré. SET NULL : le départ d'un "
            "conseiller n'efface pas l'historique du client."
        ),
    )
    mail_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Instant où le mail annonçant cet envoi est parti. Distinct de `demande_le` : un "
            "questionnaire peut être armé et rempli en rendez-vous, sans mail."
        ),
    )
    valide_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "Instant où le CLIENT a validé ses réponses. C'est lui qui FIGE "
            "la ligne : au-delà, ni l'API ni l'écran ne la modifient, et le "
            "seul chemin pour corriger est un nouvel envoi."
        ),
    )
    reponses: Mapped[dict | None] = mapped_column(
        JSONB(),
        nullable=True,
        comment=(
            "Les réponses telles que le client les a validées, copiées ici et non pointées : le "
            "référentiel des questions bouge, et un résultat qui se relirait à travers le "
            "référentiel du jour changerait de sens après coup."
        ),
    )
    score: Mapped[dict | None] = mapped_column(
        JSONB(),
        nullable=True,
        comment=(
            "Le score calculé au moment de la validation, figé avec les réponses. Le barème porte "
            "la mention « à valider par le responsable conformité » : il bougera, et un score "
            "recalculé à la lecture ferait changer un dossier signé."
        ),
    )
    # --- Les quatre colonnes du contrôle LCB-FT (migration 0111) -----------
    #
    # Elles restent NULLES pour les trois questionnaires du client, et c'est
    # la raison pour laquelle elles vivent ici plutôt que dans une table à
    # part : un contrôle LCB-FT figé est un questionnaire figé, avec ses
    # réponses, son score et son historique. Tout le reste de cette table lui
    # sert déjà.
    valide_par: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
        comment=(
            "Qui a figé la ligne. NUL = LE CLIENT, par son lien : c'est le cas de tous les "
            "questionnaires investisseur. Non nul = le conseiller, cas du LCB-FT, qui est un "
            "contrôle INTERNE et non une déclaration du client. Généralise le commentaire de "
            "`valide_le`, qui disait « le CLIENT »."
        ),
    )
    niveau_retenu: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Le niveau qu'un humain a RETENU, quand il diffère de celui que "
            "le moteur a calculé (lu dans `score`). Nul = le calcul fait "
            "foi. L'outil propose, l'humain dispose - mais il dit pourquoi."
        ),
    )
    retenu_motif: Mapped[str | None] = mapped_column(
        sa.Text,
        nullable=True,
        comment=(
            "Pourquoi le niveau retenu diffère du calculé. Exigé par "
            "contrainte dès que `niveau_retenu` est posé : un écart au calcul "
            "s'explique et se conserve, c'est ce qu'un contrôleur vient lire."
        ),
    )
    engagement_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        comment=(
            "L'instant où le conseiller s'est ENGAGÉ sur le niveau de vigilance. Avec `valide_par`, "
            "c'est toute la signature : un engagement interne horodaté, pas un parcours de "
            "signature électronique - le document porte « usage interne, ne pas diffuser » et le "
            "client ne le signe jamais."
        ),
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


COMMENTAIRE_BENEFICIAIRE_EFFECTIF = (
    "Les bénéficiaires effectifs d'une personne morale. Une TABLE et non du JSONB : le lien porte "
    "un attribut (la part détenue) et il est plusieurs-à-plusieurs, un bénéficiaire effectif "
    "pouvant l'être de deux sociétés. La doctrine « une personne, pas une table » porte sur "
    "l'entité, qui reste une `personne` du CRM ; c'est le LIEN qui a besoin d'une table."
)


class BeneficiaireEffectif(Base):
    __tablename__ = "beneficiaire_effectif"
    __table_args__ = (
        sa.UniqueConstraint(
            "societe_id", "personne_id",
            name="uq_beneficiaire_effectif_societe_personne",
        ),
        sa.Index("ix_beneficiaire_effectif_societe_id", "societe_id"),
        sa.Index("ix_beneficiaire_effectif_personne_id", "personne_id"),
        {"comment": COMMENTAIRE_BENEFICIAIRE_EFFECTIF},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    societe_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        comment=(
            "La personne MORALE dont celle-ci est bénéficiaire effectif. "
            "CASCADE et non SET NULL : c'est la LIAISON qui meurt avec l'une "
            "de ses deux extrémités, jamais la personne."
        ),
    )
    personne_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid,
        sa.ForeignKey("personne.id", ondelete="CASCADE"),
        nullable=False,
        comment=(
            "Le bénéficiaire effectif lui-même, personne du CRM à part entière : il porte sa fiche, "
            "ses pièces et son dossier, comme le conjoint du foyer."
        ),
    )
    part_detenue: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(5, 2),
        nullable=True,
        comment=(
            "Pourcentage du capital détenu, tel que le feuillet de "
            "l'assureur le demande. Nul tant qu'il n'est pas connu : un zéro "
            "affirmerait une absence de détention."
        ),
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


class OppositionTelephone(Base):
    """Empreinte des numéros en opposition (migration 0216). Une opposition
    se conserve sous forme d'empreinte du numéro, pour ne jamais le
    rappeler. Le numéro lui-même n'est pas gardé : l'empreinte
    survit à la purge du lead, et suffit à refuser sa réimportation."""

    __tablename__ = "opposition_telephone"
    __table_args__ = {
        "comment": (
            "Numéros en opposition, par empreinte SHA-256 du numéro normalisé : "
            "jamais rappelés, jamais réimportés, quel que soit le cabinet."
        )
    }

    empreinte: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
