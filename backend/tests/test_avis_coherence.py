"""Un avis lu que l'avis lui-même contredit : la rubrique confondue tombe.

Appliqué après la fusion règle + modèle (`ecarter_les_rubriques_confondues`).
L'application ne lit pas la case de résidence alternée : elle vaut None.
Chiffres inventés, personnages fictifs.
"""

import pytest

from app.services.lecture_pieces.avis_imposition import ChampsAvis, Declarant
from app.services.lecture_pieces.plausibilite_fiscale import (
    parts_minimales,
    personnes_a_charge_plausibles,
    rcm_plausibles,
)
from app.services.lecture_pieces.relecture_avis import ecarter_les_rubriques_confondues

COUPLE = {
    "declarant_1": Declarant(nom="BARBIER", prenom="Yves"),
    "declarant_2": Declarant(nom="DUPONT", prenom="Anne"),
}


def _corriges(texte=None, **champs) -> tuple[list[str], ChampsAvis]:
    avis = ChampsAvis(**champs)
    return ecarter_les_rubriques_confondues(avis, texte), avis


# --- Personnes à charge contre les parts ---------------------------------------


def test_deux_personnes_a_charge_d_un_couple_a_deux_parts_et_demie_tombent():
    corriges, avis = _corriges(situation_familiale="marie", nombre_parts=2.5,
                               nombre_personnes_a_charge=2)
    assert "nombre_personnes_a_charge" in corriges
    assert avis.nombre_personnes_a_charge is None
    # Un second déclarant suffit aussi, sans situation lue.
    corriges, _ = _corriges(**COUPLE, nombre_parts=2.5, nombre_personnes_a_charge=2)
    assert "nombre_personnes_a_charge" in corriges


@pytest.mark.parametrize("champs", [
    {**COUPLE, "nombre_parts": 2.5, "nombre_personnes_a_charge": 1},
    {**COUPLE, "nombre_parts": 3, "nombre_personnes_a_charge": 2},
    # Un quart de part sans la case lue : une garde alternée, on ne juge pas.
    {**COUPLE, "nombre_parts": 2.25, "nombre_personnes_a_charge": 1},
    # Un parent isolé a plus de parts que le minimum : jamais moins.
    {"situation_familiale": "celibataire", "nombre_parts": 2, "nombre_personnes_a_charge": 1},
    # Le veuf avec un enfant garde le quotient du couple.
    {"situation_familiale": "veuf", "nombre_parts": 2.5, "nombre_personnes_a_charge": 1},
    # Sans parts lues, rien ne se juge.
    {**COUPLE, "nombre_personnes_a_charge": 4},
])
def test_un_compte_que_les_parts_permettent_reste(champs):
    corriges, avis = _corriges(**champs)
    assert "nombre_personnes_a_charge" not in corriges
    assert avis.nombre_personnes_a_charge == champs["nombre_personnes_a_charge"]


def test_le_minimum_des_parts_suit_le_rang_des_enfants():
    assert parts_minimales(0, couple=True) == 2
    assert parts_minimales(3, couple=True) == 4
    assert parts_minimales(3, couple=False) == 3
    assert personnes_a_charge_plausibles(2, 2.5, couple=True, alternes=None) is False
    assert personnes_a_charge_plausibles(2, None, couple=True) is True


def test_des_parts_impossibles_sont_relues_sur_leur_libelle():
    corriges, avis = _corriges("Nombre de parts : 2,5\n", nombre_parts=2.7)
    assert avis.nombre_parts == 2.5 and "nombre_parts" in corriges


# --- Revenus étrangers recopiés des capitaux mobiliers -------------------------

AVIS_AU_TAUX_FORFAITAIRE = """Avis d'impôt 2026 sur les revenus de l'année 2025
Revenu brut global 44 321
Revenu imposable 41 200
Revenus des valeurs et capitaux mobiliers 1 234 567
Revenu fiscal de référence 1 278 888
Impôt sur le revenu net avant taxes annexes 165 364
Impôt étranger imputé 123 456
"""
_FORFAITAIRE = dict(
    revenu_brut_global=44321, revenu_imposable=41200, revenu_fiscal_reference=1278888,
    revenus_capitaux_mobiliers=1234567, impot_net=165364,
)


def test_des_revenus_etrangers_egaux_aux_capitaux_mobiliers_sans_ligne_propre_sortent():
    corriges, avis = _corriges(AVIS_AU_TAUX_FORFAITAIRE, **_FORFAITAIRE,
                               revenus_etrangers=1234567)
    assert "revenus_etrangers" in corriges and avis.revenus_etrangers is None
    # Les valeurs imprimées restent, même hors des ratios habituels.
    assert (avis.revenu_fiscal_reference, avis.impot_net, avis.revenus_capitaux_mobiliers) == (
        1278888, 165364, 1234567,
    )


