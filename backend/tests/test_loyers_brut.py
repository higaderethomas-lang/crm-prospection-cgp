"""Un revenu foncier remonte dans Revenus à son LOYER BRUT annuel, avant
abattement (micro) ou frais réels (réel) : 10 000 de loyers saisis se lisent
10 000, pas 5 000. L'imposable applique ensuite l'abattement ou les frais.

Mêmes cas, mêmes chiffres que `frontend/src/test/loyers-brut.test.tsx`.
"""

import copy
from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_credits, bilan_fiscalite, bilan_precaution, bilan_revenus, parametres_bilan
from tests.test_rapport_bilan import _chiffres, _rendre

LOCATIF = {"type": "Investissement locatif", "description": "T2 Tours", "attribution": "personne1"}


def _micro(loyer: str, **extra: Any) -> dict:
    return {**LOCATIF, "loyerAnnuel": loyer, "regimeFiscalLoyers": "micro", **extra}


def _reel(loyer: str, charges: str, **extra: Any) -> dict:
    return {**LOCATIF, "loyerAnnuel": loyer, "regimeFiscalLoyers": "reel", "chargesDeductibles": charges, **extra}


def _calculer(biens: list[dict], revenus: list[dict] | None = None, parametres: dict | None = None) -> dict:
    return bilan_revenus.synthese({"biensImmobiliers": biens, "revenus": revenus or []}, parametres)


def _net_imposable(s: dict) -> list[list[float]]:
    return [[d["net"], d["imposable"]] for d in s["lignes"]]


# --- Le calcul ---------------------------------------------------------------


def test_micro_10000_revenus_10000_imposable_7000() -> None:
    s = _calculer([_micro("10000")])
    assert _net_imposable(s) == [[10000, 7000]]
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (10000, 7000)


def test_reel_10000_frais_5000_revenus_10000_imposable_5000() -> None:
    s = _calculer([_reel("10000", "5000")])
    (d,) = s["lignes"]
    assert [d["net"], d["net_estime"], d["imposable"], d["abattement"]["montant"]] == [10000, False, 5000, 5000]
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (10000, 5000)


def test_le_taux_du_micro_vient_du_reglage_du_cabinet() -> None:
    parametres = copy.deepcopy(parametres_bilan.defauts())
    parametres["revenus"]["micro_foncier"]["abattement_pct"] = 40
    s = _calculer([_micro("10000")], parametres=parametres)
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (10000, 6000)


def test_deficit_foncier_imposable_zero_jamais_negatif() -> None:
    """Règle en place : les frais se bornent aux loyers ; le déficit se reporte
    par la ligne « Déficit foncier » proposée dans Fiscalité, pas ici."""
    s = _calculer([_reel("10000", "12000")])
    assert [[d["net"], d["imposable"], d["abattement"]["montant"]] for d in s["lignes"]] == [[10000, 0, 10000]]
    # Les frais saisis, non bornés : ce que l'écran et l'imprimé disent.
    assert s["lignes"][0]["frais_reels"] == 12000


def test_micro_choisi_au_dela_de_15000_le_choix_du_bien_prime() -> None:
    s = _calculer([_micro("20000")])
    assert s["lignes"][0]["regime"] == "micro_foncier"
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (20000, 14000)


def test_sans_regime_choisi_au_dela_de_15000_reel_de_droit() -> None:
    s = _calculer([{**LOCATIF, "loyerAnnuel": "20000", "chargesDeductibles": "3000"}])
    assert s["lignes"][0]["regime"] == "reel"
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (20000, 17000)


def test_bien_de_madame_au_brut_chez_madame() -> None:
    s = _calculer([_reel("10000", "5000", attribution="personne2")])
    assert s["lignes"][0]["titulaire"] == "personne2"
    assert (s["par_titulaire"]["personne2"]["net"], s["par_titulaire"]["personne2"]["imposable"]) == (10000, 5000)
    assert s["par_titulaire"]["personne1"]["net"] == 0


def test_bien_en_commun_au_brut_au_foyer() -> None:
    s = _calculer([_reel("10000", "5000", attribution="Commun")])
    assert (s["par_titulaire"]["foyer"]["net"], s["par_titulaire"]["foyer"]["imposable"]) == (10000, 5000)


def test_bien_detenu_60_40_au_reel() -> None:
    # Au serveur, les détenteurs stockés ; l'écran reçoit la `repartition` qu'il en tire.
    bien = _reel("10000", "5000", attribution="foyer",
                 detenteurs=[{"ref": "personne1", "part": "60"}, {"ref": "personne2", "part": "40"}])
    s = _calculer([bien])
    assert [[d["titulaire"], d["net"], d["imposable"]] for d in s["lignes"]] == [
        ["personne1", 6000, 3000], ["personne2", 4000, 2000],
    ]


