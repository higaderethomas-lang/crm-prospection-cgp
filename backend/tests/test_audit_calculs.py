"""Cas chiffrés à la main (oracle indépendant), gardés en non-régression.
Mêmes cas, mêmes chiffres que `frontend/src/test/calculs-chiffres-main.test.ts`.

- Fiscalité : la TMI du serveur (`tmi_calculee`, quotient plafonné) au
seuil exact et un euro au-dessus, de 1 à 5 parts ;
- loyers au brut : indicateurs du budget, plafond exact du
micro-foncier, centimes d'un bien à 60 / 40, espaces insécables ;
- une autre charge à trois montants, jusqu'au bilan imprimé ;
- un crédit à venir : hors passif et hors mensualités, à l'imprimé comme aux
charges annuelles du foyer.
"""

import re

import pytest
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_credits, bilan_fiscalite, bilan_precaution, bilan_revenus, parametres_bilan
from tests.test_rapport_bilan import _chiffres, _rendre

P = parametres_bilan.defauts()

situations = {
    "1 part": {"situationMatrimoniale": "Célibataire", "enfants": []},
    "1,5 part": {"situationMatrimoniale": "Célibataire", "enfants": [{"aCharge": True}]},
    "2 parts": {"situationMatrimoniale": "Marié(e)", "enfants": []},
    "2,5 parts": {"situationMatrimoniale": "Marié(e)", "enfants": [{"aCharge": True}]},
    "3 parts": {"situationMatrimoniale": "Pacsé(e)", "enfants": [{"aCharge": True}] * 2},
    "3,5 parts": {"situationMatrimoniale": "Divorcé(e)", "parentIsole": True, "enfants": [{"aCharge": True}] * 3},
    "4 parts": {"situationMatrimoniale": "Marié(e)", "enfants": [{"aCharge": True}] * 3},
    "5 parts": {"situationMatrimoniale": "Marié(e)", "enfants": [{"aCharge": True}] * 4},
}

# [foyer, parts, revenu imposable, TMI] : le seuil exact reste dans la tranche,
# un euro au-dessus passe à la suivante ; plafonnement : quotient aux parts de base.
CAS_FISCAUX = [
    ("1 part", 1, 11600, 0), ("1 part", 1, 11601, 11), ("1 part", 1, 100000, 41), ("1 part", 1, 181918, 45),
    ("1,5 part", 1.5, 17400, 0), ("1,5 part", 1.5, 17401, 11), ("1,5 part", 1.5, 100000, 41),
    ("2 parts", 2, 23200, 0), ("2 parts", 2, 23201, 11), ("2 parts", 2, 363834, 41), ("2 parts", 2, 363835, 45),
    ("2,5 parts", 2.5, 29000, 0), ("2,5 parts", 2.5, 29001, 11), ("2,5 parts", 2.5, 100000, 30),
    ("3 parts", 3, 34800, 0), ("3 parts", 3, 34801, 11), ("3 parts", 3, 100000, 30),
    ("3,5 parts", 3.5, 40600, 0), ("3,5 parts", 3.5, 40601, 11), ("3,5 parts", 3.5, 100000, 41),
    ("4 parts", 4, 46400, 0), ("4 parts", 4, 46401, 11), ("4 parts", 4, 100000, 30), ("4 parts", 4, 727669, 45),
    ("5 parts", 5, 58000, 0), ("5 parts", 5, 58001, 11), ("5 parts", 5, 100000, 30), ("5 parts", 5, 909586, 45),
]


@pytest.mark.parametrize(("foyer", "parts", "revenu", "tmi"), CAS_FISCAUX)
def test_tmi_du_serveur_au_seuil_et_au_dessus(foyer: str, parts: float, revenu: int, tmi: int) -> None:
    fiche = {**situations[foyer], "revenus": [{"id": "r", "titulaire": "personne1", "categorie": "divers",
                                            "montant_brut": str(revenu), "montant_net": str(revenu)}]}
    assert bilan_fiscalite.parts_retenues(fiche) == parts
    s = bilan_revenus.synthese(fiche, P)
    assert bilan_fiscalite.tmi_calculee(fiche, s, P, 2026) == tmi


