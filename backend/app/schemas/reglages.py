"""Schémas des réglages personnels."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.adresses_mail import adresse_plausible
from app.schemas.texte import SansOctetNul
from app.services.templates_mails import (
    LONGUEUR_CORPS_MAX,
    LONGUEUR_OBJET_MAX,
    LONGUEUR_SIGNATURE_MAX,
)


# --- Clé Mistral --------------------------------------------------------------

# `SansOctetNul` sur l'alias d'ENTRÉE : l'octet nul se refuse au schéma, qui
# nomme le champ fautif.
CleApi = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    SansOctetNul,
]


class EtatCleMistral(BaseModel):
    etat: Literal["aucune", "active", "erreur"]
    suffixe: str | None
    pose_le: datetime | None
    erreur_le: datetime | None
    # Aucune ligne en base et une clé dans `backend/.env` : c'est elle qui
    # sert (repli). Une ligne vidée coupe Mistral, sans repli.
    repli_env: bool = False


class PoserCleMistralCorps(BaseModel):
    cle_api: CleApi


# --- Consommation Mistral ---------------------------------------------------


class AgregatConsommationIA(BaseModel):
    appels: int
    jetons_entree: int
    jetons_sortie: int
    pages: int
    secondes_audio: float
    cout_eur_ht: float


class PeriodesConsommationIA(BaseModel):
    aujourd_hui: AgregatConsommationIA
    sept_jours: AgregatConsommationIA
    mois_en_cours: AgregatConsommationIA
    mois_precedent: AgregatConsommationIA


class UsageConsommationIA(AgregatConsommationIA):
    usage: str
    libelle: str


class ConseillerConsommationIA(AgregatConsommationIA):
    utilisateur_id: uuid.UUID | None
    prenom: str | None
    nom: str | None


class JourConsommationIA(BaseModel):
    jour: date
    appels: int
    cout_eur_ht: float


class CabinetConsommationIA(BaseModel):
    id: uuid.UUID
    nom: str


class ConsommationIA(BaseModel):
    cabinet_id: uuid.UUID | None
    # « personnelle » : les seuls appels du lecteur, `par_conseiller` vide.
    vue: Literal["cabinet", "personnelle"]
    cabinets: list[CabinetConsommationIA]
    jour: date
    periodes: PeriodesConsommationIA
    par_usage: list[UsageConsommationIA]
    par_conseiller: list[ConseillerConsommationIA]
    par_jour: list[JourConsommationIA]
    jours_ecoules: int
    jours_du_mois: int
    projection_mois_eur_ht: float
    plafond_journalier_eur_ht: float
    tarifs_du: date


# --- Mails de rendez-vous : signature et modèles ----------------------------

Signature = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=LONGUEUR_SIGNATURE_MAX
    ),
    SansOctetNul,
]
ObjetModele = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=LONGUEUR_OBJET_MAX
    ),
    SansOctetNul,
]
# Corps NON rogné : les sauts de ligne de tête ou de queue d'un textarea
# appartiennent à la mise en page voulue par le CGP.
CorpsModele = Annotated[
    str, StringConstraints(min_length=1, max_length=LONGUEUR_CORPS_MAX), SansOctetNul
]


# --- Signature structurée ---------------------------------------------------
#
# Aucun champ n'est du HTML : le CGP remplit des CHAMPS, le serveur assemble.
# Tout ce qui entre ici est donc du texte, échappé à l'assemblage
# (`app/services/signature_html.py`). Les seules valeurs qui deviennent des
# attributs (`href`, `src`) sont les URL ci-dessous, et elles sont bornées au
# http(s) : sans ce contrôle, un `javascript:` posé dans « site web »
# partirait cliquable chez des clients.

TexteCourt = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=200), SansOctetNul
]
TexteLong = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=4000), SansOctetNul
]
NomSignature = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    SansOctetNul,
]

SCHEMAS_URL_AUTORISES = ("http://", "https://")


def _url_verifiee(valeur: str) -> str:
    """Une URL de signature : vide, ou http(s). `javascript:`, `data:` et
    `vbscript:` sont les charges classiques d'un lien ou d'une image, et
    celles-là partiraient dans le mail d'un client."""
    valeur = valeur.strip()
    if not valeur:
        return ""
    if not valeur.lower().startswith(SCHEMAS_URL_AUTORISES):
        # Fin de phrase : l'écran pose l'intitulé du champ devant
        # (« Site web : URL invalide : elle doit... » portait deux deux-points).
        raise ValueError("l'adresse doit commencer par http:// ou https://.")
    return valeur


# `SansOctetNul` aussi : « https://exemple.fr/\x00 » passe le contrôle de
# schéma d'URL, le refus du caractère ne s'en déduit pas.
UrlSignature = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=1000),
    AfterValidator(_url_verifiee), SansOctetNul,
]


