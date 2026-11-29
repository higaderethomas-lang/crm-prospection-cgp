"""Bilan patrimonial : JSONB à forme fermée, pas de
validation champ par champ. La forme est spécifiée par le type TS
FicheData du front."""

import uuid

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, field_serializer
#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z


class PersonneResume(BaseModel):
    """Champs du CRM, en lecture seule : repli
    d'affichage et pré-remplissage du bilan patrimonial tant que ses
    propres champs sont vides. Jamais figés dans
    `donnees` : lus sur `personne` à chaque appel."""

    # La fiche société lit ces trois-là pour retrouver
    # son dirigeant et son bloc de qualification, qu'elle ne stocke pas.
    id: uuid.UUID | None = None
    nature: str = "physique"
    #: `lead` | `prospect` | `client` : il décide du segment d'URL de la
    #: fiche, `/prospect/...` ou `/client/...` (retour au dirigeant).
    statut: str | None = None
    dirigeant_id: uuid.UUID | None = None
    societe_origine_id: str | None = None
    # Qui signe pour la morale. Le sélecteur de
    # signataire doit afficher qui signe DÉJÀ après un rechargement, et le
    # signataire peut être le dirigeant, qui ne figure pas dans la liste des
    # bénéficiaires effectifs - `est_signataire` sur celle-ci ne suffit pas.
    signataire_id: uuid.UUID | None = None
    nom: str
    prenom: str | None
    # Pré-remplit `personne1.civilite` du bilan tant
    # qu'elle est vide. C'est elle qui permet à l'attribution d'afficher les
    # PRÉNOMS réels des deux membres à la place de « Monsieur » et
    # « Madame » ; sans elle, un bilan tout juste ouvert ne sait pas qui est
    # qui et retombe sur les deux mots.
    civilite: str | None = None
    telephone: str | None
    email: str | None
    # La ligne de voie, saisie au portail comme à la
    # fiche. Pré-remplit la carte « Coordonnées du foyer » tant qu'elle est
    # vide, comme la ville et le code postal.
    adresse: str | None = None
    ville: str | None
    code_postal: str | None
    profession: str | None
    # L'entreprise du lead : pré-remplit
    # `personne1.employeur` du bilan tant qu'il est vide.
    entreprise: str | None = None
    # Le titre du poste du lead : l'import
    # y range la colonne « Profession » d'un fichier ; il pré-remplit
    # `personne1.profession` du bilan à défaut de profession.
    titre_poste: str | None = None
    notes_objectifs: str | None
    # Pré-remplit personne1.dateNaissance du bilan
    # (format JJ/MM/AAAA côté front) tant qu'il est vide.
    date_naissance: date | None = None
    # L'affectation courante, pour le sélecteur de
    # conseiller de la fiche. Ajout additif.
    conseiller_id: uuid.UUID | None = None


class MembreBilan(BaseModel):
    """Un membre que le document du bilan NOMME.

    L'attribution vit dans le volet commun, servi depuis la ligne de
    référence ; les deux blocs d'état civil qui disaient qui est
    « personne1 » vivent dans le volet personnel, propre à chaque ligne. Le
    même octet stocké désignait donc deux personnes différentes selon la
    fiche par laquelle on entrait.

    Cette liste est la correspondance manquante, et elle ne dépend que du
    FOYER : mêmes personnes, même ordre, quelle que soit la fiche
    interrogée. Le prénom vient du CRM, jamais du texte libre du bilan, qui
    peut nommer quelqu'un d'autre. `revenu_annuel` est lu sur la ligne de
    CHAQUE membre (clé personnelle) : c'est ce qui rend « Revenus annuels
    foyer » égal des deux côtés."""

    personne_id: uuid.UUID
    prenom: str | None
    nom: str
    civilite: str | None
    # Texte libre, tel qu'il est saisi dans le bilan (`personne1.revenuAnnuel`
    # de la ligne du membre). Vide quand rien n'est déclaré.
    revenu_annuel: str = ""
    # `personne1.statutPro` de la ligne du membre, même lecture :
    # l'étiquette « Patrimoine professionnel » s'ouvre sur un
    # Dirigeant ou un TNS du foyer, conjoint compris. Vide quand rien n'est dit.
    statut_pro: str = ""


