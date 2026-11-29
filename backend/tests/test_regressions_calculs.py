"""Non-régressions, côté serveur : pour chaque règle, le cas voisin qu'elle
oublierait ou la jumelle qui ne dirait plus la même chose (écran et
serveur).

Valeurs attendues calculées à la main : barème 2026 (revenus 2025), CGI
art. 194, 197 I 2, art. 32, et les règles écrites dans le code.
Un rouge est un constat, pas une régression du test.
"""

from decimal import Decimal

import pytest

from app.services import bilan_fiscalite, bilan_revenus, parametres_bilan
from app.services.montants import depuis_saisie
from app.services.rapports import formats
from app.services.societes_fiche import part_saisie

P = parametres_bilan.defauts()


# --------------------------------------------- 1. TMI plafonnée
def _revenus(base: float) -> dict:
    """Une base au barème exacte, sans passer par un abattement."""
    return {"lignes": [{
        "categorie": "traitements_salaires", "regime": "", "imposable": base,
        "abattement": {"base_imposable": base, "montant": 0},
    }]}


def _enfants(*specs):
    return [{"aCharge": True, "lien": "enfant", **s} for s in specs]


# libellé, fiche (sans nbParts), parts, base, TMI attendue
# Calculs à la main, impôt I(R, N) au barème sans décote :
CAS_TMI = [
    # Parent isolé, 1 enfant en résidence alternée SEUL : 1,5 part, plafond
    # 1 807 + 0,5 x (4 262 - 3 614) = 2 131. Base 40 000 : I(1) = 5 103,99,
    # I(1,5) = 2 486, avantage 2 618 > 2 131 : quotient à 1 part, 30 %.
    ("parent isolé, 1 alterné, 40 000", {"situationMatrimoniale": "Divorcé(e)", "parentIsole": True,
     "enfants": _enfants({"gardeAlternee": True})}, 1.5, 40000, 30.0),
    # Même foyer, 30 000 : I(1) = 2 104, I(1,5) = 1 386, avantage 718 : 11 %.
    ("parent isolé, 1 alterné, 30 000", {"situationMatrimoniale": "Divorcé(e)", "parentIsole": True,
     "enfants": _enfants({"gardeAlternee": True})}, 1.5, 30000, 11.0),
    # Parent isolé 1 exclusif + 1 alterné : 2,25 parts ; plafond
    # 1,25 x 3 614 + 648 = 5 165,5. Base 45 000 : I(1) = 6 603,99,
    # I(2,25) = 2 079, avantage 4 525 < 5 165,5 : 11 %.
    ("parent isolé 1 exclusif + 1 alterné, 45 000", {"situationMatrimoniale": "Célibataire", "parentIsole": True,
     "enfants": _enfants({}, {"gardeAlternee": True})}, 2.25, 45000, 11.0),
    # Base 60 000 : I(1) = 11 103,99, I(2,25) = 3 729, avantage 7 375 : 30 %.
    ("parent isolé 1 exclusif + 1 alterné, 60 000", {"situationMatrimoniale": "Célibataire", "parentIsole": True,
     "enfants": _enfants({}, {"gardeAlternee": True})}, 2.25, 60000, 30.0),
    # Mariés, conjoint invalide, sans enfant : 2,5 parts, plafond 1 807 +
    # 1 801 = 3 608. Base 70 000 : I(2) = 7 207,98, I(2,5) = 4 510,
    # avantage 2 698 < 3 608 : 11 % (sans la réduction d'invalidité : 30 %).
    ("mariés, conjoint invalide, 70 000", {"situationMatrimoniale": "Marié(e)",
     "personne2": {"handicap": True}}, 2.5, 70000, 11.0),
    # Pacsés, déclarant invalide, 120 000 : q2 = 60 000 -> I(2) = 22 207,98 ;
    # q2,5 = 48 000 -> I(2,5) = 2,5 x (1 977,69 + 5 526,3) = 18 759,98 ;
    # avantage 3 448 < 3 608 : 30 % (q 48 000).
    ("pacsés, déclarant invalide, 120 000", {"situationMatrimoniale": "Pacsé(e)",
     "personne1": {"handicap": True}}, 2.5, 120000, 30.0),
    # Veuf, 2 enfants : 3 parts, base 1 ; plafond 2 x 3 614 + 2 011 = 9 239.
    # 50 000 : I(1) = 8 103,99, I(3) = 1 672, avantage 6 432 : 11 %.
    ("veuf 2 enfants, 50 000", {"situationMatrimoniale": "Veuf(ve)",
     "enfants": _enfants({}, {})}, 3, 50000, 11.0),
    # 100 000 : I(1) = 24 800,52, I(3) = 9 311,97, avantage 15 489 : 41 %.
    ("veuf 2 enfants, 100 000", {"situationMatrimoniale": "Veuf(ve)",
     "enfants": _enfants({}, {})}, 3, 100000, 41.0),
    # Mariés, 2 exclusifs + 1 alterné (rang 3 : demi-part) : 3,5 parts,
    # plafond 1,5 x 3 614 = 5 421. 200 000 : I(2) = 49 601,04,
    # I(3,5) = 35 864, avantage 13 737 : 41 %.
    ("mariés 2 exclusifs + 1 alterné, 200 000", {"situationMatrimoniale": "Marié(e)",
     "enfants": _enfants({}, {}, {"gardeAlternee": True})}, 3.5, 200000, 41.0),
    # Union civile = couple : 2 enfants, 3 parts, 200 000 : avantage 10 289
    # (cas VASSEUR) > 3 614 : 41 %.
    ("union civile 2 enfants, 200 000", {"situationMatrimoniale": "Union civile",
     "enfants": _enfants({}, {})}, 3, 200000, 41.0),
    # Remarié(e), idem.
    ("remarié 2 enfants, 200 000", {"situationMatrimoniale": "Remarié(e)",
     "enfants": _enfants({}, {})}, 3, 200000, 41.0),
    # Célibataire sans enfant, 1 part : jamais plafonné. 84 577 pile : 30 %.
    ("célibataire, 84 577 pile", {"situationMatrimoniale": "Célibataire"}, 1, 84577, 30.0),
    ("célibataire, 84 578", {"situationMatrimoniale": "Célibataire"}, 1, 84578, 41.0),
    # Enfant majeur « autre » (lien autre) : pas de part, pas de plafond.
    ("célibataire + personne à charge « autre », 40 000", {"situationMatrimoniale": "Célibataire",
     "enfants": [{"aCharge": True, "lien": "autre"}]}, 1, 40000, 30.0),
    # Sans situation saisie : parts de base lues dans
    # les parts, 3 - 1 (deux enfants) = 2, un couple ; 200 000 : avantage
    # 10 289 > 3 614, 41 % (30 % avant, quotient des parts écrites).
    ("sans situation, 3 parts, 200 000", {"enfants": _enfants({}, {})}, 3, 200000, 41.0),
    # Couple, enfant invalide exclusif : 3 parts (2 + 0,5 + 0,5), plafond
    # 2 x 1 807 + 1 801 = 5 415. 100 000 : q3 33 333 (30 %), q2 50 000
    # (30 %) : 30 % des deux côtés.
    ("mariés, 1 enfant invalide, 100 000", {"situationMatrimoniale": "Marié(e)",
     "enfants": _enfants({"handicap": True})}, 3, 100000, 30.0),
    # 75 000 : q3 = 25 000 (11 %), q2 = 37 500 (30 %). I(2) = 2 x
    # (1 977,69 + 2 376,3) = 8 707,98 ; I(3) = 3 x 1 474 = 4 422 ;
    # avantage 4 286 < 5 415 : 11 %.
    ("mariés, 1 enfant invalide, 75 000", {"situationMatrimoniale": "Marié(e)",
     "enfants": _enfants({"handicap": True})}, 3, 75000, 11.0),
]


