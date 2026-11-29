"""Le réglage CENTRAL des hypothèses de calcul du bilan : une ligne
`parametres_bilan` de la table des paramètres de plateforme, posée par
l'administrateur de la plateforme (le Master) et appliquée à tous les cabinets. Un
cabinet qui a posé sa propre valeur la garde (`parametres_bilan.fusionner`).

Comme pour les cabinets, on ne stocke que les SURCHARGES : un défaut recalibré
dans le code rattrape tout ce que le Master n'a pas explicitement changé.
"""

from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.models.plateforme import ParametrePlateforme

SERVICE = "parametres_bilan"


def lire_surcharges(session: SessionSql) -> dict[str, Any]:
    ligne = session.get(ParametrePlateforme, SERVICE)
    return dict(ligne.valeur_json) if ligne is not None and ligne.valeur_json else {}


def ecrire_surcharges(session: SessionSql, valides: dict[str, Any]) -> dict[str, Any]:
    """Fusionne les surcharges VALIDÉES sur celles qui sont stockées. `None`
    efface (retour au défaut du produit), sur deux niveaux, comme le PUT d'un
    cabinet."""
    fusionnees = lire_surcharges(session)
    for cle, valeur in valides.items():
        if valeur is None:
            fusionnees.pop(cle, None)
            continue
        if not isinstance(valeur, dict):
            fusionnees[cle] = valeur
            continue
        existant = fusionnees.get(cle)
        courant = {**existant} if isinstance(existant, dict) else {}
        for sous_cle, sous_valeur in valeur.items():
            if sous_valeur is None:
                courant.pop(sous_cle, None)
            else:
                courant[sous_cle] = sous_valeur
        if courant:
            fusionnees[cle] = courant
        else:
            fusionnees.pop(cle, None)
    ligne = session.get(ParametrePlateforme, SERVICE)
    if ligne is None:
        ligne = ParametrePlateforme(service=SERVICE)
        session.add(ligne)
    # Réaffectation, jamais une mutation en place : le JSONB n'est pas suivi.
    ligne.valeur_json = fusionnees
    session.flush()
    return fusionnees
