"""Les crédits du foyer (bloc 9.1).

Le bloc ne peut pas se limiter à un capital restant dû et une mensualité :
il manquerait trop d'informations.

Ce que ces tests tiennent :
- les formules d'amortissement, sur des cas vérifiables à la main ;
- « le CGP saisit ce qu'il a, l'outil calcule le reste » : la mensualité et
  le capital restant dû se déduisent, et une valeur forcée se DIT ;
- un crédit à trois champs reste valide : rien n'est bloquant ;
- les DEUX taux d'endettement, jamais confondus ;
- l'échéancier : quelle mensualité se libère, et quand.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.services import bilan_credits as credits
from app.services import parametres_bilan

P = parametres_bilan.defauts()
AU = date(2026, 1, 1)
CORPUS = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
    .read_text(encoding="utf-8")
)["credits"]


# --- Les formules ---------------------------------------------------------


@pytest.mark.parametrize("cas", CORPUS["mensualites"], ids=lambda c: c["nom"])
def test_la_mensualite_amortissable(cas: dict) -> None:
    taux = credits.taux_de_periode(cas["taux_annuel_pct"], "mensuelle")
    calculee = credits.mensualite_amortissable(cas["capital"], taux, cas["echeances"])
    assert round(calculee, 2) == cas["mensualite"]


@pytest.mark.parametrize("cas", CORPUS["capital_restant_du"], ids=lambda c: c["nom"])
def test_le_capital_restant_du(cas: dict) -> None:
    taux = credits.taux_de_periode(cas["taux_annuel_pct"], "mensuelle")
    calcule = credits.capital_restant_du(
        cas["capital"], taux, cas["echeances"], cas["payees"]
    )
    assert round(calcule, 2) == cas["crd"]


def test_un_in_fine_ne_sert_que_les_interets() -> None:
    """Le capital ne s'amortit pas : l'échéance est le seul intérêt, et le
    capital reste entier jusqu'au bout."""
    credit = {
        "id": "c1", "type": "in_fine", "nature": "in_fine",
        "capital_initial": "200 000", "taux_nominal_pct": "3", "duree_mois": "120",
        "date_deblocage": "2021-01-01", "bien_id": "b1",
    }
    detail = credits.detail_credit(credit, AU, P)
    # 200 000 x 3 % / 12 = 500 euros par mois.
    assert round(detail["mensualite"], 2) == 500.0
    assert detail["capital_restant_du"] == 200000.0
    # Le coût total d'un in fine : les intérêts sur toute la durée.
    assert round(detail["cout_total"], 2) == 60000.0


def test_un_differe_partiel_amortit_sur_ce_qui_reste() -> None:
    """Pendant le différé, on ne sert que les intérêts (la
    mensualité d'après ne s'affiche pas dès le début) ; ensuite
    l'amortissement se concentre sur les échéances restantes, donc la
    mensualité monte."""
    base = {
        "id": "c1", "type": "immo_rp", "capital_initial": "200 000",
        "taux_nominal_pct": "3", "duree_mois": "240", "date_deblocage": "2025-01-01",
        "bien_id": "b1",
    }
    sans = credits.detail_credit({**base, "nature": "amortissable"}, AU, P)
    differe = {**base, "nature": "differe_partiel", "differe_mois": "24"}
    # Au 2026-01-01, douze mois dans le différé : 200 000 x 3 % / 12.
    assert round(credits.detail_credit(differe, AU, P)["mensualite"], 2) == 500.0
    avec = credits.detail_credit(differe, date(2027, 2, 1), P)
    assert avec["mensualite"] > sans["mensualite"]
    # 216 échéances au lieu de 240.
    taux = credits.taux_de_periode(3.0, "mensuelle")
    assert round(avec["mensualite"], 2) == round(
        credits.mensualite_amortissable(200000, taux, 216), 2
    )


# --- Le CGP saisit ce qu'il a, l'outil calcule le reste --------------------


def _credit_complet(**champs):
    return {
        "id": "c1", "type": "immo_rp", "libelle": "Résidence principale",
        "preteur": "Banque", "titulaire": "foyer", "bien_id": "b1",
        "nature": "amortissable", "periodicite": "mensuelle",
        "capital_initial": "200 000", "taux_nominal_pct": "3",
        "duree_mois": "240", "date_deblocage": "2021-01-01",
        **champs,
    }


def test_la_mensualite_se_deduit_et_ne_se_redemande_pas() -> None:
    detail = credits.detail_credit(_credit_complet(), AU, P)
    assert round(detail["mensualite"], 2) == 1109.2
    assert detail["mensualite_forcee"] is False


def test_une_mensualite_saisie_est_FORCÉE_et_le_dit() -> None:
    """Sinon le conseiller croit lire un calcul."""
    detail = credits.detail_credit(_credit_complet(mensualite="1 200"), AU, P)
    assert detail["mensualite"] == 1200.0
    assert detail["mensualite_forcee"] is True
    # Le calcul reste servi à côté : c'est lui qui permet de voir l'écart.
    assert round(detail["mensualite_calculee"], 2) == 1109.2


def test_le_capital_restant_du_se_reconstitue_a_la_date() -> None:
    """Cinq ans après le déblocage, soixante échéances sont passées."""
    detail = credits.detail_credit(_credit_complet(), date(2026, 1, 1), P)
    assert round(detail["capital_restant_du"], 2) == 160617.53
    assert detail["capital_restant_du_force"] is False


