"""Schémas des référentiels de dépannage."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Moi(BaseModel):
    """Identité et rôle de l'utilisateur du jeton.

    Sans le rôle, le front afficherait l'administration financière à tout le
    monde et laisserait le back répondre 403 au premier geste. Un écran
    qu'on ne peut pas utiliser ne s'ouvre pas.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    nom: str
    prenom: str
    role_global: Literal["admin_groupe", "responsable_reseau"] | None
    # Le téléphone du CGP connecté,
    # pour la signature des mails composés côté front (bloc « Préparer le
    # mail »). Nul tant que personne ne l'a saisi : la signature omet la
    # ligne.
    telephone: str | None = None
    # La photo du conseiller pour
    # l'avatar de l'en-tête, prise de sa signature de mail. Nulle = pas de
    # photo déposée, l'en-tête retombe sur les initiales. Posée par le
    # routeur, pas lue sur l'utilisateur.
    photo_url: str | None = None
    # Vrai quand l'utilisateur ne voit que SON portefeuille (rattaché
    # comme conseiller seulement). Le
    # front masque alors la barre de filtres d'équipe : filtrer sur un
    # confrère ne rendrait que des zéros. Posé par le routeur.
    borne_au_portefeuille: bool = False
    # Vrai quand le serveur accepte les
    # écritures du dossier client (personnes, rendez-vous, documents) : rôle groupe, conseiller, titulaire ou assistante. Faux
    # pour un responsable conformité sans autre rôle : le front n'offre
    # alors ni « Ajouter », ni « Supprimer ». Le
    # contrôle LCB-FT et la levée d'un gel restent ouverts. Posé par le
    # routeur (`auth.ecrit_les_dossiers`).
    ecrit_les_dossiers: bool = False
    # Vrai quand l'utilisateur est
    # rattaché comme conseiller ou titulaire quelque part, donc porte un
    # portefeuille (`ROLES_PORTEFEUILLE`). Faux pour une assistante ou un
    # responsable conformité : le tableau de bord lui montre alors le
    # cabinet, pas un « Mon pipe » toujours vide. Posé par le routeur.
    porte_un_portefeuille: bool = False
    # Vrai quand une clé Mistral est active (en base, ou `MISTRAL_API_KEY` en
    # repli) : sans elle, le front dit les gestes IA désactivés et renvoie
    # vers Réglages. Jamais la clé. Posé par le routeur.
    ia_disponible: bool = False
    # Vrai pour l'admin groupe et le titulaire d'un cabinet : ils saisissent
    # la clé Mistral dans Réglages (`auth.peut_regler_ia`). Posé par le
    # routeur.
    peut_regler_ia: bool = False


class Conseiller(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nom: str
    prenom: str
    cabinet_ids: list[uuid.UUID]


class ListeConseillers(BaseModel):
    elements: list[Conseiller]


class Cabinet(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nom: str
    reseau_id: uuid.UUID
    # Ce que l'utilisateur ÉCRIT dans ce cabinet : `cabinet` (entier), `portefeuille` (pour lui-même ou sans
    # conseiller), nul (rien). Les modales de création filtrent leur menu
    # dessus ; la garde reste au serveur (`verifier_ecriture_du_cabinet`).
    ecriture: Literal["cabinet", "portefeuille"] | None = None


class ListeCabinets(BaseModel):
    elements: list[Cabinet]


class Reseau(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nom: str


class ListeReseaux(BaseModel):
    elements: list[Reseau]


class PieceDepot(BaseModel):
    """Une entrée du référentiel des 22 pièces du dossier client : le libellé cabinet et sa formulation client."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    libelle: str
    libelle_client: str
    requis: bool


class ListePiecesDepot(BaseModel):
    elements: list[PieceDepot]


