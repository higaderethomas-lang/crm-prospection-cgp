"""Contrôle de bout en bout, zone « sociétés ».

Patrimoine professionnel en profondeur : holdings à plusieurs étages,
détention croisée des deux époux, liens multiples, sociétés rattachées, AGA
et BSPCE, et la parité des trois chiffres d'une même ligne (page de
synthèse `donnees_bilan._quote_part_societe`, ligne du tableau imprimé
`bilan._quote_part`, total du tableau `patrimoine.professionnel`).

Valeurs attendues calculées à la main depuis les règles écrites :
- la quote-part ne lit que la part en direct (les niveaux ne
  s'additionnent pas) ; une filiale détenue par une holding ne pèse
  rien de plus, sa valeur est dans celle de la holding ;
- une part hors ]0 ; 100] laisse la valorisation entière ;
- une société rattachée sans part ne compte pas ;
- sous le statut « Aucun », la rémunération ne compte pas.

Roster fictif : Pascal Lambert, Géraldine et Pierre Vasseur, Henri Bertin,
famille Mercier.
"""

from datetime import date

import pytest

from app.services import bilan_credits, parametres_bilan, societes_fiche
from app.services.rapports import bilan, donnees_bilan
from app.services.reglementaire import _total_des_parts, synthese_societes

AU = date(2026, 11, 17)


def _patrimoine(fiche: dict):
    credits = bilan_credits.synthese(fiche, {}, parametres_bilan.defauts(), au=AU)
    return donnees_bilan._patrimoine(fiche, credits)


def _ligne_imprimee(societe: dict) -> dict:
    """La ligne que le tableau « Titres de sociétés » du bilan imprimé lit."""
    return synthese_societes({"societes": [societe]}, None)["lignes"][0]


# --- 1. Parité : la ligne imprimée et la page de synthèse -------------------
#
# Une même société, deux lectures : `_quote_part_societe` (page de synthèse,
# total du tableau) et `bilan._quote_part` (cellule « Quote-part » de la
# ligne). La seconde relit la part après son passage en TEXTE arrondi à deux
# décimales (`_total_des_parts`), la première la lit telle que saisie.

PARITE = [
    # (nom, valorisation, parts, autres liens, attendu calculé à la main)
    ("33 %", "3 000 000", "33", [], 990_000.0),
    ("33,333 % : 3 M x 0,33333", "3 000 000", "33,333", [], 999_990.0),
    ("12,345 % de 10 M", "10 000 000", "12,345", [], 1_234_500.0),
    ("66,666 % de 1,5 M", "1 500 000", "66,666", [], 999_990.0),
    ("99,999 % de 1 M", "1 000 000", "99,999", [], 999_990.0),
    ("0,125 % de 8 M", "8 000 000", "0,125", [], 10_000.0),
    ("50.5 % au point", "2 000 000", "50.5", [], 1_010_000.0),
    ("« 25 % » avec le signe", "800 000", "25 %", [], 200_000.0),
    ("vide : entière", "800 000", "", [], 800_000.0),
    ("100 %", "800 000", "100", [], 800_000.0),
    ("120 % : entière", "800 000", "120", [], 800_000.0),
    ("-10 % : entière", "800 000", "-10", [], 800_000.0),
    ("deux liens directs 30 + 20", "1 000 000", "30", [{"detenuPar": "", "parts": "20"}], 500_000.0),
    ("deux liens directs 33,333 + 33,333", "3 000 000", "33,333",
     [{"detenuPar": "", "parts": "33,333"}], 1_999_980.0),
    ("deux liens directs 60 + 50 : 110, entière", "1 000 000", "60",
     [{"detenuPar": "", "parts": "50"}], 1_000_000.0),
    ("direct vide + direct 40 : 40", "1 000 000", "", [{"detenuPar": "", "parts": "40"}], 400_000.0),
    ("direct -20 + direct 70 : 50", "1 000 000", "-20", [{"detenuPar": "", "parts": "70"}], 500_000.0),
    ("holding 95 + direct 4,999", "1 000 000", "95", "H", 49_990.0),
]