def test_un_ecart_avec_le_crd_saisi_est_SIGNALÉ_pas_corrigé() -> None:
    """Le relevé de la banque fait foi pour le conseiller ; l'outil dit
    seulement que les deux ne collent pas, et ne bloque rien."""
    proche = credits.detail_credit(_credit_complet(capital_restant_du="161 000",
                                                   date_valorisation="2026-01-01"), AU, P)
    assert proche["ecart_crd_signale"] is False
    assert proche["capital_restant_du"] == 161000.0

    loin = credits.detail_credit(_credit_complet(capital_restant_du="120 000",
                                                 date_valorisation="2026-01-01"), AU, P)
    assert loin["ecart_crd_signale"] is True
    assert round(loin["ecart_crd_pct"], 1) == 25.3
    # La valeur saisie reste celle qui compte : on ne corrige pas le client.
    assert loin["capital_restant_du"] == 120000.0


def test_la_date_de_fin_se_deduit_du_deblocage_et_de_la_duree() -> None:
    assert credits.detail_credit(_credit_complet(), AU, P)["date_fin"] == "2041-01-01"


# --- Rien n'est bloquant --------------------------------------------------


def test_un_credit_a_trois_champs_reste_valide() -> None:
    """« Permettre de créer un crédit avec le strict minimum (type, CRD,
    mensualité) et de compléter plus tard. » C'est la reprise la plus
    fréquente : le refuser viderait le bloc."""
    minimal = {
        "id": "c1", "type": "consommation",
        "capital_restant_du": "8 000", "mensualite": "250",
    }
    detail = credits.detail_credit(minimal, AU, P)
    assert detail["capital_restant_du"] == 8000.0
    assert detail["mensualite"] == 250.0
    assert detail["reconstituable"] is False
    # Et l'écran dit ce qui manque pour aller plus loin.
    assert "capital_initial" in detail["champs_manquants"]
    assert "date_valorisation" in detail["champs_manquants"]


def test_un_credit_immobilier_sans_bien_est_signale() -> None:
    """Un passif en face de rien fait mentir l'actif net."""
    manquants = credits.champs_manquants({"type": "immo_locatif", "capital_initial": "1"})
    assert "bien_id" in manquants
    assert "bien_id" not in credits.champs_manquants({"type": "auto"})


def test_un_bilan_sans_credit_ne_leve_pas() -> None:
    resume = credits.synthese({}, {"net_recurrent": 60000}, P, AU)
    assert resume["passif_total"] == 0.0
    assert resume["taux_endettement_pct"] == 0.0


# --- Les deux taux d'endettement ------------------------------------------


def test_les_deux_taux_sont_distincts_et_legendes() -> None:
    """« Afficher aussi la variante avec les revenus locatifs pondérés à
    70 %. Les deux valeurs doivent être distinguées, jamais confondues. »"""
    fiche = {"credits": [_credit_complet()]}
    resume = credits.synthese(
        fiche, {"net_recurrent": 60000, "net_locatif": 12000}, P, AU
    )
    # Brut : 1109,20 sur 5 000 par mois.
    assert round(resume["taux_endettement_pct"], 2) == 22.18
    # Bancaire : les 12 000 de locatif comptent pour 70 %, soit 3 600 de
    # moins sur l'année, donc 4 700 par mois.
    assert round(resume["taux_endettement_bancaire_pct"], 2) == 23.6
    assert resume["ponderation_locative_pct"] == 70


def test_les_loyers_bruts_comptent_pour_70_pour_cent() -> None:
    """« Mensualités ÷ revenus nets avant impôt
    (loyers à 70 %) ». Les loyers BRUTS, pas leur net après prélèvements :
    3 000 €/mois nets + 1 000 €/mois de loyers bruts (net estimé 828 €),
    mensualité 1 000 € : 1 000 / 3 700 = 27,0 %. Jumeau de
    `bilan-credits-capacite.test.ts`."""
    fiche = {"credits": [{
        "id": "c1", "type": "consommation", "titulaire": "foyer",
        "mensualite": "1 000", "capital_restant_du": "50 000",
        "periodicite": "mensuelle", "nature": "amortissable",
    }]}
    resume = credits.synthese(
        fiche,
        {"net_recurrent": 36000 + 9936, "net_locatif": 9936, "brut_locatif": 12000},
        P, AU,
    )
    assert resume["taux_endettement_bancaire_pct"] == pytest.approx(1000 / 3700 * 100)
    assert round(resume["taux_endettement_bancaire_pct"], 2) == 27.03
    assert resume["capacite_residuelle_mensuelle"] == pytest.approx(3700 * 0.35 - 1000)


def test_la_capacite_residuelle_dit_aussi_le_depassement() -> None:
    """Un foyer déjà au-dessus du seuil a une capacité NÉGATIVE, et c'est
    exactement ce qu'il faut lui dire."""
    fiche = {"credits": [_credit_complet(capital_initial="1 500 000", duree_mois="300")]}
    resume = credits.synthese(fiche, {"net_recurrent": 240000}, P, AU)
    assert round(resume["taux_endettement_pct"], 2) == 35.57
    assert resume["capacite_residuelle_mensuelle"] < 0


def test_l_assurance_entre_dans_le_taux() -> None:
    """C'est la mensualité TOUTE CHARGE que la banque regarde."""
    fiche = {"credits": [_credit_complet(assurance={"prime_mensuelle": "60"})]}
    resume = credits.synthese(fiche, {"net_recurrent": 60000}, P, AU)
    assert round(resume["mensualites_avec_assurance"], 2) == 1169.2
    assert round(resume["taux_endettement_pct"], 2) == 23.38


