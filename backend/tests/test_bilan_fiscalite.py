"""Les revenus du foyer et la TMI retenus par le bilan imprimé, jumeaux de
l'écran (`lib/impot-revenu.ts`).

La TMI retenue est la SAISIE du CGP (depuis l'avis), rien d'autre ;
la tranche calculée (`tmi_calculee`) n'est lue par aucun document.
« Revenus du foyer » est le total des lignes de « Revenus »,
non modifiable ; une ancienne saisie (`revenusFoyer`) n'est plus lue.

Barème des revenus 2025 (`parametres_bilan.defauts`) : 0 % jusqu'à 11 600,
11 % jusqu'à 29 579, 30 % jusqu'à 84 577, 41 % jusqu'à 181 917, 45 % au-delà.
"""

import json
from pathlib import Path

import pytest

from app.services import bilan_fiscalite, bilan_revenus, parametres_bilan

PARAMETRES = parametres_bilan.defauts()
ANNEE = 2026

# Le bilan imprimé recalcule les parts que
# l'écran montre (`partsRetenuesDeLaFiche`, `lib/parts-fiscales`) ; mêmes cas
# que `parts-fiscales.test.ts`.
CORPUS_PARTS = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
    .read_text(encoding="utf-8")
)["parts_fiscales"]["cas"]


@pytest.mark.parametrize("cas", CORPUS_PARTS, ids=lambda c: c["nom"])
def test_les_parts_retenues_sont_celles_de_l_ecran(cas: dict) -> None:
    assert bilan_fiscalite.parts_retenues(cas["fiche"]) == cas["parts"]


# Le revenu imposable estimé et la TMI estimée de l'étiquette Fiscalité,
# mêmes cas que `estimation-impot.test.ts` (foyer de démonstration).
FISCALITE_ESTIMEE = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
    .read_text(encoding="utf-8")
)["fiscalite_estimee"]


@pytest.mark.parametrize("cas", FISCALITE_ESTIMEE["cas"], ids=lambda c: c["nom"])
def test_le_revenu_imposable_et_la_tmi_estimes_sont_ceux_de_l_ecran(cas: dict) -> None:
    parametres = parametres_bilan.defauts()
    parametres["revenus"] = {**parametres["revenus"], **FISCALITE_ESTIMEE["parametres_revenus"]}
    fiche, annee = cas["fiche"], FISCALITE_ESTIMEE["annee"]
    revenus = bilan_revenus.synthese(fiche, parametres)
    bareme, _, _ = bilan_fiscalite.bases_du_foyer(fiche, revenus)
    assert bareme - bilan_fiscalite._deductions_en_cours(fiche, annee) == cas["revenu_imposable"]
    assert bilan_fiscalite.parts_retenues(fiche) == cas["parts"]
    assert bilan_fiscalite.tmi_calculee(fiche, revenus, parametres, annee) == cas["tmi"]


def _revenus(fiche: dict) -> dict:
    return bilan_revenus.synthese(fiche, PARAMETRES)


def _salaire(net: str) -> dict:
    return {
        "id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
        "libelle": "Salaire", "montant_net": net,
    }


def test_les_revenus_du_foyer_sont_la_somme_des_revenus_avant_abattements() -> None:
    fiche = {"revenus": [_salaire("50 000")]}
    assert bilan_fiscalite.revenus_du_foyer_calcules(_revenus(fiche)) == 50000


def test_un_rachat_d_assurance_vie_ne_compte_que_sa_part_imposable() -> None:
    """Le capital d'un rachat n'est pas
    un revenu ; seule la part imposable saisie compte, rien sinon. Mêmes cas
    que `impot-revenu.test.ts`."""
    rachat = {"id": "r", "titulaire": "personne1", "categorie": "rachats_assurance_vie",
              "regime": "pfu", "montant_net": "30000"}
    fiche = {"revenus": [_salaire("50000"), rachat]}
    assert bilan_fiscalite.revenus_du_foyer_calcules(_revenus(fiche)) == 50000
    fiche = {"revenus": [_salaire("50000"), {**rachat, "montant_imposable": "4000"}]}
    assert bilan_fiscalite.revenus_du_foyer_calcules(_revenus(fiche)) == 54000


def test_une_ancienne_saisie_des_revenus_du_foyer_n_est_plus_lue() -> None:
    """Un total ne se modifie pas à la main."""
    fiche = {"revenus": [_salaire("50 000")], "revenusFoyer": "60 000"}
    assert bilan_fiscalite.revenus_du_foyer_calcules(_revenus(fiche)) == 50000
    bareme, _, _ = bilan_fiscalite.bases_du_foyer(fiche, _revenus(fiche))
    assert bareme == 45000
    sans_ligne = {"revenusFoyer": "93 000", "nbParts": "1"}
    assert bilan_fiscalite.bases_du_foyer(sans_ligne, _revenus(sans_ligne)) == (0, 0, False)


def test_la_tmi_retenue_est_la_seule_saisie() -> None:
    """Sans saisie, aucune TMI, même quand les revenus la situent."""
    fiche = {"revenus": [_salaire("50 000")], "nbPartsSaisi": "1"}
    assert bilan_fiscalite.tmi_retenue(fiche) is None
    assert bilan_fiscalite.tmi_retenue({**fiche, "tmi": "41%"}) == "41"
    assert bilan_fiscalite.tmi_retenue({**fiche, "tmi": "30"}) == "30"
    assert bilan_fiscalite.tmi_retenue({**fiche, "tmi": "  "}) is None


