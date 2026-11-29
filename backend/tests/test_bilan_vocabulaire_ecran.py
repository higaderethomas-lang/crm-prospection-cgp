"""L'imprimé nomme comme l'écran.

Le bilan imprimé ne dit pas « Titulaire » quand toute la fiche dit
« Détenteur », ni « Capital dû » quand la liste des crédits dit « Restant
dû », ni « Valeur estimée » quand les fenêtres disent « Valorisation », ni
« Nature », « Enveloppe » ou « Support » quand la fenêtre d'un actif dit
« Type ». Une même donnée, un même nom, de l'écran au papier.

Personnages du roster fictif fermé : Géraldine et Pierre VASSEUR.
"""

import re

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from tests.test_rapport_bilan import _bilan_dense, _rendre

#: Les mots de l'imprimé d'avant, absents de l'écran pour la même donnée.
ANCIENS = ("Titulaire", "Capital dû", "Valeur estimée", "Valeur", "Nature", "Enveloppe", "Support")


def _entetes(html: str) -> list[list[str]]:
    """Les en-têtes de chaque tableau du document, dans l'ordre."""
    return [
        re.findall(r"<th>(.*?)</th>", thead)
        for thead in re.findall(r"<thead>(.*?)</thead>", html, re.S)
    ]


def _document(session: SessionSql, utilisateur: Utilisateur) -> str:
    fiche = _bilan_dense()
    fiche["placementsFinanciers"].append(
        {"type": "Or physique", "libelle": "Lingots", "encours": "18 000",
         "bloc": "alternatifs", "attribution": "Commun"},
    )
    return _rendre(session, utilisateur, fiche)


def test_les_tableaux_du_patrimoine_parlent_comme_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    entetes = _entetes(_document(session, utilisateur_dev))

    assert ["Bien", "Type", "Détenteur", "Valorisation", "Restant dû", "Loyers"] in entetes
    assert ["Type", "Établissement", "Détenteur", "Montant"] in entetes
    assert [
        "Type", "Établissement", "Détenteur", "Ouverture", "Versement initial",
        "Par mois", "Rendement", "Valorisation",
    ] in entetes
    assert ["Désignation", "Type", "Détenteur", "Valorisation"] in entetes


def test_le_tableau_des_credits_dit_detenteur_et_restant_du(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    entetes = _entetes(_document(session, utilisateur_dev))
    credits = next(ligne for ligne in entetes if ligne[:2] == ["Objet", "Prêteur"])

    assert credits == [
        "Objet", "Prêteur", "Détenteur", "Capital emprunté", "Début", "Durée", "Taux", "Fin",
        "Restant dû", "Mensualités",
    ]


def test_plus_aucun_mot_d_avant_en_en_tete(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _document(session, utilisateur_dev)
    for mot in ANCIENS:
        assert f"<th>{mot}</th>" not in html, mot
    # Le sous-titre de l'immobilier suit les en-têtes, son titre celui de la carte.
    assert "valeur, dette" not in html
    assert "Patrimoine immobilier" in html


def test_la_colonne_type_dit_le_type_et_sa_precision(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Relecture : « Type » imprimait le libellé seul, quand l'écran sépare le
    type et sa précision (« Autre » puis « Précisez »)."""
    fiche = _bilan_dense()
    fiche["placementsFinanciers"] += [
        {"type": "Assurance-vie", "libelle": "Contrat Exemple 2", "etablissement": "Assureur Exemple",
         "encours": "40 000", "bloc": "investie", "attribution": "Commun"},
        {"type": "Autre", "libelle": "Compte épargne logement", "etablissement": "Banque Exemple",
         "encours": "5 000", "bloc": "disponibilites", "attribution": "Commun"},
    ]
    html = _rendre(session, utilisateur_dev, fiche)

    # L'espace avant le deux-points est insécable (`_saisi`).
    assert "<td>Assurance-vie\u00a0: Contrat Exemple 2</td>" in html
    assert "<td>Compte épargne logement</td>" in html
    assert "<td>Autre</td>" not in html
