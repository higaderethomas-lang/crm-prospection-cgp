"""Cas de bout en bout, zone « foyers », côté serveur.

Jumelle de `frontend/src/test/foyers-cas-limites.test.ts` : ce que le bilan
imprimé calcule (revenus, TMI) sur des foyers variés. Valeurs attendues
calculées à la main (barème 2026, revenus 2025, et règles du code ou du
CGI). Un rouge est une divergence à expliquer.
"""

import uuid

import pytest

from app.services import bilan_fiscalite, bilan_revenus, parametres_bilan

P = parametres_bilan.defauts()


def _ligne(**extra):
    return {
        "id": str(uuid.uuid4()), "titulaire": "personne1", "categorie": "traitements_salaires",
        "abattement": "auto", "periodicite": "annuelle", "recurrent": True, **extra,
    }


def _synthese(lignes, **fiche):
    return bilan_revenus.synthese({"revenus": lignes, **fiche}, P)


# --------------------------------------------------------------- abattements
@pytest.mark.parametrize(
    ("libelle", "lignes", "imposable_foyer"),
    [
        ("salaires 300 000 et 3 000", [_ligne(montant_net="300000"), _ligne(titulaire="personne2", montant_net="3000")], 287936),
        ("gérant : salaire 100 000 + art. 62 80 000, un plafond", [_ligne(montant_net="100000"), _ligne(categorie="remuneration_gerance", montant_net="80000")], 165445),
        ("pensions 2 000 et 1 000 : deux planchers", [_ligne(categorie="pensions_retraites", montant_net="2000"), _ligne(categorie="pensions_retraites", titulaire="personne2", montant_net="1000")], 2092),
        ("pensions 50 000 et 1 000 : plafond du foyer", [_ligne(categorie="pensions_retraites", montant_net="50000"), _ligne(categorie="pensions_retraites", titulaire="personne2", montant_net="1000")], 46561),
        ("pension 300 : imposable 0", [_ligne(categorie="pensions_retraites", montant_net="300")], 0),
        ("salaire 99 999 999", [_ligne(montant_net="99999999")], 99985444),
        ("pension 99 999 999", [_ligne(categorie="pensions_retraites", montant_net="99999999")], 99995560),
        ("salaire 1 €", [_ligne(montant_net="1")], 0),
        ("dividendes au barème 10 000", [_ligne(categorie="rcm_dividendes", regime="bareme", montant_brut="10000")], 6000),
        ("BIC vente micro 100 000", [_ligne(categorie="bic", regime="micro_bic", sous_type="vente", montant_brut="100000")], 29000),
        ("allocations 6 000 : non imposables", [_ligne(categorie="prestations_sociales", titulaire="foyer", montant_net="6000")], 0),
        ("ligne vide", [_ligne(montant_net="", montant_brut="")], 0),
    ],
)
def test_imposable_du_foyer(libelle, lignes, imposable_foyer):
    assert round(_synthese(lignes)["foyer"]["imposable"], 2) == pytest.approx(imposable_foyer, abs=0.01), libelle


def test_revenus_du_foyer_allocations_comprises():
    """Le total de la colonne de Revenus ;
    l'exonération joue sur l'imposable, pas sur les revenus du foyer."""
    revenus = _synthese([
        _ligne(montant_net="30000"),
        _ligne(categorie="prestations_sociales", titulaire="foyer", montant_net="6000"),
    ])
    assert bilan_fiscalite.revenus_du_foyer_calcules(revenus) == 36000


def test_fiche_vide_aucune_tmi_aucun_revenu():
    revenus = bilan_revenus.synthese({}, P)
    assert revenus["foyer"] == {"brut": 0, "net": 0, "imposable": 0}
    assert bilan_fiscalite.tmi_retenue({}) is None
    assert bilan_fiscalite.tmi_calculee({}, revenus, P, 2026) is None
    assert bilan_fiscalite.revenus_du_foyer_calcules(revenus) == 0


# ------------------------------------------------- TMI et quotient familial
# La tranche calculée n'est plus imprimée ni retenue ;
# le calcul reste juste pour l'estimation indicative de l'écran.
def _tmi_calculee(fiche, revenus):
    calculee = bilan_fiscalite.tmi_calculee(fiche, revenus, P, 2026)
    return f"{calculee:g}" if calculee is not None else None


def _enfants(n, **extra):
    return [{"aCharge": True, "lien": "enfant", **extra} for _ in range(n)]