def test_la_tranche_calculee_suit_le_quotient_familial_et_les_deductions_en_cours() -> None:
    # 50 000 - 10 % = 45 000 pour une part : tranche à 30 %.
    une_part = {"revenus": [_salaire("50 000")], "nbPartsSaisi": "1"}
    assert bilan_fiscalite.tmi_calculee(une_part, _revenus(une_part), PARAMETRES, ANNEE) == 30
    # 45 000 sur 2 parts (un couple marié) : 22 500, tranche à 11 %.
    deux_parts = {"revenus": [_salaire("50 000")], "situationMatrimoniale": "Marié(e)"}
    assert bilan_fiscalite.tmi_calculee(deux_parts, _revenus(deux_parts), PARAMETRES, ANNEE) == 11
    # 105 000 - 10 % = 94 500 ; une déduction de 15 000 en cours la ramène à 79 500 (30 %),
    # une déduction échue ne compte pas.
    fiche = {
        "revenus": [_salaire("105 000")], "nbPartsSaisi": "1",
        "dispositifsDeductions": [
            {"dispositif": "Versements PER", "montant": "15 000", "anneeFin": ""},
            {"dispositif": "Ancien", "montant": "50 000", "anneeFin": "2020"},
        ],
    }
    assert bilan_fiscalite.tmi_calculee(fiche, _revenus(fiche), PARAMETRES, ANNEE) == 30


def test_une_fiche_d_avant_calcule_sa_tranche_sur_son_revenu_fiscal_de_reference() -> None:
    fiche = {"revenuFiscalReference": "60 000", "nbPartsSaisi": "1"}
    assert bilan_fiscalite.tmi_calculee(fiche, _revenus(fiche), PARAMETRES, ANNEE) == 30


def test_le_revenu_fiscal_de_reference_n_est_pas_un_revenu_du_foyer() -> None:
    """La somme des lignes de « Revenus », rien d'autre."""
    fiche = {"revenuFiscalReference": "48 000"}
    assert bilan_fiscalite.revenus_du_foyer_calcules(_revenus(fiche)) == 0


def test_les_parts_de_la_tranche_sont_celles_de_l_ecran_jamais_le_nb_parts_stocke() -> None:
    """Parts imprimées recalculées : la tranche lit les parts retenues
    (`parts_retenues`), comme l'escalier de l'écran
    (`partsRetenuesDeLaFiche`). Le `nbParts` stocké, périmé sur les fiches
    anciennes, n'est pas lu : un couple sans lui garde ses 2 parts (jamais
    une part supposée), un `nbParts` faux ne compte pas."""
    fiche = {"revenus": [_salaire("50 000")], "situationMatrimoniale": "Marié(e)"}
    assert bilan_fiscalite.tmi_calculee(fiche, _revenus(fiche), PARAMETRES, ANNEE) == 11
    perime = {**fiche, "nbParts": "1"}
    assert bilan_fiscalite.tmi_calculee(perime, _revenus(perime), PARAMETRES, ANNEE) == 11
    saisi = {**perime, "nbPartsSaisi": "1"}
    assert bilan_fiscalite.tmi_calculee(saisi, _revenus(saisi), PARAMETRES, ANNEE) == 30


def test_sans_revenu_ni_saisie_pas_de_tmi() -> None:
    assert bilan_fiscalite.tmi_retenue({}) is None
    assert bilan_fiscalite.tmi_calculee({}, _revenus({}), PARAMETRES, ANNEE) is None
    assert bilan_fiscalite.revenus_du_foyer_calcules(_revenus({})) == 0


def test_un_bien_au_reel_rend_le_meme_net_partout() -> None:
    """15 000 de loyers, 8 000 de charges déductibles, 67 000 de salaire. La
    ligne de Revenus dit le loyer brut, 15 000, le total 82 000, les revenus du foyer
    82 000 ; l'imposable du bien reste 7 000. Jumeau de
    `revenus-foncier-reel-coherent.test.ts`."""
    fiche = {
        "revenus": [_salaire("67 000")],
        "biensImmobiliers": [{
            "type": "Investissement locatif", "description": "T2", "loyerAnnuel": "15000",
            "regimeFiscalLoyers": "reel", "chargesDeductibles": "8000", "attribution": "personne1",
        }],
    }
    revenus = _revenus(fiche)
    loyer = next(d for d in revenus["lignes"] if d["origine"] == "bien_locatif")
    assert (loyer["net"], loyer["imposable"], loyer["net_estime"]) == (15000, 7000, False)
    assert revenus["foyer"]["net"] == 82000
    assert bilan_fiscalite.revenus_du_foyer_calcules(revenus) == 82000


def test_au_micro_le_net_avant_abattement_est_le_loyer() -> None:
    fiche = {"biensImmobiliers": [{
        "type": "Investissement locatif", "loyerAnnuel": "15000", "regimeFiscalLoyers": "micro",
    }]}
    loyer = _revenus(fiche)["lignes"][0]
    assert (loyer["net"], loyer["imposable"]) == (15000, 10500)
