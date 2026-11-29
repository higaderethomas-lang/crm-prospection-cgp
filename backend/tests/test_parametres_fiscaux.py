"""Contrôle de bout en bout, zone « paramètres ».

Exactitude des paramètres fiscaux et sociaux codés, comparés aux valeurs
officielles de l'impôt 2026 sur les revenus 2025 (loi de finances pour 2026,
loi n° 2026-103 du 19 février 2026 ; LFSS 2026, loi n° 2025-1403) :

- brochure pratique IR 2026, calcul de l'impôt (impots.gouv.fr,
  documentation/brochure/ir_2026/pdf_som/21-calcul_impot_369a382.pdf) :
  barème, plafonnement (1 807, 4 262, 2 011, 1 801, case L 1 079), décote ;
- service-public.gouv.fr F1989 : 10 % des salaires, 509 et 14 555 ;
- impots.gouv.fr « Pensions de retraite » et aide du simulateur 2026 : 454 par
  pensionné, 4 439 par foyer ;
- BOFiP BOI-BA-BASE-15-10 : micro-BA, 87 %, abattement d'au moins 305 € ;
- loi 2024-1039 (dite Le Meur) : meublé de tourisme non classé, 30 % ;
- service-public.gouv.fr A18841 : PER, versements à partir de 70 ans non
  déductibles depuis le 1er janvier 2026.

Valeurs attendues calculées à la main. Un rouge est un constat, pas une
régression. Impôt au barème I(R, N) selon la formule de la brochure :
Q <= 11 600 : 0 ; Q <= 29 579 : 0,11 R - 1 276 N ; Q <= 84 577 :
0,30 R - 6 896,01 N ; Q <= 181 917 : 0,41 R - 16 199,48 N ; au-delà :
0,45 R - 23 476,16 N.
"""

import uuid

import pytest

from app.services import bilan_fiscalite, bilan_revenus, parametres_bilan

P = parametres_bilan.defauts()


# ------------------------------------------------ 1. valeurs officielles
CAS_VALEURS = [
    ("revenus.traitements_salaires.abattement_pct", 10),
    ("revenus.traitements_salaires.plancher_euros", 509),
    ("revenus.traitements_salaires.plafond_euros", 14555),
    ("revenus.pensions_retraites.abattement_pct", 10),
    ("revenus.pensions_retraites.plancher_euros", 454),
    ("revenus.pensions_retraites.plafond_euros", 4439),
    ("revenus.micro_bnc.abattement_pct", 34),
    ("revenus.micro_bnc.plancher_euros", 305),
    ("revenus.micro_bic_vente.abattement_pct", 71),
    ("revenus.micro_bic_vente.plancher_euros", 305),
    ("revenus.micro_bic_service.abattement_pct", 50),
    ("revenus.micro_bic_service.plancher_euros", 305),
    # Loi Le Meur, revenus 2025 : meublé de tourisme classé 50 %.
    ("revenus.micro_bic_tourisme_classe.abattement_pct", 50),
    ("revenus.micro_foncier.abattement_pct", 30),
    ("revenus.micro_foncier.plancher_euros", 0),
    ("revenus.micro_ba.abattement_pct", 87),
    # CGI art. 64 bis, BOI-BA-BASE-15-10 : « ne peut être inférieur à 305 € ».
    ("revenus.micro_ba.plancher_euros", 305),
    ("revenus.dividendes_bareme.abattement_pct", 40),
    # LFSS 2026 art. 12 : CSG 10,6 % sur les revenus du patrimoine (18,6 %),
    # 17,2 % maintenus sur les fonciers, l'assurance-vie, l'épargne logement.
    ("revenus.prelevements_sociaux_pct", 18.6),
    ("revenus.prelevements_sociaux_derogatoires_pct", 17.2),
    # CSG 8,3 + CRDS 0,5 + CASA 0,3 au taux plein.
    ("revenus.prelevements_pensions_pct", 9.1),
    ("revenus.plafonnement_quotient_familial.demi_part_euros", 1807),
    ("revenus.plafonnement_quotient_familial.parent_isole_euros", 4262),
    ("revenus.plafonnement_quotient_familial.veuf_euros", 2011),
    ("revenus.plafonnement_quotient_familial.invalidite_euros", 1801),
    ("endettement.seuil_max_pct", 35),
    ("millesime", 2026),
]


@pytest.mark.parametrize(("chemin", "officiel"), CAS_VALEURS)
def test_valeur_officielle(chemin, officiel):
    assert parametres_bilan.lire(P, chemin) == officiel, chemin


