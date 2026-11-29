"""Séparer un foyer rend deux bilans complets.

Chacun repart avec ses éléments du bilan et les éléments communs EN ENTIER ;
les éléments de l'autre ne le suivent pas. Le double compte des communs dans
la Base client est assumé (il renverse la règle d'avant, où le détachement ne
recopiait rien pour l'éviter).

Deux temps, parce que le lien défait change ce qu'on lit :

- `lire_avant_separation`, AVANT de défaire le lien : le bilan composé de
  chaque membre et l'ordre de ses positions (porteur en tête), sur tout le
  foyer et sans périmètre (le conjoint en sort peut-être aussi, même hors de
  la vue de celui qui sépare) ;
- `reposer_apres_separation`, APRÈS : pour chaque membre sorti du foyer, sa
  ligne est remplacée par `bilan_separe`. Hors foyer, `ecrire_bilan` n'écrit
  que sa propre ligne.
"""

import copy
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.services import bilan_foyer
from app.services.bilan_revenus import titulaire_depuis_attribution

# Les listes communes où chaque ligne nomme son propriétaire : `attribution`
# (biens, placements, sociétés, AGA, anciens crédits, prévoyance), sinon
# `titulaire` (revenus, crédits, retraite, supports de liquidités). Même
# partage que `TABLEAUX_ATTRIBUES` et `LISTES_A_TITULAIRE` du front
# (`FicheClient.tsx`). Une liste sans ni l'un ni l'autre (objectifs
# d'entreprise, donations) se recopie entière.
CLES_LISTES = bilan_foyer.CLES_PATRIMOINE | bilan_foyer.CLES_BLOC9

# Les montants en trois cases, plus la valorisation de l'ancienne société à
# champs plats, qui en a gardé les trois clés (`bilan_foyer.CLES_PATRIMOINE`).
CHAMPS_TROIS_CASES = (*bilan_foyer.MONTANTS_TROIS_CASES, "valorisationSociete")

# L'ancienne société à champs plats : une seule pastille pour tout le bloc.
CLES_SOCIETE_PLATE = (
    "nomSociete", "formeSociete", "partsSociete", "valorisationSociete",
)

PERMUTATION = {"personne1": "personne2", "personne2": "personne1"}


def _permuter(valeur: Any) -> Any:
    return PERMUTATION.get(valeur, valeur) if isinstance(valeur, str) else valeur


