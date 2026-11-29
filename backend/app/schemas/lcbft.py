"""Schémas du contrôle LCB-FT."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_serializer

from app.schemas.criblage import Correspondance

#: La convention de date de l'API vit à un seul endroit.
from app.schemas.dates import iso_z as _iso_z


class CorpsControle(BaseModel):
    modele: str
    reponses: dict
    # OBLIGATOIRE, et sans valeur par défaut : figer un niveau de vigilance
    # que personne ne signe, c'est produire un document réglementaire que
    # personne n'assume. Le front coche une case explicite.
    engagement: bool
    # Le niveau qu'un humain RETIENT, quand il diffère du calcul. Il ne peut
    # être que PLUS sévère : descendre reviendrait à désarmer à la main
    # un couperet réglementaire.
    niveau_retenu: str | None = None
    retenu_motif: str | None = Field(default=None, max_length=2000)


class CouperetLu(BaseModel):
    motif: str
    libelle: str
    niveau: str


class MotifDeclenchement(BaseModel):
    """Un cas du mémo lu dans les données déjà saisies, qui fait SORTIR le
    contrôle : résidence fiscale étrangère, PPE,
    correspondance au registre des gels."""

    motif: str
    libelle: str


class CorpsEvaluation(BaseModel):
    reponses: dict
    # Facultatif : `lcbft_client` refuse les
    # questions d'opération comme l'enregistrement. Absent, rien ne change.
    modele: str | None = None


class Evaluation(BaseModel):
    """Ce que le moteur dirait de ces réponses, SANS RIEN ÉCRIRE.
    Le conseiller lit le niveau avant de s'engager : retenir un niveau
    plus sévère suppose de connaître celui du calcul."""

    niveau: str
    couperets: list[CouperetLu]
    score: int
    seuil_renforcee: int
    visio_requise: bool
    justificatifs_requis: list[str]


class Controle(BaseModel):
    id: uuid.UUID
    modele: str
    # Le niveau qui FAIT FOI : le retenu s'il existe, sinon le calculé.
    niveau: str
    # Ce que le moteur avait calculé, servi à côté du précédent : un écart
    # entre les deux est exactement ce qu'un contrôleur vient lire.
    niveau_calcule: str
    niveau_retenu: str | None
    retenu_motif: str | None
    couperets: list[CouperetLu]
    score: int
    seuil_renforcee: int
    visio_requise: bool
    justificatifs_requis: list[str]
    engagement_le: datetime | None
    engage_par_nom: str | None
    valide_le: datetime | None

    @field_serializer("engagement_le", "valide_le")
    def _serialiser_instants(self, valeur: datetime | None) -> str | None:
        return None if valeur is None else _iso_z(valeur)


class EtatLcbft(BaseModel):
    # Le DERNIER contrôle de chaque niveau. Nuls quand il n'y en a pas :
    # « pas de RLAB = pas d'exécution », un contrôle absent ne se lit pas
    # comme un contrôle réussi, et surtout pas comme « vigilance normale ».
    client: Controle | None
    # Tous les contrôles, du plus récent au plus ancien. La vigilance est
    # constante : c'est la suite qui se lit, pas seulement le dernier.
    historique: list[Controle]
    # LE CONTRÔLE CLIENT EST-IL DÛ ? Faux sur un dossier standard : l'écran
    # ne montre alors rien. `motifs` dit pourquoi il sort,
    # `prefill` ce que la fiche impose déjà au questionnaire.
    requis: bool = False
    motifs: list[MotifDeclenchement] = []
    prefill: dict = {}
    # Les correspondances du criblage DÉJÀ POSÉES, statuées ou non : la fiche dit qu'un gel
    # est à lever, et la levée de doute (qui, quand, motif) y reste lisible
    # quand le contrôle cesse d'être dû. Lues sans recribler : cette route
    # n'écrit rien.
    correspondances: list[Correspondance] = []
    # Figer un contrôle et statuer une correspondance sont permis à
    # l'utilisateur (`personnes.peut_figer_lcbft`) :
    # l'écran n'offre « Contrôler », « Lever » et « Retenir » qu'avec lui.
    peut_controler_lcbft: bool = False
