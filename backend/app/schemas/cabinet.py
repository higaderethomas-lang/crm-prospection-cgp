"""Schémas de la fiche du cabinet : son identité et les mentions
réglementaires que le DER, la lettre de mission et les pieds de page
impriment (`services/fiche_cabinet.py`)."""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    PlainSerializer,
    StringConstraints,
    ValidationError,
    field_serializer,
    model_validator,
)

from app.schemas.adresses_mail import AdresseMail
#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import DatetimeZ
from app.schemas.dates import iso_z as _iso_z
from app.schemas.texte import SansOctetNul
from app.services.horloge import aujourdhui_paris

RoleCabinetEnum = Literal["conseiller", "titulaire", "assistante", "responsable_conformite"]
StatutCabinetEnum = Literal["actif", "inactif"]
# Fiche réglementaire du cabinet (migration 0138).
CategorieCourtierEnum = Literal["a", "b", "c"]
# Les modes de rémunération sont une LISTE depuis la migration 0146 :
# `combinaison` n'est plus une valeur, c'est la coche des deux
# premiers.
ModeRemunerationEnum = Literal["honoraires", "commission", "autre"]
# Au moins un mode : un cabinet est rémunéré d'une façon ou d'une autre, et
# le DER imprime un paragraphe par mode.
ModesRemuneration = Annotated[list[ModeRemunerationEnum], Field(min_length=1)]
NiveauConseilEnum = Literal[1, 2, 3]

def _nom_rogne(valeur: object) -> object:
    """Un nom tient sur une ligne et ne commence ni ne finit par des blancs :
    `"   "` passerait `min_length=1`, et « Ajouter un cabinet » fabriquerait la
    raison sociale `- -COURTAGE`."""
    if isinstance(valeur, str):
        valeur = valeur.strip()
        if "\n" in valeur or "\r" in valeur:
            raise ValueError("tient sur une seule ligne.")
        # Un double blanc tapé par mégarde ne fait pas un second nom.
        valeur = " ".join(valeur.split())
    return valeur


# Raison sociale du cabinet. 200 caractères : une
# raison sociale réelle n'en approche pas, un collage accidentel si.
NomNonVide = Annotated[
    str,
    BeforeValidator(_nom_rogne),
    StringConstraints(min_length=1, max_length=200),
    SansOctetNul,
]


def _vide_en_nul(valeur: object) -> object:
    """Un champ effacé à l'écran arrive en chaîne vide : c'est un effacement,
    pas une valeur. Sans cette normalisation la base porterait des `''`
    indistinguables d'un « non renseigné » à la lecture."""
    if isinstance(valeur, str):
        return valeur.strip() or None
    return valeur


# Texte facultatif d'une fiche cabinet : trimé, vide compris comme nul.
TexteOptionnel = Annotated[str | None, BeforeValidator(_vide_en_nul)]

# LES FORMATS DE LA FICHE DER. Sans format imposé (« ces valeurs sont
# recopiées d'un papier »), SIREN `ABC`, ORIAS `x` et un site `pas une url`
# passeraient jusqu'au document d'entrée en relation, tuile « Fiche
# complète » à l'appui. Les contrôles ne portent
# que sur ce que le PATCH REÇOIT : une valeur déjà en base n'est jamais
# relue, elle s'affiche et se corrige sans bloquer un autre champ. Chaque
# message est la fin d'une phrase dont l'écran pose l'intitulé du champ.

_BLANCS = re.compile(r"\s")
_TELEPHONE = re.compile(r"^\+?[\d\s.\-()]+$")
# Schéma http(s) facultatif, un hôte pointé dont l'extension est alphabétique,
# un chemin sans blanc. `javascript:` ou une adresse e-mail ne passent pas.
# Les segments d'hôte EXCLUENT le point : une écriture où le point passait
# dans deux quantificateurs imbriqués prenait 11 s sur 46 caractères (retour
# arrière exponentiel). Même motif au front.
_ADRESSE_WEB = re.compile(
    r"^(https?://)?([^\s/@:.?#]+\.)+[A-Za-z]{2,}(:\d+)?([/?#]\S*)?$", re.IGNORECASE
)