def bilan_separe(
    donnees: dict[str, Any],
    garde: uuid.UUID,
    autre: uuid.UUID,
    porteur_en_tete: Sequence[uuid.UUID],
) -> dict[str, Any]:
    """Le bilan que `garde` emporte, depuis le bilan COMPOSÉ du foyer qu'elle
    lisait (`bilan_foyer.lire_bilan`). Pur : rien n'est lu ni écrit en base,
    `donnees` n'est pas muté.

    Les positions (`personne1`, `<champ>Personne1`) se lisent contre
    `porteur_en_tete`, comme partout (`titulaire_depuis_attribution`).
    Seule, `garde` est en tête de son bilan : si elle était en position 2,
    ses cases et ses positions passent en 1.

    Ce qui ne nomme personne (fiscalité, objectifs, situation, coordonnées,
    charges sans pastille) et les clés personnelles de `garde` traversent
    tels quels."""
    resultat = copy.deepcopy(donnees)
    rang_garde = titulaire_depuis_attribution(
        bilan_foyer.cle_membre(garde), porteur_en_tete
    )
    rang_autre = titulaire_depuis_attribution(
        bilan_foyer.cle_membre(autre), porteur_en_tete
    )

    def a_l_autre(valeur: Any) -> bool:
        """`autre` seul : « Commun », le foyer, un héritage genré, un membre
        inconnu ne le désignent pas (on ne devine jamais)."""
        return rang_autre != "foyer" and (
            titulaire_depuis_attribution(valeur, porteur_en_tete) == rang_autre
        )

    def detenu_par_garde(ligne: dict[str, Any]) -> bool:
        """Un bien à parts (ou démembré) dont `garde` est détentrice reste
        entier chez elle, même si sa pastille nomme l'autre."""
        return any(
            isinstance(d, dict)
            and titulaire_depuis_attribution(d.get("ref"), porteur_en_tete) == rang_garde
            for d in ligne.get("detenteurs") or []
        )

    for cle in CLES_LISTES:
        lignes = resultat.get(cle)
        if not isinstance(lignes, list):
            continue
        resultat[cle] = [
            ligne for ligne in lignes
            if not isinstance(ligne, dict)
            or not a_l_autre(ligne.get("attribution") or ligne.get("titulaire"))
            or detenu_par_garde(ligne)
        ]

    # Les montants à pastille (`<x>` et `<x>Attribution`) : vidés, et la
    # pastille repasse à « Commun », sinon elle nommerait un membre parti.
    for cle_attribution in bilan_foyer.CLES_ATTRIBUTION:
        if not a_l_autre(resultat.get(cle_attribution)):
            continue
        resultat[cle_attribution] = "Commun"
        # L'impôt est celui du foyer fiscal,
        # sa pastille d'avant n'est plus lue ; il se recopie avec la fiscalité.
        if cle_attribution == "impotRevenuAttribution":
            continue
        if cle_attribution == "societeAttribution":
            for cle in CLES_SOCIETE_PLATE:
                if cle in resultat:
                    resultat[cle] = ""
            if "detientSociete" in resultat:
                resultat["detientSociete"] = False
            continue
        champ = cle_attribution.removesuffix("Attribution")
        if champ in resultat:
            resultat[champ] = ""

    # Les montants en trois cases : celle de l'autre se vide.
    for champ in CHAMPS_TROIS_CASES:
        _, case1, case2 = bilan_foyer.cases_du_montant(champ)
        case_autre = {"personne1": case1, "personne2": case2}.get(rang_autre)
        if case_autre in resultat:
            resultat[case_autre] = ""
    # Les cases par personne d'une autre charge, de même.
    case_autre = {"personne1": "montantPersonne1", "personne2": "montantPersonne2"}.get(rang_autre)
    for ligne in _autres_charges(resultat):
        if case_autre in ligne:
            ligne[case_autre] = ""

    if rang_garde == "personne2":
        _passer_en_tete(resultat)
    return resultat


def _passer_en_tete(resultat: dict[str, Any]) -> None:
    """Les positions du volet commun, permutées : `garde` était en position
    2, elle est seule et donc en 1. Même table que `permuterTitulaires`
    (`FicheClient.tsx`), complétée des positions héritées des attributions,
    des cases et des détenteurs. L'état civil est personnel et n'y est pas :
    la ligne propre de `garde` la nomme déjà en `personne1`."""
    for champ in CHAMPS_TROIS_CASES:
        _, case1, case2 = bilan_foyer.cases_du_montant(champ)
        if case1 in resultat or case2 in resultat:
            resultat[case1], resultat[case2] = (
                resultat.get(case2, ""), resultat.get(case1, ""),
            )
    for ligne in _autres_charges(resultat):
        if "montantPersonne1" in ligne or "montantPersonne2" in ligne:
            ligne["montantPersonne1"], ligne["montantPersonne2"] = (
                ligne.get("montantPersonne2", ""), ligne.get("montantPersonne1", ""),
            )
    for cle_attribution in bilan_foyer.CLES_ATTRIBUTION:
        if cle_attribution in resultat:
            resultat[cle_attribution] = _permuter(resultat[cle_attribution])
    for cle in CLES_LISTES:
        lignes = resultat.get(cle)
        if not isinstance(lignes, list):
            continue
        for ligne in lignes:
            if not isinstance(ligne, dict):
                continue
            for champ in ("attribution", "titulaire", "dirigeantTitulaire"):
                if champ in ligne:
                    ligne[champ] = _permuter(ligne[champ])
            for detenteur in ligne.get("detenteurs") or []:
                if isinstance(detenteur, dict) and "ref" in detenteur:
                    detenteur["ref"] = _permuter(detenteur["ref"])


def _autres_charges(resultat: dict[str, Any]) -> list[dict[str, Any]]:
    """Les lignes « Autre » des charges, et leurs cases par personne."""
    lignes = resultat.get("autresChargesLignes")
    return [ligne for ligne in lignes if isinstance(ligne, dict)] if isinstance(lignes, list) else []