@pytest.mark.parametrize(("libelle", "fiche", "parts", "base", "attendu"), CAS_TMI)
def test_tmi_plafonnee(libelle, fiche, parts, base, attendu):
    fiche = {**fiche, "nbPartsSaisi": str(parts)}
    assert bilan_fiscalite.tmi_calculee(fiche, _revenus(base), P, 2026) == attendu, libelle


# ------------------------------- 2. Montants saisis (e15bfbb9, jumelle écran)
# Ce que `montantEnNombre` (écran) rend pour la même chaîne : le bilan
# imprimé doit dire le même chiffre que la fiche.
CAS_MONTANTS = [
    ("1e5", 0.0), ("1E5", 0.0), ("-1e5", 0.0), ("Infinity", 0.0), ("inf", 0.0), ("nan", 0.0),
    ("100000", 100000.0), ("100 000", 100000.0), ("100 000", 100000.0), ("1.234.567", 1234567.0),
    ("1.234,56", 1234.56), ("1,234.56", 1234.56), ("12,5", 12.5), ("12.5", 12.5), ("-3,5", -3.5),
    ("", 0.0), ("-", 0.0), (",", 0.0),
    # `parseFloat` (écran) lit le début d'une chaîne : « 1_000 » vaut 1 à
    # l'écran ; Python `float` accepte le tiret bas et lit 1 000.
    ("1_000", 1.0),
    # « 100000 environ » : « 0e » se lit notation scientifique, 0 des deux côtés.
    ("100000 environ", 0.0),
]