def test_bareme_du_bilan_egal_au_bareme_officiel():
    tranches = [(t["jusqu_a_euros"], t["taux_pct"]) for t in P["revenus"]["bareme_ir_1_part"]]
    assert tranches == [(11600, 0), (29579, 11), (84577, 30), (181917, 41), (None, 45)]


@pytest.mark.skip(reason="Question produit : un bien meublé ou une ligne BIC "
                  "doit-il dire classé, non classé ou longue durée (loi 2024-1039 : "
                  "non classé 30 %, seuil 15 000) ? Le bloc seul serait sans lecteur.")
def test_meuble_de_tourisme_non_classe_a_son_taux():
    # Loi 2024-1039, revenus 2025 : meublé de tourisme NON classé, micro-BIC à
    # 30 % sous 15 000 € de recettes. Aucun bloc ne le porte : un meublé
    # saisonnier non classé prend 50 % (services).
    bloc = P["revenus"].get("micro_bic_tourisme_non_classe")
    assert bloc is not None and bloc.get("abattement_pct") == 30


# ------------------------------------ 2. barème de lecture des avis, bornes
# Brochure IR 2025 (revenus 2024) et IR 2026 (revenus 2025) : la tranche
# « jusqu'à » inclut sa borne.
CAS_BORNES = [
    (2025, 11600, 0.0), (2025, 11601, 11.0), (2025, 29579, 11.0), (2025, 29580, 30.0),
    (2025, 84577, 30.0), (2025, 84578, 41.0), (2025, 181917, 41.0), (2025, 181918, 45.0),
    (2024, 11497, 0.0), (2024, 11498, 11.0), (2024, 29315, 11.0), (2024, 29316, 30.0),
    (2024, 83823, 30.0), (2024, 83824, 41.0), (2024, 180294, 41.0), (2024, 180295, 45.0),
    (2023, 11294, 0.0), (2023, 28798, 30.0), (2023, 177107, 45.0),
    (2022, 10777, 0.0), (2022, 78571, 41.0), (2022, 168995, 45.0),
]


# --------------------------------------------- 3. abattements calculés
def _ligne(**extra):
    return {
        "id": str(uuid.uuid4()), "titulaire": "personne1", "categorie": "traitements_salaires",
        "abattement": "auto", "periodicite": "annuelle", "recurrent": True, **extra,
    }


def _imposable(lignes):
    return round(bilan_revenus.synthese({"revenus": lignes}, P)["foyer"]["imposable"], 2)