def test_un_taux_d_assurance_se_calcule_sur_le_capital_initial() -> None:
    """Convention des offres de prêt en France."""
    detail = credits.detail_credit(
        _credit_complet(assurance={"taux_pct": "0.36"}), AU, P
    )
    assert round(detail["mensualite_assurance"], 2) == 60.0


# --- Le coût total, décomposé --------------------------------------------


def test_l_assurance_totale_multiplie_la_prime_par_la_duree() -> None:
    detail = credits.detail_credit(
        _credit_complet(assurance={"prime_mensuelle": "60"}), AU, P
    )
    assert detail["assurance_totale"] == pytest.approx(60 * 240)


def test_sans_assurance_l_assurance_totale_est_nulle_mais_connue() -> None:
    """Zéro n'est pas la même chose qu'une absence : la durée est connue,
    l'assurance totale se calcule, elle vaut zéro."""
    detail = credits.detail_credit(_credit_complet(), AU, P)
    assert detail["assurance_totale"] == 0.0


def test_sans_duree_l_assurance_totale_ne_se_calcule_pas() -> None:
    detail = credits.detail_credit(
        _credit_complet(duree_mois="", assurance={"prime_mensuelle": "60"}), AU, P
    )
    assert detail["assurance_totale"] is None


def test_le_cout_total_du_credit_additionne_interets_et_assurance() -> None:
    detail = credits.detail_credit(
        _credit_complet(assurance={"prime_mensuelle": "60"}), AU, P
    )
    assert detail["cout_total_credit"] == pytest.approx(
        detail["cout_total"] + detail["assurance_totale"]
    )


def test_le_montant_total_rembourse_additionne_capital_et_cout_total() -> None:
    detail = credits.detail_credit(
        _credit_complet(assurance={"prime_mensuelle": "60"}), AU, P
    )
    assert detail["montant_total_rembourse"] == pytest.approx(
        200000.0 + detail["cout_total_credit"]
    )


def test_sans_reconstitution_possible_les_deux_totaux_restent_nuls() -> None:
    """Un crédit à trois champs (rien n'est bloquant) ne suffit pas à
    calculer un coût total ou un montant remboursé : il manque le taux."""
    minimal = {
        "id": "c1", "type": "consommation",
        "capital_restant_du": "8 000", "mensualite": "250",
    }
    detail = credits.detail_credit(minimal, AU, P)
    assert detail["assurance_totale"] is None
    assert detail["cout_total_credit"] is None
    assert detail["montant_total_rembourse"] is None


# --- L'échéancier ---------------------------------------------------------


def test_l_echeancier_dit_quelle_mensualite_se_libere_et_quand() -> None:
    """« C'est un argument commercial direct pour un CGP » : dans dix-huit
    mois, telle somme se libère, on la place."""
    fiche = {"credits": [
        _credit_complet(id="long", duree_mois="240"),
        _credit_complet(id="court", type="auto", bien_id=None, duree_mois="60",
                        capital_initial="20 000", libelle="Auto"),
    ]}
    resume = credits.synthese(fiche, {"net_recurrent": 60000}, P, AU)
    etapes = resume["echeancier"]
    assert [e["credit_id"] for e in etapes] == ["court", "long"]
    assert etapes[0]["date_fin"] == "2026-01-01"
    # Le cumul dit ce qui sera libéré à terme, pas seulement à chaque date.
    assert round(etapes[1]["mensualite_liberee_cumulee"], 2) == round(
        resume["mensualites_avec_assurance"], 2
    )


# --- Migration des fiches existantes --------------------------------------


def test_les_credits_d_avant_se_projettent_sans_perte_ni_invention() -> None:
    """« Les crédits existants doivent être conservés tels quels, marqués
    comme incomplets, sans perte ni valeur inventée. Aucune donnée ne doit
    être reconstituée arbitrairement. »"""
    fiche = {"creditsEnCours": [
        {"type": "Immobilier", "capitalRestant": "150 000", "mensualite": "800",
         "echeanceFin": "2035-06-01", "attribution": "personne1"},
        {"type": "", "capitalRestant": "", "mensualite": "", "echeanceFin": ""},
    ]}
    resume = credits.synthese(fiche, {"net_recurrent": 60000}, P, AU)
    # La ligne vide ne devient pas un crédit.
    assert len(resume["lignes"]) == 1
    [ligne] = resume["lignes"]
    assert ligne["capital_restant_du"] == 150000.0
    assert ligne["mensualite"] == 800.0
    assert ligne["date_fin"] == "2035-06-01"
    assert ligne["titulaire"] == "personne1"
    # Rien n'est inventé : ni capital initial, ni taux.
    assert ligne["capital_initial"] == 0.0
    assert ligne["reconstituable"] is False
    assert "taux_nominal_pct" in ligne["champs_manquants"]
    # Le passif et l'endettement, eux, comptent dès maintenant.
    assert resume["passif_total"] == 150000.0
    assert round(resume["taux_endettement_pct"], 2) == 16.0


def test_un_type_libre_inconnu_devient_autre_et_n_exige_pas_de_bien() -> None:
    """Deviner « immobilier » sur un libellé qu'on ne reconnaît pas
    imposerait un bien financé qui n'existe peut-être pas."""
    fiche = {"creditsEnCours": [
        {"type": "Prêt famille", "capitalRestant": "5 000", "mensualite": "100"},
    ]}
    [ligne] = credits.synthese(fiche, None, P, AU)["lignes"]
    assert ligne["type"] == "autre"
    assert "bien_id" not in ligne["champs_manquants"]