def _societe_parite(valorisation: str, parts: str, autres) -> dict:
    if autres == "H":
        return {"id": "s", "valorisation": valorisation, "parts": parts, "detenuPar": "h",
                "autresDetenteurs": [{"detenuPar": "", "parts": "4,999"}]}
    return {"id": "s", "valorisation": valorisation, "parts": parts, "autresDetenteurs": autres}


@pytest.mark.parametrize(("nom", "valorisation", "parts", "autres", "attendu"), PARITE)
def test_page_de_synthese_quote_part_calculee_a_la_main(nom, valorisation, parts, autres, attendu) -> None:
    societe = _societe_parite(valorisation, parts, autres)
    assert donnees_bilan._quote_part_societe(societe) == pytest.approx(attendu, abs=0.01), nom


@pytest.mark.parametrize(("nom", "valorisation", "parts", "autres", "attendu"), PARITE)
def test_ligne_imprimee_meme_quote_part_que_la_synthese(nom, valorisation, parts, autres, attendu) -> None:
    """La cellule « Quote-part » d'une ligne doit valoir ce que le
    total du même tableau compte pour elle."""
    societe = _societe_parite(valorisation, parts, autres)
    if autres == "H":
        # La holding doit exister dans la liste pour que le lien tienne.
        ligne = synthese_societes({"societes": [{"id": "h", "nom": "H"}, societe]}, None)["lignes"][1]
    else:
        ligne = _ligne_imprimee(societe)
    assert bilan._quote_part(ligne) == pytest.approx(attendu, abs=0.01), nom


# --- 2. Holdings à plusieurs étages, détention croisée ---------------------

GROUPES = [
    (
        "trois étages : seule la tête compte",
        [
            {"id": "h", "nature": "holding", "valorisation": "1 000 000", "parts": "100"},
            {"id": "f", "valorisation": "600 000", "parts": "60", "detenuPar": "h"},
            {"id": "sf", "valorisation": "300 000", "parts": "80", "detenuPar": "f"},
        ],
        1_000_000.0,
    ),
    (
        "tête à 70 % : 70 % de la holding, rien des filles",
        [
            {"id": "h", "nature": "holding", "valorisation": "2 000 000", "parts": "70"},
            {"id": "f", "valorisation": "900 000", "parts": "100", "detenuPar": "h"},
        ],
        1_400_000.0,
    ),
    (
        "époux à deux holdings qui tiennent une même fille",
        [
            {"id": "h1", "nature": "holding", "valorisation": "1 000 000", "parts": "60",
             "attribution": "personne1"},
            {"id": "h2", "nature": "holding", "valorisation": "500 000", "parts": "40",
             "attribution": "personne2"},
            {"id": "f", "valorisation": "800 000", "parts": "50", "detenuPar": "h1",
             "autresDetenteurs": [{"detenuPar": "h2", "parts": "50"}]},
        ],
        600_000.0 + 200_000.0,
    ),
    (
        "fille tenue par la holding ET en direct à 10 %",
        [
            {"id": "h", "nature": "holding", "valorisation": "1 000 000", "parts": "100"},
            {"id": "f", "valorisation": "500 000", "parts": "90", "detenuPar": "h",
             "autresDetenteurs": [{"detenuPar": "", "parts": "10"}]},
        ],
        1_000_000.0 + 50_000.0,
    ),
    (
        "petite-fille tenue en direct à 5 % sous deux étages",
        [
            {"id": "h", "nature": "holding", "valorisation": "3 000 000", "parts": "100"},
            {"id": "f", "valorisation": "1 000 000", "parts": "100", "detenuPar": "h"},
            {"id": "pf", "valorisation": "400 000", "parts": "95", "detenuPar": "f",
             "autresDetenteurs": [{"detenuPar": "", "parts": "5"}]},
        ],
        3_000_000.0 + 20_000.0,
    ),
    (
        "holding commune aux époux, 50 + 50 en direct",
        [
            {"id": "h", "nature": "holding", "valorisation": "1 200 000", "parts": "50",
             "attribution": "Commun", "autresDetenteurs": [{"detenuPar": "", "parts": "50"}]},
        ],
        1_200_000.0,
    ),
    (
        "lien vers une holding disparue : redevient direct au nettoyage, pas avant",
        [
            {"id": "f", "valorisation": "500 000", "parts": "40", "detenuPar": "fantome"},
        ],
        0.0,
    ),
]