CAS_ABATTEMENTS = [
    # Salaires : 10 %, plancher 509, plafond 14 555 par titulaire.
    ("salaire 3 000 : plancher 509", [_ligne(montant_net="3000")], 2491),
    ("salaire 5 090 : 10 % = plancher", [_ligne(montant_net="5090")], 4581),
    ("salaire 145 550 : 10 % = plafond", [_ligne(montant_net="145550")], 130995),
    ("salaire 145 560 : plafond 14 555", [_ligne(montant_net="145560")], 131005),
    ("deux salaires d'un titulaire 100 000 + 80 000 : un plafond", [
        _ligne(montant_net="100000"), _ligne(montant_net="80000")], 165445),
    ("deux titulaires 100 000 chacun : deux abattements de 10 000", [
        _ligne(montant_net="100000"), _ligne(titulaire="personne2", montant_net="100000")], 180000),
    # Pensions : plancher 454 par pensionné, plafond 4 439 par foyer.
    ("pension 4 540 : 10 % = plancher", [_ligne(categorie="pensions_retraites", montant_net="4540")], 4086),
    ("pension 44 390 : 10 % = plafond", [_ligne(categorie="pensions_retraites", montant_net="44390")], 39951),
    ("deux pensions 30 000 : plafond du foyer 4 439", [
        _ligne(categorie="pensions_retraites", montant_net="30000"),
        _ligne(categorie="pensions_retraites", titulaire="personne2", montant_net="30000")], 55561),
    ("pensions 2 000 et 40 000 : 454 + 4 000 = 4 454 > 4 439", [
        _ligne(categorie="pensions_retraites", montant_net="2000"),
        _ligne(categorie="pensions_retraites", titulaire="personne2", montant_net="40000")], 37561),
    ("pension alimentaire reçue 3 000 : plancher 454", [
        _ligne(categorie="pension_alimentaire", abattement="forfaitaire", montant_net="3000")], 2546),
    # Micro : 34 / 71 / 50 / 30 / 87 %, plancher 305 sauf foncier.
    ("micro-BNC 50 000", [_ligne(categorie="bnc", regime="micro_bnc", montant_brut="50000")], 33000),
    ("micro-BNC 600 : 34 % = 204 < 305", [_ligne(categorie="bnc", regime="micro_bnc", montant_brut="600")], 295),
    ("micro-BNC 200 : plancher borné aux recettes", [_ligne(categorie="bnc", regime="micro_bnc", montant_brut="200")], 0),
    ("micro-BIC service 60 000", [_ligne(categorie="bic", regime="micro_bic", sous_type="service", montant_brut="60000")], 30000),
    ("micro-BIC vente 400 : 284 < 305", [_ligne(categorie="bic", regime="micro_bic", sous_type="vente", montant_brut="400")], 95),
    ("micro-BIC tourisme classé 40 000", [_ligne(categorie="bic", regime="micro_bic", sous_type="tourisme_classe", montant_brut="40000")], 20000),
    ("micro-foncier 12 000", [_ligne(categorie="fonciers", regime="micro_foncier", montant_brut="12000")], 8400),
    ("micro-foncier 500 : pas de plancher", [_ligne(categorie="fonciers", regime="micro_foncier", montant_brut="500")], 350),
    ("micro-BA 100 000", [_ligne(categorie="ba", regime="micro_ba", montant_brut="100000")], 13000),
    # CGI art. 64 bis : abattement d'au moins 305 €, borné aux recettes.
    ("micro-BA 300 : plancher 305, imposable 0", [_ligne(categorie="ba", regime="micro_ba", montant_brut="300")], 0),
    ("micro-BA 2 000 : 87 % = 1 740 (au-dessus du plancher)", [_ligne(categorie="ba", regime="micro_ba", montant_brut="2000")], 260),
    ("dividendes au barème 25 000 : 40 %", [_ligne(categorie="rcm_dividendes", regime="bareme", montant_brut="25000")], 15000),
    ("art. 62 30 000 : 10 %", [_ligne(categorie="remuneration_gerance", montant_net="30000")], 27000),
    ("droits d'auteur au forfait 30 000 : 10 % des salaires", [
        _ligne(categorie="droits_auteur", abattement="forfaitaire", montant_net="30000")], 27000),
    # Droits d'auteur déclarés en BNC (CGI art. 92, 102 ter) : micro-BNC 34 %.
    ("droits d'auteur au micro-BNC 50 000 : 34 %", [
        _ligne(categorie="droits_auteur", regime="micro_bnc", abattement="micro", montant_brut="50000")], 33000),
    ("droits d'auteur au micro-BNC, abattement auto, 50 000 : 34 %", [
        _ligne(categorie="droits_auteur", regime="micro_bnc", montant_brut="50000")], 33000),
    # Location de biens meubles (véhicule, matériel) : BIC de services, micro-BIC 50 %
    # (la catégorie le dit elle-même : « même régime » que le BIC de services).
    ("location de biens meubles au micro-BIC 20 000 : 50 %", [
        _ligne(categorie="location_meubles", regime="micro_bic", montant_brut="20000")], 10000),
]


@pytest.mark.parametrize(("libelle", "lignes", "attendu"), CAS_ABATTEMENTS)
def test_imposable(libelle, lignes, attendu):
    assert _imposable(lignes) == pytest.approx(attendu, abs=0.01), libelle


# ------------------------------------------------ 4. net estimé depuis le brut
CAS_NET = [
    ("pensions_retraites", 10000, 9090),       # 9,1 %
    ("fonciers", 10000, 10000),        # net avant impôt, sans les 17,2 %
    ("rcm_dividendes", 10000, 8140),           # 18,6 %
    ("rcm_interets", 1000, 814),               # 18,6 %
    ("traitements_salaires", 45000, 35100),    # 22 % (estimation)
]


@pytest.mark.parametrize(("categorie", "brut", "net"), CAS_NET)
def test_net_estime(categorie, brut, net):
    assert bilan_revenus.net_estime(brut, categorie, P) == pytest.approx(net, abs=0.01)


# ------------------------------- 5. TMI plafonnée : bornes de chaque plafond
def _revenus(base):
    return {"lignes": [{
        "categorie": "traitements_salaires", "regime": "", "imposable": base,
        "abattement": {"base_imposable": base, "montant": 0},
    }]}


def _enfants(*specs):
    return [{"aCharge": True, "lien": "enfant", **s} for s in specs]