@pytest.mark.parametrize(("saisie", "attendu"), CAS_MONTANTS)
def test_depuis_saisie_jumelle_de_l_ecran(saisie, attendu):
    assert depuis_saisie(saisie) == pytest.approx(attendu)


# Parts de société : jumelle de `pourcentage` de
# `lib/groupe-societes` (« 95 % » 95, « 1e1 » 0, « 1_0 » 0 car l'écran
# n'accepte que chiffres et une décimale).
@pytest.mark.parametrize(("saisie", "attendu"), [
    ("95 %", 95.0), ("95%", 95.0), ("33,33", 33.33), ("1e1", 0.0), ("0x14", 0.0), ("1_0", 0.0), ("", 0.0),
])
def test_part_saisie_jumelle_de_l_ecran(saisie, attendu):
    assert part_saisie(saisie) == pytest.approx(attendu)


# ------------------- 3. Le zéro signé au document (même règle à l'écran)
# L'écran écrit « 0 € » tout ce qui s'arrondit à zéro ; les documents
# imprimés passent par
# `formats.euros` / `pourcent` / `decimal`.
@pytest.mark.parametrize(("appel", "attendu"), [
    (lambda: formats.euros(-0.4), "0 €"),
    (lambda: formats.euros(-0.49), "0 €"),
    (lambda: formats.euros(-0.004, centimes=True), "0,00 €"),
    (lambda: formats.pourcent(-0.004), "0,00 %"),
    (lambda: formats.pourcent(-0.04, 1), "0,0 %"),
    (lambda: formats.decimal(-0.001), "0,00"),
    # Témoins : le demi s'arrondit au-dessus en valeur absolue (Intl).
    (lambda: formats.euros(-0.5), "−1 €"),
    (lambda: formats.euros(-2.5), "−3 €"),
    (lambda: formats.euros(250.5), "251 €"),
    (lambda: formats.pourcent(2.25, 1), "2,3 %"),
    (lambda: formats.pourcent(0.125), "0,13 %"),
])
def test_zero_signe_au_document(appel, attendu):
    assert appel().replace(" ", " ").replace(" ", " ") == attendu.replace(" ", " ")


# Plus fort reste, somme 100.
@pytest.mark.parametrize(("valeurs", "attendu"), [
    ([1, 1, 1], [34, 33, 33]),
    ([11.6, 2.3, 86.1], [12, 2, 86]),
    ([50, 50], [50, 50]),
    ([1], [100]),
    ([0.4, 99.6], [0, 100]),
])
def test_pourcentages_entiers(valeurs, attendu):
    assert formats.pourcentages_entiers(valeurs) == attendu


def test_demi_superieur_negatif():
    # Comme Intl (halfExpand) : le demi s'éloigne de zéro.
    assert formats.demi_superieur(-2.25, 1) == Decimal("-2.3")
    assert formats.demi_superieur(2.25, 1) == Decimal("2.3")


# ----------------------------- 4. Micro-foncier au foyer
def _bien(loyer, **extra):
    return {"id": f"b{loyer}", "usage": "locatif", "loyerAnnuel": str(loyer), "valeur": "200000",
            "repartition": [], **extra}


def _regimes(fiche):
    return [l["regime"] for l in bilan_revenus.lignes_derivees(fiche) if l.get("categorie") == bilan_revenus.FONCIERS]


@pytest.mark.parametrize(("libelle", "fiche", "attendu"), [
    # 7 500 + 7 500 = 15 000 pile : le seuil (« dépasse 15 000 ») n'est pas franchi.
    ("deux biens à 7 500 : 15 000 pile", {"biensImmobiliers": [_bien(7500), _bien(7501 - 1)]}, ["micro_foncier"] * 2),
    ("deux biens 7 500 + 7 501", {"biensImmobiliers": [_bien(7500), _bien(7501)]}, ["reel"] * 2),
    # Ligne saisie en net seul (le cas courant) : elle compte.
    ("bien 8 000 + SCPI nette 8 000", {"biensImmobiliers": [_bien(8000)],
     "revenus": [{"id": "s1", "categorie": "fonciers", "titulaire": "foyer", "montant_net": "8000"}]}, ["reel"]),
    # Le meublé n'entre pas au seuil foncier.
    ("bien nu 8 000 + meublé 20 000", {"biensImmobiliers": [_bien(8000), _bien(20000, regimeLocatif="bic")]},
     ["micro_foncier"]),
    # Le régime choisi prime.
    ("deux biens 10 000, micro choisi sur l'un", {"biensImmobiliers": [_bien(10000, regimeFiscalLoyers="micro"),
     _bien(10001)]}, ["micro_foncier", "reel"]),
])
def test_micro_foncier_du_foyer(libelle, fiche, attendu):
    assert _regimes(fiche) == attendu, libelle
