"""L'écran et le bilan imprimé, sur la même fiche.

Le corpus `tools/cas_reference_bilan.json`
ne couvrait ni les lignes dérivées des biens, ni le total des charges, ni le
patrimoine : des charges d'un bien au réel déduites deux fois au bilan
imprimé, ou des revenus nets du support R1 exceptionnels compris, y seraient
passés. Mêmes cas, mêmes chiffres que `frontend/src/test/parite-bilan-imprime.test.ts`.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.services import bilan_credits, bilan_precaution, bilan_revenus
from app.services.rapports import donnees_bilan

CAS = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
    .read_text(encoding="utf-8")
)["bilan_ecran_imprime"]["cas"]


@pytest.mark.parametrize("cas", CAS, ids=lambda c: c["nom"])
def test_l_ecran_et_l_imprime_disent_le_meme_chiffre(cas: dict) -> None:
    fiche = cas["fiche"]
    au = date.fromisoformat(cas["au"])
    assert round(bilan_precaution.charges_courantes_annuelles(fiche), 2) == cas["charges_courantes"]
    assert round(bilan_precaution.charge_emprunt_annuelle(fiche), 2) == cas["charge_emprunt"]
    assert round(bilan_precaution.patrimoine_financier(fiche), 2) == cas["patrimoine_financier"]
    credits = bilan_credits.synthese(fiche, au=au)
    assert round(donnees_bilan._passif(fiche, credits), 2) == cas["passif"]
    # La charge d'emprunt du bilan imprimé (`rapports/bilan._charge_emprunt_imprimee`) :
    # douze fois le total « Mensualités » du tableau des crédits.
    par_mois = credits["mensualites_saisies_par_mois"]
    imprimee = (par_mois or 0.0) * 12 if credits["lignes"] else bilan_precaution.charge_emprunt_annuelle(fiche)
    assert round(imprimee, 2) == cas["charge_emprunt"]
    charges = bilan_precaution.charges_du_foyer(fiche, imprimee)
    assert {cle: round(v, 2) for cle, v in charges.items()} == cas["charges_du_foyer"]
    revenus = bilan_revenus.synthese(fiche)
    assert round(revenus["net_recurrent"], 2) == cas["net_recurrent"]
    assert round(revenus["foyer"]["net"], 2) == cas["net_foyer"]
    # Les loyers bruts (70 %), facultatifs dans le corpus.
    if "brut_locatif" in cas:
        assert round(revenus["brut_locatif"], 2) == cas["brut_locatif"]
    # L'imposable du foyer et le net par titulaire, facultatifs.
    if "imposable_foyer" in cas:
        assert round(revenus["foyer"]["imposable"], 2) == cas["imposable_foyer"]
    if "net_par_titulaire" in cas:
        assert {t: round(v["net"], 2) for t, v in revenus["par_titulaire"].items()} == cas["net_par_titulaire"]
    derivees = [
        {"source": ligne["source"], "net": round(ligne["net"], 2)}
        for ligne in revenus["lignes"] if ligne["origine"] == "bien_locatif"
    ]
    assert derivees == cas["lignes_derivees"]


def test_une_ligne_recurrent_null_est_recurrente_comme_a_l_ecran() -> None:
    """`recurrent: null` valait non récurrent ici et
    récurrent à l'écran (`?? true`) ; les revenus nets du bilan imprimé
    perdaient la ligne."""
    fiche = {"revenus": [{"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
                          "montant_net": "50000", "recurrent": None}]}
    assert bilan_revenus.synthese(fiche)["net_recurrent"] == 50000
    assert bilan_revenus.synthese(
        {"revenus": [{**fiche["revenus"][0], "recurrent": False}]}
    )["net_recurrent"] == 0


def test_une_date_iso_a_un_chiffre_donne_le_meme_age_qu_a_l_ecran() -> None:
    """« 1986-5-12 » donnait 40 ans à l'écran
    (`ageDepuis`) et aucun âge ici."""
    from app.services.bilan_retraite import age_depuis

    assert age_depuis("1986-5-12", date(2026, 11, 24)) == 40
    assert age_depuis("1986-05-12", date(2026, 11, 24)) == 40
    assert age_depuis("1986-13-12", date(2026, 11, 24)) is None