def _chiffres(nombre: int):
    """SIREN (9), ORIAS (8) : les blancs de présentation se retirent, la
    valeur se range en chiffres seuls."""

    def valider(valeur: object) -> object:
        valeur = _vide_en_nul(valeur)
        if not isinstance(valeur, str):
            return valeur
        compact = _BLANCS.sub("", valeur)
        if not (compact.isdigit() and len(compact) == nombre and compact.isascii()):
            raise ValueError(f"{nombre} chiffres attendus.")
        return compact

    return valider


# Nomenclature NAF rév. 2 : quatre chiffres et une lettre, le point de
# présentation facultatif (« 6622Z », « 66.22Z »).
_CODE_NAF = re.compile(r"^\d{2}\.?\d{2}[A-Z]$")


def _code_naf(valeur: object) -> object:
    """Le code NAF du DER : « ZZZ » ne passe pas. Blancs retirés, lettre en
    capitale."""
    valeur = _vide_en_nul(valeur)
    if not isinstance(valeur, str):
        return valeur
    compact = _BLANCS.sub("", valeur).upper()
    if not _CODE_NAF.match(compact):
        raise ValueError("4 chiffres et une lettre attendus (exemple : 6622Z).")
    return compact


def _telephone(valeur: object) -> object:
    valeur = _vide_en_nul(valeur)
    if not isinstance(valeur, str):
        return valeur
    chiffres = sum(c.isdigit() for c in valeur)
    if not _TELEPHONE.match(valeur) or not 9 <= chiffres <= 15:
        raise ValueError("numéro invalide (exemple : 01 23 45 67 89).")
    return valeur


def _adresse_web(valeur: object) -> object:
    valeur = _vide_en_nul(valeur)
    if isinstance(valeur, str) and not _ADRESSE_WEB.match(valeur):
        raise ValueError("adresse web invalide (exemple : https://www.cabinet.fr).")
    return valeur


def _pas_dans_le_futur(valeur: date | None) -> date | None:
    if valeur is not None and valeur > aujourdhui_paris():
        raise ValueError("ne peut pas être dans le futur.")
    return valeur


Siren = Annotated[str | None, BeforeValidator(_chiffres(9))]
Orias = Annotated[str | None, BeforeValidator(_chiffres(8))]
Telephone = Annotated[str | None, BeforeValidator(_telephone)]
CodeNaf = Annotated[str | None, BeforeValidator(_code_naf)]
AdresseWeb = Annotated[str | None, BeforeValidator(_adresse_web)]
DatePasseeOuDuJour = Annotated[date | None, AfterValidator(_pas_dans_le_futur)]
# Un texte réglementaire libre, borné : la mention par défaut fait moins de
# 1 000 caractères, 5 000 laissent toute la place à une version du cabinet.
# La borne porte sur la chaîne seule : posée sur `str | None`, Pydantic
# l'appliquait au nul que rend `_vide_en_nul` et le PATCH d'une mention vidée
# tombait en 500.
MentionLongue = Annotated[
    Annotated[str, StringConstraints(max_length=5000)] | None,
    BeforeValidator(_vide_en_nul),
]

# Le capital social : un montant en euros, deux décimales, nombre en JSON
# (même sérialisation que les montants du CRM). Vide à l'écran = effacé.
CapitalSaisi = Annotated[Decimal, Field(ge=0, lt=Decimal(10) ** 12, decimal_places=2)]
CapitalOptionnel = Annotated[CapitalSaisi | None, BeforeValidator(_vide_en_nul)]
# Un plafond de garantie se chiffre : zéro n'est pas une garantie.
PlafondRcp = Annotated[Decimal, Field(gt=0, lt=Decimal(10) ** 12, decimal_places=2)]
PlafondRcpOptionnel = Annotated[PlafondRcp | None, BeforeValidator(_vide_en_nul)]
CapitalLu = Annotated[
    Decimal | None,
    PlainSerializer(float, return_type=float, when_used="unless-none"),
]


CategorieOriasEnum = Literal["coa", "ma", "mia"]
AssociationEnum = Literal[
    "cncgp", "anacofi", "cncef", "compagnie_cgp_cif", "endya", "planete_csca", "autre",
]
AssociationCifEnum = Literal["cncef", "cncgp", "anacofi", "compagnie_cgp_cif", "autre"]
RtoRemunerationEnum = Literal["aucune", "honoraires"]


