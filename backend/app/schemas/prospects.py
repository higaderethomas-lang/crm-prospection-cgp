"""Schémas des écrans Prospects et Pipe."""

import uuid
from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints, field_serializer, model_validator

from app.schemas.texte import NomPersonne

from app.schemas.profil_client import ProfilClient

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z as _iso_z

#: Celle des adresses e-mail en entrée aussi.
from app.schemas.adresses_mail import AdresseMail

#: Le téléphone saisi à la main.
from app.schemas.telephones import Telephone


# Compte rendu de rendez-vous. Facultatif partout : forcer la
# saisie produirait des "RAS". Borné comme les autres textes libres, à 4000 :
# un compte rendu complet doit rester resauvable par le PATCH.
LONGUEUR_MAX_COMMENTAIRE = 4000
Commentaire = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=LONGUEUR_MAX_COMMENTAIRE)
]

# Nom personnalisé d'un rendez-vous. Borné court : c'est un titre affiché à
# la place du libellé du
# type, pas un second compte rendu.
LONGUEUR_MAX_TITRE_RENDEZ_VOUS = 120
TitreRendezVous = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=LONGUEUR_MAX_TITRE_RENDEZ_VOUS)
]

Etape = Literal["r_moins_1", "r0", "r1", "r2", "r_sign"]
Civilite = Literal["M.", "Mme"]
# État de pipe exposé par la liste. `signee` : le dossier est sorti du pipe
# par sa signature (après Rsign) ; la personne reste un prospect, retrouvable
# par le filtre « signés ».
StatutOpportunite = Literal["en_cours", "perdue", "en_pause", "signee"]
# Taxonomie de la sortie du pipe.
MotifPerte = Literal["pas_interesse", "hors_cible", "autre"]
# La perte se qualifie, définitive ou simple report.
IssuePerte = Literal["definitive", "report"]
# Commentaire de perte, requis et non vide après rognage (contrairement au
# compte rendu de rendez-vous ci-dessus : ici forcer la saisie est le but).
# Borné à 2000 : un motif est plus court qu'un compte rendu.
CommentairePerte = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
# Taxonomie interne du lapin (rendez-vous non honoré), à faire valider.
MotifNonHonore = Literal[
    "sans_nouvelle", "prevenu_dernier_moment", "report_demande", "autre"
]
Origine = Literal[
    # Lead appelé à froid (phoning) ; libellé « Cold call ».
    "cold_call",
    "reseau_personnel",
    "recommandation",
    "apporteur",
    "linkedin",
    "evenement",
    "autre",
]

# Ordre du pipe, donc ordre des colonnes du kanban et référence
# d'adjacence du changement d'étape.
ORDRE_DES_ETAPES: tuple[Etape, ...] = ("r_moins_1", "r0", "r1", "r2", "r_sign")


class Montants(BaseModel):
    """Les quatre montants agrégés, en nombres JSON (jamais de chaînes, d'où
    `float` et non `Decimal`, que Pydantic sérialiserait en chaîne)."""

    montant_pu: float
    montant_pp_annualise: float
    montant_ps: float
    prime_annuelle_ht: float


class MembreFoyerNomme(BaseModel):
    prenom: str | None
    nom: str