def test_des_qu_un_credit_est_saisi_les_anciens_ne_se_projettent_plus() -> None:
    """Sinon le passif serait compté deux fois."""
    fiche = {
        "creditsEnCours": [{"type": "Immobilier", "capitalRestant": "150 000"}],
        "credits": [_credit_complet()],
    }
    resume = credits.synthese(fiche, None, P, AU)
    assert len(resume["lignes"]) == 1
    assert resume["lignes"][0]["id"] == "c1"


def test_une_echeance_trimestrielle_ne_pese_qu_un_tiers_dans_l_endettement() -> None:
    """Un prêt professionnel trimestriel ne doit pas faire afficher 92,6 % de
    taux d'endettement là où le foyer est sous 50 %.

    `mensualite` est l'échéance de la PÉRIODE. Additionnée telle quelle,
    une échéance trimestrielle compte pour trois mensualités et une annuelle
    pour douze. Le taux, la capacité résiduelle et l'échéancier se calculent
    sur l'échéance RAMENÉE AU MOIS."""
    revenus = {"net_recurrent": 120_000.0, "net_locatif": 0.0}
    mensuel = credits.synthese(
        {"credits": [{
            "id": "m", "type": "professionnel", "titulaire": "foyer",
            "nature": "amortissable", "periodicite": "mensuelle",
            "capital_initial": "120 000", "taux_nominal_pct": "2",
            "duree_mois": "120", "date_deblocage": "2024-01-01",
        }]},
        revenus,
        au=date(2026, 8, 27),
    )
    trimestriel = credits.synthese(
        {"credits": [{
            "id": "t", "type": "professionnel", "titulaire": "foyer",
            "nature": "amortissable", "periodicite": "trimestrielle",
            "capital_initial": "120 000", "taux_nominal_pct": "2",
            "duree_mois": "120", "date_deblocage": "2024-01-01",
        }]},
        revenus,
        au=date(2026, 8, 27),
    )

    # Même capital, même taux, même durée : la charge mensuelle est la même
    # à quelques euros près, quelle que soit la périodicité de prélèvement.
    assert abs(
        mensuel["mensualites_totales"] - trimestriel["mensualites_totales"]
    ) < 20, (mensuel["mensualites_totales"], trimestriel["mensualites_totales"])
    assert abs(
        mensuel["taux_endettement_pct"] - trimestriel["taux_endettement_pct"]
    ) < 0.3

    # Et l'échéance BRUTE reste servie : c'est elle que la banque prélève.
    ligne = trimestriel["lignes"][0]
    assert ligne["mensualite"] > ligne["mensualite_equivalente"] * 2.5
    assert ligne["echeances_par_an"] == 4


# --- Le vocabulaire ---------------------------------------------------------


def test_pret_etudiant_est_un_type_de_credit() -> None:
    """Un prêt étudiant se saisit comme un
    crédit, pour un enfant à charge. Le débiteur reste personne1/personne2
    (un mineur n'est pas juridiquement titulaire d'un prêt) : seul le TYPE
    change, pas le titulaire."""
    types = dict(credits.TYPES_CREDIT)
    assert types["pret_etudiant"] == "Prêt étudiant"
    assert {"code": "pret_etudiant", "libelle": "Prêt étudiant", "immobilier": False} \
        in credits.definition_formulaire()["types"]


# --- Un crédit terminé ne pèse plus (socle `credit_en_cours`) --------------


@pytest.mark.parametrize(
    "cas", CORPUS["credits_termines"]["cas"], ids=lambda c: c["nom"]
)
def test_un_credit_se_dit_termine_ou_en_cours(cas: dict) -> None:
    """Corpus partagé avec `frontend/src/test/bilan-credits.test.ts`."""
    au = date.fromisoformat(CORPUS["credits_termines"]["au"])
    assert credits.detail_credit(cas["credit"], au, P)["termine"] is cas["termine"]


def test_un_credit_termine_ne_pese_plus_dans_l_endettement() -> None:
    """Même règle que `revenu_du_foyer.credit_en_cours` : un prêt auto
    remboursé dont le tableau reste au dossier ne doit pas faire 30 %
    d'endettement au lieu de 20 %. La ligne reste
    rendue (le conseiller la voit), elle ne compte plus."""
    auto = {"id": "auto", "type": "auto", "mensualite": "500",
            "date_fin": "2025-06-01"}
    resume = credits.synthese(
        {"credits": [_credit_complet(), auto]}, {"net_recurrent": 60000}, P, AU
    )
    lignes = {ligne["id"]: ligne for ligne in resume["lignes"]}
    assert lignes["auto"]["termine"] is True
    assert lignes["c1"]["termine"] is False
    assert round(resume["mensualites_totales"], 2) == 1109.2
    assert round(resume["mensualites_avec_assurance"], 2) == 1109.2
    assert round(resume["taux_endettement_pct"], 2) == 22.18
    assert [e["credit_id"] for e in resume["echeancier"]] == ["c1"]


# --- Le capital saisi vieillit depuis sa date (socle `capital_restant_a_date`)


@pytest.mark.parametrize(
    "cas", CORPUS["capital_vieilli"]["cas"], ids=lambda c: c["nom"]
)
def test_le_capital_saisi_vieillit_depuis_sa_date(cas: dict) -> None:
    """Corpus partagé avec `frontend/src/test/bilan-credits.test.ts`."""
    detail = credits.detail_credit(cas["credit"], date.fromisoformat(cas["au"]), P)
    assert round(detail["capital_restant_du"], 2) == cas["crd"]
    assert detail["capital_restant_du_recalcule"] is cas["recalcule"]
    assert detail["echeance_sous_interets"] is cas["sous_interets"]
    assert detail["ecart_crd_signale"] is False


