"""La retraite du foyer (bloc Retraite).

Un gros sujet pour un CGP, et le plus absent des outils concurrents en
saisie structurée.

Ce que ces tests tiennent :
- l'arithmétique de projection, sur des cas vérifiables à la main ;
- ce que le module NE FAIT PAS : il ne recalcule pas les droits, il les lit
  du relevé de carrière, et `source` dit d'où vient chaque estimation ;
- ce qui est DÉJÀ constitué ne se redemande pas au client ;
- les revenus qui continuent à la retraite réduisent l'écart ;
- sans âge, aucun effort d'épargne n'est inventé.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.services import bilan_retraite as retraite
from app.services import parametres_bilan

P = parametres_bilan.defauts()
CORPUS = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
    .read_text(encoding="utf-8")
)["retraite"]


@pytest.mark.parametrize("cas", CORPUS["capital_pour_une_rente"], ids=lambda c: c["nom"])
def test_le_capital_necessaire_pour_une_rente(cas: dict) -> None:
    calcule = retraite.capital_pour_une_rente(
        cas["rente"], cas["annees"], cas["rendement_pct"]
    )
    assert round(calcule, 2) == cas["capital"]


@pytest.mark.parametrize("cas", CORPUS["effort_mensuel"], ids=lambda c: c["nom"])
def test_l_effort_mensuel_pour_un_capital(cas: dict) -> None:
    calcule = retraite.effort_mensuel_pour_un_capital(
        cas["capital"], cas["annees"], cas["rendement_pct"]
    )
    assert round(calcule, 2) == cas["effort"]


def test_le_capital_futur_compte_l_acquis_et_les_versements() -> None:
    """100 000 placés à 3 % pendant 20 ans, plus 500 par mois."""
    assert round(retraite.capital_futur(100000, 500, 20, 3.0), 2) == 346226.5
    # Sans durée, rien ne capitalise : c'est l'encours d'aujourd'hui.
    assert retraite.capital_futur(100000, 500, 0, 3.0) == 100000


# --- L'analyse du besoin --------------------------------------------------


def _fiche(**champs):
    return {
        "retraiteDroits": [
            {"titulaire": "personne1", "age_actuel": "45", "age_depart_souhaite": "65",
             "trimestres_acquis": "100", "trimestres_requis": "172"},
        ],
        "retraitePensions": [
            {"titulaire": "personne1", "regime": "regime_general",
             "montant_brut_annuel": "24 000", "montant_net_annuel": "21 000",
             "source": "releve_officiel"},
        ],
        **champs,
    }


def test_le_taux_de_remplacement_et_l_ecart_a_combler() -> None:
    """Les trois chiffres du graphique que le conseiller montre au client :
    ce qu'il gagne, ce qu'il touchera, l'écart."""
    resume = retraite.synthese(_fiche(), {"net_recurrent": 60000}, P)
    assert resume["revenu_actuel"] == 60000.0
    assert resume["pensions_estimees"] == 21000.0
    # Cible par défaut : 70 % du revenu actuel.
    assert resume["revenu_cible"] == 42000.0
    assert round(resume["taux_remplacement_pct"], 2) == 35.0
    assert resume["ecart_annuel"] == 21000.0


def test_une_cible_en_montant_prime_sur_le_taux() -> None:
    resume = retraite.synthese(
        _fiche(retraiteCibleMode="montant", retraiteCibleMontant="50 000"),
        {"net_recurrent": 60000}, P,
    )
    assert resume["revenu_cible"] == 50000.0
    assert resume["ecart_annuel"] == 29000.0


def test_les_revenus_qui_CONTINUENT_reduisent_l_ecart() -> None:
    """« Prise en compte des revenus complémentaires à la retraite :
    revenus fonciers, rentes, dividendes de la holding. » Les oublier
    ferait vendre un besoin qui n'existe pas."""
    resume = retraite.synthese(
        _fiche(retraiteRevenusComplementaires="12 000"), {"net_recurrent": 60000}, P,
    )
    assert resume["ressources_retraite"] == 33000.0
    assert resume["ecart_annuel"] == 9000.0