@pytest.mark.parametrize(("nom", "societes", "attendu"), GROUPES)
def test_patrimoine_professionnel_d_un_groupe(nom, societes, attendu) -> None:
    assert _patrimoine({"societes": societes}).professionnel == pytest.approx(attendu), nom


def test_le_net_compte_le_groupe_et_les_titres_attribues() -> None:
    """Henri Bertin : RP 600 000 avec 200 000 de dette, livret 50 000,
    holding 1 M à 100 %, filiale 400 000 sous la holding, SCI 300 000 à 5 %
    en direct, AGA 30 000, BSPCE 12 500,50.
    Pro = 1 000 000 + 0 + 15 000 + 30 000 + 12 500,50 = 1 057 500,50.
    Net = 600 000 + 50 000 + 1 057 500,50 - 200 000 = 1 507 500,50."""
    fiche = {
        "biensImmobiliers": [{"type": "Résidence principale", "valeur": "600 000",
                              "creditRestant": "200 000"}],
        "placementsFinanciers": [{"type": "Livret A", "encours": "50 000"}],
        "societes": [
            {"id": "h", "nature": "holding", "valorisation": "1 000 000", "parts": "100"},
            {"id": "f", "valorisation": "400 000", "parts": "100", "detenuPar": "h"},
            {"id": "sci", "valorisation": "300 000", "parts": "95", "detenuPar": "h",
             "autresDetenteurs": [{"detenuPar": "", "parts": "5"}]},
        ],
        "titresAttribues": [
            {"type": "AGA", "valeur": "30 000"},
            {"type": "BSPCE", "valeur": "12 500,50"},
        ],
    }
    p = _patrimoine(fiche)
    assert p.professionnel == pytest.approx(1_057_500.50)
    assert p.net == pytest.approx(1_507_500.50)
    assert {poche.libelle: poche.montant for poche in p.poches}["Titres de sociétés"] == pytest.approx(1_057_500.50)


TITRES = [
    ("AGA seule", [{"type": "AGA", "valeur": "15 000"}], 15_000.0),
    ("BSPCE au point de milliers", [{"type": "BSPCE", "valeur": "1.250.000"}], 1_250_000.0),
    ("Autre à la virgule", [{"type": "Autre", "valeur": "2 500,75"}], 2_500.75),
    ("valeur vide", [{"type": "AGA", "valeur": ""}], 0.0),
    ("deux titres", [{"type": "AGA", "valeur": "10 000"}, {"type": "BSPCE", "valeur": "5 000"}], 15_000.0),
    ("ligne non dictionnaire ignorée", ["AGA", {"type": "AGA", "valeur": "1 000"}], 1_000.0),
]


@pytest.mark.parametrize(("nom", "titres", "attendu"), TITRES)
def test_titres_attribues_au_patrimoine(nom, titres, attendu) -> None:
    assert _patrimoine({"titresAttribues": titres}).professionnel == pytest.approx(attendu), nom


def test_titres_attribues_seuls_rendent_le_bilan_renseigne() -> None:
    assert _patrimoine({"titresAttribues": [{"type": "AGA", "valeur": "1"}]}).renseigne is True


# --- 3. Sociétés rattachées (societeFicheId) --------------------------------

RATTACHEES = [
    ("rattachée vide", {"parts": ""}, 0.0),
    ("rattachée « 0 »", {"parts": "0"}, 0.0),
    ("rattachée 25 %", {"parts": "25"}, 250_000.0),
    ("rattachée 25 % mais détenue via holding", {"parts": "25", "detenuPar": "h"}, 0.0),
]