def _renseigne(valeur: Any) -> bool:
    if isinstance(valeur, str):
        return valeur.strip() != ""
    return valeur not in (None, [], {})


def conjoint_a_jour(ancien: Any, etat_civil_autre: Any) -> dict[str, Any]:
    """Le bloc conjoint (`personne2`) d'une fiche seule après la séparation :
    l'état civil que l'autre membre tenait sur SA ligne (`personne1`) posé
    sur l'ancien bloc. Ce que l'autre a renseigné l'emporte ; un champ qu'il
    a laissé vide garde l'ancienne saisie. Pur."""
    resultat = copy.deepcopy(ancien) if isinstance(ancien, dict) else {}
    if isinstance(etat_civil_autre, dict):
        resultat.update(
            {
                cle: copy.deepcopy(valeur)
                for cle, valeur in etat_civil_autre.items()
                if _renseigne(valeur)
            }
        )
    return resultat


@dataclass(frozen=True)
class BilanAvantSeparation:
    """Ce qu'un membre lisait juste avant la séparation."""

    donnees: dict[str, Any]
    porteur_en_tete: list[uuid.UUID]
    porteur: bool
    # Deux bilans remplis, aucun choix posé : le foyer n'a jamais été unifié,
    # chacun lit déjà sa propre ligne (`bilan_foyer.resoudre`, règle 5).
    choix_requis: bool = False


def lire_avant_separation(
    session: SessionSql, personne: Personne
) -> dict[uuid.UUID, BilanAvantSeparation]:
    """Le bilan composé et l'ordre des positions de CHAQUE membre du foyer de
    `personne`, avant que le lien ne soit défait. Vide hors foyer."""
    if personne.foyer_id is None:
        return {}
    membres = session.execute(
        sa.select(Personne).where(Personne.foyer_id == personne.foyer_id)
    ).scalars().all()
    lus = {}
    for membre in membres:
        reference = bilan_foyer.resoudre(session, None, membre)
        lus[membre.id] = BilanAvantSeparation(
            donnees=bilan_foyer.lire_bilan(session, None, membre),
            porteur_en_tete=[
                m.id for m in bilan_foyer.membres_porteur_en_tete(reference)
            ],
            porteur=reference.personne_id == membre.id,
            choix_requis=reference.choix_requis,
        )
    return lus


def reposer_apres_separation(
    session: SessionSql, lus: dict[uuid.UUID, BilanAvantSeparation]
) -> None:
    """Remplace la ligne de chaque membre sorti du foyer par son bilan
    séparé, son bloc conjoint (`personne2`) mis à jour de l'état civil de
    l'autre (`conjoint_a_jour`). Le non-porteur voit d'abord sa ligne archivée
    (`bilan_foyer.archiver_avant_foyer`) ; le porteur n'en a pas besoin, son
    bilan EST celui du foyer. Un membre resté dans un foyer n'est pas touché.

    En attente d'un choix de bilan (`choix_requis`), rien ne bouge : chaque
    ligne porte déjà le bilan propre de son membre, intact, et le séparer en
    retirerait les éléments attribués au conjoint sans archive.

    `autre` : le premier des autres membres dans l'ordre des positions. Un
    foyer de plus de deux membres (d'avant le plafond de deux) laisse le
    troisième hors des positions : ses éléments se lisent au foyer et
    restent, on ne retire que ce qu'on sait attribuer."""
    for personne_id, lu in lus.items():
        personne = session.get(Personne, personne_id)
        if personne is None or personne.foyer_id is not None or lu.choix_requis:
            continue
        autres = [m for m in lu.porteur_en_tete if m != personne_id]
        if not autres:
            continue
        separe = bilan_separe(lu.donnees, personne_id, autres[0], lu.porteur_en_tete)
        lu_autre = lus.get(autres[0])
        if lu_autre is not None:
            separe["personne2"] = conjoint_a_jour(
                separe.get("personne2"), lu_autre.donnees.get("personne1")
            )
        if not lu.porteur:
            bilan_foyer.archiver_avant_foyer(session, personne_id, separe)
        with bilan_foyer.ecrire_bilan(session, None, personne) as ecriture:
            ecriture.donnees.clear()
            ecriture.donnees.update(separe)
