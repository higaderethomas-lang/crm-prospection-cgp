"""Schémas de la fiche personne et de la fiche société."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from app.schemas.adresses_mail import AdresseMail
from app.schemas.leads import DateNaissance

#: Nom d'une personne, physique ou morale : rogné, non vide,
#: sur une seule ligne, 120 caractères au plus.
from app.schemas.texte import NomPersonne, NomPersonneEffacable
from app.services.montants import depuis_saisie


class RefusSuppression(BaseModel):
    """Le 409 que la suppression rendrait, dit d'avance."""

    code: str
    message: str
    details: dict | None = None


class ApercuSuppression(BaseModel):
    """GET /personnes/{id}/suppression : ce que le geste
    ferait, pour la confirmation. Les compteurs nuls ne figurent pas."""

    mode: Literal["suppression", "archivage"]
    # Suppression : ce qui part avec la fiche. Vide en archivage.
    supprimes: dict[str, int]
    # Archivage : les traces opposables conservées. Vide en suppression.
    conserves: dict[str, int]
    refus: RefusSuppression | None = None


class CorpsRattacherFoyer(BaseModel):
    """Corps de POST /personnes/{id}/foyer/rattacher : l'autre membre,
    celui dont on rejoint le foyer."""

    autre_personne_id: uuid.UUID


class ReponseFoyer(BaseModel):
    foyer_id: uuid.UUID
    # Vrai quand les deux membres avaient chacun un bilan rempli :
    # l'écran doit demander lequel devient celui du foyer. Faux quand un seul
    # est rempli (il est pris) ou qu'aucun ne l'est (il n'y a rien à
    # arbitrer) : dans les deux cas la référence se déduit.
    choix_bilan_requis: bool = False


class CorpsCreerSociete(BaseModel):
    """Ce qu'il faut pour ouvrir la fiche d'une société.

    Le NOM seul est exigé : tout le reste de la qualification vit déjà dans
    l'audit du dirigeant et se relit à la source. Le redemander ici ferait
    deux vérités sur la même société.
    """

    nom: NomPersonne
    # L'identifiant de la ligne d'audit dont la société naît. Il évite d'en
    # créer deux pour la même ligne, et relie la fiche à sa source.
    societe_origine_id: str | None = None


class CorpsRattacherSociete(BaseModel):
    """Rattacher une personne à une société DÉJÀ dans l'outil.
    Rôle et part sont obligatoires : sans eux, la personne ne
    peut pas entrer aux bénéficiaires effectifs, et son patrimoine compterait
    la société entière."""

    societe_id: uuid.UUID
    role: Literal["dirigeant", "associe"]
    parts: str = Field(min_length=1, max_length=20)

    @field_validator("parts")
    @classmethod
    def _part_detenue(cls, valeur: str, info: ValidationInfo) -> str:
        # Un dirigeant peut ne rien détenir (gérant non associé) :
        # 0 % lui est permis, jamais à un associé.
        part = depuis_saisie(valeur)
        plancher_atteint = part >= 0 if info.data.get("role") == "dirigeant" else part > 0
        if not (plancher_atteint and part <= 100):
            raise ValueError("La part détenue doit être comprise entre 0 et 100 %.")
        return valeur


class SocieteRattachable(BaseModel):
    """Une société du périmètre, proposée à la saisie d'une dénomination."""

    id: uuid.UUID
    nom: str
    statut: str


class CorpsRenommerSociete(BaseModel):
    """Corriger la RAISON SOCIALE d'une fiche société.

    Sans ce geste, la société se nommait à la création et jamais plus : une
    faute de frappe, ou un nom écrasé par un miroir, restait à vie.

    Le nom SEUL : tout le reste de la qualification vit dans l'audit du
    dirigeant et s'y corrige. Le nom fait exception parce qu'il vit aux DEUX
    endroits - la ligne d'audit et la ligne CRM de la morale - et que la
    route les écrit ensemble.
    """

    nom: NomPersonne


class ReponseSocieteCreee(BaseModel):
    personne_id: uuid.UUID
    dirigeant_id: uuid.UUID


class SocieteLiee(BaseModel):
    """Une société vue depuis la fiche de son dirigeant."""

    id: uuid.UUID
    nom: str
    statut: str
    societe_origine_id: str | None = None


class SocieteBeneficiaire(BaseModel):
    """Une société vue depuis la fiche de son bénéficiaire effectif."""

    id: uuid.UUID
    nom: str
    statut: str
    part_detenue: Decimal | None = None
    est_signataire: bool = False


