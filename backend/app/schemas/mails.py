"""Schémas de POST /personnes/{id}/mails.

Le corps est ce que la modale a COMPOSÉ, sujet et corps compris : les
templates vivent au front pour ce geste-là (`frontend/src/lib/mail-rdv.ts`)
et le CGP les édite avant d'envoyer. Le back ne recompose rien ici, il
envoie et il trace.
"""

import uuid
from datetime import date, datetime, time
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    StringConstraints,
    field_serializer,
    model_validator,
)

from app.schemas.adresses_mail import adresse_plausible
from app.schemas.prospects import Etape
from app.schemas.texte import TexteNonVide

#: La convention de date de l'API vit a un seul endroit.
from app.schemas.dates import iso_z

# Le destinataire suit la règle commune de l'API (`schemas/adresses_mail.py`) : une seule écriture du motif. Le vide y vaut absence, donc refus
# ici, où le destinataire est requis.
Email = Annotated[str, BeforeValidator(adresse_plausible)]
# Adresse postale saisie à la main, rognée de ses espaces de bord. Bornée
# large : elle voyage dans un mail et dans un événement d'agenda, pas dans
# une colonne.
Adresse = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class DemandeAgenda(BaseModel):
    """L'invitation Google Agenda demandée avec le mail.

    Le jour et l'heure sont ceux saisis dans la modale, et non ceux d'un
    rendez-vous en base : la modale de PLANIFICATION compose son mail avant
    que le rendez-vous existe. Ils se lisent en heure de Paris.

    `heure_rdv` est OBLIGATOIRE là où elle est optionnelle sur un
    rendez-vous : un créneau d'agenda sans heure n'existe pas. Le front désactive
    la case avec son motif tant que l'heure manque.
    """

    date_rdv: date
    heure_rdv: time
    # Le Meet ne sert qu'en visio : il se coche,
    # il ne se déduit jamais du type de rendez-vous.
    avec_visio: bool = False
    # Le lieu du rendez-vous en présentiel (l'adresse, si c'est au domicile
    # de la personne). Va dans `location` de
    # l'événement et remplace l'ancre `{adresse}` du corps du mail.
    adresse: Adresse | None = None
    # L'étape du rendez-vous annoncé : elle donne sa
    # couleur à l'événement (`agenda_google.couleur_agenda`). Absente :
    # la couleur du rendez-vous d'étape générique.
    etape: Etape | None = None

    @model_validator(mode="after")
    def _un_seul_lieu(self) -> "DemandeAgenda":
        """PRÉSENTIEL OU VISIO, JAMAIS LES DEUX. Un
        mail qui annonce une adresse ET un lien de visioconférence ne dit
        pas au client où se rendre : le refus est ici, une fois, plutôt
        qu'une règle que chaque écran aurait à retenir."""
        if self.avec_visio and self.adresse:
            raise ValueError(
                "Un rendez-vous est en présentiel ou en visio, pas les deux."
            )
        return self


class DemandeEnvoiMail(BaseModel):
    destinataire: Email
    sujet: TexteNonVide
    corps: TexteNonVide
    # Le rendez-vous que le mail annonce, quand il existe déjà. La modale de
    # PLANIFICATION compose son mail avant que le rendez-vous soit créé :
    # facultatif, jamais déduit.
    rendez_vous_id: uuid.UUID | None = None
    # Absent : aucun événement n'est créé, le mail part seul.
    agenda: DemandeAgenda | None = None


class ResultatAgenda(BaseModel):
    """Ce que l'invitation a produit, dit au conseiller après coup.

    `motif` renseigné avec `invitation_creee` à vrai est un cas réel : la
    visio peut manquer sur un événement bien créé.
    """

    invitation_creee: bool
    lien_visio: str | None = None
    motif: str | None = None


class MailEnvoye(BaseModel):
    """La trace posée par l'envoi : c'est la ligne que le journal de la
    personne affichera."""

    id: uuid.UUID
    destinataire: str
    sujet: str
    envoye_le: datetime
    # Nul quand aucune invitation n'a été demandée : le mail seul n'a rien à
    # raconter de l'agenda.
    agenda: ResultatAgenda | None = None

    @field_serializer("envoye_le")
    def _serialiser_date(self, valeur: datetime) -> str:
        return iso_z(valeur)