class ConditionsMissionCif(BaseModel):
    """Les conditions de la mission CIF, telles que la lettre de mission les reprend.

    Le montant des honoraires est requis dès que la mission en comporte
    (honoraires, mixte) : sans lui la lettre imprimerait « d'un montant de , ».
    La durée est d'au moins un mois."""

    mode_remuneration: Literal["honoraires", "commissions", "mixte"]
    honoraires_montant: Annotated[str, StringConstraints(max_length=200), SansOctetNul]
    duree_mois: int = Field(gt=0)
    suivi_periodique: bool

    @model_validator(mode="after")
    def _montant_si_honoraires(self) -> "ConditionsMissionCif":
        if self.mode_remuneration != "commissions" and not self.honoraires_montant.strip():
            raise ValueError("le montant des honoraires est requis avec des honoraires.")
        return self


def conditions_valides(brutes: object) -> ConditionsMissionCif | None:
    """Une valeur stockée (JSONB) relue sans faire tomber l'écran : invalide
    (saisie d'avant les contrôles, écriture à la main), elle vaut absente."""
    if not brutes:
        return None
    try:
        return ConditionsMissionCif.model_validate(brutes)
    except ValidationError:
        return None


ConditionsMissionCifLue = Annotated[
    ConditionsMissionCif | None, BeforeValidator(conditions_valides)
]


class LigneBaremeRto(BaseModel):
    libelle: Annotated[str, StringConstraints(max_length=200), SansOctetNul]
    montant: Annotated[str, StringConstraints(max_length=100), SansOctetNul]


NomAssureur = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                               max_length=200), SansOctetNul]


class ManqueFiche(BaseModel):
    champ: str
    libelle: str


class FicheDer(BaseModel):
    """Ce que le document d'entrée en relation exige de la fiche cabinet et
    qui manque encore (`services/fiche_cabinet.py`)."""

    complete: bool
    manquants: list[ManqueFiche]


class FicheCabinet(BaseModel):
    """La fiche d'un cabinet. Les champs sont nuls tant que personne ne les a
    saisis : l'écran affiche « À compléter », il n'invente pas de valeur."""

    id: uuid.UUID
    # `nom` est la raison sociale ; le nom commercial est le nom d'usage,
    # celui que les documents impriment quand il est renseigné.
    nom: str
    statut: StatutCabinetEnum
    reseau_id: uuid.UUID
    # Le rôle de l'appelant dans ce cabinet, nul pour un rôle groupe sans
    # rattachement.
    mon_role: RoleCabinetEnum | None = None
    # Le lecteur peut-il écrire cette fiche : admin groupe, titulaire ou
    # assistante du cabinet. Même règle que la garde du PATCH.
    modifiable: bool
    agrement_coa: bool
    agrement_carte_t: bool
    categorie_orias_assurance: CategorieOriasEnum | None = None
    association: AssociationEnum | None = None
    agrement_cif: bool = False
    association_cif: AssociationCifEnum | None = None
    numero_adherent_cif: str | None = None
    conseil_cif_independant: bool | None = None
    # Lue avec indulgence : une valeur stockée invalide vaut absente, la
    # fiche ne tombe pas en 500.
    conditions_mission_cif: ConditionsMissionCifLue = None
    rto_remuneration: RtoRemunerationEnum | None = None
    rto_bareme: list[LigneBaremeRto] = []
    statuts_modifies_le: DatetimeZ | None = None
    evaluation_periodique_souscrite: bool = False
    assureurs_plus_33_pct: list[str] = []
    nom_commercial: str | None = None
    siren: str | None = None
    forme_juridique: str | None = None
    adresse: str | None = None
    telephone: str | None = None
    email: str | None = None
    code_orias: str | None = None
    numero_cncef: str | None = None
    rcp_assureur: str | None = None
    rcp_numero_police: str | None = None
    rcp_date_expiration: date | None = None
    rcp_montant_sinistre: CapitalLu = None
    rcp_montant_annee: CapitalLu = None
    rcp_date_debut: date | None = None
    date_adhesion: date | None = None
    rcs: str | None = None
    capital_social: CapitalLu = None
    code_naf: str | None = None
    site_internet: str | None = None
    categorie_courtier: CategorieCourtierEnum | None = None
    niveau_conseil: NiveauConseilEnum | None = None
    liens_financiers: str | None = None
    encaisse_des_fonds: bool = False
    garantie_financiere_assureur: str | None = None
    garantie_financiere_numero: str | None = None
    # Les modes retenus, calculés (`fiche_cabinet.modes_remuneration`) : la
    # liste en base, ou le repli sur la colonne scalaire. Jamais vide.
    modes_remuneration: ModesRemuneration
    remuneration_precision: str | None = None
    # La mention servie est celle qui s'imprimera : le défaut du produit tant
    # que le cabinet ne l'a pas réécrite (`fiche_cabinet.MENTION_SUR_COMMISSIONS`).
    percoit_sur_commissions: bool = False
    mention_sur_commissions: str
    reclamation_adresse: str | None = None
    reclamation_email: str | None = None
    reclamation_responsable: str | None = None
    reclamation_procedure_url: str | None = None
    mediateur_nom: str | None = None
    mediateur_adresse: str | None = None
    mediateur_email: str | None = None
    mediateur_site: str | None = None
    rgpd_responsable: str | None = None
    rgpd_dpo: str | None = None
    fiche_der: FicheDer
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class ListeFichesCabinet(BaseModel):
    elements: list[FicheCabinet]


