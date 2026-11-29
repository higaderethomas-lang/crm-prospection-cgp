"""Corrections de calculs du bilan. Mêmes cas, mêmes chiffres que
`frontend/src/test/corrections-calculs.test.ts`.

- des frais réels négatifs saisis sur une ligne ne grossissent pas
  l'imposable, et l'imprimé n'écrit pas « -5 000 € » de frais ;
- un montant d'actif négatif (« - » sur sa ligne) ne se retranche pas des
  totaux ni du patrimoine, sauf un découvert en disponibilités ;
- un crédit à venir imprime « - » en restant dû, comme l'écran ;
- une ligne d'avant qui remplace le loyer d'un bien suit le régime de ce
  bien (au réel : pas d'abattement de 30 %).
"""

import re

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_precaution, bilan_revenus, parametres_bilan
from app.services.rapports import donnees_bilan
from tests.test_rapport_bilan import _chiffres, _rendre

P = parametres_bilan.defauts()


def _texte(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _chiffres(html)))


# --- Frais réels négatifs ------------------------------------------------

FONCIER_FRAIS_NEGATIFS = {
    "id": "f", "titulaire": "personne1", "categorie": "fonciers", "libelle": "SCPI",
    "montant_net": "10000", "abattement": "frais_reels", "frais_reels": "-5000",
}


def test_frais_negatifs_aucun_frais_imposable_10000() -> None:
    calcul = bilan_revenus.abattement(FONCIER_FRAIS_NEGATIFS, P)
    assert [calcul["montant"], calcul["base_imposable"]] == [0, 10000]
    detail = bilan_revenus.synthese({"revenus": [FONCIER_FRAIS_NEGATIFS]}, P)["lignes"][0]
    assert [detail["imposable"], detail["frais_reels"]] == [10000, 0]


def test_imprime_pas_de_frais_negatifs(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    t = _texte(_rendre(session, utilisateur_dev, {"revenus": [FONCIER_FRAIS_NEGATIFS]}))
    revenus = t.split("Revenus annuels")[1].split("Charges récurrentes")[0]
    assert "-5 000" not in revenus
    assert "SCPI Revenus fonciers 10 000 €" in revenus


# --- Montant d'actif négatif ---------------------------------------------


def test_valeur_d_actif() -> None:
    assert [bilan_precaution.valeur_d_actif(v) for v in ("-5000", "", "abc", "345 000", None, "999 999 999")] == [
        0, 0, 0, 345000, 0, 999999999,
    ]


def test_patrimoine_financier_et_immobilier_sans_negatif() -> None:
    fiche = {
        "placementsFinanciers": [
            {"type": "Assurance-vie", "bloc": "investie", "encours": "225 000"},
            {"type": "Livret A", "bloc": "disponibilites", "encours": "150 000"},
            {"type": "PER", "bloc": "retraite", "encours": "-5000"},
        ],
        "liquidites": "1000",
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "Maison", "valeur": "345000"},
            {"type": "Investissement locatif", "description": "T2", "valeur": "-20000"},
        ],
        "titresAttribues": [{"id": "t", "type": "AGA", "valeur": "-1000"}, {"id": "u", "type": "BSPCE", "valeur": "4000"}],
    }
    assert bilan_precaution.patrimoine_financier(fiche) == 376000
    # L'entame de la précaution lit les placements de la même façon : 375 000 sans les liquidités.
    assert bilan_precaution.placements_financiers(fiche) == 375000
    patrimoine = donnees_bilan._patrimoine(fiche, {"passif_total": 0, "lignes": []})
    assert patrimoine.immobilier == 345000
    assert patrimoine.financier == 376000
    assert patrimoine.professionnel == 4000


def test_un_decouvert_en_disponibilites_se_deduit() -> None:
    fiche = {"placementsFinanciers": [{"type": "Compte courant", "encours": "-2000"},
                                      {"type": "Assurance-vie", "encours": "50000"}]}
    assert bilan_precaution.patrimoine_financier(fiche) == 48000
    assert bilan_precaution.encours_du_placement({"type": "Compte courant", "encours": "-2000"}) == -2000
    assert bilan_precaution.encours_du_placement({"type": "Assurance-vie", "encours": "-2000"}) == 0
    assert bilan_precaution.encours_du_placement({"bloc": "alternatifs", "type": "Or", "encours": "-1"}) == 0


