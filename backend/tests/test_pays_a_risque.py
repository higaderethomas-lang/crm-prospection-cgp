"""Les pays à risque de la LCB-FT, base datée et relue : la nationalité du
client préremplit « Pays à haut risque »."""

import warnings
from datetime import timedelta

from app.services import pays_a_risque
from app.services.horloge import aujourdhui_paris
from app.services.lcbft_declenchement import prefill_client


def test_la_base_se_lit_et_chaque_pays_liste_a_sa_fiche() -> None:
    base = pays_a_risque.base()
    assert {liste["cle"] for liste in base["listes"]} == {
        "gafi_appel_a_action", "gafi_surveillance_renforcee", "ue_pays_tiers_haut_risque",
    }


def test_mot_entier_sans_accents_ni_casse() -> None:
    assert pays_a_risque.pays_cites("Libanaise") == ["LB"]
    assert pays_a_risque.pays_cites("biélorusse") == []
    assert pays_a_risque.pays_cites("Soudanaise") == []
    assert pays_a_risque.pays_cites("Française") == []


def test_le_niveau_suit_la_liste_la_plus_severe() -> None:
    assert pays_a_risque.niveau_de_la_question(["iranienne"]) == "appel_action"
    assert pays_a_risque.niveau_de_la_question(["monégasque"]) == "surveillance_renforcee"
    assert pays_a_risque.niveau_de_la_question(["Française", None]) is None


def test_la_pleniere_d_octobre_2026_est_appliquee() -> None:
    """Base relue : la Bulgarie sort de la liste grise sans
    figurer sur celle de l'Union ; la Côte d'Ivoire, la RD Congo et Monaco en
    sortent aussi mais restent sur la liste de l'Union."""
    grise = next(
        liste for liste in pays_a_risque.base()["listes"]
        if liste["cle"] == "gafi_surveillance_renforcee"
    )
    assert not {"BG", "CI", "CD", "MC"} & set(grise["pays"])
    assert pays_a_risque.niveau_de_la_question(["bulgare"]) is None
    assert pays_a_risque.niveau_de_la_question(["ivoirienne"]) == "surveillance_renforcee"


def test_la_nationalite_preremplit_jamais_aucun() -> None:
    assert prefill_client({"personne1": {"nationalite": "Libanais"}})["pays_liste"] == (
        "surveillance_renforcee"
    )
    assert "pays_liste" not in prefill_client({"personne1": {"nationalite": "Française"}})


def test_la_base_se_relit_apres_chaque_pleniere() -> None:
    """Avertit sans rougir : une base vieille de plus de
    `a_relire_apres_jours` est à relire (GAFI : février, juin, octobre)."""
    limite = pays_a_risque.relue_le() + timedelta(
        days=int(pays_a_risque.base()["a_relire_apres_jours"])
    )
    if aujourdhui_paris() > limite:
        warnings.warn(
            f"pays_a_risque.yaml relue le {pays_a_risque.relue_le()} : à relire.",
            stacklevel=1,
        )


def test_une_nationalite_composee_se_lit() -> None:
    assert pays_a_risque.pays_cites("Franco-libanaise") == ["LB"]
    assert pays_a_risque.pays_cites("française et libanaise") == ["LB"]