def test_l_alerte_d_ecart_compare_deux_chiffres_du_meme_jour() -> None:
    """Le capital lu deux ans plus tôt était comparé au calcul du jour :
    l'écart signalé n'était que le temps écoulé. Vieilli, il colle."""
    taux = credits.taux_de_periode(3.0, "mensuelle")
    lu = round(credits.capital_restant_du(200000, taux, 240, 36))
    detail = credits.detail_credit(
        _credit_complet(capital_restant_du=str(lu), date_valorisation="2024-01-01"),
        AU, P,
    )
    assert detail["capital_restant_du_recalcule"] is True
    assert round(detail["capital_restant_du"]) == round(detail["capital_restant_du_calcule"])
    assert detail["ecart_crd_signale"] is False


# --- Champs vides et calculs ---------------------------------------------
#
# Aucun champ pré-rempli : un capital, un taux, une durée ou une date de début
# laissés vides RESTENT vides. La mensualité et le
# capital restant dû ne se calculent qu'avec les quatre données saisies ; ils
# restent saisissables à la main. Mêmes cas au front (`bilan-credits.test.ts`).

AU_CH13 = date(2026, 11, 8)


def _credit_partiel(**champs: str) -> dict:
    return {"id": "c1", "type": "immo_rp", "titulaire": "foyer",
            "nature": "amortissable", "periodicite": "mensuelle", **champs}


def test_un_champ_vide_reste_vide_rien_ne_s_en_deduit() -> None:
    """Le taux ne se déduit plus d'une mensualité saisie : ni taux, ni capital
    restant dû calculés."""
    detail = credits.detail_credit(
        _credit_partiel(capital_initial="200000", mensualite="1109.20", duree_mois="240",
                        date_deblocage="2016-11-08"),
        AU_CH13, P,
    )
    assert detail["taux_nominal_pct"] == 0
    assert detail["capital_restant_du_calcule"] is None
    assert detail["capital_restant_du"] == 0
    assert detail["mensualite"] == 1109.2
    assert "taux_nominal_pct" in detail["champs_manquants"]


def test_un_in_fine_sans_taux_doit_son_capital_jusqu_au_terme() -> None:
    """Le capital restant dû
    d'un in fine ou d'un relais est le capital emprunté saisi tant que le
    terme n'est pas passé (inconnu : encore dû) ; sans taux, aucune mensualité
    ne se calcule. 150 000 € dus ; terme 2005 + 180 mois passé : 0."""
    for nature in ("in_fine", "relais"):
        detail = credits.detail_credit(_credit_partiel(nature=nature, capital_initial="150000"), AU_CH13, P)
        assert (detail["capital_restant_du"], detail["capital_restant_du_calcule"]) == (150000, 150000)
        assert detail["mensualite"] == 0
    echu = credits.detail_credit(_credit_partiel(
        nature="in_fine", capital_initial="150000", duree_mois="180", date_deblocage="2005-01-01",
    ), AU_CH13, P)
    assert (echu["capital_restant_du"], echu["termine"]) == (0, True)
    # Une mensualité saisie se lit : elle pèse dans l'endettement, le capital au passif.
    avec_echeance = credits.detail_credit(_credit_partiel(
        nature="in_fine", capital_initial="150000", mensualite="400",
    ), AU_CH13, P)
    assert (avec_echeance["capital_restant_du"], avec_echeance["mensualite"]) == (150000, 400)


def test_un_capital_restant_du_ne_date_plus_le_debut() -> None:
    """G1 retiré : taux, durée et capital restant dû ne déduisent plus la date
    de début, donc ni fin ni durée restante ; le capital lu reste."""
    credit = _credit_partiel(capital_initial="1000000", date_valorisation="2026-11-15",
                             taux_nominal_pct="2", duree_mois="240", capital_restant_du="709962")
    detail = credits.detail_credit(credit, date(2026, 11, 15), P)
    assert detail["date_fin"] is None
    assert detail["capital_restant_du"] == 709962
    assert "date_deblocage" in detail["champs_manquants"]


def test_amortissable_et_ptz_refaits_a_la_main() -> None:
    """200 000 € à 3,5 % sur 240 mois : i = 0,035 / 12, M = K i / (1 - (1+i)^-240)
    = 1 159,92 € ; après 24 échéances, CRD = K ((1+i)^240 - (1+i)^24) /
    ((1+i)^240 - 1) = 185 687,70 € ; intérêts sur la durée : 240 M - K =
    78 380,66 €. PTZ de 60 000 € sur 240 mois : 250 €/mois, 38 échéances
    payées : 60 000 x 202 / 240 = 50 500 €, aucun intérêt."""
    au = date(2026, 11, 25)
    amortissable = credits.detail_credit(_credit_partiel(
        capital_initial="200000", taux_nominal_pct="3.5", duree_mois="240", date_deblocage="2024-11-25",
    ), au, P)
    assert round(amortissable["mensualite"], 2) == 1159.92
    assert round(amortissable["capital_restant_du"], 2) == 185687.70
    assert round(amortissable["cout_total"], 2) == 78380.66
    ptz = credits.detail_credit(_credit_partiel(
        nature="ptz", capital_initial="60000", taux_nominal_pct="0", duree_mois="240", date_deblocage="2023-09-01",
    ), au, P)
    assert (ptz["mensualite"], ptz["capital_restant_du"], ptz["cout_total"]) == (250.0, 50500.0, 0.0)