@pytest.mark.parametrize(("nom", "surcharge", "attendu"), RATTACHEES)
def test_societe_rattachee(nom, surcharge, attendu) -> None:
    societe = {"id": "s", "valorisation": "1 000 000", "societeFicheId": "f1", **surcharge}
    assert donnees_bilan._quote_part_societe(societe) == pytest.approx(attendu), nom


# --- 4. Le total des parts imprimé ------------------------------------------

TOTAUX = [
    (["33,33", "33,33", "33,34"], "100"),
    (["95", "5"], "100"),
    (["12,5", "12,5"], "25"),
    (["0,1", "0,2"], "0,3"),
    (["50", ""], "50"),
    (["", ""], ""),
    (["95 %", "5 %"], "100"),
    (["10,25", "10,25"], "20,5"),
]


@pytest.mark.parametrize(("parts", "attendu"), TOTAUX)
def test_total_des_parts(parts, attendu) -> None:
    liens = [{"detenuPar": "", "parts": p} for p in parts]
    assert _total_des_parts(liens) == attendu


# --- 5. La synthèse du groupe ----------------------------------------------


def test_synthese_trois_etages_ordre_et_detenteurs() -> None:
    societes = [
        {"id": "sf", "nom": "Mercier Logistique", "parts": "80", "detenuPar": "f"},
        {"id": "f", "nom": "Mercier Industrie", "parts": "60", "detenuPar": "h"},
        {"id": "h", "nom": "Mercier Holding", "nature": "holding", "parts": "100"},
    ]
    synthese = synthese_societes({"societes": societes}, None)
    noms = [l["nom"] for l in synthese["lignes"]]
    # Holding d'abord, puis l'ordre de saisie.
    assert noms == ["Mercier Holding", "Mercier Logistique", "Mercier Industrie"]
    par_nom = {l["nom"]: l for l in synthese["lignes"]}
    assert par_nom["Mercier Logistique"]["detenue_par"] == "Mercier Industrie"
    assert par_nom["Mercier Industrie"]["detenue_par"] == "Mercier Holding"
    assert par_nom["Mercier Holding"]["detenue_par"] == "En direct"
    assert par_nom["Mercier Logistique"]["part_directe"] is None
    assert par_nom["Mercier Holding"]["part_directe"] == "100"


REMUNERATIONS = [
    # (statut, rémunération, dividendes, rému comptée, dividendes comptés)
    ("TNS", "60 000", "10 000", 60_000.0, 10_000.0),
    ("Assimilé salarié", "85 000,50", "", 85_000.50, 0.0),
    ("Facturation", "120 000", "0", 120_000.0, 0.0),
    ("Aucun", "40 000", "25 000", 0.0, 25_000.0),
    ("Aucun revenu de la société", "40 000", "", 0.0, 0.0),
    ("", "30 000", "5 000", 30_000.0, 5_000.0),
    ("TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)", "1.200.000", "", 1_200_000.0, 0.0),
]


@pytest.mark.parametrize(("statut", "remu", "divs", "attendu_remu", "attendu_divs"), REMUNERATIONS)
def test_remuneration_et_dividendes_du_dirigeant(statut, remu, divs, attendu_remu, attendu_divs) -> None:
    synthese = synthese_societes({"societes": [{
        "id": "s", "nom": "Lambert Conseil", "statutSocialDirigeant": statut,
        "remunerationDirigeant": remu, "dividendesPercus": divs,
    }]}, None)
    assert synthese["remuneration_totale"] == pytest.approx(attendu_remu)
    assert synthese["dividendes_totaux"] == pytest.approx(attendu_divs)


def test_les_totaux_additionnent_tout_le_groupe() -> None:
    synthese = synthese_societes({"societes": [
        {"id": "h", "nom": "Lambert Holding", "nature": "holding", "statutSocialDirigeant": "TNS",
         "remunerationDirigeant": "50 000", "dividendesPercus": "20 000", "valorisation": "1 000 000"},
        {"id": "f", "nom": "Lambert Conseil", "detenuPar": "h", "statutSocialDirigeant": "Aucun",
         "remunerationDirigeant": "99 999", "dividendesPercus": "", "valorisation": "300 000"},
        {"id": "g", "nom": "Lambert Data", "detenuPar": "h", "statutSocialDirigeant": "Assimilé salarié",
         "remunerationDirigeant": "70 000", "dividendesPercus": "5 000,50", "valorisation": "200 000,50"},
    ]}, None)
    assert synthese["remuneration_totale"] == pytest.approx(120_000.0)
    assert synthese["dividendes_totaux"] == pytest.approx(25_000.50)
    assert synthese["valorisation_totale"] == pytest.approx(1_500_000.50)


