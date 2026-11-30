"""Dossier réglementaire (mission, honoraires, LCB-FT) et documents
générés (DER, lettre de mission, rapport LCB-FT, bilan patrimonial)."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, StringConstraints, field_serializer

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.cabinet import ConditionsMissionCifLue
from app.schemas.dates import iso_z as _iso_z
from app.schemas.texte import SansOctetNul, TexteNonVide
from app.services.nettoyage_html import nettoyer

TypeDocumentReglementaire = Literal[
    "der", "lettre_mission", "rapport_lcb_ft", "bilan_patrimonial", "convention_rto",
]
StatutDocumentGenere = Literal[
    "brouillon", "finalise", "envoye_signature", "signe", "refuse"
]


class DossierReglementaire(BaseModel):
    donnees: dict[str, Any]
    updated_at: datetime | None

    @field_serializer("updated_at")
    def _serialiser_updated_at(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)


class DossierReglementaireCorps(BaseModel):
    """Le document complet, et la VERSION de celui qu'on a lu.

    `updated_at` est REQUIS, nul autorisé : le `PUT` remplace intégralement,
    et un écran qui ne dit pas sur quelle version il écrit ne peut pas être
    distingué d'un écran périmé (verrou optimiste, même patron que la fiche
    patrimoniale). Il reprend tel quel le champ du
    même nom rendu par le `GET` ; ce n'est pas une instruction, le serveur
    compare. Nul = le dossier lu n'avait jamais été enregistré.
    """

    donnees: dict[str, Any]
    updated_at: datetime | None


class ElementSignataire(BaseModel):
    """Un signataire attendu sur un document. `signe_le` nul = il
    n'a pas encore signé : c'est le dénominateur du « un sur deux »."""

    id: uuid.UUID
    personne_id: uuid.UUID | None
    nom: str
    email: str | None
    signe_le: date | None


class ElementDocumentGenere(BaseModel):
    id: uuid.UUID
    personne_id: uuid.UUID
    type: TypeDocumentReglementaire
    # Nul dans la liste d'une personne : le contenu se lit
    # document par document.
    contenu_html: str | None
    statut: StatutDocumentGenere
    genere_le: datetime
    finalise_le: datetime | None
    signe_le: date | None
    # Cycle de signature. `en_retard` est calculé au SERVEUR : c'est lui
    # qui décide qu'il faut relancer, pas le navigateur.
    date_limite_signature: date | None = None
    signataires: list[ElementSignataire] = []
    nb_signes: int = 0
    nb_signataires: int = 0
    en_retard: bool = False
    # L'exemplaire signé déposé à la main (migration 0174) :
    # nul tant qu'aucun scan n'est déposé, ou quand l'exemplaire vient du
    # prestataire. L'écran ne propose le dépôt que tant qu'il est nul.
    exemplaire_signe_depose_le: datetime | None = None
    depot_exemplaire_possible: bool = False
    # DER ou lettre de mission signés avant un changement de statut du
    # cabinet : à refaire signer. Calculé à la lecture, jamais bloquant.
    a_mettre_a_jour: bool = False

    @field_serializer("genere_le")
    def _serialiser_genere_le(self, valeur: datetime) -> str:
        return _iso_z(valeur)

    @field_serializer("finalise_le", "exemplaire_signe_depose_le")
    def _serialiser_finalise_le(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)


class SignalSignature(BaseModel):
    """Sans compte Yousign, l'envoi part en repli et le dit.
    `a_reconnecter` : même repli, compte présent mais cassé,
    plus utilisé pour émettre (`services/enveloppe_signature.SIGNAL_A_RECONNECTER`)."""

    code: Literal["non_configure", "a_reconnecter"]
    message: str
    destination: Literal["reglages_yousign"]


class ElementDocumentEnvoye(ElementDocumentGenere):
    """La réponse de l'envoi unitaire : le document, plus le
    signal du repli sans compte ou compte à reconnecter (`null` quand le
    cabinet a un compte `connecte`)."""

    signature_electronique: SignalSignature | None = None


class ListeDocumentsGeneres(BaseModel):
    elements: list[ElementDocumentGenere]
    # Le cabinet de la personne est-il CIF : la lettre CIF et la convention
    # RTO ne se proposent qu'à lui.
    cabinet_cif: bool = False


class CreerDocumentGenereCorps(BaseModel):
    type: TypeDocumentReglementaire


class MissionCifClient(BaseModel):
    """Les conditions de la mission CIF d'un client et ce qui les encadre :
    le cabinet est-il CIF, son conseil est-il indépendant, ses conditions
    par défaut (qui pré-remplissent l'écran). `conditions_client` est nul
    tant que le dossier n'en porte pas : la lettre de mission prend alors
    celles du cabinet."""

    cabinet_cif: bool
    conseil_cif_independant: bool | None
    # Lues avec indulgence : une valeur stockée invalide vaut absente.
    conditions_cabinet: ConditionsMissionCifLue
    conditions_client: ConditionsMissionCifLue


# `SansOctetNul` sur chaque champ texte d'ENTRÉE : l'octet nul se refuse au
# schéma, qui nomme le champ fautif. Le contenu HTML d'un document est LE
# champ de copier-coller.


def _nettoyer_non_vide(valeur: str) -> str:
    """Le contenu réduit à la liste blanche, refusé s'il ne reste plus rien :
    un `<script>` seul nettoyé donnerait une chaîne vide, stockée sans le
    dire au CGP."""
    nettoye = nettoyer(valeur)
    if not nettoye.strip():
        raise ValueError("Le contenu est vide une fois nettoyé.")
    return nettoye


class EditerContenuCorps(BaseModel):
    # Nettoyé à l'entrée : liste blanche de
    # l'éditeur riche, le seul producteur légitime de ce champ.
    contenu_html: Annotated[TexteNonVide, AfterValidator(_nettoyer_non_vide)]


class ConfirmerSignatureCorps(BaseModel):
    date_signature: date


class SignataireDemande(BaseModel):
    """Un signataire désigné à l'envoi. `personne_id` quand c'est quelqu'un
    du CRM (le client, son conjoint), nul pour un tiers."""

    personne_id: uuid.UUID | None = None
    nom: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                          max_length=200), SansOctetNul]
    email: Annotated[str, StringConstraints(strip_whitespace=True,
                                            max_length=320), SansOctetNul] | None = None


class EnvoyerSignatureCorps(BaseModel):
    """Corps OPTIONNEL de l'envoi en signature. Sans lui, l'envoi
    garde le comportement d'avant le cycle : aucune échéance, et le client
    comme unique signataire."""

    date_limite: date | None = None
    signataires: list[SignataireDemande] | None = None


class ConstaterSignatureCorps(BaseModel):
    """Signature CONSTATÉE : le conseiller dit qu'untel a signé.
    C'est ce qui fait tourner le cycle sans prestataire branché."""

    date: date