def test_in_fine_les_interets_seuls_puis_le_capital_au_terme() -> None:
    """100 000 € in fine à 3 % sur 120 mois : 100 000 x 0,03 / 12 = 250 €/mois
    d'intérêts, le capital entier dû jusqu'au terme (2035-01-01), 30 000 €
    d'intérêts sur la durée (250 x 120), plus rien dû après le terme."""
    credit = _credit_partiel(nature="in_fine", capital_initial="100000", taux_nominal_pct="3",
                             duree_mois="120", date_deblocage="2025-01-01")
    pendant = credits.detail_credit(credit, date(2026, 11, 25), P)
    assert (pendant["mensualite"], pendant["capital_restant_du"]) == (250.0, 100000.0)
    assert round(pendant["cout_total"], 2) == 30000.0
    assert pendant["date_fin"] == "2035-01-01"
    apres = credits.detail_credit(credit, date(2035, 1, 2), P)
    assert (apres["capital_restant_du"], apres["termine"]) == (0, True)


def test_un_pret_autre_ne_se_calcule_pas() -> None:
    credit = _credit_partiel(nature="autre", capital_initial="200000", taux_nominal_pct="3.5",
                             duree_mois="240", date_deblocage="2024-11-25")
    detail = credits.detail_credit(credit, date(2026, 11, 25), P)
    assert (detail["mensualite"], detail["capital_restant_du_calcule"]) == (0, None)
    assert {"code": "autre", "libelle": "Autre"} in credits.definition_formulaire()["natures"]


# --- Sans date de début ---------------------------------------------------
# Rien ne se déduit, la fin attend le début saisi.

AU_G1 = date(2026, 11, 15)


def _g1(**champs: str) -> dict:
    return {**_credit_partiel(capital_initial="1000000", date_valorisation="2026-11-15"), **champs}


def test_taux_et_duree_sans_debut_la_date_de_fin_attend() -> None:
    detail = credits.detail_credit(_g1(taux_nominal_pct="2", duree_mois="240"), AU_G1, P)
    # Sans date de début saisie, aucune mensualité.
    assert detail["mensualite"] == 0.0
    assert detail["date_fin"] is None
    assert "date_deblocage" in detail["champs_manquants"]


def test_taux_duree_debut_donnent_le_restant_du_et_la_fin() -> None:
    credit = _g1(taux_nominal_pct="2", duree_mois="240", date_deblocage="2020-03-15")
    detail = credits.detail_credit(credit, AU_G1, P)
    assert round(detail["capital_restant_du"]) == 709962
    assert detail["date_fin"] == "2040-03-15"
    assert credits.detail_credit({**credit, "duree_mois": "243"}, AU_G1, P)["date_fin"] == "2040-06-15"


def test_un_restant_du_calcule_n_exige_pas_de_date() -> None:
    in_fine = _credit_partiel(nature="in_fine", capital_initial="150000", taux_nominal_pct="2",
                              duree_mois="120", date_deblocage="2024-01-01")
    assert "date_valorisation" not in credits.detail_credit(in_fine, AU_G1, P)["champs_manquants"]
    saisi = {**in_fine, "nature": "amortissable", "capital_restant_du": "120000"}
    assert "date_valorisation" in credits.detail_credit(saisi, AU_G1, P)["champs_manquants"]


# --- Le libellé généré des crédits immobiliers ---------------------
#
# Le libellé d'un crédit immobilier ne se saisit plus,
# il se génère selon le bien. Jumelle de `lib/bilan-credits.libelleDuCredit`
# (front, `libelle-du-credit.test.ts`), mêmes cas.

BIENS_CH19 = [
    {"type": "Résidence principale", "description": "Maison de Tours"},
    {"type": "Investissement locatif", "description": "T2 Lyon"},
    {"type": "SCPI", "description": "SCPI Rivoli"},
    {"type": "Résidence secondaire", "description": "Chalet"},
    {"type": "Résidence principale", "description": ""},
]


@pytest.mark.parametrize(
    ("credit", "attendu"),
    [
        ({"type": "immo_rp", "bien_id": "bien:0", "libelle": "Saisi d'avant"},
         "Prêt résidence principale · Maison de Tours"),
        ({"type": "immo_rp", "bien_id": "bien:1"}, "Prêt investissement locatif · T2 Lyon"),
        ({"type": "immo_rp", "bien_id": "bien:2"}, "Prêt investissement locatif · SCPI Rivoli"),
        ({"type": "immo_rp", "bien_id": "bien:3"}, "Prêt résidence secondaire · Chalet"),
        ({"type": "relais", "bien_id": "bien:0"}, "Prêt relais · Maison de Tours"),
        ({"type": "immo_rp", "bien_id": "bien:4"}, "Prêt résidence principale"),
        ({"type": "immo_locatif", "bien_id": None}, "Prêt investissement locatif"),
        ({"type": "autre", "bien_id": "bien:9"}, "Prêt immobilier"),
        # Un crédit travaux ou auto rattaché à un
        # bien garde son libellé libre ; « autre » reste nommé par le bien.
        ({"type": "travaux", "bien_id": "bien:0", "libelle": "Toiture"}, "Toiture"),
        ({"type": "auto", "bien_id": "bien:0", "libelle": ""}, "Crédit auto"),
        ({"type": "autre", "bien_id": "bien:0"}, "Prêt résidence principale · Maison de Tours"),
        ({"type": "auto", "libelle": " Voiture "}, "Voiture"),
        ({"type": "auto", "libelle": ""}, "Crédit auto"),
        ({"type": "inconnu", "libelle": ""}, "Crédit"),
    ],
)
def test_le_libelle_se_genere_selon_le_bien(credit: dict, attendu: str) -> None:
    libelle = credits.libelle_du_credit(credit, BIENS_CH19)
    assert libelle == attendu
    assert "\u2013" not in libelle and "\u2014" not in libelle