# --- 6. Racines de détention ------------------------------------------------

FOYER_VASSEUR = societes_fiche.Detenteurs.des_membres(
    [("p1", "Pierre", "Vasseur"), ("p2", "Géraldine", "Vasseur")]
)

RACINES = [
    ("personne1", "personne:p1"),
    ("personne2", "personne:p2"),
    ("personne:p2", "personne:p2"),
    ("personne:p1", "personne:p1"),
    ("Commun", "foyer"),
    ("", "foyer"),
    ("personne:inconnu", "foyer"),
]


@pytest.mark.parametrize(("attribution", "cle"), RACINES)
def test_racine_d_une_societe(attribution, cle) -> None:
    assert FOYER_VASSEUR.racine_de({"attribution": attribution}).cle == cle


def test_le_foyer_de_meme_nom_se_nomme_une_fois() -> None:
    assert FOYER_VASSEUR.foyer.libelle == "Pierre et Géraldine VASSEUR"


def test_detenue_par_nomme_le_conjoint_et_la_holding_dans_un_lien_double() -> None:
    synthese = synthese_societes({"societes": [
        {"id": "h", "nom": "Vasseur Holding", "nature": "holding", "parts": "100", "attribution": "personne1"},
        {"id": "sci", "nom": "Vasseur Pierre", "parts": "70", "detenuPar": "h", "attribution": "personne2",
         "autresDetenteurs": [{"detenuPar": "", "parts": "30"}]},
    ]}, None, FOYER_VASSEUR)
    sci = synthese["lignes"][1]
    assert sci["detenue_par"] == "Vasseur Holding 70 % · En direct (Géraldine VASSEUR) 30 %"
    assert sci["part_detenue"] == "100"
    assert sci["part_directe"] == "30"


# --- 7. Nettoyage des liens --------------------------------------------------

NETTOYAGES = [
    (
        "cycle à trois : a <- c <- b <- a, le premier lien qui ferme saute",
        [
            {"id": "a", "detenuPar": "c"},
            {"id": "b", "detenuPar": "a"},
            {"id": "c", "detenuPar": "b"},
        ],
        ["", "a", "b"],
    ),
    (
        "chaîne de quatre sans cycle : rien ne bouge",
        [
            {"id": "a", "detenuPar": ""},
            {"id": "b", "detenuPar": "a"},
            {"id": "c", "detenuPar": "b"},
            {"id": "d", "detenuPar": "c"},
        ],
        ["", "a", "b", "c"],
    ),
    (
        "auto-détention",
        [{"id": "a", "detenuPar": "a"}],
        [""],
    ),
    (
        "lien vers une société sans id",
        [{"nom": "Sans id"}, {"id": "b", "detenuPar": "x"}],
        ["", ""],
    ),
]


@pytest.mark.parametrize(("nom", "societes", "attendu"), NETTOYAGES)
def test_nettoyer_detentions(nom, societes, attendu) -> None:
    resultat = societes_fiche.nettoyer_detentions({"societes": societes})
    assert [s.get("detenuPar", "") or "" for s in resultat["societes"]] == attendu, nom


def test_le_nettoyage_d_un_cycle_par_lien_complementaire() -> None:
    """a détenue à 100 % en direct et à 10 % par b ; b détenue par a : le
    lien complémentaire de a ferme la boucle."""
    donnees = {"societes": [
        {"id": "a", "detenuPar": "", "autresDetenteurs": [{"detenuPar": "b", "parts": "10"}]},
        {"id": "b", "detenuPar": "a"},
    ]}
    resultat = societes_fiche.nettoyer_detentions(donnees)
    assert resultat["societes"][0]["autresDetenteurs"][0]["detenuPar"] == ""
    assert resultat["societes"][1]["detenuPar"] == "a"