#: Les champs que seul l'admin groupe écrit : ils ne disent pas l'identité du
#: cabinet, ils l'organisent.
CHAMPS_ADMIN_GROUPE = frozenset({"nom", "statut", "agrement_coa", "agrement_carte_t"})


class CabinetPatch(BaseModel):
    """Sémantique PATCH : un champ absent n'est pas touché, un champ à `null`
    est effacé. `nom`, `statut` et les agréments ne s'effacent pas (colonnes
    non nulles) et sont réservés à l'admin groupe ; l'identité juridique
    s'efface et son titulaire la saisit lui-même."""

    nom: NomNonVide | None = None
    statut: StatutCabinetEnum | None = None
    agrement_coa: bool | None = None
    agrement_carte_t: bool | None = None
    categorie_orias_assurance: CategorieOriasEnum | None = None
    association: AssociationEnum | None = None
    # Titulaire et assistante : les conditions de la mission et la rémunération
    # RTO ne sont pas des statuts (ceux-ci passent par PUT /agrements).
    conditions_mission_cif: ConditionsMissionCif | None = None
    rto_remuneration: RtoRemunerationEnum | None = None
    rto_bareme: Annotated[list[LigneBaremeRto], Field(max_length=50)] | None = None
    evaluation_periodique_souscrite: bool | None = None
    assureurs_plus_33_pct: list[NomAssureur] | None = None
    # S'efface, contrairement à `nom` : un cabinet a toujours une raison
    # sociale, il n'a pas toujours de nom commercial.
    nom_commercial: TexteOptionnel = None
    forme_juridique: TexteOptionnel = None
    siren: Siren = None
    adresse: TexteOptionnel = None
    telephone: Telephone = None
    # C'est celle que le DER imprime, une faute de frappe y part chez le client.
    email: AdresseMail = None
    code_orias: Orias = None
    numero_cncef: TexteOptionnel = None
    rcp_assureur: TexteOptionnel = None
    rcp_numero_police: TexteOptionnel = None
    rcp_date_expiration: date | None = None
    rcp_montant_sinistre: PlafondRcpOptionnel = None
    rcp_montant_annee: PlafondRcpOptionnel = None
    rcp_date_debut: date | None = None
    date_adhesion: DatePasseeOuDuJour = None
    rcs: TexteOptionnel = None
    capital_social: CapitalOptionnel = None
    code_naf: CodeNaf = None
    site_internet: AdresseWeb = None
    categorie_courtier: CategorieCourtierEnum | None = None
    niveau_conseil: NiveauConseilEnum | None = None
    liens_financiers: TexteOptionnel = None
    encaisse_des_fonds: bool | None = None
    garantie_financiere_assureur: TexteOptionnel = None
    garantie_financiere_numero: TexteOptionnel = None
    modes_remuneration: ModesRemuneration | None = None
    remuneration_precision: TexteOptionnel = None
    # `null` (ou vide) sur la mention : retour au texte par défaut.
    percoit_sur_commissions: bool | None = None
    mention_sur_commissions: MentionLongue = None
    reclamation_adresse: TexteOptionnel = None
    reclamation_email: AdresseMail = None
    reclamation_responsable: TexteOptionnel = None
    reclamation_procedure_url: AdresseWeb = None
    mediateur_nom: TexteOptionnel = None
    mediateur_adresse: TexteOptionnel = None
    mediateur_email: AdresseMail = None
    mediateur_site: AdresseWeb = None
    rgpd_responsable: TexteOptionnel = None
    rgpd_dpo: TexteOptionnel = None
