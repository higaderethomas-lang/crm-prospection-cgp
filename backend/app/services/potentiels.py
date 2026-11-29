"""Agrégats de potentiel et journal d'estimations.

Les badges PU/PP/PS des cartes, le bloc `potentiel` des prospects et les
sous-totaux du kanban lisent tous la même somme : elle est calculée ici, une
fois.

Le business potentiel est saisi à la main à chaque étape : aucune proposition
ni affaire ne vient l'ajuster ou le convertir. Toutes les lignes d'une
personne comptent, tant que son opportunité est dans le pipe.
"""

import uuid
from collections.abc import Iterable
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.activite import EstimationBusiness, Potentiel
from app.models.crm import Opportunite

CHAMPS_MONTANTS = (
    "montant_pu",
    "montant_pp_annualise",
    "montant_ps",
    "prime_annuelle_ht",
)


def agregats_vides() -> dict[str, Decimal]:
    return {champ: Decimal("0") for champ in CHAMPS_MONTANTS}


def a_une_ligne(session: SessionSql, personne_id: uuid.UUID) -> bool:
    """La personne porte au moins une ligne de business potentiel."""
    return (
        session.execute(
            sa.select(Potentiel.id).where(Potentiel.personne_id == personne_id).limit(1)
        ).first()
        is not None
    )


# La colonne de l'agrégat est un `Numeric(14, 2)`, donc bornée à 10^12 comme
# chaque ligne. DEUX lignes sous la borne suffisent à faire déborder leur
# SOMME : `999 999 999 999` deux fois rendait 500 (`numeric field overflow`),
# et le cumul par appels successifs sur la même personne aussi.
#
# Le refus se pose ICI plutôt que sur le corps de la requête, parce que c'est
# le seul point par lequel passent les deux chemins : une seule requête à deux
# lignes, et N requêtes qui s'ajoutent. Un potentiel de business au-dessus de
# mille milliards d'euros n'existe pas ; ce qui existe, c'est une faute de
# frappe, et elle mérite un message plutôt qu'une erreur interne.
PLAFOND_AGREGAT = Decimal(10) ** 12


def _refuser_un_agregat_hors_colonne(agregats: dict[str, Decimal]) -> None:
    hors_bornes = {
        champ: "montant total trop élevé"
        for champ, valeur in agregats.items()
        if valeur is not None and abs(Decimal(valeur)) >= PLAFOND_AGREGAT
    }
    if hors_bornes:
        raise ErreurApi(
            "montant_hors_bornes",
            "Le total des lignes de business dépasse ce que l'outil sait "
            "porter (mille milliards d'euros). Vérifiez les montants saisis.",
            422,
            hors_bornes,
        )


def agregats_potentiel(
    session: SessionSql, personne_id: uuid.UUID
) -> dict[str, Decimal]:
    """Somme des lignes de potentiel d'une personne. Zéro si aucune ligne."""
    return agregats_par_personnes(session, [personne_id])[personne_id]


def agregats_par_personnes(
    session: SessionSql, personne_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Decimal]]:
    """Version groupée pour les listes et le kanban : une requête pour N
    personnes. Toute personne demandée est présente dans le retour, à zéro si
    elle n'a aucune ligne."""
    identifiants = list(personne_ids)
    agregats = {personne_id: agregats_vides() for personne_id in identifiants}
    if not identifiants:
        return agregats
    sommes = [
        sa.func.coalesce(sa.func.sum(getattr(Potentiel, champ)), 0).label(champ)
        for champ in CHAMPS_MONTANTS
    ]
    lignes = session.execute(
        sa.select(Potentiel.personne_id, *sommes)
        .where(Potentiel.personne_id.in_(identifiants))
        .group_by(Potentiel.personne_id)
    ).all()
    for ligne in lignes:
        agregats[ligne.personne_id] = {
            champ: ligne._mapping[champ] for champ in CHAMPS_MONTANTS
        }
    return agregats


def somme_potentiel(champ: str) -> sa.ColumnElement:
    """Agrégat de potentiel d'une personne, en sous-requête corrélée : sert
    uniquement les tris `montant_*` de la liste, les valeurs affichées passent
    par `agregats_par_personnes`. Ramené à 0 sans ligne de potentiel, comme la
    valeur exposée : un prospect sans potentiel se trie donc à 0, il ne part
    pas en fin de liste dans les deux sens."""
    from app.models.crm import Personne

    return sa.func.coalesce(
        sa.select(sa.func.sum(getattr(Potentiel, champ)))
        .where(Potentiel.personne_id == Personne.id)
        .correlate(Personne)
        .scalar_subquery(),
        0,
    )


def ecrire_estimation(
    session: SessionSql,
    personne_id: uuid.UUID,
    etape: str,
    etape_precedente: str | None,
    auteur_id: uuid.UUID | None,
) -> EstimationBusiness | None:
    """Photographie les agrégats de potentiel dans `estimation_business`.

    `etape_precedente` nul = révision de montants sans transition, renseigné
    = changement d'étape. Retourne `None` sans rien écrire si la personne n'a
    pas d'opportunité en cours : le journal est attaché à l'opportunité, pas
    de pipe, pas d'estimation.
    """
    opportunite_id = session.execute(
        sa.select(Opportunite.id).where(
            Opportunite.personne_id == personne_id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()
    if opportunite_id is None:
        return None
    agregats = agregats_potentiel(session, personne_id)
    _refuser_un_agregat_hors_colonne(agregats)
    estimation = EstimationBusiness(
        opportunite_id=opportunite_id,
        etape=etape,
        etape_precedente=etape_precedente,
        auteur_id=auteur_id,
        **agregats,
    )
    session.add(estimation)
    session.flush()
    return estimation