def test_ce_qui_est_deja_constitue_ne_se_redemande_pas() -> None:
    """Sans cela, l'effort serait surestimé de tout ce qui est déjà là, et
    le conseiller passerait pour un vendeur."""
    sans = retraite.synthese(_fiche(), {"net_recurrent": 60000}, P)
    avec = retraite.synthese(
        # L'épargne retraite est celle du Patrimoine personnel.
        _fiche(placementsFinanciers=[
            {"bloc": "retraite", "type": "PER individuel", "attribution": "personne1",
             "encours": "150 000", "versementMensuel": "300"},
        ]),
        {"net_recurrent": 60000}, P,
    )
    assert avec["capital_necessaire"] == sans["capital_necessaire"]
    assert avec["capital_deja_constitue"] > 150000
    assert avec["capital_a_constituer"] < sans["capital_a_constituer"]
    assert avec["effort_epargne_mensuel"] < sans["effort_epargne_mensuel"]


def test_un_capital_deja_suffisant_ne_demande_plus_d_effort() -> None:
    """Le besoin est couvert : l'outil doit le DIRE, pas proposer un
    versement de plus."""
    resume = retraite.synthese(
        _fiche(placementsFinanciers=[
            {"bloc": "retraite", "type": "PER individuel", "attribution": "personne1",
             "encours": "900 000"},
        ]),
        {"net_recurrent": 60000}, P,
    )
    assert resume["capital_a_constituer"] == 0.0
    assert resume["effort_epargne_mensuel"] == 0.0


def test_sans_age_aucun_effort_n_est_invente() -> None:
    """Un effort d'épargne calculé sans savoir combien d'années restent
    serait un chiffre inventé, dans un document remis au client."""
    fiche = _fiche(retraiteDroits=[{"titulaire": "personne1", "age_depart_souhaite": "65"}])
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P)
    assert resume["annees_avant_depart"] is None
    assert resume["effort_epargne_mensuel"] is None
    # Le capital nécessaire, lui, ne dépend pas de l'âge : il se calcule.
    assert resume["capital_necessaire"] > 0


# --- L'âge de départ de l'état civil ---------------------------------------
#
# « Âge de départ à la retraite envisagé, utile pour l'approche retraite et le
# PER » : saisi à l'état civil, il doit servir au calcul, pas dormir sur la
# fiche. La section retraite, plus précise, prime quand elle le porte.

AUJOURD_HUI = date(2026, 11, 6)


def _fiche_etat_civil(droits, personne1):
    return _fiche(retraiteDroits=droits, personne1=personne1)


def test_l_age_de_depart_de_l_etat_civil_sert_au_calcul() -> None:
    fiche = _fiche_etat_civil(
        [{"titulaire": "personne1", "age_actuel": "45"}], {"ageDepartRetraite": "62"},
    )
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P, aujourdhui=AUJOURD_HUI)
    assert resume["annees_avant_depart"] == 17
    assert resume["par_titulaire"]["personne1"]["age_depart_souhaite"] == 62.0


def test_la_section_retraite_prime_sur_l_etat_civil() -> None:
    fiche = _fiche_etat_civil(
        [{"titulaire": "personne1", "age_actuel": "45", "age_depart_souhaite": "65"}],
        {"ageDepartRetraite": "62"},
    )
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P, aujourdhui=AUJOURD_HUI)
    assert resume["annees_avant_depart"] == 20


def test_l_age_actuel_se_deduit_de_la_date_de_naissance() -> None:
    fiche = _fiche_etat_civil(
        [{"titulaire": "personne1"}],
        {"dateNaissance": "15/03/1981", "ageDepartRetraite": "62"},
    )
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P, aujourdhui=AUJOURD_HUI)
    # 45 ans au 2026-11-06 : 62 - 45.
    assert resume["annees_avant_depart"] == 17
    assert resume["effort_epargne_mensuel"] is not None


def test_l_anniversaire_pas_encore_passe_ne_vieillit_pas_la_personne() -> None:
    fiche = _fiche_etat_civil(
        [{"titulaire": "personne1"}],
        {"dateNaissance": "20/12/1981", "ageDepartRetraite": "62"},
    )
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P, aujourdhui=AUJOURD_HUI)
    # 44 ans : l'anniversaire du 20 décembre n'a pas eu lieu.
    assert resume["annees_avant_depart"] == 18


def test_une_date_illisible_n_invente_aucun_age() -> None:
    fiche = _fiche_etat_civil(
        [{"titulaire": "personne1"}],
        {"dateNaissance": "n'importe quoi", "ageDepartRetraite": "62"},
    )
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P, aujourdhui=AUJOURD_HUI)
    assert resume["annees_avant_depart"] is None
    assert resume["effort_epargne_mensuel"] is None