def test_un_micro_et_un_reel_revenus_20000_imposable_12000() -> None:
    s = _calculer([_micro("10000"), _reel("10000", "5000", description="Studio")])
    assert _net_imposable(s) == [[10000, 7000], [10000, 5000]]
    assert (s["par_categorie"]["fonciers"]["net"], s["par_categorie"]["fonciers"]["imposable"]) == (20000, 12000)
    # Revenus du foyer de Fiscalité au brut, base du barème au net.
    assert bilan_fiscalite.revenus_du_foyer_calcules(s) == 20000
    assert bilan_fiscalite.bases_du_foyer({}, s)[0] == 12000


def test_meuble_au_reel_aussi_au_brut() -> None:
    s = _calculer([_reel("10000", "5000", regimeLocatif="bic")])
    assert [[d["categorie"], d["net"], d["imposable"]] for d in s["lignes"]] == [["bic", 10000, 5000]]


def test_loyer_vide_ou_nul_aucune_ligne() -> None:
    for loyer in ("", "0"):
        s = _calculer([_reel(loyer, "5000")])
        assert s["lignes"] == []
        assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (0, 0)


def test_endettement_bancaire_inchange_et_precaution_sur_le_brut() -> None:
    salaire = {"id": "s", "titulaire": "personne1", "categorie": "traitements_salaires", "montant_net": "36000"}
    s = _calculer([_reel("10000", "5000")], [salaire])
    assert [s["net_recurrent"], s["net_locatif"], s["brut_locatif"]] == [46000, 10000, 10000]
    # 36 000 + 10 000 x 70 % = 43 000 €/an, comme avant (41 000 - 5 000 + 7 000).
    credits = bilan_credits.synthese({"credits": [{"id": "c", "type": "auto", "titulaire": "personne1",
                                                   "mensualite": "1000"}]}, revenus=s)
    assert round(credits["taux_endettement_bancaire_pct"], 3) == round(1000 / (43000 / 12) * 100, 3)
    assert bilan_precaution.cible_proposee(s["net_recurrent"], 3) == 11500


# --- Les anciennes données ---------------------------------------------------


def test_ligne_d_avant_qui_remplace_le_loyer_sans_double_ajout() -> None:
    copie = {"id": "r", "titulaire": "personne1", "categorie": "fonciers", "montant_net": "5000",
             "remplace": "bien:0:loyer"}
    s = _calculer([_reel("10000", "5000")], [copie])
    assert [[d["id"], d["net"]] for d in s["lignes"]] == [["r", 5000]]
    assert s["foyer"]["net"] == 5000


def test_foncier_saisi_au_reel_comme_le_bien() -> None:
    saisie = {"id": "r", "titulaire": "personne1", "categorie": "fonciers", "montant_net": "10000",
              "abattement": "frais_reels", "frais_reels": "5000"}
    s = _calculer([], [saisie])
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (10000, 5000)


def test_charges_detaillees_d_avant_deduites_une_fois_de_l_imposable() -> None:
    bien = {**LOCATIF, "loyerAnnuel": "10000", "regimeFiscalLoyers": "reel",
            "chargesCopropriete": "3000", "fraisGestion": "2000"}
    s = _calculer([bien])
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (10000, 5000)


def test_loyer_d_avant_au_mois_au_reel() -> None:
    bien = {**LOCATIF, "loyerMensuel": "1000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "5000"}
    s = _calculer([bien])
    assert (s["foyer"]["net"], s["foyer"]["imposable"]) == (12000, 7000)


# --- Le bilan imprimé --------------------------------------------------------


def _tableau_revenus(html: str) -> str:
    return _chiffres(html).split("Revenus annuels")[1].split("</table>")[0]


def test_imprime_le_loyer_au_reel_brut_et_ses_frais_dans_leur_colonne(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {
        "biensImmobiliers": [_reel("10000", "5000", attribution="Commun", valeur="250 000")],
        "revenus": [{"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
                     "montant_net": "45000"}],
    }
    tableau = _tableau_revenus(_rendre(session, utilisateur_dev, fiche))
    assert "Frais réels</th>" in tableau
    ligne = [r for r in tableau.split("<tr") if "T2 Tours" in r][0]
    assert "<td>10 000 €</td>" in ligne or ">10 000 €<" in ligne
    assert "<td class='gauche'>Réel</td>" in ligne
    assert ">5 000 €<" in ligne
    total = tableau.split("Total")[1]
    assert ">55 000 €<" in total and ">5 000 €<" in total


def test_imprime_un_deficit_foncier_dit_les_frais_saisis_entiers(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"biensImmobiliers": [_reel("10000", "12000", attribution="Commun", valeur="250 000")]}
    tableau = _tableau_revenus(_rendre(session, utilisateur_dev, fiche))
    ligne = [r for r in tableau.split("<tr") if "T2 Tours" in r][0]
    assert ">10 000 €<" in ligne and ">12 000 €<" in ligne


def test_imprime_le_micro_sans_colonne_de_frais(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"biensImmobiliers": [_micro("10000", attribution="Commun", valeur="250 000")]}
    tableau = _tableau_revenus(_rendre(session, utilisateur_dev, fiche))
    assert "Frais réels</th>" not in tableau
    assert ">10 000 €<" in tableau
    assert "<td class='gauche'>Micro-foncier (30 %)</td>" in tableau
