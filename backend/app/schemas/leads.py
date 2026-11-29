"""Schémas Pydantic de l'écran Leads."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    field_serializer,
    model_validator,
)

from app.services.horloge import aujourdhui_paris

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z as _iso_z

#: Celle des adresses e-mail en entrée aussi.
from app.schemas.adresses_mail import AdresseMail, adresse_plausible

#: Celle des noms de personne aussi.
from app.schemas.texte import NomPersonne, NomPersonneEffacable, SansOctetNul, TexteNonVide

#: Le téléphone saisi à la main.
from app.schemas.telephones import Telephone

# Même motif que schemas/prospects.py : rogné, non vide après rognage.


def _jamais_future(valeur: date | None) -> date | None:
    """Une date de naissance future est toujours une faute de saisie, jamais
    une donnée. Jour métier Europe/Paris (horloge.py)."""
    if valeur is not None and valeur > aujourdhui_paris():
        raise ValueError("La date de naissance ne peut pas être future.")
    return valeur


DateNaissance = Annotated[date | None, AfterValidator(_jamais_future)]

OrigineEnum = Literal[
    # Lead appelé à froid (phoning) ; libellé « Cold call ».
    "cold_call",
    "reseau_personnel",
    "recommandation",
    "apporteur",
    "linkedin",
    "evenement",
    "autre",
]
StatutLeadEnum = Literal[
    "nouveau",
    "injoignable",
    "a_rappeler",
    "rdv_pris",
    "pas_interesse",
    "hors_cible",
    "opposition",
]
ProfilLeadEnum = Literal["dirigeant", "salarie"]
ResultatAppelEnum = Literal[
    "rdv",
    "a_relancer",
    "pas_interesse",
    "hors_cible",
    "opposition",
    "pas_de_reponse",
    "messagerie",
    "faux_numero",
]


class DernierAppel(BaseModel):
    """Le dernier appel du journal, résumé pour la ligne du tableau."""

    resultat: ResultatAppelEnum
    appele_le: datetime
    auteur_nom: str | None
    commentaire: str | None
    date_prevue: datetime | None

    @field_serializer("appele_le")
    def _serialiser_appele_le(self, valeur: datetime) -> str:
        return _iso_z(valeur)

    @field_serializer("date_prevue")
    def _serialiser_date_prevue(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)


class LeadElement(BaseModel):
    id: uuid.UUID
    civilite: str | None
    nom: str
    prenom: str | None
    # « physique » ou « morale ». Une morale est une
    # société : l'écran la nomme dans la colonne Société, pas Dirigeant.
    nature: str = "physique"
    # Anniversaires clients, migration 0033.
    date_naissance: date | None
    telephone: str | None
    email: str | None
    origine: OrigineEnum | None
    statut_lead: StatutLeadEnum | None
    archive: bool
    conseiller_id: uuid.UUID | None
    conseiller_nom: str | None
    titre_poste: str | None
    entreprise: str | None
    linkedin_url: str | None
    photo_url: str | None
    import_lot_id: uuid.UUID | None
    date_relance: date | None
    statut_lead_depuis: datetime | None
    # Migration 0212 : la fiche du lead façon outil de phoning.
    profil_lead: ProfilLeadEnum | None
    entreprise_ville: str | None
    entreprise_forme: str | None
    entreprise_siren: str | None
    entreprise_naf: str | None
    entreprise_effectif: str | None
    entreprise_activite: str | None
    entreprise_ca: float | None
    entreprise_resultat: float | None
    base_legale: str | None
    date_collecte: date | None
    date_purge: date | None
    # Migration 0217 : le reste de la fiche de phoning, et « Pris le »
    # (dernier appel conclu en RDV).
    annee_naissance: int | None = None
    entreprise_exercice: str | None = None
    entreprise_region: str | None = None
    entreprise_autres: str | None = None
    societe_op_nom: str | None = None
    societe_op_siren: str | None = None
    societe_op_ca: float | None = None
    commentaire_import: str | None = None
    source_donnees: str | None = None
    rdv_pris_le: datetime | None = None
    # Gestion des leads (migration 0216) : information RGPD
    # donnée, et le « Dernier conseiller » d'un lead du pot commun.
    info_donnee_le: datetime | None = None
    conseiller_precedent_id: uuid.UUID | None = None
    conseiller_precedent_nom: str | None = None
    # Le dernier appel du journal, nul si le lead n'a jamais été
    # appelé ; `bloque_jusqu_au` : jour du rappel possible d'un « pas
    # intéressé » ; `opposition` : lead définitivement injoignable.
    dernier_appel: DernierAppel | None = None
    bloque_jusqu_au: date | None = None
    opposition: bool = False
    created_at: datetime
    updated_at: datetime
    # Le lecteur peut-il écrire CE lead ? Calculé par la liste
    # (`colonne_peut_ecrire`) ; vrai par
    # construction dans la réponse d'une écriture, que la garde a laissée
    # passer.
    peut_ecrire: bool = True

    @field_serializer("created_at", "updated_at")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)

    @field_serializer("statut_lead_depuis")
    def _serialiser_statut_depuis(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)


class ListeLeads(BaseModel):
    elements: list[LeadElement]
    total: int
    page: int
    par_page: int


class StatsProspectionReponse(BaseModel):
    leads: int
    appeles: int
    decroches: int
    taux_decroche_pct: int
    rdv_pris: int
    taux_rdv_pct: int
    nb_actifs: int
    nb_archives: int


class LeadCreation(BaseModel):
    # `NomPersonne` et non un `TexteNonVide` local, qui ne bornait rien et
    # laissait passer un saut de ligne.
    nom: NomPersonne
    prenom: NomPersonneEffacable | None = None
    # Saisie à la main, donc contrôlés : voir `schemas/telephones.py` et
    # `schemas/adresses_mail.py`. L'import (`LigneImport`) ne l'est PAS, et
    # c'est délibéré.
    telephone: Telephone = None
    email: AdresseMail = None
    origine: OrigineEnum | None = None
    conseiller_id: uuid.UUID | None = None
    cabinet_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _joignable(self) -> "LeadCreation":
        """Même garde qu'à l'import (`LigneImport._joignable`) : sans elle,
        la saisie manuelle créait un lead sans aucun moyen de contact, que
        l'import refuse."""
        if not self.telephone and not self.email:
            raise ValueError("Un lead sans téléphone ni email ne peut être contacté.")
        return self