class CorpsCreerBeneficiaire(BaseModel):
    """Le bénéficiaire effectif à CRÉER.

    Les sept champs que le feuillet de l'assureur demande. Le reste se
    remplit ensuite dans SA fiche : la création ouvre un dossier, elle ne le
    remplit pas.
    """

    civilite: Literal["M.", "Mme"] | None = None
    # `NomPersonne` et non `Field(min_length=1)`, qui ne rognait pas (trois
    # espaces passaient, le routeur les rangeait en chaîne vide) et
    # n'interdisait pas le saut de ligne.
    nom: NomPersonne
    prenom: NomPersonneEffacable | None = None
    # Contrôlée comme toute saisie manuelle : un bénéficiaire
    # effectif signe, donc il reçoit des mails.
    email: AdresseMail = Field(default=None, max_length=255)
    telephone: str | None = Field(default=None, max_length=40)
    # JAMAIS FUTURE, comme au PATCH du lead et à l'import.
    # `date | None` nu laissait passer « 3000-12-31 » en 201 :
    # la date s'écrivait sur `personne.date_naissance`,
    # la colonne que le criblage des gels et sanctions compare aux registres et
    # que le rapport LCB-FT imprime. De la donnée de conformité fausse, et
    # signée. Le refus est le bon geste ici, rien n'est encore enregistré et la
    # modale écrit le motif sous le bouton. Le 422 n'est proscrit que sur
    # l'autosave de la fiche, où il emporterait tout le bilan.
    date_naissance: DateNaissance = None
    # Seul des sept sans colonne sur `personne` : il s'écrit sur
    # `lieuNaissance` du bilan, le champ que la fiche de l'intéressé affiche
    # déjà. Une colonne de plus ferait deux vérités.
    pays_naissance: str | None = Field(default=None, max_length=120)
    part_detenue: Decimal | None = Field(default=None, ge=0, le=100)


class ReponseBeneficiaireCree(BaseModel):
    """La personne créée, et la liaison qui la relie à la société."""

    personne_id: uuid.UUID
    beneficiaire_id: uuid.UUID


class CorpsRattacherBeneficiaire(BaseModel):
    """Un bénéficiaire effectif DÉJÀ dans la base.

    Chemin distinct de la création, et non un corps à deux formes : deux
    gestes différents, deux refus différents. Même doctrine que le conjoint
    créé et le conjoint rattaché.
    """

    personne_id: uuid.UUID
    part_detenue: Decimal | None = Field(default=None, ge=0, le=100)


class BeneficiaireLie(BaseModel):
    """Un bénéficiaire effectif vu depuis la fiche de sa société.

    L'identité vient de `personne` et non d'une copie : elle se corrige sur
    SA fiche et se répercute ici, comme le bloc 01 du dirigeant.
    """

    # L'identifiant de la LIAISON : c'est lui que le PATCH et le DELETE
    # visent, jamais celui de la personne, qui vit sa propre vie.
    id: uuid.UUID
    personne_id: uuid.UUID
    civilite: str | None = None
    nom: str
    prenom: str | None = None
    email: str | None = None
    telephone: str | None = None
    date_naissance: date | None = None
    statut: str
    nature: str
    part_detenue: Decimal | None = None
    # La détention DIRECTE que l'audit du dirigeant donne à cette personne :
    # lue, jamais écrite sur la liaison.
    # L'écran l'affiche quand `part_detenue` est nulle ; `part_detenue` reste
    # la seule saisie, que le PATCH corrige ou efface.
    part_auditee: Decimal | None = None
    est_signataire: bool = False


class CorpsPatchBeneficiaire(BaseModel):
    """Corrige la part détenue d'une liaison. L'identité de la
    personne se corrige sur SA fiche, jamais ici."""

    part_detenue: Decimal | None = Field(default=None, ge=0, le=100)


class CorpsSignataire(BaseModel):
    """Qui signe pour la société.

    `null` retire la désignation. La QUALITÉ (président, gérant, directeur
    général) ne passe pas par ici : c'est un libellé du bulletin assureur,
    porté par la clé `qualiteRepresentant` de la fiche et écrit par son
    enregistrement automatique.
    """

    personne_id: uuid.UUID | None = None


class ReponseSignataire(BaseModel):
    signataire_id: uuid.UUID | None = None


class CorpsCreerConjoint(BaseModel):
    """Corps de POST /personnes/{id}/foyer/conjoint : le
    conjoint qui N'EXISTE PAS ENCORE dans la base, à créer puis à rattacher.

    Le strict nécessaire pour nommer quelqu'un, parce que le reste se
    remplit ensuite dans SA fiche : le geste du conseiller est « je mets un
    nouveau contact », pas « je saisis un second dossier ». Seul le nom est
    exigé, comme partout ailleurs sur la personne (colonne NOT NULL).
    """

    civilite: Literal["M.", "Mme"] | None = None
    # `NomPersonne` et non `Field(min_length=1)`, qui ne rognait pas (trois
    # espaces passaient, le routeur les rangeait en chaîne vide) et
    # n'interdisait pas le saut de ligne.
    nom: NomPersonne
    prenom: NomPersonneEffacable | None = None
    # Contrôlée comme partout ailleurs en saisie manuelle :
    # le conjoint reçoit les mêmes mails et le même lien de dépôt que le
    # membre d'origine, une adresse fautive y coûte le même silence.
    email: AdresseMail = Field(default=None, max_length=255)
    telephone: str | None = Field(default=None, max_length=40)
    # La date de naissance saisie avec l'union, en
    # texte comme dans la fiche (« 12/05/1986 » ou ISO). Lue par le critère unique
    # (`services/date_naissance`) : illisible, future ou de plus de 120 ans, elle
    # est ignorée sans refuser la création.
    date_naissance: str | None = Field(default=None, max_length=20)