def test_la_synthese_sert_le_libelle_genere_jusqu_a_l_echeancier() -> None:
    """Le bilan imprimé, l'échéancier et l'adéquation lisent `synthese` : le
    libellé généré y est servi, le libellé stocké reste en base."""
    fiche = {
        "biensImmobiliers": [{"type": "Résidence principale", "description": "Maison"}],
        "credits": [
            _credit_complet(id="rp", bien_id="bien:0", libelle="RP saisie"),
            _credit_complet(id="auto", type="auto", bien_id=None, duree_mois="60",
                            capital_initial="20 000", libelle="Voiture"),
        ],
    }
    resume = credits.synthese(fiche, {"net_recurrent": 60000}, P, AU)
    assert [l["libelle"] for l in resume["lignes"]] == ["Prêt résidence principale · Maison", "Voiture"]
    assert {e["libelle"] for e in resume["echeancier"]} == {"Prêt résidence principale · Maison", "Voiture"}
    assert fiche["credits"][0]["libelle"] == "RP saisie"


@pytest.mark.parametrize(
    ("natures", "attendus"),
    [
        # Un PTZ s'appelle « PTZ · nom du bien ».
        (["amortissable", "ptz"],
         ["Prêt résidence principale · Maison de Tours", "PTZ · Maison de Tours"]),
        (["amortissable", "amortissable", "in_fine"],
         ["Prêt résidence principale · Maison de Tours (1)",
          "Prêt résidence principale · Maison de Tours (2)",
          "Prêt résidence principale · Maison de Tours (in fine)"]),
        (["ptz"], ["PTZ · Maison de Tours"]),
        (["ptz", "ptz"], ["PTZ · Maison de Tours (1)", "PTZ · Maison de Tours (2)"]),
    ],
)
def test_deux_prets_du_meme_bien_se_distinguent(natures: list[str], attendus: list[str]) -> None:
    """Deux crédits immobiliers sur le même bien ne donnent pas deux lignes
    identiques. Jumelle de `libellesDesCredits`."""
    liste = [{"type": "immo_rp", "bien_id": "bien:0", "nature": n} for n in natures]
    assert credits.libelles_des_credits(liste, BIENS_CH19) == attendus


def test_un_pret_relais_ne_repete_pas_relais() -> None:
    liste = [{"type": "relais", "bien_id": "bien:0", "nature": "relais"}] * 2
    assert credits.libelles_des_credits(liste, BIENS_CH19) == [
        "Prêt relais · Maison de Tours (1)", "Prêt relais · Maison de Tours (2)",
    ]


def test_deux_libelles_libres_identiques_ne_changent_pas() -> None:
    liste = [{"type": "auto", "libelle": "Voiture"}, {"type": "auto", "libelle": "Voiture"}]
    assert credits.libelles_des_credits(liste, BIENS_CH19) == ["Voiture", "Voiture"]


def test_la_synthese_distingue_le_pret_principal_du_ptz() -> None:
    fiche = {
        "biensImmobiliers": [{"type": "Résidence principale", "description": "Maison"}],
        "credits": [
            _credit_complet(id="rp", bien_id="bien:0"),
            _credit_complet(id="ptz", bien_id="bien:0", nature="ptz"),
        ],
    }
    resume = credits.synthese(fiche, {"net_recurrent": 60000}, P, AU)
    assert [l["libelle"] for l in resume["lignes"]] == [
        "Prêt résidence principale · Maison", "PTZ · Maison",
    ]


# --- Les seules saisies, pour le bilan signé -----------------------------


def test_les_saisies_d_un_credit_trimestriel_avec_prime_par_taux() -> None:
    """L'échéance trimestrielle saisie, ramenée au mois, plus la prime tirée du
    taux d'assurance et du capital SAISI. La fin : déblocage + durée saisis."""
    saisi = credits.saisies_du_credit({
        "periodicite": "trimestrielle", "mensualite": "3 000", "capital_initial": "120 000",
        "taux_nominal_pct": "2", "duree_mois": "120", "date_deblocage": "2020-03-15",
        "assurance": {"taux_pct": "0,3"},
    }, AU)
    assert saisi["mensualite_par_mois"] == pytest.approx(1000 + 30)
    assert saisi["date_fin"] == "2030-03-15"
    assert (saisi["capital_initial"], saisi["taux_nominal_pct"]) == (120000, 2)
    # Le début et la durée, tels que saisis.
    assert (saisi["date_debut"], saisi["duree_mois"]) == ("2020-03-15", 120)


def test_une_prime_a_zero_cede_au_taux_d_assurance() -> None:
    """Comme `detail_credit` et la fenêtre du crédit : une prime à 0 à côté d'un
    taux d'assurance laisse le taux faire la prime."""
    saisi = credits.saisies_du_credit({
        "mensualite": "500", "capital_initial": "120 000",
        "assurance": {"prime_mensuelle": "0", "taux_pct": "0,3"},
    }, AU)
    assert saisi["mensualite_par_mois"] == pytest.approx(530)


