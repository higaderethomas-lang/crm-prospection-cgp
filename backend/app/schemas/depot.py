"""Schémas du portail de dépôt. Les formes publiques sont
VERROUILLÉES avec la page client : le front est codé contre elles."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_serializer

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z as _iso_z


class PieceAttendue(BaseModel):
    """Une pièce requise jamais déposée, dite dans les mots du client.
    `type` est l'id du référentiel des pièces."""

    type: str
    libelle_client: str


class PieceManquanteCgp(BaseModel):
    """Une pièce que le client doit encore déposer, vue du CGP.

    Distincte de `PieceAttendue` par le LIBELLÉ : ici le mot du cabinet
    (« Justificatif de domicile »), là-bas la phrase adressée au client
    (« Un justificatif de domicile de moins de 3 mois »). Le même texte
    aux deux endroits aurait fait lire au conseiller une consigne écrite
    pour quelqu'un d'autre."""

    type: str
    libelle: str


class PieceDuReferentiel(BaseModel):
    """Une pièce du référentiel entier, pour la case à cocher du
    CGP - `requis` marque celles que le calcul historique par étape
    demandait déjà, cochées d'office la première fois qu'on ouvre l'écran
    sur une personne."""

    type: str
    libelle: str
    requis: bool


class PiecesDemandees(BaseModel):
    """Le choix du CGP pour une personne (migration 0147).

    `personnalise` distingue « rien choisi encore » de « choisi et vide » :
    un choix vide (le CGP a tout décoché) doit rester un choix, pas repartir
    sur le calcul par étape au prochain chargement."""

    personnalise: bool
    pieces: list[str]
    referentiel: list[PieceDuReferentiel]


class PiecesDemandeesEcriture(BaseModel):
    pieces: list[str]


class VerdictClientDepot(BaseModel):
    """Un verdict de conformité DIT AU CLIENT.

    Le portail ne rend QUE `texte_client`, jamais `texte_cgp`, jamais le
    champ visé, jamais rien de la fiche : un lien volé ne doit toujours
    rendre aucune donnée personnelle. `gravite` décide de la
    couleur : rouge sur `bloquant` (la pièce est refusée ou à refaire),
    ambre sur `avertissement` (acceptée, mais à surveiller)."""

    code: str
    gravite: Literal["bloquant", "avertissement", "information"]
    texte: str


class PieceRecue(BaseModel):
    """Une pièce arrivée par CE lien : le nom, la date et ce que le
    contrôle en dit au client, jamais le contenu.

    `libelle_affiche` : le nom métier, mot du référentiel des pièces
    quand le type est connu, nom du fichier sinon. Le client relit
    « Justificatif de domicile » et non le nom qu'a produit son téléphone,
    sans que le fichier soit renommé pour autant. Aucune donnée
    personnelle : le référentiel est le même pour tout le monde.

    `id` : ce que le client vise pour retirer SA pièce
    (`DELETE /depot/{jeton}/pieces/{id}`). Il ne sort que pour les pièces
    de ce lien, déjà nommées ici.

    `hors_demande` : le type RECONNU par la lecture sûre de la pièce, en
    clair (mot du référentiel), quand il n'est AUCUNE des pièces demandées
    au client. Nul sinon, et nul quand rien n'a été reconnu : le portail
    demande alors « Est-ce une erreur ? »."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nom_fichier: str
    libelle_affiche: str
    type_piece: str | None
    deposee_le: datetime
    verdicts: list[VerdictClientDepot] = []
    hors_demande: str | None = None

    @field_serializer("deposee_le")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class CoordonneesDepot(BaseModel):
    """Les cinq coordonnées de la personne du lien, servies pour qu'elle
    les RELISE.

    Les champs sont déclarés un par un, et c'est la garde : le modèle se
    remplit depuis la ligne `personne` par `model_validate`, donc une
    colonne ajoutée demain à `personne` (profil, score, note) ne peut pas
    sortir par ce canal sans que quelqu'un l'écrive ici. Même liste
    blanche qu'à l'écriture (`CHAMPS_COORDONNEES` du routeur) : ce qui se
    relit est exactement ce qui se corrige.

    Clés toujours présentes, valeurs nulles quand le CRM ne sait rien :
    « le serveur ignore ce champ » et « le conseiller ne l'a pas rempli »
    ne doivent pas se confondre côté front."""

    model_config = ConfigDict(from_attributes=True)

    email: str | None = None
    telephone: str | None = None
    adresse: str | None = None
    ville: str | None = None
    code_postal: str | None = None


class FormulaireDepot(BaseModel):
    """Le bloc formulaire de la page publique : les coordonnées
    courantes, et l'état (envoyé le X, ou jamais).

    PRÉ-REMPLI plutôt que vide. Motif : le client relit et
    valide, il ne ressaisit pas ce que son conseiller vient d'écrire ; une
    double saisie se fait mal, ou pas du tout. Coût accepté en
    connaissance de cause : un lien volé (mail transféré, boîte partagée,
    téléphone déverrouillé) rend désormais ces cinq champs en clair. Un
    récapitulatif masqué a été proposé, il a été écarté.

    Ce que ça ne change pas : rien d'autre ne sort. Ni profil, ni score,
    ni notes, ni état civil au-delà de ces cinq champs, ni quoi que ce soit
    d'une autre personne du foyer - un lien porte sur UNE personne."""

    coordonnees: CoordonneesDepot
    coordonnees_soumises_le: datetime | None

    @field_serializer("coordonnees_soumises_le")
    def _serialiser_dates(self, valeur: datetime | None) -> str | None:
        return _iso_z(valeur)