class LeadPatch(BaseModel):
    # Les imports LinkedIn polluent le nom, le drawer corrige. `nom` ne
    # s'efface pas (garde dans le routeur), `prenom` si. La FORME, elle, se
    # contrôle des deux côtés : nus, un `setattr` les descendrait tels quels.
    # `nom` garde son `| None` : c'est le routeur qui dit « ne peut pas être
    # effacé », avec son message, et le schéma ne le double pas.
    nom: NomPersonneEffacable | None = None
    prenom: NomPersonneEffacable | None = None
    # Éditables comme le reste du schéma (nullables, effacement par `null`
    # explicite). Forme contrôlée, mais par le ROUTEUR et
    # seulement quand la valeur change : l'import ne la contrôle pas, et un
    # lead importé doit rester enregistrable sans retoucher son numéro.
    telephone: str | None = None
    # `null` et la chaîne blanche effacent toujours : le validateur les
    # laisse passer, il ne refuse que ce qui prétend être une adresse.
    email: AdresseMail = None
    statut_lead: StatutLeadEnum | None = None
    titre_poste: str | None = None
    entreprise: str | None = None
    linkedin_url: str | None = None
    conseiller_id: uuid.UUID | None = None
    archive: bool | None = None
    date_relance: date | None = None
    # Nullable, effacement par `null` explicite. Jamais future.
    date_naissance: DateNaissance = None
    # Migration 0212 : fiche entreprise et RGPD.
    profil_lead: ProfilLeadEnum | None = None
    entreprise_ville: str | None = None
    entreprise_forme: str | None = None
    entreprise_siren: str | None = None
    entreprise_naf: str | None = None
    entreprise_effectif: str | None = None
    entreprise_activite: str | None = None
    entreprise_ca: Annotated[Decimal | None, Field(lt=Decimal(10) ** 12, gt=-(Decimal(10) ** 12))] = None
    entreprise_resultat: Annotated[Decimal | None, Field(lt=Decimal(10) ** 12, gt=-(Decimal(10) ** 12))] = None
    base_legale: str | None = None
    date_collecte: date | None = None
    date_purge: date | None = None
    # Migration 0217 : les lignes ajoutées au bloc
    # « Holding / Société ».
    entreprise_exercice: str | None = None
    entreprise_region: str | None = None
    entreprise_autres: str | None = None


class AppelLeadCorps(BaseModel):
    """Corps de POST /leads/{id}/appels. Les exigences par résultat
    (date prévue, commentaire) se contrôlent dans le service."""

    resultat: ResultatAppelEnum
    # Avec fuseau obligatoire : une date naïve est ambiguë, 422.
    date_prevue: AwareDatetime | None = None
    commentaire: Annotated[str | None, SansOctetNul] = None
    # « Origine du contact et droit d'opposition indiqués » (RGPD) : date
    # `info_donnee_le` au premier oui.
    info_donnee: bool = False


