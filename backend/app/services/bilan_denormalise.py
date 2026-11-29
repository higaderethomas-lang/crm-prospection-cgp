"""Les quelques MONTANTS du bilan recopiés sur `personne`, pour que la base
client se filtre (par exemple sur les personnes qui ont trop peu d'épargne
de précaution).

Un filtre qui doit parcourir plusieurs milliers de fiches ne peut pas relire un JSONB en
Python ligne à ligne.

**ON DÉNORMALISE LES MONTANTS, JAMAIS LE VERDICT.** Le statut (insuffisante,
conforme, excédentaire) dépend du nombre de mois de charges retenu, qui est
un paramètre de CABINET : un verdict figé en base deviendrait faux
le jour où un cabinet le change, sans que rien ne le dise. Les montants,
eux, sont des faits. Le statut se calcule en SQL au moment du filtre, avec
le paramètre en variable liée.

**NUL VEUT DIRE « PAS DIT », PAS ZÉRO.** Un foyer sans liquidités déclarées
n'est pas un foyer à zéro euro : c'est une fiche à compléter, et c'est
probablement le filtre le plus utile au démarrage. La distinction est
doctrinale dans ce repo et elle se perd si on écrit 0 par défaut.

Le recalcul se branche sur `bilan_foyer.ecrire_bilan`, seul chemin
d'écriture du bilan : il n'y a donc pas deux endroits où la
dénormalisation peut se désynchroniser.
"""

import uuid
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.services import bilan_precaution
from app.services.montants import est_renseigne

# Les colonnes tenues par ce module, dans l'ordre de la migration 0115.
COLONNES = (
    "bilan_liquidites",
    "bilan_precaution_affectee",
    "bilan_charges_courantes",
    "bilan_precaution_cible_manuelle",
)


def _decimal(valeur: float) -> Decimal:
    return Decimal(str(round(valeur, 2)))


def valeurs_du_bilan(donnees: dict[str, Any]) -> dict[str, Decimal | None]:
    """Ce qu'on recopie sur la personne, depuis le bilan qu'elle AFFICHE
    (le composé du foyer). Nul partout où rien n'est dit."""
    resume = bilan_precaution.synthese(donnees)
    liquidites_dites = bool(resume["supports"])
    charges_dites = bilan_precaution.charges_renseignees(donnees)
    cible_manuelle = (
        _decimal(bilan_precaution.depuis_saisie(donnees.get("precautionCibleManuelle")))
        if donnees.get("precautionCibleMode") == "manuelle"
        and est_renseigne(donnees.get("precautionCibleManuelle"))
        else None
    )
    return {
        "bilan_liquidites": _decimal(resume["liquidites_totales"]) if liquidites_dites else None,
        # L'affectation n'a de sens que s'il y a des liquidités : sans
        # elles, « 0 affecté » se lirait comme un client sans précaution
        # alors qu'on ne sait rien de lui.
        "bilan_precaution_affectee": _decimal(resume["affectee"]) if liquidites_dites else None,
        # LA BASE DE LA CIBLE, charge d'emprunt comprise : c'est ce que
        # `base_client._cible_precaution` divise par douze.
        # `charges_courantes_annuelles` s'entend hors crédit ; la colonne, elle, garde le
        # nom de la migration 0115 et
        # porte les décaissements, sinon le filtre de la base client dirait
        # d'un foyer endetté que sa précaution est conforme.
        "bilan_charges_courantes": (
            _decimal(resume["decaissements_annuels"]) if charges_dites else None
        ),
        "bilan_precaution_cible_manuelle": cible_manuelle,
    }


def rafraichir(
    session: SessionSql, personne_ids: list[uuid.UUID], donnees: dict[str, Any]
) -> None:
    """Recopie les montants sur ces personnes. Un seul UPDATE, sans charger
    les objets : ce chemin est traversé à chaque enregistrement automatique
    du bilan (toutes les deux secondes de saisie)."""
    if not personne_ids:
        return
    session.execute(
        sa.update(Personne)
        .where(Personne.id.in_(personne_ids))
        .values(**valeurs_du_bilan(donnees))
        .execution_options(synchronize_session=False)
    )