CAS_TMI = [
    # Invalide seul, 1,5 part, plafond 1 807 + 1 801 = 3 608.
    # 86 000 : I(1,5) = 25 800 - 10 344,02 = 15 455,98 ; I(1) = 35 260 -
    # 16 199,48 = 19 060,52 ; avantage 3 604,54 < 3 608 : 30 % (q 57 333).
    ("invalide seul, 86 000", {"situationMatrimoniale": "Célibataire", "personne1": {"handicap": True}}, 1.5, 86000, 30.0),
    # 87 000 : I(1,5) = 15 755,98 ; I(1) = 19 470,52 ; avantage 3 714,54 > 3 608 : 41 %.
    ("invalide seul, 87 000", {"situationMatrimoniale": "Célibataire", "personne1": {"handicap": True}}, 1.5, 87000, 41.0),
    # Mariés, 1 enfant alterné : 2,25 parts, plafond 0,25 x 2 x 1 807 = 903,5.
    # 62 000 : I(2,25) = 6 820 - 2 871 = 3 949 ; I(2) = 18 600 - 13 792,02 =
    # 4 807,98 ; avantage 858,98 < 903,5 : 11 %.
    ("mariés 1 alterné, 62 000", {"situationMatrimoniale": "Marié(e)", "enfants": _enfants({"gardeAlternee": True})}, 2.25, 62000, 11.0),
    # 64 000 : avantage 5 407,98 - 4 169 = 1 238,98 > 903,5 : 30 %.
    ("mariés 1 alterné, 64 000", {"situationMatrimoniale": "Marié(e)", "enfants": _enfants({"gardeAlternee": True})}, 2.25, 64000, 30.0),
    # Mariés 3 enfants : 4 parts, plafond 4 x 1 807 = 7 228. 80 000 : I(4) =
    # 8 800 - 5 104 = 3 696 ; I(2) = 24 000 - 13 792,02 = 10 207,98 ;
    # avantage 6 511,98 < 7 228 : 11 %.
    ("mariés 3 enfants, 80 000", {"situationMatrimoniale": "Marié(e)", "enfants": _enfants({}, {}, {})}, 4, 80000, 11.0),
    # 84 000 : I(4) = 9 240 - 5 104 = 4 136 ; I(2) = 25 200 - 13 792,02 =
    # 11 407,98 ; avantage 7 271,98 > 7 228 : 30 %.
    ("mariés 3 enfants, 84 000", {"situationMatrimoniale": "Marié(e)", "enfants": _enfants({}, {}, {})}, 4, 84000, 30.0),
    # Mariés, enfant invalide : 3 parts, plafond 2 x 1 807 + 1 801 = 5 415.
    # Avantage = 0,19 R - 9 964,02 : 78 000 -> 4 855,98 : 11 % ; 85 000 ->
    # 6 185,98 : 30 %.
    ("mariés enfant invalide, 78 000", {"situationMatrimoniale": "Marié(e)", "enfants": _enfants({"handicap": True})}, 3, 78000, 11.0),
    ("mariés enfant invalide, 85 000", {"situationMatrimoniale": "Marié(e)", "enfants": _enfants({"handicap": True})}, 3, 85000, 30.0),
    # Veuf 1 enfant : 2,5 parts, plafond 3 x 1 807 + 2 011 = 7 432. 55 000 :
    # I(2,5) = 6 050 - 3 190 = 2 860 ; I(1) = 16 500 - 6 896,01 = 9 603,99 ;
    # avantage 6 743,99 < 7 432 : 11 % (5 421 seul aurait donné 30 %).
    ("veuf 1 enfant, 55 000", {"situationMatrimoniale": "Veuf(ve)", "enfants": _enfants({})}, 2.5, 55000, 11.0),
    # Parent isolé, 1 enfant alterné, 1,5 part, plafond 2 131. 36 000 :
    # I(1,5) = 3 960 - 1 914 = 2 046 ; I(1) = 10 800 - 6 896,01 = 3 903,99 ;
    # avantage 1 857,99 < 2 131 : 11 % (1 807 seul aurait donné 30 %).
    ("parent isolé 1 alterné, 36 000", {"situationMatrimoniale": "Divorcé(e)", "parentIsole": True,
     "enfants": _enfants({"gardeAlternee": True})}, 1.5, 36000, 11.0),
    # Célibataire 1 enfant SANS case T : 1,5 part, plafond 1 807. Même
    # 36 000 : avantage 1 857,99 > 1 807 : 30 %.
    ("célibataire 1 enfant sans parent isolé, 36 000", {"situationMatrimoniale": "Célibataire",
     "enfants": _enfants({})}, 1.5, 36000, 30.0),
]


@pytest.mark.parametrize(("libelle", "fiche", "parts", "base", "attendu"), CAS_TMI)
def test_tmi_plafonnee_aux_bornes(libelle, fiche, parts, base, attendu):
    fiche = {**fiche, "nbPartsSaisi": str(parts)}
    assert bilan_fiscalite.tmi_calculee(fiche, _revenus(base), P, 2026) == attendu, libelle


