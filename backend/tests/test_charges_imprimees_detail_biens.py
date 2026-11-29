"""Au « détail des biens » de l'imprimé, la colonne Charges dit les frais
que les revenus retiennent, au réel choisi comme au réel de droit (régime
non choisi, loyers fonciers du foyer au-dessus de 15 000 EUR). Jamais « - »
pour un bien au réel retenu dont les 4 000 EUR de frais comptent."""

from app.services import bilan_revenus
from app.services.rapports.bilan import _detail_des_biens


def _charges(ligne: list[str]) -> str:
    return ligne[-1].replace(" ", " ").replace("\xa0", " ")


def test_reel_de_droit_les_frais_s_impriment():
    sci = {"description": "Bureaux", "loyerAnnuel": "12000", "chargesDeductibles": "4000", "adresse": "Tours"}
    t3 = {"description": "T3", "loyerAnnuel": "20000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "11000"}
    biens = [sci, t3]
    assert bilan_revenus.charges_retenues_du_bien(sci, biens) == 4000
    lignes = {ligne[0]: ligne for ligne in _detail_des_biens(biens)}
    assert _charges(lignes["Bureaux"]) == "4 000 €"
    assert _charges(lignes["T3"]) == "11 000 €"


def test_micro_de_droit_pas_de_frais():
    studio = {"description": "Studio", "loyerAnnuel": "9000", "chargesDeductibles": "3000", "adresse": "Blois"}
    assert bilan_revenus.charges_retenues_du_bien(studio, [studio]) == 0
    assert ">-<" in _charges(_detail_des_biens([studio])[0])


def test_micro_choisi_et_bien_non_loue():
    micro = {"loyerAnnuel": "30000", "regimeFiscalLoyers": "micro", "chargesDeductibles": "5000"}
    maison = {"type": "Résidence principale", "chargesDeductibles": "2000"}
    biens = [micro, maison]
    assert bilan_revenus.charges_retenues_du_bien(micro, biens) == 0
    assert bilan_revenus.charges_retenues_du_bien(maison, biens) == 0


def test_reel_choisi_sans_loyer_rien():
    vide = {"description": "Garage", "regimeFiscalLoyers": "reel", "chargesDeductibles": "2500"}
    assert bilan_revenus.charges_retenues_du_bien(vide, [vide]) == 0


def test_meuble_reel_de_droit_au_dela_du_micro_bic():
    meuble = {"description": "Meublé", "loyerAnnuel": "80000", "regimeLocatif": "bic", "chargesDeductibles": "5000"}
    assert bilan_revenus.charges_retenues_du_bien(meuble, [meuble]) == 5000
    assert _charges(_detail_des_biens([meuble])[0]) == "5 000 €"
    sous_le_seuil = {**meuble, "loyerAnnuel": "70000"}
    assert bilan_revenus.charges_retenues_du_bien(sous_le_seuil, [sous_le_seuil]) == 0


def test_seuil_franchi_par_une_ligne_fonciere_saisie():
    studio = {"description": "Studio", "loyerAnnuel": "9000", "chargesDeductibles": "3000", "adresse": "Blois"}
    scpi = [{"categorie": "fonciers", "montant_brut": "7000"}]
    assert bilan_revenus.charges_retenues_du_bien(studio, [studio], scpi) == 3000
    assert _charges(_detail_des_biens([studio], scpi)[0]) == "3 000 €"