class ReponseConjointCree(BaseModel):
    """Le conjoint créé et le foyer qui réunit désormais les deux."""

    personne_id: uuid.UUID
    foyer_id: uuid.UUID


class MembreFoyer(BaseModel):
    """Un AUTRE membre du foyer, vu de la fiche. Le
    statut sert à l'écran : le conjoint d'un client peut n'être que
    prospect, et le dire évite de croire à une erreur de rattachement."""

    id: uuid.UUID
    prenom: str | None
    nom: str
    statut: str
    # Le volet COMMUN de la ligne de ce membre porte quelque chose.
    # C'est ce qui rend le choix lisible à l'écran (« lequel des deux
    # bilans ? ») et ce qui signale un bilan conservé.
    bilan_rempli: bool = False


class EtatFoyer(BaseModel):
    """Le foyer d'une personne. `foyer_id` nul = pas de foyer, `membres`
    est alors vide. La personne interrogée n'est jamais dans `membres` :
    l'écran qui appelle sait déjà de qui il parle."""

    foyer_id: uuid.UUID | None
    membres: list[MembreFoyer]
    # Le membre dont la fiche porte le bilan du foyer,
    # déduit ou choisi. Nul sans foyer.
    bilan_personne_id: uuid.UUID | None = None
    # Deux bilans remplis, aucun arbitrage rendu : l'écran doit demander.
    choix_bilan_requis: bool = False
    # Le volet commun de la personne interrogée, comme `bilan_rempli` sur
    # chaque membre : l'écran a besoin des deux pour poser la question.
    bilan_rempli: bool = False
    # Tous les membres visibles, la personne interrogée comprise, dans
    # l'ordre du foyer (`foyer.premier_membre_id`, puis ancienneté). `membres`
    # reste la liste des AUTRES, triés par nom, pour les écrans existants.
    ordre: list[MembreFoyer] = []


class CorpsChoixBilanFoyer(BaseModel):
    """Corps de PUT /personnes/{id}/foyer/bilan : le membre dont le
    bilan devient celui du foyer. L'autre n'est ni supprimé ni écrasé, il
    reste sur sa ligne et reste consultable."""

    bilan_personne_id: uuid.UUID


class ElementVerdict(BaseModel):
    """Un point de contrôle rendu sur une pièce.

    `code` est l'identité STABLE de la règle : c'est sur lui que le front
    décide, jamais sur le texte. `texte_cgp` est ce que lit le conseiller ;
    `texte_client` est la phrase adressée au client, nulle quand rien ne se
    redemande (une divergence de données s'arbitre au cabinet). `champ`
    nomme le champ de la fiche à trancher, quand il y en a un.
    """

    code: str
    gravite: Literal["bloquant", "avertissement", "information"]
    texte_cgp: str
    texte_client: str | None
    champ: str | None
    calcule_le: datetime


class ElementPiece(BaseModel):
    """Pièce justificative du dossier. `televerse_par_nom`
    est déjà le prénom+nom joint : le front n'a pas à résoudre un identifiant
    d'utilisateur pour l'afficher. `deposee_par_client` et `type_piece` :
    l'origine et le type fin, portés par le portail de dépôt et le typage
    CGP.

    `verdicts` et `analyse_le` : le socle de conformité.
    `analyse_le` nul = pièce JAMAIS contrôlée, ce qui n'est pas la même
    chose qu'une liste de verdicts vide (contrôlée, rien à signaler). Le
    front doit distinguer les deux : afficher « conforme » sur une pièce
    jamais lue serait exactement le défaut qu'on corrige.

    `libelle_affiche` : le NOM MÉTIER de la pièce, ce que le CGP
    lit en titre de ligne (« Justificatif de domicile » là où le client a
    envoyé « attestation de domicileEDF.pdf »). Calculé côté serveur, le
    référentiel des pièces étant la source unique du mot ; `nom_fichier` reste
    rendu à côté, le fichier n'est jamais renommé.
    """

    id: uuid.UUID
    type: str
    nom_fichier: str
    libelle_affiche: str
    taille_octets: int
    mime: str
    televerse_le: datetime
    televerse_par_nom: str | None
    deposee_par_client: bool
    type_piece: str | None
    verdicts: list[ElementVerdict] = []
    analyse_le: datetime | None = None


class ListePieces(BaseModel):
    elements: list[ElementPiece]