def test_rien_de_deduit_ne_passe_pour_saisi() -> None:
    """Sans capital, taux, durée ni fin saisis : rien, même quand
    `completer_par_le_calcul` en déduirait. Une durée restante seule ne fait
    pas de fin. Un taux de 0 saisi (PTZ) est une réponse ; un texte illisible
    n'en est pas une. Un crédit terminé ne prélève plus rien."""
    saisi = credits.saisies_du_credit({
        "mensualite": "1 000", "capital_restant_du": "100 000", "duree_restante_mois": "120",
        "date_deblocage": "2020-01-01", "date_valorisation": "2026-01-01",
    }, AU)
    assert saisi == {
        "capital_initial": None, "taux_nominal_pct": None, "date_fin": None,
        "mensualite_par_mois": 1000,
        # La date de début saisie s'imprime ; aucune durée initiale saisie.
        "date_debut": "2020-01-01", "duree_mois": None,
    }
    assert credits.saisies_du_credit({"taux_nominal_pct": "0"}, AU)["taux_nominal_pct"] == 0
    illisible = credits.saisies_du_credit({"taux_nominal_pct": "Euribor+1", "mensualite": "-"}, AU)
    assert (illisible["taux_nominal_pct"], illisible["mensualite_par_mois"]) == (None, None)
    termine = credits.saisies_du_credit({"mensualite": "300", "date_fin": "2020-01-01"}, AU, termine=True)
    assert (termine["mensualite_par_mois"], termine["date_fin"]) == (None, "2020-01-01")


def test_la_synthese_totalise_les_mensualites_saisies_ou_tirees_des_quatre_saisies() -> None:
    """La mensualité calculée des quatre données saisies entre au total « Par
    mois » du bilan signé ; une mensualité
    sur données incomplètes (taux manquant), non."""
    fiche = {"credits": [
        _credit_complet(id="calcule"),
        {"id": "saisi", "type": "auto", "mensualite": "250"},
        _credit_complet(id="incomplet", taux_nominal_pct=""),
    ]}
    resume = credits.synthese(fiche, {"net_recurrent": 60000}, P, AU)
    assert round(resume["mensualites_saisies_par_mois"], 2) == 1359.2
    sans_taux = {"credits": [_credit_complet(taux_nominal_pct="")]}
    assert credits.synthese(sans_taux, {}, P, AU)["mensualites_saisies_par_mois"] is None


# --- Différés, début futur, date de fin -----------------------------------


@pytest.mark.parametrize("cas", CORPUS["a_date"]["cas"], ids=lambda c: c["nom"])
def test_la_mensualite_et_le_capital_restant_du_a_date(cas: dict) -> None:
    """Corpus partagé avec `frontend/src/test/bilan-credits.test.ts`."""
    detail = credits.detail_credit(cas["credit"], date.fromisoformat(cas["au"]), P)
    assert round(detail["mensualite"], 2) == cas["mensualite"]
    assert round(detail["capital_restant_du"], 2) == cas["crd"]
    calcule = detail["capital_restant_du_calcule"]
    assert (None if calcule is None else round(calcule, 2)) == cas["crd_calcule"]
    assert (not detail["termine"] and not detail["a_venir"]) is cas["en_cours"]
    if "date_fin" in cas:
        assert detail["date_fin"] == cas["date_fin"]
    if "recalcule" in cas:
        assert detail["capital_restant_du_recalcule"] is cas["recalcule"]
    if "ecart_signale" in cas:
        assert detail["ecart_crd_signale"] is cas["ecart_signale"]
    if "manquants" in cas:
        assert detail["champs_manquants"] == cas["manquants"]
    if "apres_differe" in cas:
        apres = detail["apres_differe"]
        attendu = cas["apres_differe"]
        assert (None if apres is None else {
            "mensualite": round(apres["mensualite_avec_assurance_equivalente"], 2),
            "a_partir_du": apres["a_partir_du"],
        }) == attendu


def test_un_credit_incomplet_ne_fausse_plus_l_endettement() -> None:
    """A1 : 200 000 € saisis seuls à côté d'un vrai crédit de 1 159,92 €/mois,
    60 000 € de revenus. Avant : 201 159,92 €/mois et 4 023 % d'endettement."""
    vrai = _credit_complet(taux_nominal_pct="3.5")
    seul = {"id": "c2", "type": "consommation", "capital_initial": "200000",
            "taux_nominal_pct": "3.5", "duree_mois": "0", "date_deblocage": "2021-01-01"}
    resume = credits.synthese({"credits": [vrai, seul]}, {"net_recurrent": 60000}, P, AU)
    assert round(resume["mensualites_totales"], 2) == 1159.92
    assert round(resume["taux_endettement_pct"], 2) == 23.2


def test_un_credit_qui_n_a_pas_commence_ne_pese_pas() -> None:
    """Débloqué le 2027-03-01, lu le 2026-11-24 : ni passif ni mensualité au
    total ; la charge d'emprunt de la précaution ne le compte pas non plus."""
    futur = _credit_complet(date_deblocage="2027-03-01")
    resume = credits.synthese({"credits": [futur]}, {"net_recurrent": 60000}, P, date(2026, 11, 24))
    assert resume["passif_total"] == 0
    assert resume["mensualites_totales"] == 0
    assert resume["echeancier"] == []


def test_l_echeancier_libere_l_echeance_d_apres_le_differe() -> None:
    """Un différé total (0 aujourd'hui) ne sort pas de l'échéancier ; un
    partiel n'y libère pas que ses 500 € d'intérêts."""
    total = _credit_complet(id="t", date_deblocage="2025-01-01", nature="differe_total", differe_mois="24")
    partiel = _credit_complet(id="p", date_deblocage="2025-01-01", nature="differe_partiel", differe_mois="24")
    resume = credits.synthese({"credits": [total, partiel]}, {"net_recurrent": 60000}, P, date(2026, 11, 24))
    liberees = {e["credit_id"]: round(e["mensualite_liberee"], 2) for e in resume["echeancier"]}
    assert liberees == {"t": 1273.52, "p": 1199.45}
    # L'endettement d'aujourd'hui reste sur l'échéance de la période.
    assert round(resume["mensualites_totales"], 2) == 500.0