class AppelLeadElement(BaseModel):
    id: uuid.UUID
    resultat: ResultatAppelEnum
    decroche: bool
    appele_le: datetime
    date_prevue: datetime | None
    commentaire: str | None
    auteur_id: uuid.UUID | None
    auteur_nom: str | None

    @field_serializer("appele_le")
    def _serialiser_appele_le(self, valeur: datetime) -> str:
        return _iso_z(valeur)

    @field_serializer("date_prevue")
    def _serialiser_date_prevue(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)


class ListeAppelsLead(BaseModel):
    elements: list[AppelLeadElement]


class InteractionElement(BaseModel):
    id: uuid.UUID
    date: datetime
    texte: str
    auteur_id: uuid.UUID | None
    auteur_nom: str | None

    @field_serializer("date")
    def _serialiser_date(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class ListeInteractions(BaseModel):
    elements: list[InteractionElement]


class InteractionCreation(BaseModel):
    texte: TexteNonVide


class LigneImport(BaseModel):
    # CONTRÔLÉS : c'est la seule porte d'entrée de personnes par fichier, et
    # une cellule fusionnée d'un classeur entrerait avec son saut de ligne
    # jusqu'en base.
    #
    # L'import est tolérant sur l'ADRESSE (vidée et comptée, voir plus bas) ;
    # il ne peut pas l'être sur le nom, qui ne se remplace par rien. Le lot
    # est refusé et la ligne nommée, comme pour une ligne sans moyen de
    # contact (`_joignable`).
    nom: NomPersonne
    prenom: NomPersonneEffacable | None = None
    # Facultatif : un export d'outil de prospection par mail n'a souvent PAS
    # de numéro, et l'import refuserait tout le fichier. Ce qui reste exigé :
    # un moyen de JOINDRE la personne.
    telephone: str | None = None
    # PAS `AdresseMail`, délibérément : un fichier de 200
    # contacts dont trois adresses sont fautives doit entrer avec 197 adresses
    # et trois vides, pas être refusé en bloc. Même doctrine que le téléphone
    # facultatif - l'import prend ce qu'on lui donne, la
    # saisie manuelle est contrôlée. L'adresse fautive est VIDÉE et comptée,
    # jamais rangée telle quelle : rangée, elle deviendrait le destinataire
    # figé d'un mail qui ne partirait jamais.
    email: str | None = None
    titre_poste: str | None = None
    entreprise: str | None = None
    linkedin_url: str | None = None
    # URL source (LinkedIn, signée, expire) : le serveur télécharge une copie
    # à l'import et ne conserve jamais cette valeur telle quelle.
    photo_url: str | None = None
    # Colonne optionnelle de l'import (anniversaires).
    # Jamais future : la ligne fautive est nommée au 422.
    date_naissance: DateNaissance = None
    # La civilité du fichier : perdue, les documents écriraient « Madame,
    # Monsieur » à un client connu. Le front la ramène au vocabulaire de la
    # fiche.
    civilite: Literal["M.", "Mme"] | None = None
    # Les colonnes du fichier de phoning : holding, société commerciale,
    # commentaire et RGPD. Le front les lit par en-tête exact.
    annee_naissance: Annotated[int | None, Field(ge=1900, le=2100)] = None
    entreprise_siren: str | None = None
    entreprise_forme: str | None = None
    entreprise_ca: Annotated[Decimal | None, Field(lt=Decimal(10) ** 12, gt=-(Decimal(10) ** 12))] = None
    entreprise_resultat: Annotated[Decimal | None, Field(lt=Decimal(10) ** 12, gt=-(Decimal(10) ** 12))] = None
    entreprise_exercice: str | None = None
    entreprise_naf: str | None = None
    entreprise_ville: str | None = None
    entreprise_region: str | None = None
    societe_op_nom: str | None = None
    societe_op_siren: str | None = None
    societe_op_ca: Annotated[Decimal | None, Field(lt=Decimal(10) ** 12, gt=-(Decimal(10) ** 12))] = None
    entreprise_effectif: str | None = None
    entreprise_activite: str | None = None
    entreprise_autres: str | None = None
    commentaire_import: str | None = None
    source_donnees: str | None = None
    base_legale: str | None = None
    date_collecte: date | None = None
    date_purge: date | None = None
    # Les colonnes du fichier qu'aucun champ ne reçoit,
    # « Colonne : valeur » par ligne : elles deviennent un commentaire de la
    # fiche, rien du fichier ne se perd.
    informations_supplementaires: Annotated[str | None, SansOctetNul] = None
    # Posé par le nettoyage ci-dessous, jamais reçu du client : le routeur
    # les compte pour le rapport d'import.
    email_ignore: bool = Field(default=False, exclude=True)

    @model_validator(mode="after")
    def _nettoyer_email(self) -> "LigneImport":
        """Une adresse qui ne peut pas être routée vaut absence, et se dit.

        AVANT `_joignable`, dans cet ordre : une ligne sans téléphone dont la
        seule adresse est fautive n'est PAS joignable, et doit être refusée
        comme si elle n'avait rien. L'ordre des validateurs `mode="after"`
        est celui de leur déclaration."""
        if self.email is None:
            return self
        try:
            self.email = adresse_plausible(self.email)
        except ValueError:
            self.email = None
            self.email_ignore = True
        return self

    @model_validator(mode="after")
    def _joignable(self) -> "LigneImport":
        """Un moyen de joindre la personne, au moins. Le téléphone n'est pas
        exigé, mais un lead sans téléphone NI email n'est pas un
        lead : personne ne pourra jamais l'appeler ni lui écrire, et il
        encombrerait le pipe sans qu'aucune action ne soit possible."""
        if not (self.telephone or "").strip() and not (self.email or "").strip():
            raise ValueError(
                "Un lead sans téléphone ni email ne peut être contacté."
            )
        return self


class ImportLeadsRequete(BaseModel):
    origine: OrigineEnum
    cabinet_id: uuid.UUID | None = None
    # Un conseiller pour tout le lot, comme l'origine. OBLIGATOIRE : un lot
    # entier sans conseiller laisse des personnes invisibles de tous les
    # briefings. Le 422 nomme le champ, même forme que les champs requis des
    # lignes.
    conseiller_id: uuid.UUID
    # max_length : garde anti-abus, au-dessus du volume banal d'un
    # export de fichier de prospection (~400 lignes).
    lignes: list[LigneImport] = Field(min_length=1, max_length=500)


class ImportLeadsReponse(BaseModel):
    import_lot_id: uuid.UUID
    nb_importes: int
    # Les leads créés, DANS L'ORDRE DES LIGNES REÇUES.
    lead_ids: list[uuid.UUID] = []
    # Lignes entrées SANS leur adresse, parce qu'elle ne pouvait pas être
    # routée. Le lead existe et reste joignable par téléphone ;
    # ce compte est là pour que le conseiller le SACHE, plutôt que de le
    # découvrir sur un mail qui n'est jamais parti.
    nb_emails_ignores: int = 0
    # Lignes NON créées parce qu'elles répètent une ligne du fichier ou une
    # fiche du périmètre. `rang` est l'index dans
    # `lignes` reçues ; `lead_ids` ne porte que les créées, dans l'ordre.
    doublons: list["DoublonLigne"] = []
    # Lignes NON créées parce que leur numéro a fait opposition.
    nb_oppositions_ecartees: int = 0


# Champ brut d'une ligne à vérifier : borné et sans octet nul (Postgres le
# refuse en 500 dans le `IN` de la recherche), jamais validé sur sa forme.
ChampDoublon = Annotated[str, StringConstraints(max_length=255), SansOctetNul]


class LigneDoublon(BaseModel):
    """Une personne à créer, telle que la vérification la reçoit.
    Champs bruts : on cherche la ressemblance, on ne valide pas la forme."""

    nom: ChampDoublon | None = None
    prenom: ChampDoublon | None = None
    telephone: ChampDoublon | None = None
    email: ChampDoublon | None = None
    # La même que celle de l'import : deux homonymes nés à des
    # dates différentes ne sont pas un doublon. Sans elle, l'aperçu les
    # signalait et l'écran retirait du lot une ligne que l'import acceptait.
    # La forme seule est lue (ISO) : une naissance à venir se refuse à
    # l'import, qui nomme la ligne, pas à l'aperçu.
    date_naissance: date | None = None


class CorpsDoublons(BaseModel):
    # Même plafond que l'import : l'aperçu vérifie le lot entier.
    lignes: list[LigneDoublon] = Field(min_length=1, max_length=500)
    # Le cabinet où les personnes entreront, quand l'écran le choisit : chez
    # un cabinet voisin, la même personne est une autre relation client.
    cabinet_id: uuid.UUID | None = None


CritereDoublon = Literal["email", "telephone", "nom"]


class CorrespondanceDoublon(BaseModel):
    personne_id: uuid.UUID
    nom: str
    prenom: str | None
    statut: Literal["lead", "prospect", "client"]
    archive: bool
    conseiller_nom: str | None
    criteres: list[CritereDoublon]


class DoublonLigne(BaseModel):
    rang: int
    # La ligne précédente de la même liste qu'elle répète, sinon nul.
    doublon_de_rang: int | None = None
    criteres_internes: list[CritereDoublon] = []
    correspondances: list[CorrespondanceDoublon] = []


class ReponseDoublons(BaseModel):
    """Les seules lignes qui ont un doublon, par rang croissant."""

    doublons: list[DoublonLigne]


ImportLeadsReponse.model_rebuild()