class LienSocial(BaseModel):
    """Un réseau social de la signature : le libellé s'affiche, l'URL
    s'ouvre. Pas d'icône : aucune image d'icône n'est hébergée, et une
    ligne propre vaut mieux qu'une icône cassée."""

    libelle: TexteCourt
    url: UrlSignature


class BlocDistinction(BaseModel):
    """Le bloc « trophée » de la colonne droite. Entièrement optionnel : un
    CGP sans distinction n'a simplement pas la colonne, ni sa barre."""

    surtitre: TexteCourt = ""
    titre: TexteCourt = ""
    sous_titre: TexteCourt = ""


class SignatureStructuree(BaseModel):
    """Les champs de la signature. SEUL `nom` est obligatoire : la signature
    s'assemble avec ce qui est renseigné, sans trou ni barre orpheline."""

    nom: NomSignature
    titres: Annotated[list[TexteCourt], Field(max_length=6)] = []
    photo_url: UrlSignature = ""
    logo_url: UrlSignature = ""
    email: TexteCourt = ""
    telephone: TexteCourt = ""
    adresse: TexteCourt = ""
    site_web: UrlSignature = ""
    liens_sociaux: Annotated[list[LienSocial], Field(max_length=6)] = []
    distinction: BlocDistinction | None = None
    mentions_legales: TexteLong = ""


# --- Ce qui ENTRE dans la signature ------------------------------------------
#
# « pasunemail » et « abc » s'enregistraient et partaient en pied de chaque
# mail du CGP (le téléphone devient un lien `tel:`). Le contrôle vit sur le
# corps du PUT et NON sur `SignatureStructuree`, qui sert aussi la LECTURE :
# une signature enregistrée avant lui doit s'afficher et se corriger, pas
# faire tomber l'écran en 500.

_TELEPHONE = re.compile(r"^\+?[\d\s.\-()]+$")


def _email_signature(valeur: str) -> str:
    return adresse_plausible(valeur) or ""


def _telephone_signature(valeur: str) -> str:
    """Même règle que le téléphone d'un utilisateur ou d'un cabinet : des
    chiffres et leurs séparateurs usuels, 9 à 15 chiffres."""
    if not valeur:
        return ""
    chiffres = sum(c.isdigit() for c in valeur)
    if not _TELEPHONE.match(valeur) or not 9 <= chiffres <= 15:
        raise ValueError("numéro invalide (exemple : 06 12 34 56 78).")
    return valeur


class SignatureStructureeCorps(SignatureStructuree):
    email: Annotated[TexteCourt, AfterValidator(_email_signature)] = ""
    telephone: Annotated[TexteCourt, AfterValidator(_telephone_signature)] = ""


class SignatureMail(BaseModel):
    # Le service rend des dataclasses (`SignatureResolue`, `ModeleResolu`) :
    # elles se sérialisent par attributs, sans conversion à la main.
    model_config = ConfigDict(from_attributes=True)

    texte: str
    personnalisee: bool
    # Ce qui partira réellement dans la partie HTML du mail : assemblé
    # des champs quand la signature est structurée, dérivé du texte sinon.
    # Servi pour que l'aperçu de l'écran soit le mail, pas une imitation.
    html: str
    # Les champs tels qu'ils sont enregistrés, pour réalimenter le
    # formulaire. Nul = ce CGP n'a pas de signature structurée. Les mentions
    # légales héritées du cabinet n'y sont PAS : elles ne sont pas
    # enregistrées, elles se recomposent.
    structuree: SignatureStructuree | None
    # Les mentions légales composées de la fiche du CABINET, "" si
    # son cabinet n'en donne aucune. L'écran les affiche quand le CGP n'a
    # rien saisi, en disant d'où elles viennent : sans ce champ, il verrait
    # des mentions dans l'aperçu et un champ vide dans le formulaire.
    mentions_cabinet: str


class PoserSignatureCorps(BaseModel):
    signature: Signature


class ImageSignatureDeposee(BaseModel):
    """Ce que le front reçoit après un dépôt : l'URL est la seule chose
    qu'il repose ensuite dans le champ photo ou logo de la signature."""

    id: uuid.UUID
    url: str
    mime: str
    taille_octets: int


class VariableModele(BaseModel):
    cle: str
    description: str


class ModeleMail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cle: str
    libelle: str
    objet: str
    corps: str
    personnalise: bool
    maj_le: datetime | None


class PoserModeleCorps(BaseModel):
    objet: ObjetModele
    corps: CorpsModele


class ReglagesMailsRdv(BaseModel):
    signature: SignatureMail
    variables: list[VariableModele]
    modeles: list[ModeleMail]