def test_imprime_ligne_tiret_et_total_sans_le_negatif(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    fiche = {
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "Maison", "valeur": "345000"},
            {"type": "Investissement locatif", "description": "T2", "valeur": "-20000"},
        ],
        "placementsFinanciers": [
            {"type": "Assurance-vie", "bloc": "investie", "encours": "225000"},
            {"type": "Assurance-vie", "bloc": "investie", "encours": "-5000"},
            {"type": "Compte courant", "bloc": "disponibilites", "encours": "-100"},
            {"type": "LDDS", "bloc": "disponibilites", "encours": "3000"},
            {"type": "Or", "bloc": "alternatifs", "libelle": "Lingot", "encours": "-1"},
            {"type": "Crypto", "bloc": "alternatifs", "libelle": "Bitcoin", "encours": "15000"},
        ],
    }
    t = _texte(_rendre(session, utilisateur_dev, fiche))
    immobilier = t.split("Valorisation Restant dû Loyers")[1]
    assert "Total 345 000 €" in immobilier
    supports = t.split("Supports financiers")[1]
    assert "Total 225 000 €" in supports
    # En disponibilités, un découvert s'imprime et se déduit.
    disponibles = t.split("Disponibilités bancaires")[1]
    assert "\u2212100 €" in disponibles and "Total 2 900 €" in disponibles
    alternatifs = t.split("Placements alternatifs")[1]
    assert "Total 15 000 €" in alternatifs


# --- Crédit à venir -------------------------------------------------------


def test_credit_a_venir_restant_du_tiret(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    fiche = {"credits": [
        {"id": "c1", "type": "auto", "titulaire": "personne1", "libelle": "Auto", "mensualite": "500",
         "capital_restant_du": "10000", "date_deblocage": "2024-01-01", "duree_mois": "48"},
        {"id": "c2", "type": "auto", "titulaire": "personne1", "libelle": "Moto", "mensualite": "300",
         "capital_initial": "15000", "date_deblocage": "2099-03-01", "duree_mois": "48"},
    ]}
    credits = _texte(_rendre(session, utilisateur_dev, fiche)).split("Restant dû Mensualités")[1]
    # Moto : prêteur -, Géraldine, capital 15 000, début 03/2099, 48 mois, taux non
    # saisi, fin 03/2103, restant dû -, mensualité à venir.
    # Sa mensualité dit « à venir » et son montant
    # futur, comme la sous-ligne de l'écran ; toujours hors du total.
    assert "Moto - Géraldine 15 000 € 03/2099 48 mois - 03/2103 - à venir : 300 €/mois" in credits
    assert "Total 10 000 € 500 €" in credits


# --- Ligne d'avant et régime du bien --------------------------------------

AU_REEL = {"type": "Investissement locatif", "description": "T2", "attribution": "personne1",
           "loyerAnnuel": "10000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "5000"}
ANCIENNE = {"id": "a", "titulaire": "personne1", "categorie": "fonciers", "libelle": "Loyers - T2",
            "montant_net": "5000", "remplace": "bien:0:loyer"}


def _lignes(biens: list[dict], saisies: list[dict]) -> list[dict]:
    return bilan_revenus.lignes_du_bilan({"biensImmobiliers": biens, "revenus": saisies})


def test_bien_au_reel_ligne_d_avant_imposable_5000() -> None:
    lignes = _lignes([AU_REEL], [ANCIENNE])
    assert [l["regime"] for l in lignes] == ["reel"]
    detail = bilan_revenus.synthese({"biensImmobiliers": [AU_REEL], "revenus": [ANCIENNE]}, P)["lignes"][0]
    assert [detail["imposable"], detail["abattement"]["methode"]] == [5000, "aucun"]


def test_bien_au_micro_ligne_d_avant_3500() -> None:
    bien = {**AU_REEL, "regimeFiscalLoyers": "micro"}
    assert [l["regime"] for l in _lignes([bien], [ANCIENNE])] == ["micro_foncier"]
    detail = bilan_revenus.synthese({"biensImmobiliers": [bien], "revenus": [ANCIENNE]}, P)["lignes"][0]
    assert detail["imposable"] == 3500


def test_bien_sans_regime_choisi_micro_de_droit() -> None:
    assert [l["regime"] for l in _lignes([{**AU_REEL, "regimeFiscalLoyers": ""}], [ANCIENNE])] == ["micro_foncier"]


def test_bien_a_60_40_la_ligne_d_un_detenteur_suit_le_reel() -> None:
    bien = {**AU_REEL, "detenteurs": [{"ref": "personne1", "part": "60"}, {"ref": "personne2", "part": "40"}]}
    lignes = _lignes([bien], [{**ANCIENNE, "remplace": "bien:0:loyer:personne1"}])
    assert [(l.get("source") or l["id"], l["regime"]) for l in lignes] == [
        ("a", "reel"), ("bien:0:loyer:personne2", "reel"),
    ]


def test_bien_disparu_regle_du_foyer() -> None:
    assert [l["regime"] for l in _lignes([AU_REEL], [{**ANCIENNE, "remplace": "bien:3:loyer"}])][0] == "micro_foncier"