def test_le_conjoint_lit_son_propre_etat_civil() -> None:
    fiche = _fiche(
        retraiteDroits=[{"titulaire": "personne2", "age_actuel": "50"}],
        personne1={"ageDepartRetraite": "60"},
        personne2={"ageDepartRetraite": "63"},
    )
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P, aujourdhui=AUJOURD_HUI)
    assert resume["par_titulaire"]["personne2"]["annees_avant_depart"] == 13


# --- Ce que le module NE FAIT PAS -----------------------------------------


def test_les_droits_se_LISENT_ils_ne_se_recalculent_pas() -> None:
    """L'âge du taux plein et les trimestres requis dépendent de la loi et
    de la caisse : les recalculer donnerait un chiffre faux le jour d'une
    réforme, dans un document opposable. Ils viennent du relevé."""
    resume = retraite.synthese(_fiche(), {"net_recurrent": 60000}, P)
    personne = resume["par_titulaire"]["personne1"]
    assert personne["trimestres_acquis"] == 100
    assert personne["trimestres_requis"] == 172
    assert personne["annees_avant_depart"] == 20


def test_la_source_la_moins_sure_commande_le_discours() -> None:
    """La source conditionne le niveau de prudence du discours dans les
    documents. Une pension faite d'un relevé et d'une
    estimation ne s'annonce pas comme un relevé."""
    fiche = _fiche(retraitePensions=[
        {"titulaire": "personne1", "montant_brut_annuel": "20 000", "source": "releve_officiel"},
        {"titulaire": "personne1", "montant_brut_annuel": "4 000", "source": "saisie_cgp"},
    ])
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P)
    assert resume["par_titulaire"]["personne1"]["pensions"]["source"] == "saisie_cgp"


def test_une_pension_sans_net_compte_son_brut_plutot_que_zero() -> None:
    """Rendre zéro ferait disparaître une pension du bilan."""
    fiche = _fiche(retraitePensions=[
        {"titulaire": "personne1", "montant_brut_annuel": "24 000", "source": "releve_officiel"},
    ])
    resume = retraite.synthese(fiche, {"net_recurrent": 60000}, P)
    assert resume["pensions_estimees"] == 24000.0


# --- Les hypothèses -------------------------------------------------------


def test_les_hypotheses_voyagent_avec_le_resultat() -> None:
    """« Toutes les hypothèses doivent être affichées et modifiables,
    jamais cachées dans le code, et reprises en pied de page des documents
    générés. »"""
    resume = retraite.synthese(_fiche(), {"net_recurrent": 60000}, P)
    cles = {h["cle"] for h in resume["hypotheses"]}
    assert "retraite.rendement_annuel_pct" in cles
    assert "retraite.duree_restitution_annees" in cles
    assert all(h["libelle"] and h["valeur"] is not None for h in resume["hypotheses"])


def test_un_cabinet_qui_change_ses_hypotheses_change_la_projection() -> None:
    prudent = parametres_bilan.fusionner({"retraite": {"rendement_annuel_pct": 1.0}})
    optimiste = parametres_bilan.fusionner({"retraite": {"rendement_annuel_pct": 6.0}})
    effort_prudent = retraite.synthese(_fiche(), {"net_recurrent": 60000}, prudent)
    effort_optimiste = retraite.synthese(_fiche(), {"net_recurrent": 60000}, optimiste)
    assert effort_prudent["effort_epargne_mensuel"] > effort_optimiste["effort_epargne_mensuel"]


def test_le_plafond_per_se_lit_il_ne_se_calcule_pas() -> None:
    """Il dépend de revenus que le bilan ne porte pas tous : il se saisit
    depuis l'avis d'imposition, reports des trois années comprises."""
    plafond = retraite.plafond_per_disponible([
        {"plafond_disponible": "4 000", "reports_anterieurs": "8 000",
         "deductibilite_utilisee": "3 000"},
    ])
    assert plafond["disponible"] == 9000.0


def test_un_bilan_vide_ne_leve_pas() -> None:
    resume = retraite.synthese({}, None, P)
    assert resume["pensions_estimees"] == 0.0
    assert resume["taux_remplacement_pct"] is None
    assert resume["effort_epargne_mensuel"] is None