# --- 8. Lignes vides de la fiche société -------------------------------------

EPURATIONS = [
    ("support seul : sort", {"tresorerie": [{"support": "Compte-titres"}]}, 0),
    ("montant 0 : reste", {"tresorerie": [{"support": "", "montant": "0"}]}, 1),
    ("espaces seulement : sort", {"tresorerie": [{"etablissement": "   "}]}, 0),
    ("échéance seule : reste", {"tresorerie": [{"echeance": "2027"}]}, 1),
    ("dette concours seul : sort", {"dettes": [{"concours": "Emprunt bancaire 1"}]}, 0),
    ("dette mensualité seule : reste", {"dettes": [{"mensualite": "1 200"}]}, 1),
]


@pytest.mark.parametrize(("nom", "donnees", "reste"), EPURATIONS)
def test_epurer_lignes_vides(nom, donnees, reste) -> None:
    resultat = societes_fiche.epurer_lignes_vides(dict(donnees))
    cle = next(iter(donnees))
    assert len(resultat[cle]) == reste, nom


# --- 9. Le tableau imprimé : lignes et total --------------------------------


def _imprimer(session, utilisateur, donnees: dict) -> str:
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from tests.factories import completer_fiche_cabinet, make_fiche_patrimoniale, make_personne

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_personne(session, nom="Bertin", prenom="Henri", statut="client")
    session.flush()
    make_fiche_patrimoniale(session, personne, {
        "personne1": {"civilite": "M.", "nom": "Bertin", "prenom": "Henri"},
        "situationMatrimoniale": "Célibataire", **donnees,
    })
    session.flush()
    return bilan.construire_html(donnees_bilan.rassembler(session, utilisateur, personne, au=AU))


def _tableau(html: str, titre: str) -> str:
    tableau = html.split(titre, 1)[1].split("</table>", 1)[0]
    return tableau.replace(" ", " ").replace(" ", " ")


def test_les_lignes_du_tableau_imprime_font_son_total(session, utilisateur_dev) -> None:
    """Vu sur le document : 33,333 % d'une société de 3 M. La page de
    synthèse et le total comptent 999 990 € ; la ligne doit dire la même
    chose."""
    html = _imprimer(session, utilisateur_dev, {"societes": [
        {"id": "s", "nom": "Bertin Partners", "forme": "SAS",
         "valorisation": "3 000 000", "parts": "33,333"},
    ]})
    titres = _tableau(html, "détenus en direct")
    ligne = titres.split("Bertin Partners", 1)[1].split("</tr>", 1)[0]
    assert "999 990 €" in ligne
    assert "999 990 €" in titres.split("Total", 1)[1]


def test_le_tableau_du_dirigeant_imprime_le_groupe_entier(session, utilisateur_dev) -> None:
    html = _imprimer(session, utilisateur_dev, {"societes": [
        {"id": "h", "nom": "Bertin Holding", "nature": "holding", "valorisation": "1 000 000",
         "parts": "100", "statutSocialDirigeant": "TNS", "remunerationDirigeant": "60 000",
         "dividendesPercus": "15 000"},
        {"id": "f", "nom": "Bertin Assurances", "detenuPar": "h", "valorisation": "500 000",
         "parts": "100", "statutSocialDirigeant": "Aucun", "remunerationDirigeant": "30 000",
         "dividendesPercus": ""},
    ]})
    dirigeant = _tableau(html, "ce que le dirigeant en retire")
    assert "Bertin Assurances" in dirigeant
    total = dirigeant.split("Total", 1)[1]
    assert "60 000 €" in total and "15 000 €" in total
    titres = _tableau(html, "détenus en direct")
    # Seule la holding est détenue en direct ; la filiale n'a pas de ligne.
    assert "Bertin Assurances" not in titres
    assert "1 000 000 €" in titres.split("Total", 1)[1]
