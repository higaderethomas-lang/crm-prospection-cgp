"""Documents « à mettre à jour » après un changement de statut du cabinet.

Un DER ou une lettre de mission signés AVANT que le cabinet change de statut
(`Cabinet.statuts_modifies_le` : agrément CIF, COA, carte T, association,
conseil indépendant) ne disent peut-être plus la vérité. C'est un signal :
calculé à la lecture, rien n'est stocké, rien ne bloque (un nouvel envoi en
signature reste possible).

Comparaison au JOUR de Paris : la date de signature (`signe_le`) sinon, à
défaut, le jour de finalisation ; contre le jour du changement. Strictement
avant : un document signé le jour même du changement n'est pas signalé.
"""

from datetime import date, datetime

import sqlalchemy as sa

from app.models.crm import Personne
from app.models.organisation import Cabinet
from app.models.reglementaire import DocumentGenere
from app.services.horloge import FUSEAU_PARIS, date_paris

TYPES_A_METTRE_A_JOUR = ("der", "lettre_mission")


def est_a_mettre_a_jour(
    type_document: str,
    statut: str,
    signe_le: date | None,
    finalise_le: datetime | None,
    statuts_modifies_le: datetime | None,
) -> bool:
    if (
        type_document not in TYPES_A_METTRE_A_JOUR
        or statut != "signe"
        or statuts_modifies_le is None
    ):
        return False
    if signe_le is not None:
        jour_signature = signe_le
    elif finalise_le is not None:
        jour_signature = date_paris(finalise_le)
    else:
        return False
    return jour_signature < date_paris(statuts_modifies_le)


def statuts_modifies_le_de_la_personne(session, personne_id) -> datetime | None:
    """Le changement de statut du cabinet de la personne du document."""
    return session.execute(
        sa.select(Cabinet.statuts_modifies_le)
        .join(Personne, Personne.cabinet_id == Cabinet.id)
        .where(Personne.id == personne_id)
    ).scalar_one_or_none()


def document_a_mettre_a_jour(session, document: DocumentGenere) -> bool:
    if document.type not in TYPES_A_METTRE_A_JOUR or document.statut != "signe":
        return False
    return est_a_mettre_a_jour(
        document.type, document.statut, document.signe_le, document.finalise_le,
        statuts_modifies_le_de_la_personne(session, document.personne_id),
    )


def condition_sql() -> sa.ColumnElement[bool]:
    """Le même critère en SQL (jointure sur `Personne` et `Cabinet` requise),
    pour borner une liste sans la charger entière."""
    nom_fuseau = getattr(FUSEAU_PARIS, "key", "Europe/Paris")

    def _jour(colonne):
        return sa.cast(sa.func.timezone(nom_fuseau, colonne), sa.Date)

    return sa.and_(
        DocumentGenere.type.in_(TYPES_A_METTRE_A_JOUR),
        DocumentGenere.statut == "signe",
        Cabinet.statuts_modifies_le.is_not(None),
        sa.func.coalesce(DocumentGenere.signe_le, _jour(DocumentGenere.finalise_le))
        < _jour(Cabinet.statuts_modifies_le),
    )