class FichePatrimoniale(BaseModel):
    donnees: dict[str, Any]
    personne: PersonneResume
    # None : aucune fiche enregistrée pour cette personne pour l'instant (pas
    # de 404, la fiche "vide" est l'état par défaut).
    updated_at: datetime | None
    # Bilan commun au foyer. `bilan_personne_id` : le
    # membre dont la ligne porte le volet commun de ce qui est servi ; il
    # vaut la personne interrogée hors foyer, ce qui est le cas courant.
    bilan_personne_id: uuid.UUID | None = None
    # Vrai quand le bilan affiché est celui d'un AUTRE membre : l'écran le
    # dit, sinon le conseiller croit remplir deux bilans et n'en remplit
    # qu'un.
    bilan_partage: bool = False
    # Les deux membres avaient chacun un bilan rempli : personne n'a encore
    # dit lequel fait foi, et tant que c'est le cas chacun garde le sien.
    choix_bilan_requis: bool = False
    # Cette personne porte un volet commun non vide sur SA propre ligne.
    # Avec `bilan_partage`, c'est le bilan conservé que le foyer n'a pas
    # retenu : jamais réécrit, relisible par `?propre=true`.
    bilan_propre_rempli: bool = False
    # Les membres que ce document nomme, PORTEUR DU BILAN EN TÊTE.
    # L'ordre est celui du foyer, jamais celui de la fiche ouverte : c'est
    # lui qui fait qu'une attribution désigne la même personne des deux
    # côtés. Un seul élément = pas de foyer à deux, l'écran retombe sur les
    # blocs d'état civil du bilan.
    membres_bilan: list[MembreBilan] = []
    # Les mêmes membres, dans l'ordre du foyer (titre, onglets d'état civil),
    # et non plus porteur du bilan en tête.
    membres_foyer: list[MembreBilan] = []
    # Le serveur accepterait les écritures du dossier de CETTE personne :
    # capacité ET périmètre d'écriture, par
    # la fonction de la garde (`personnes.personne_ecrivable`).
    peut_ecrire: bool

    @field_serializer("updated_at")
    def _serialiser_updated_at(self, valeur: datetime | None) -> str | None:
        return iso_z(valeur)


class BilanAvantFoyer(BaseModel):
    """`?avant_foyer=true` : le bilan que portait la ligne
    de cette personne avant la séparation de son foyer, tel qu'archivé."""

    donnees: dict[str, Any]
    archive_le: datetime

    @field_serializer("archive_le")
    def _serialiser_archive_le(self, valeur: datetime) -> str | None:
        return iso_z(valeur)


class FichePatrimonialeCorps(BaseModel):
    """Le document complet, et la VERSION de celui qu'on a lu.

    Les deux champs de version sont requis, nuls autorisés : le `PUT`
    remplace intégralement, un écran qui ne dit pas sur quelle version il
    écrit ne peut pas être distingué d'un écran périmé (verrou
    optimiste). Ils reprennent tels quels les champs du même
    nom rendus par le `GET`, aucun n'est une instruction : le serveur ne
    change jamais de ligne de référence parce qu'un client le lui demande,
    il compare.
    """

    donnees: dict[str, Any]
    # Nul : la fiche lue n'avait jamais été enregistrée.
    updated_at: datetime | None
    # Nul : réponse d'un back d'avant le bilan de foyer. Traité comme une
    # version qui ne correspond à rien, donc refusé sur un foyer.
    bilan_personne_id: uuid.UUID | None
    # LES MIROIRS D'IDENTITÉ NE PARTENT QUE D'UN ÉCRAN QUI MONTRE L'IDENTITÉ.
    # `personne1.nom` et `personne1.prenom` du bilan
    # ÉCRASENT la ligne CRM (seule exception à « le bilan pose ») ;
    # les quatre autres se posent sur une colonne vide. C'est juste tant que
    # l'écrivain est la fiche du client, l'endroit où le conseiller relit et
    # retape cette identité.
    #
    # La fiche SOCIÉTÉ écrit aussi le document du dirigeant
    # (ses exercices). Cet écran ne montre nulle part l'état civil du
    # dirigeant : une frappe sur un chiffre d'affaires y suffirait à
    # réappliquer un `personne1` lu dix minutes plus tôt, donc à annuler une
    # correction de nom faite entre-temps ailleurs (PATCH lead, autre écran).
    # Même défaut que sur la morale, transposé sur la physique.
    #
    # Le drapeau dit d'où vient l'écriture, il ne demande pas une faveur :
    # faux = « ce document ne vient pas de l'écran d'identité ». Vrai par
    # défaut, donc aucun client existant ne change de comportement.
    miroirs_identite: bool = True