@pytest.mark.parametrize(
    ("libelle", "net_salaire", "parts", "foyer", "attendu"),
    [
        # Base au barème = net - 14 555 au-delà de 145 550 de net (plafond des
        # 10 %), net x 0,9 en deçà.
        # Mariés 3 enfants, base 300 000 : plafonnement (art. 197-2), 41 %.
        ("mariés 3 enfants, base 300 000", 314555, "4",
         {"situationMatrimoniale": "Marié(e)", "enfants": _enfants(3)}, "41"),
        # Mariés 2 enfants, base 200 000 : plafonnement, 41 %.
        ("mariés 2 enfants, base 200 000", 214555, "3",
         {"situationMatrimoniale": "Marié(e)", "enfants": _enfants(2)}, "41"),
        # Témoin : mariés 2 enfants, base 100 000, sans plafonnement : 30 %.
        ("mariés 2 enfants, base 100 000", 111112, "3",
         {"situationMatrimoniale": "Marié(e)", "enfants": _enfants(2)}, "30"),
        # Veuf : UNE part de base au plafonnement (CGI art. 197 I 2, brochure
        # IR 2026 : « 1 part si vous êtes […] veuf »), plus la réduction
        # complémentaire de 2 011 € de sa part supplémentaire (relecture V2-01).
        # Plafond à 2,5 parts : 3 x 1 807 + 2 011 = 7 432.
        # Témoin : base 50 000, avantage 5 794 < 7 432 : 11 % (quotient 20 000).
        ("veuf 1 enfant, base 50 000", 55556, "2.5",
         {"situationMatrimoniale": "Veuf(ve)", "enfants": _enfants(1)}, "11"),
        # Base 150 000 : avantage 17 541 > 7 432, plafonné, quotient 150 000 à
        # 1 part : 41 % (2 parts de base donnaient 30 %).
        ("veuf 1 enfant, base 150 000", 164555, "2.5",
         {"situationMatrimoniale": "Veuf(ve)", "enfants": _enfants(1)}, "41"),
        # Base 60 000 : avantage 7 694 > 7 432, 30 % (quotient 60 000 à 1 part).
        ("veuf 1 enfant, base 60 000", 66667, "2.5",
         {"situationMatrimoniale": "Veuf(ve)", "enfants": _enfants(1)}, "30"),
        # Invalide seul, 1,5 part, base 40 000 : avantage 2 618 < 1 807 + 1 801
        # (réduction complémentaire de la demi-part d'invalidité) : 11 %
        # (quotient 26 667), et non 30 % au quotient d'une part.
        ("célibataire invalide, base 40 000", 44445, "1.5",
         {"situationMatrimoniale": "Célibataire", "personne1": {"handicap": True}}, "11"),
        # Parent isolé 1 enfant, base 100 000 à 2 parts : avantage 8 593 >
        # 4 262, 41 % (quotient à 1 part).
        ("parent isolé 1 enfant, base 100 000", 111112, "2",
         {"situationMatrimoniale": "Divorcé(e)", "parentIsole": True, "enfants": _enfants(1)}, "41"),
        # Témoin : parent isolé 1 enfant, base 44 000 : avantage 4 016 < 4 262,
        # 11 % (le plafond de droit commun, 2 x 1 807 = 3 614, aurait donné 30 %).
        ("parent isolé 1 enfant, base 44 000", 48889, "2",
         {"situationMatrimoniale": "Divorcé(e)", "parentIsole": True, "enfants": _enfants(1)}, "11"),
    ],
)
def test_tranche_calculee_quotient_familial(libelle, net_salaire, parts, foyer, attendu):
    fiche = {"revenus": [_ligne(montant_net=str(net_salaire))], "nbParts": parts, **foyer}
    revenus = bilan_revenus.synthese(fiche, P)
    assert _tmi_calculee(fiche, revenus) == attendu, libelle


def test_plafond_enfant_invalide_en_alternance():
    # Jumelle du test écran : la moitié de la réduction d'invalidité.
    fiche = {"situationMatrimoniale": "Marié(e)", "enfants": _enfants(1, handicap=True, gardeAlternee=True)}
    assert bilan_fiscalite._plafonnement(fiche, 2.5, P) == (2.0, 1807 + 1801 / 2)


def test_tmi_dividendes_pfu_seuls():
    fiche = {"revenus": [_ligne(categorie="rcm_dividendes", montant_brut="50000")], "nbParts": "1"}
    revenus = bilan_revenus.synthese(fiche, P)
    assert _tmi_calculee(fiche, revenus) is None


def test_tmi_deduction_per_fait_baisser_la_tranche():
    # Base 90 000 à 1 part (41 %) ; PER déduit 10 000 -> 80 000 (30 %).
    fiche = {
        "revenus": [_ligne(montant_net="104555")], "nbParts": "1",
        "dispositifsDeductions": [{"dispositif": "PER", "montant": "10000", "anneeFin": ""}],
    }
    revenus = bilan_revenus.synthese(fiche, P)
    assert _tmi_calculee(fiche, revenus) == "30"
