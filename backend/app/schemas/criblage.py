"""Schémas du criblage LCB-FT."""

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, field_serializer, field_validator

#: La convention de date de l'API vit à un seul endroit.
from app.schemas.dates import iso_z as _iso_z


class Correspondance(BaseModel):
    id: uuid.UUID
    id_registre: int
    nom_registre: str
    # « nom » ou « alias » : un alias qui se rapproche n'a pas la même force,
    # et celui qui lève doit le savoir.
    source: str
    nature: str | None
    date_naissance_registre: date | None
    # Les motifs publiés par le Trésor. Une correspondance sans eux ne se
    # lève pas en connaissance de cause : c'est là qu'on lit « ancien membre
    # de la Douma » plutôt qu'un simple numéro de registre.
    motifs_registre: str
    fondements: list[str]
    statut: str
    motif: str | None
    statue_le: datetime | None
    statue_par_nom: str | None
    trouve_le: datetime
    publication_le: date

    @field_serializer("statue_le")
    def _serialiser_statue_le(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)

    @field_serializer("trouve_le")
    def _serialiser_trouve_le(self, valeur: datetime) -> str:
        return _iso_z(valeur)


class EtatCriblage(BaseModel):
    # Les quatre valeurs du référentiel `services/lcbft.CRIBLAGE`, servies
    # telles quelles : c'est cette chaîne que l'écran recopie dans les
    # réponses du questionnaire LCB-FT, où elle devient un couperet.
    etat: str
    # Faux = jamais chargé, ou périmé. L'écran doit pouvoir dire au conseiller
    # qu'il ne sait pas, plutôt que de laisser lire « rien trouvé ».
    registre_disponible: bool
    publication_le: date | None
    importe_le: date | None
    correspondances: list[Correspondance]
    # Pour une société : `etat` est le plus grave entre elle,
    # ses bénéficiaires effectifs et son dirigeant (`criblage_retenu`), et
    # ces deux champs nomment la liée qui le porte. Nuls quand l'état vient
    # de la fiche elle-même : ses `correspondances` le disent déjà, celles
    # de la liée se lèvent sur sa propre fiche.
    en_cause_id: uuid.UUID | None = None
    en_cause_nom: str | None = None


#: Les bornes du motif d'une décision (`CorpsStatuer`).
LONGUEUR_MINIMALE_MOTIF = 20
LONGUEUR_MAXIMALE_MOTIF = 400

# Un « mot » : au moins deux lettres à la suite. Ni « 1958 » ni « ....... »
# ne motivent rien.
_MOT = re.compile(r"[^\W\d_]{2,}")


class CorpsStatuer(BaseModel):
    # `a_lever` n'est PAS acceptable : on lève ou on retient, on ne revient
    # pas à l'indécision. Corriger une appréciation, c'est statuer autrement
    # avec un nouveau motif.
    statut: Literal["levee", "retenue"]
    motif: str

    @field_validator("motif")
    @classmethod
    def _motif_recevable(cls, valeur: str) -> str:
        """Une levée sans motif ne se relit pas, et c'est elle qu'un
        contrôleur viendra lire. La base l'exige aussi (contrainte CHECK) :
        ici on refuse en 422 plutôt que de laisser remonter un 500.

        LE CONTENU, PAS SEULEMENT LA PRÉSENCE : un motif « . » ne doit pas
        lever une correspondance forte. Vingt caractères et
        deux mots au moins, pas une liste fermée de motifs types : un motif
        choisi dans un déroulant serait celui de l'outil, pas celui du
        conseiller. Vaut aussi pour « retenue ».

        Quatre cents caractères au plus : ce texte libre est conservé tel
        quel, et c'est une motivation qu'on demande, pas un dossier. Refusé,
        jamais tronqué : tronquer mutilerait une pièce de preuve.

        Raccourci : aucun secret n'est masqué dans le motif. Plafond : un
        IBAN collé dans le motif est conservé. Évolution possible : une
        phrase sous le champ, côté écran, qui dit ce que ce texte devient
        (la seule garde qui tienne sur du texte libre).
        """
        texte = valeur.strip()
        if not texte:
            raise ValueError("le motif est requis")
        if len(texte) < LONGUEUR_MINIMALE_MOTIF or len(_MOT.findall(texte)) < 2:
            raise ValueError(
                "Le motif dit POURQUOI ce n'est pas la même personne (date de "
                "naissance, nationalité, pièce vérifiée), en "
                f"{LONGUEUR_MINIMALE_MOTIF} caractères au moins."
            )
        if len(texte) > LONGUEUR_MAXIMALE_MOTIF:
            raise ValueError(
                f"Le motif ne peut pas dépasser {LONGUEUR_MAXIMALE_MOTIF} "
                "caractères."
            )
        return texte
