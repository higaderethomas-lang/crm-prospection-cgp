"""Zone « bilan » : jumelles serveur des calculs de la fiche (revenus, abattements, TMI du bilan imprimé). Valeurs attendues
calculées à la main (barème 2026, défauts de `parametres_bilan`)."""

import pytest

from app.services import bilan_fiscalite, bilan_revenus, parametres_bilan

P = parametres_bilan.defauts()


def _imposables(fiche):
    return [round(l["imposable"], 2) for l in bilan_revenus.synthese(fiche, P)["lignes"]]


@pytest.mark.parametrize(
    "ligne, imposable",
    [
        ({"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "30000"}, 27000),
        ({"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "4000"}, 3491),
        ({"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "200000"}, 185445),
        ({"categorie": "traitements_salaires", "titulaire": "personne1", "montant_brut": "45000"}, 31590),
        ({"categorie": "pensions_retraites", "titulaire": "personne1", "montant_net": "3000"}, 2546),
        ({"categorie": "pensions_retraites", "titulaire": "personne1", "montant_net": "60000"}, 55561),
        ({"categorie": "bnc", "regime": "micro_bnc", "titulaire": "personne1", "montant_net": "50000"}, 33000),
        ({"categorie": "bnc", "regime": "micro_bnc", "titulaire": "personne1", "montant_net": "600"}, 295),
        ({"categorie": "bic", "regime": "micro_bic", "sous_type": "vente", "titulaire": "personne1", "montant_net": "100000"}, 29000),
        ({"categorie": "fonciers", "regime": "micro_foncier", "titulaire": "foyer", "montant_net": "10000"}, 7000),
        ({"categorie": "rcm_dividendes", "regime": "bareme", "titulaire": "foyer", "montant_net": "10000"}, 6000),
        ({"categorie": "rcm_dividendes", "regime": "pfu", "titulaire": "foyer", "montant_net": "10000"}, 10000),
    ],
)
def test_imposable_par_ligne(ligne, imposable):
    assert _imposables({"revenus": [ligne]}) == [imposable]


def test_pensions_du_couple_plafond_du_foyer():
    fiche = {"revenus": [
        {"categorie": "pensions_retraites", "titulaire": "personne1", "montant_net": "30000"},
        {"categorie": "pensions_retraites", "titulaire": "personne2", "montant_net": "30000"},
    ]}
    assert _imposables(fiche) == [27780.5, 27780.5]


def test_synthese_foyer_et_loyer_derive():
    fiche = {
        "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "40000"}],
        "biensImmobiliers": [{"type": "Appartement", "loyerAnnuel": "12000"}],
    }
    s = bilan_revenus.synthese(fiche, P)
    # Le loyer du bien au micro compte pour ses
    # loyers en net avant impôt (12 000), plus pour 82,8 % (9 936) : 49 936 -> 52 000.
    assert round(s["net_recurrent"], 2) == 52000
    assert round(s["brut_locatif"], 2) == 12000
    assert round(s["foyer"]["imposable"], 2) == 36000 + 8400


def test_micro_foncier_s_apprecie_sur_le_foyer():
    """CGI art. 32 : 15 000 € de loyers bruts fonciers pour TOUT le foyer."""
    fiche = {"biensImmobiliers": [{"loyerAnnuel": "10000"}, {"loyerAnnuel": "10000"}]}
    regimes = [l["regime"] for l in bilan_revenus.lignes_derivees(fiche)]
    assert regimes == ["reel", "reel"]


def test_micro_foncier_du_foyer_compte_les_fonciers_saisis():
    """Une SCPI saisie dans Revenus (10 000) et un bien loué nu
    (10 000) font 20 000 € de fonciers bruts : le bien sort du micro. Jumelle
    de calculs-bilan.test.ts (front)."""
    scpi = {"id": "s", "origine": "saisie", "categorie": "fonciers", "titulaire": "foyer", "montant_net": "10000"}
    fiche = {"biensImmobiliers": [{"loyerAnnuel": "10000"}], "revenus": [scpi]}
    assert [l["regime"] for l in bilan_revenus.lignes_derivees(fiche)] == ["reel"]
    derivee = next(l for l in bilan_revenus.lignes_du_bilan(fiche) if l["origine"] == "bien_locatif")
    assert derivee["regime"] == "reel"


def test_micro_foncier_ligne_detachee_comptee_une_fois():
    """Une ligne qui `remplace` le loyer d'un bien en est la copie : 4 000 +
    10 000 restent sous le seuil."""
    detachee = {
        "id": "d", "origine": "saisie", "categorie": "fonciers", "titulaire": "foyer",
        "montant_brut": "10000", "remplace": "bien:1:loyer",
    }
    fiche = {"biensImmobiliers": [{"loyerAnnuel": "4000"}, {"loyerAnnuel": "10000"}], "revenus": [detachee]}
    assert bilan_revenus.lignes_derivees(fiche)[0]["regime"] == "micro_foncier"


@pytest.mark.parametrize(
    "fiche, attendu",
    [
        # 50 000 net de salaire = 45 000 imposables ; 1 part -> 30 %.
        ({"nbPartsSaisi": "1", "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "50000"}]}, "30"),
        # 2 parts -> 22 500 -> 11 %.
        ({"nbPartsSaisi": "2", "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "50000"}]}, "11"),
        # 14 000 de déductions : 45 000 - 14 000 = 31 000 / 1 -> 30 %.
        ({"nbPartsSaisi": "1", "dispositifsDeductions": [{"montant": "14000", "anneeFin": ""}],
          "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "50000"}]}, "30"),
        # 45 000 - 16 000 = 29 000 -> 11 %.
        ({"nbPartsSaisi": "1", "dispositifsDeductions": [{"montant": "16000", "anneeFin": ""}],
          "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "50000"}]}, "11"),
        # Déduction échue en 2025 : ignorée.
        ({"nbPartsSaisi": "1", "dispositifsDeductions": [{"montant": "16000", "anneeFin": "2025"}],
          "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "50000"}]}, "30"),
        # Sans parts saisies ni situation : les parts de l'état civil, une seule
        # (les parts de l'écran, jamais le `nbParts` stocké) -> 30 %.
        ({"revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "50000"}]}, "30"),
        # Dividendes au PFU seuls : rien au barème.
        ({"nbPartsSaisi": "1", "revenus": [{"categorie": "rcm_dividendes", "titulaire": "foyer", "montant_net": "50000"}]}, None),
        # RFR historique 42 000 à 1 part -> 30 %.
        ({"nbPartsSaisi": "1", "revenuFiscalReference": "42000"}, "30"),
        # Quotient sous 11 600 : 0 %.
        ({"nbPartsSaisi": "2", "revenus": [{"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "20000"}]}, "0"),
        # Des revenus du foyer saisis (sans ligne) ne sont plus lus.
        ({"nbPartsSaisi": "1", "revenusFoyer": "100000"}, None),
    ],
)
def test_tranche_calculee(fiche, attendu):
    """La tranche calculée n'est plus imprimée (`tmi_retenue` ne lit
    que la saisie) ; le calcul reste juste pour l'estimation indicative."""
    revenus = bilan_revenus.synthese(fiche, P)
    calculee = bilan_fiscalite.tmi_calculee(fiche, revenus, P, 2026)
    assert (f"{calculee:g}" if calculee is not None else None) == attendu
    assert bilan_fiscalite.tmi_retenue(fiche) is None


def test_revenus_du_foyer_avant_abattements():
    fiche = {"revenus": [
        {"categorie": "traitements_salaires", "titulaire": "personne1", "montant_net": "30000"},
        {"categorie": "rcm_dividendes", "titulaire": "foyer", "montant_net": "10000"},
    ]}
    assert bilan_fiscalite.revenus_du_foyer_calcules(bilan_revenus.synthese(fiche, P)) == 40000