class ElementProspect(BaseModel):
    id: uuid.UUID
    civilite: str | None
    nom: str
    prenom: str | None
    # « physique » ou « morale ». L'écran s'en sert pour
    # dire SOCIÉTÉ à la place d'un prénom absent, et pour marquer la ligne
    # d'un symbole d'entreprise plutôt que d'initiales.
    nature: str = "physique"
    statut: str = "prospect"
    telephone: str | None
    email: str | None
    conseiller_id: uuid.UUID | None
    conseiller_nom: str | None
    # Nuls quand la personne n'a plus d'opportunité en cours (prospect perdu) :
    # elle reste dans la liste, elle sort du kanban.
    etape: Etape | None
    date_prochain_rdv: date | None
    # Heure optionnelle, écrasée avec la date.
    heure_prochain_rdv: time | None
    opportunite_id: uuid.UUID | None
    # Le business potentiel saisi, agrégé sur toutes les lignes de la
    # personne (zéros sans ligne).
    potentiel: Montants
    # L'état de pipe se LIT, il ne se déduit pas de
    # `opportunite_id is None`. `en_cours` = dans le pipe, `perdue` = sortie
    # par la perte, `en_pause` = sortie par la pause, `signee` = sortie par
    # la signature, `null` = la personne n'a jamais eu d'opportunité (conjoint créé depuis
    # un foyer) et n'est donc PAS perdue.
    statut_opportunite: StatutOpportunite | None
    # La date à laquelle on reprend le prospect mis en pause. Nulle
    # sur toutes les autres lignes.
    date_relance: date | None
    profil: ProfilClient
    photo_url: str | None
    # Vrai quand le dernier rendez-vous de l'opportunité en cours est
    # non honoré sans remplaçant planifié (badge "RDV manqué" du kanban).
    rdv_manque: bool
    # La perte de la ligne perdue. Nuls sur les
    # lignes du pipe et sur les pertes antérieures aux champs.
    issue_perte: IssuePerte | None
    commentaire_perte: str | None
    # Vrai quand l'opportunité en cours porte au moins une dérogation
    # de conformité (passage forcé). Marqueur discret de la carte kanban : la
    # traçabilité doit se voir. Faux sans opportunité en cours.
    derogation_conformite: bool
    # Le lecteur peut-il écrire CE dossier ? Calculé par la liste et le
    # kanban ; vrai par
    # construction dans la réponse d'une écriture.
    peut_ecrire: bool = True
    # Les membres du foyer dans l'ordre du foyer, pour
    # nommer la ligne comme la fiche (« Géraldine et Pierre VASSEUR »). Vide pour une
    # personne seule, ou quand la fiche ne se titre pas au foyer (un membre
    # visible, choix de bilan en attente).
    membres_foyer: list[MembreFoyerNomme] = []
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def _serialiser_dates(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class ListeProspects(BaseModel):
    elements: list[ElementProspect]
    total: int
    page: int
    par_page: int


class ColonneKanban(BaseModel):
    etape: Etape
    cartes: list[ElementProspect]
    totaux: Montants


class TotauxKanban(Montants):
    nb_contrats: int
    nb_prospects: int


class Kanban(BaseModel):
    etapes: list[ColonneKanban]
    totaux: TotauxKanban


class CorpsSignature(BaseModel):
    """Le dossier est signé : il sort du pipe (après Rsign), sans client ni
    affaire. La date est celle de la signature constatée, jamais future."""

    date_signature: date
    commentaire: Commentaire | None = None


class CorpsPromotion(BaseModel):
    date_rdv: date
    # Heure optionnelle du rendez-vous, comme sur les deux corps
    # suivants : elle voyage toujours avec la date.
    heure_rdv: time | None = None
    etape: Etape


class CorpsEntreeDansLePipe(BaseModel):
    """Faire entrer dans le pipe une personne qui n'y a jamais été.

    Un foyer ou une société créés arrivent dans Prospects hors pipe : ce
    geste les range directement à une étape (R-1, R0, R1 ou R2).

    La date est FACULTATIVE, contrairement à la promotion d'un lead : on
    range une personne à son étape sans forcément savoir quand on la
    reverra. Exiger une date obligerait à en inventer une, et une date
    inventée arme des relances et des rappels que personne n'a voulus.
    """

    etape: Etape
    date_rdv: date | None = None
    heure_rdv: time | None = None


class CorpsChangementEtape(BaseModel):
    """Le passage d'étape ne fait que le rendez-vous.

    `potentiel_confirme` et `forcer_conformite` ont disparu avec les gardes
    qu'ils servaient. Ils ne sont pas refusés pour autant : le
    modèle ignore les champs inconnus, un front encore déployé continue de
    passer."""

    etape_cible: Etape
    date_rdv: date
    heure_rdv: time | None = None
    # Avancée : compte rendu du rendez-vous quitté. Recul : motif du recul,
    # porté par le rendez-vous créé.
    commentaire: Commentaire | None = None
    # L'ANTI-DOUBLE. Vrai quand le conseiller
    # vient d'envoyer SON mail depuis la modale : la confirmation
    # automatique n'est alors pas programmée, le rappel de veille si.
    #
    # Le front l'annonce parce qu'il est le seul à le savoir : son mail part
    # AVANT le changement d'étape, quand le rendez-vous cible n'existe pas
    # encore, donc sa trace ne porte aucun `rendez_vous_id` à rapprocher
    # côté serveur. Faux par défaut : un front plus ancien continue de
    # passer, et il reçoit le comportement d'avant (les deux mails).
    confirmation_manuelle_envoyee: bool = False


class CorpsReportRdv(BaseModel):
    date_rdv: date
    heure_rdv: time | None = None


class CorpsCreationProspect(BaseModel):
    # Obligatoires : la chaîne vide n'en est pas une valeur.
    # `NomPersonne` et non un `TexteNonVide` local, qui n'a ni borne ni refus
    # de saut de ligne : un nom de 300 caractères sortirait l'en-tête de
    # fiche du viewport.
    prenom: NomPersonne
    nom: NomPersonne
    civilite: Civilite | None = None
    # Saisie à la main : voir `schemas/adresses_mail.py`.
    email: AdresseMail = None
    telephone: Telephone = None
    ville: str | None = None
    code_postal: str | None = None
    profession: str | None = None
    origine: Origine | None = None
    conseiller_id: uuid.UUID | None = None
    cabinet_id: uuid.UUID | None = None
    date_rdv: date | None = None
    heure_rdv: time | None = None
    notes_objectifs: str | None = None
    # Étape d'entrée dans le pipe : on peut arriver directement à R0, le
    # défaut reste R-1. Qui ne choisit pas ne voit
    # aucun changement. Même champ, même défaut qu'à la promotion.
    etape: Etape = "r_moins_1"

    @model_validator(mode="after")
    def _heure_avec_date(self) -> "CorpsCreationProspect":
        # Une heure sans date ne désigne aucun rendez-vous : le
        # refuser plutôt que la perdre en silence.
        if self.heure_rdv is not None and self.date_rdv is None:
            raise ValueError("heure_rdv exige date_rdv")
        return self


class CorpsPerte(BaseModel):
    # Requis : la taxonomie remplace le texte
    # libre. `hors_cible` est de plus borné aux étapes R-1 et R0 par l'API.
    motif: MotifPerte
    # Requis tous deux : l'issue fermée
    # (perte définitive ou simple report) et le commentaire libre qui précise
    # la perte.
    issue: IssuePerte
    commentaire: CommentairePerte


class CorpsPause(BaseModel):
    """La date de relance est le seul champ, et elle est REQUISE : quand
    va-t-on le relancer ? Une pause sans date serait un prospect oublié,
    exactement ce qu'elle est censée éviter."""

    date_relance: date


class CorpsNoShow(BaseModel):
    motif: MotifNonHonore


TypeRendezVous = Literal[
    "presentation", "bilan_patrimonial", "strategie", "allocation", "signature",
    # Hors pipe : posés depuis la fiche, jamais par une action du pipe.
    "appel", "autre",
]
StatutRendezVous = Literal[
    "planifie", "honore", "reporte", "non_honore",
    # Migration 0083 : prévu, puis plus lieu d'être. Posé par la reprise d'un
    # prospect en pause sur la relance qu'elle referme.
    "annule",
]


class ElementRendezVous(BaseModel):
    """Historique des rendez-vous d'une personne, lecture de la table
    `rendez_vous` (écrite par la promotion, les changements d'étape et les
    reports)."""

    id: uuid.UUID
    type: TypeRendezVous
    date_prevue: date
    heure_prevue: time | None
    statut: StatutRendezVous
    motif_non_honore: MotifNonHonore | None
    # Compte rendu du rendez-vous, null tant que personne n'en
    # a écrit.
    commentaire: str | None
    # Nom personnalisé, null tant que
    # personne n'en a écrit : l'écran affiche alors le libellé du type.
    titre: str | None
    created_at: datetime

    @field_serializer("created_at")
    def _serialiser_created_at(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class ListeRendezVous(BaseModel):
    elements: list[ElementRendezVous]


class CorpsCommentaireRendezVous(BaseModel):
    """Correction ou complément du compte rendu depuis la fiche.

    `titre` renomme le
    rendez-vous, même sémantique de champ absent/vide que `commentaire`.
    `statut` n'accepte QUE `annule` - ce PATCH n'est pas la voie du cycle de
    vie du pipe (report, lapin, avancée ont leurs routes) ; le
    routeur borne encore l'usage aux rendez-vous hors pipe (`appel`,
    `autre`), un type d'étape ne se regardant qu'à l'exécution."""

    commentaire: Commentaire | None = None
    titre: TitreRendezVous | None = None
    statut: Literal["annule"] | None = None


class CorpsReassignationConseiller(BaseModel):
    """Le champ voyage toujours, null = désassignation explicite."""

    conseiller_id: uuid.UUID | None


class ReassignationConseillerReponse(BaseModel):
    id: uuid.UUID
    conseiller_id: uuid.UUID | None
    conseiller_nom: str | None