def test_des_revenus_etrangers_que_leur_ligne_imprime_restent():
    texte = AVIS_AU_TAUX_FORFAITAIRE + "Revenus de source étrangère 1 234 567\n"
    corriges, avis = _corriges(texte, **_FORFAITAIRE, revenus_etrangers=1234567)
    assert "revenus_etrangers" not in corriges and avis.revenus_etrangers == 1234567


def test_des_revenus_etrangers_d_un_autre_montant_restent():
    _, avis = _corriges(AVIS_AU_TAUX_FORFAITAIRE, **_FORFAITAIRE, revenus_etrangers=12000)
    assert avis.revenus_etrangers == 12000


# --- Capitaux mobiliers que le revenu fiscal de référence ne porte pas ----------


def test_la_regle_le_rfr_porte_toujours_les_capitaux_mobiliers():
    assert rcm_plausibles(1_511_838, 61_400) is False
    assert rcm_plausibles(1_511_838, 1_570_000) is True
    # La marge : CSG déductible au barème, abattement d'assurance-vie.
    assert rcm_plausibles(40_000, 30_000) is True
    assert rcm_plausibles(1_511_838, None) is True
    assert rcm_plausibles(1_511_838, 0) is True


def test_des_capitaux_mobiliers_hors_du_rfr_sont_retires():
    corriges, avis = _corriges(revenu_brut_global=55252, revenu_fiscal_reference=61400,
                               revenus_capitaux_mobiliers=1511838)
    assert "revenus_capitaux_mobiliers" in corriges
    assert avis.revenus_capitaux_mobiliers is None
    assert avis.revenu_fiscal_reference == 61400


def test_des_capitaux_mobiliers_dans_le_rfr_restent():
    corriges, avis = _corriges(revenu_fiscal_reference=98000, revenus_capitaux_mobiliers=12500)
    assert corriges == [] and avis.revenus_capitaux_mobiliers == 12500


# --- L'impôt net confondu avec une autre rubrique -------------------------------


def test_un_impot_egal_au_revenu_fiscal_sans_ligne_propre_sort():
    corriges, avis = _corriges("Revenu fiscal de référence 52 000\n",
                               revenu_fiscal_reference=52000, impot_net=52000)
    assert "impot_net" in corriges and avis.impot_net is None


def test_un_impot_que_sa_ligne_porte_reste():
    texte = "Revenu fiscal de référence 52 000\nImpôt sur le revenu net 52 000\n"
    corriges, avis = _corriges(texte, revenu_fiscal_reference=52000, impot_net=52000)
    assert "impot_net" not in corriges and avis.impot_net == 52000


def _avis_par_ocr(monkeypatch, texte: str, lu_par_le_modele: dict) -> dict:
    from app.config import reglages
    from app.services import mistral_ocr

    class ClientFactice:
        def __init__(self, *args, **kwargs):
            pass

        def ocr(self, contenu, mime):
            return texte

        def extraire(self, texte, schema):
            return lu_par_le_modele

    monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientFactice)
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")
    return mistral_ocr.analyser_piece(b"scan", "image/jpeg", "avis_imposition")


_AVIS_SANS_TMI = (
    "Avis d'impôt 2025 sur les revenus de l'année 2024\n"
    "| Revenu fiscal de référence | 62 400 |\n"
    "| Revenu net imposable | 60 000 |\n"
    "| Nombre de parts | 1 |\n"
)


def test_une_tmi_que_l_avis_n_imprime_pas_ne_se_propose_pas(monkeypatch):
    """Ne se proposent ni la tranche déduite du quotient familial (30 %
    ici), ni le taux que le modèle rend sans que le texte le porte."""
    champs = _avis_par_ocr(monkeypatch, _AVIS_SANS_TMI, {"taux_marginal_imposition": 11})
    assert "tmi" not in champs
    assert champs["revenuImposable"] == "60000"


def test_une_tmi_imprimee_lue_par_le_modele_se_propose(monkeypatch):
    texte = _AVIS_SANS_TMI + "| TMI | 30 |\n"
    champs = _avis_par_ocr(monkeypatch, texte, {"taux_marginal_imposition": 30})
    assert champs["tmi"] == "30%"


def test_un_libelle_coupe_par_l_ocr_reste_une_tmi_imprimee(monkeypatch):
    texte = _AVIS_SANS_TMI + "| Taux\nmarginal  d'imposition | 30 % |\n"
    champs = _avis_par_ocr(monkeypatch, texte, {"taux_marginal_imposition": 30})
    assert champs["tmi"] == "30%"