class PageDepot(BaseModel):
    """Ce que la page publique montre : le prénom (le client doit se
    reconnaître en une seconde), ce qu'on attend de lui, ce qui est déjà
    arrivé. Aucune donnée patrimoniale ne sort par ce canal."""

    prenom: str | None
    pieces_attendues: list[PieceAttendue]
    pieces_recues: list[PieceRecue]
    formulaire: FormulaireDepot


class ReponseDepotPiece(BaseModel):
    """Accusé du dépôt. `deja_presente` : le même contenu était
    déjà au dossier (dédup sha256), rien n'a été réécrit. `verdicts` : ce
    que le contrôle de conformité dit au client sur CETTE pièce (acceptée ;
    une pièce refusée sort en 422 `piece_refusee`, pas ici)."""

    recu: bool
    deja_presente: bool
    verdicts: list[VerdictClientDepot] = []


class LienDepotCree(BaseModel):
    """Réponse du POST CGP (« obtenir ou créer ») : le lien vivant
    tel quel, ou le lien qui vient de naître. `chemin` : à suffixer à l'URL
    publique de l'app pour composer le lien complet. Le jeton reste
    relisible ensuite (GET)."""

    jeton: str
    chemin: str
    # Nul : le lien ne meurt que par révocation. Le champ reste servi
    # pour les anciens liens, qui portent leur date.
    expire_le: datetime | None

    @field_serializer("expire_le")
    def _serialiser_dates(self, valeur: datetime | None) -> str | None:
        return _iso_z(valeur) if valeur else None


class CorpsTypePiece(BaseModel):
    """Type fin d'une pièce, corrigé par le CGP.

    Le portail rend le typage FACULTATIF au client : un client pressé
    dépose tout en « Sans précision », et la pièce arrive sans type fin.
    Le conseiller doit pouvoir la nommer
    après coup, sinon le dépôt le plus complet ne produit rien."""

    type_piece: str


class CorpsFormulaireDepot(BaseModel):
    """Ce que le client soumet : ses coordonnées, bloc optionnel,
    absent il ne touche à rien. Toute autre clé est ignorée."""

    coordonnees: dict | None = None


class ReponseFormulaireDepot(BaseModel):
    """Accusé de la soumission. `champs_manquants` : toujours vide
    (gardé pour la forme verrouillée avec la page client)."""

    recu: bool
    champs_manquants: list[str]


class ElementProposition(BaseModel):
    """Une proposition d'extraction : un champ, une valeur, un sort.
    `champ_cible` : l'acceptation écrira sur la fiche."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    piece_id: uuid.UUID
    nom_fichier: str
    champ: str
    champ_cible: bool
    valeur: str
    statut: Literal["proposee", "acceptee", "refusee"]
    cree_le: datetime
    traite_le: datetime | None
    # Ce que la validation REMPLACERA sur la fiche, servi par la liste sur une
    # proposition en attente ; nul : la case est vide, ou la proposition
    # ajoute une ligne et ne remplace rien.
    valeur_actuelle: str | None = None

    @field_serializer("cree_le", "traite_le")
    def _serialiser_dates(self, valeur: datetime | None) -> str | None:
        return _iso_z(valeur)


class ListePropositions(BaseModel):
    elements: list[ElementProposition]


class MailLienDepot(BaseModel):
    """Le mail prérempli du lien de dépôt : l'écran l'ouvre dans le
    circuit du mail manuel."""

    personne_id: uuid.UUID
    destinataires: list[str]
    sujet: str
    corps: str
    url: str


class EtatLienDepot(BaseModel):
    """Le bloc « Lien de dépôt » de la fiche. Décrit le dernier
    lien non révoqué : `vivant`, `expire` (mention explicite) ou
    `aucun` (jamais créé, ou révoqué sans successeur).
    `chemin` : le chemin public du lien vivant (jeton relisible),
    affiché en clair sur la fiche avec le bouton Copier ; nul
    hors `vivant`, ou sur un lien d'avant la migration 0045 (la fiche
    propose alors de renouveler). Le badge « N pièces reçues » se calcule
    côté front par comparaison de dates (`derniere_piece_le`), jamais par
    un drapeau « lu »."""

    etat: Literal["vivant", "expire", "aucun"]
    cree_le: datetime | None
    expire_le: datetime | None
    ouvert_le: datetime | None
    revocable: bool
    chemin: str | None
    nb_pieces_recues: int
    derniere_piece_le: datetime | None
    # Ce que le client doit encore déposer (l'écran montre LES PIÈCES,
    # pas seulement leur nombre). Même
    # définition que la page publique et que les relances : les pièces des
    # étapes atteintes qui manquent encore. Vide = le dossier est complet.
    pieces_manquantes: list[PieceManquanteCgp] = []

    @field_serializer(
        "cree_le",
        "expire_le",
        "ouvert_le",
        "derniere_piece_le",
    )
    def _serialiser_dates(self, valeur: datetime | None) -> str | None:
        return _iso_z(valeur)