def test_revenu_nul_pas_de_tmi() -> None:
    assert bilan_fiscalite.tmi_calculee({}, bilan_revenus.synthese({}, P), P, 2026) is None


SALAIRE = {"id": "s", "titulaire": "personne1", "categorie": "traitements_salaires", "montant_net": "36000"}
CREDIT = {"id": "c", "type": "auto", "titulaire": "personne1", "mensualite": "1000"}
LOC = {"type": "Investissement locatif", "description": "T2", "attribution": "personne1"}


def _budget(biens: list[dict]) -> tuple[dict, dict]:
    s = bilan_revenus.synthese({"biensImmobiliers": biens, "revenus": [SALAIRE]}, P)
    return s, bilan_credits.synthese({"credits": [CREDIT]}, revenus=s)


def test_budget_salaire_et_reel_10000_frais_5000() -> None:
    s, c = _budget([{**LOC, "loyerAnnuel": "10000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "5000"}])
    assert [s["net_recurrent"], s["net_locatif"], s["brut_locatif"]] == [46000, 10000, 10000]
    assert bilan_fiscalite.revenus_du_foyer_calcules(s) == 46000
    assert bilan_fiscalite.bases_du_foyer({}, s)[0] == 37400
    # 6 mois de 46 000 € (l'ancienne règle donnait 20 500 € sur 41 000).
    assert bilan_precaution.cible_proposee(s["net_recurrent"], P["revenus"]["mois_epargne_precaution"]) == 23000
    assert c["taux_endettement_pct"] == pytest.approx(12000 / 46000 * 100)
    # 36 000 + 10 000 x 70 % = 43 000 : inchangé.
    assert c["taux_endettement_bancaire_pct"] == pytest.approx(12000 / 43000 * 100)
    assert c["capacite_residuelle_mensuelle"] == pytest.approx(43000 / 12 * 0.35 - 1000)


def test_plafond_du_micro_foncier_au_centime() -> None:
    pile, _ = _budget([{**LOC, "loyerAnnuel": "7500", "chargesDeductibles": "3000"}, {**LOC, "loyerAnnuel": "7500"}])
    assert [[d["regime"], d["imposable"]] for d in pile["lignes"][1:]] == [["micro_foncier", 5250], ["micro_foncier", 5250]]
    dessus, _ = _budget([{**LOC, "loyerAnnuel": "7500,01", "chargesDeductibles": "3000"}, {**LOC, "loyerAnnuel": "7500"}])
    assert [[d["regime"], round(d["imposable"], 2), d["frais_reels"]] for d in dessus["lignes"][1:]] == [
        ["reel", 4500.01, 3000], ["reel", 7500, None],
    ]


def test_60_40_au_centime() -> None:
    s, _ = _budget([{**LOC, "loyerAnnuel": "10000,01", "regimeFiscalLoyers": "reel", "chargesDeductibles": "3333",
                     "detenteurs": [{"ref": "personne1", "part": "60"}, {"ref": "personne2", "part": "40"}]}])
    assert [[d["titulaire"], d["net"], d["frais_reels"], round(d["imposable"], 2)] for d in s["lignes"][1:]] == [
        ["personne1", 6000.01, 1999.8, 4000.21], ["personne2", 4000.0, 1333.2, 2666.8],
    ]


def test_espaces_insecables_et_decimales_50_50() -> None:
    s, _ = _budget([{**LOC, "loyerAnnuel": "10 000,50", "regimeFiscalLoyers": "reel",
                     "chargesDeductibles": "1 234,56",
                     "detenteurs": [{"ref": "personne1", "part": "50"}, {"ref": "personne2", "part": "50"}]}])
    assert [[d["net"], round(d["imposable"], 2)] for d in s["lignes"][1:]] == [[5000.25, 4382.97], [5000.25, 4382.97]]


def test_loyer_negatif_ou_texte_aucune_ligne_charges_negatives_ignorees() -> None:
    assert len(_budget([{**LOC, "loyerAnnuel": "-10000", "regimeFiscalLoyers": "reel"}])[0]["lignes"]) == 1
    assert len(_budget([{**LOC, "loyerAnnuel": "environ 10000", "regimeFiscalLoyers": "reel"}])[0]["lignes"]) == 1
    s, _ = _budget([{**LOC, "loyerAnnuel": "10000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "-5000"}])
    assert [s["lignes"][1]["imposable"], s["lignes"][1]["frais_reels"]] == [10000, None]


def test_trois_montants_et_ligne_d_avant() -> None:
    fiche = {"autresChargesLignes": [
        {"id": "a", "libelle": "Cantine", "montantPersonne1": "1 200", "montantPersonne2": "800,50", "montant": "300"},
        {"id": "b", "libelle": "Club", "montant": "900"},
    ]}
    assert bilan_precaution.autres_charges_lignes_annuelles(fiche) == 3200.5
    assert bilan_precaution.charges_du_foyer(fiche, 0)["total"] == 3200.5
    assert bilan_precaution.autres_charges_lignes_annuelles({"autresChargesLignes": [
        {"id": "a", "montantPersonne1": "-100", "montantPersonne2": "abc", "montant": "1 000"},
    ]}) == 900


def _texte(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _chiffres(html)))


def test_imprime_loyers_bruts_et_credit_a_venir(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    """Salaire 36 000 + réel 10 000 (frais 5 000) + micro 6 000 = 52 000 € ;
    charges : loyer 2 400 + Cantine 2 300,50 + Club 900 = 5 600,50, emprunts
    500 x 12 = 6 000 (la moto à venir n'y est pas), total 11 600,50."""
    fiche = {
        "biensImmobiliers": [
            {**LOC, "description": "T2 Tours", "attribution": "Commun", "valeur": "250000",
             "loyerAnnuel": "10000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "5000"},
            {**LOC, "description": "Studio Lyon", "valeur": "120000", "loyerAnnuel": "6000", "regimeFiscalLoyers": "micro"},
        ],
        "revenus": [SALAIRE],
        "loyerCharges": "2400",
        "autresChargesLignes": [
            {"id": "a", "libelle": "Cantine", "montantPersonne1": "1200", "montantPersonne2": "800,50", "montant": "300"},
            {"id": "b", "libelle": "Club", "montant": "900"},
        ],
        "credits": [
            {"id": "c1", "type": "auto", "titulaire": "personne1", "libelle": "Auto", "mensualite": "500",
             "capital_restant_du": "10000", "date_deblocage": "2024-01-01", "duree_mois": "48"},
            {"id": "c2", "type": "auto", "titulaire": "personne1", "libelle": "Moto", "mensualite": "300",
             "capital_initial": "15000", "date_deblocage": "2099-03-01", "duree_mois": "48"},
        ],
    }
    t = _texte(_rendre(session, utilisateur_dev, fiche))
    assert "Revenus nets du foyer 52 000 €" in t
    revenus = t.split("Revenus annuels")[1].split("Charges récurrentes")[0]
    assert "Revenus fonciers 10 000 € Réel 5 000 €" in revenus
    assert "Revenus fonciers 6 000 € Micro-foncier (30 %) -" in revenus
    assert "Total 52 000 € 5 000 €" in revenus
    assert "Loyer 2 400 € Autre : Cantine 2 301 € Autre : Club 900 €" in t
    charges = t.split("Charges annuelles du foyer")[1]
    assert "Charges récurrentes 5 601 € Emprunts 6 000 € Fiscalité 0 € Total 11 601 €" in charges
    credits = t.split("Restant dû Mensualités")[1]
    # La moto à venir imprime un tiret en restant dû, comme l'écran.
    # Sa mensualité dit « à venir » et son montant
    # futur, comme la sous-ligne de l'écran ; toujours hors du total.
    assert "Moto - Géraldine 15 000 € 03/2099 48 mois - 03/2103 - à venir : 300 €/mois" in credits
    assert "Total 10 000 € 500 €" in credits
