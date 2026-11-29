"""Contrôle de la zone « patrimoine ».

Valeurs attendues calculées à la main depuis les règles écrites
(`donnees_bilan._patrimoine`, `_quote_part_societe`, `societes_fiche.part_directe`,
`bilan_precaution.patrimoine_financier`) et comparées aux jumelles de l'écran
(`lib/groupe-societes.quotePartSociete`, `lib/bilan-patrimoine`). Fonctions
pures : aucune écriture en base.

Roster fictif : Serge Clement, Hervé Marchand.
"""

from datetime import date
from types import SimpleNamespace

import pytest

from app.services import bilan_credits, bilan_precaution, parametres_bilan, societes_fiche
from app.services.rapports import donnees_bilan

AU = date(2026, 11, 17)


def _societe(**surcharge: object) -> dict:
    return {"valorisation": "2 000 000", "parts": "", "detenuPar": "", **surcharge}


@pytest.mark.parametrize(
    ("nom", "societe", "attendu"),
    [
        ("33 % en direct", _societe(parts="33"), 660_000.0),
        ("100 %", _societe(parts="100"), 2_000_000.0),
        ("part vide : entière", _societe(parts=""), 2_000_000.0),
        ("33,3 %", _societe(parts="33,3"), 666_000.0),
        ("50.5 %", _societe(parts="50.5"), 1_010_000.0),
        # L'écran lit 95 (`groupe-societes.pourcentage` retire le signe %) : 1 900 000.
        ("« 95 % » avec le signe, comme l'écran", _societe(parts="95 %"), 1_900_000.0),
        ("« 95% » collé, comme l'écran", _societe(parts="95%"), 1_900_000.0),
        ("0 % : entière (règle écrite)", _societe(parts="0"), 2_000_000.0),
        ("150 % : entière", _societe(parts="150"), 2_000_000.0),
        ("via holding seule", _societe(parts="80", detenuPar="h1"), 0.0),
        (
            "5 % direct + 95 % holding",
            _societe(parts="95", detenuPar="h1", autresDetenteurs=[{"detenuPar": "", "parts": "5"}]),
            100_000.0,
        ),
        (
            "deux liens directs 30 + 20",
            _societe(parts="30", autresDetenteurs=[{"detenuPar": "", "parts": "20"}]),
            1_000_000.0,
        ),
        ("rattachée sans part", _societe(parts="", societeFicheId="f1"), 0.0),
        ("rattachée 40 %", _societe(parts="40", societeFicheId="f1"), 800_000.0),
        ("valorisation vide", _societe(valorisation="", parts="50"), 0.0),
        ("valorisation 1.500.000", _societe(valorisation="1.500.000", parts="50"), 750_000.0),
    ],
)
def test_quote_part_societe(nom: str, societe: dict, attendu: float) -> None:
    assert donnees_bilan._quote_part_societe(societe) == pytest.approx(attendu), nom


@pytest.mark.parametrize(
    ("societe", "attendu"),
    [
        (_societe(parts="60"), 60.0),
        (_societe(parts=""), 0.0),
        (_societe(parts="95", detenuPar="h1"), None),
        (_societe(parts="95", detenuPar="h1", autresDetenteurs=[{"detenuPar": "", "parts": "5"}]), 5.0),
        (_societe(parts="95 %"), 95.0),
    ],
)
def test_part_directe(societe: dict, attendu: float | None) -> None:
    assert societes_fiche.part_directe(societe) == attendu


@pytest.mark.parametrize(
    ("placement", "bloc"),
    [
        ({"type": "Livret A"}, "disponibilites"),
        ({"type": "Compte de dépôt / courant"}, "disponibilites"),
        ({"type": "PER"}, "retraite"),
        ({"type": "Madelin"}, "retraite"),
        ({"type": "Crypto-actifs"}, "alternatifs"),
        ({"type": "Assurance-vie"}, "investie"),
        ({"type": ""}, "investie"),
        ({}, "investie"),
        ({"type": "Livret A", "bloc": "retraite"}, "retraite"),
    ],
)
def test_bloc_du_placement(placement: dict, bloc: str) -> None:
    assert bilan_precaution.bloc_du_placement(placement) == bloc


PLACEMENTS = [
    {"type": "Livret A", "encours": "10 000"},
    {"type": "Assurance-vie", "encours": "100 000"},
    {"type": "PER individuel", "encours": "50 000"},
    {"type": "Crypto-actifs", "encours": "20 000"},
]


def _fiche_type() -> dict:
    """Serge Clement : RP 300 000 (case crédit 120 000, aucun crédit au bloc),
    liquidités 5 000, placements du foyer type, 33 % d'une société à 2 M,
    AGA 15 000."""
    return {
        "personne1": {"nom": "Clement", "prenom": "Serge"},
        "biensImmobiliers": [{"type": "Résidence principale", "valeur": "300 000", "creditRestant": "120 000"}],
        "placementsFinanciers": PLACEMENTS,
        "liquidites": "5 000",
        "societes": [{"id": "s1", "valorisation": "2 000 000", "parts": "33"}],
        "titresAttribues": [{"type": "AGA", "valeur": "15 000"}],
    }


def _patrimoine(fiche: dict):
    credits = bilan_credits.synthese(fiche, {}, parametres_bilan.defauts(), au=AU)
    return donnees_bilan._patrimoine(fiche, credits)


def test_le_foyer_type_au_centime() -> None:
    p = _patrimoine(_fiche_type())
    assert p.immobilier == 300_000.0
    # Les 20 000 de placements alternatifs sont dans le financier.
    assert p.financier == 185_000.0
    assert p.professionnel == 675_000.0
    assert p.passif == 120_000.0
    assert p.net == 300_000.0 + 185_000.0 + 675_000.0 - 120_000.0
    assert p.liquidites == 15_000.0
    assert {poche.libelle: poche.montant for poche in p.poches} == {
        "Immobilier": 300_000.0, "Patrimoine financier": 185_000.0, "Titres de sociétés": 675_000.0,
    }


def test_un_credit_rattache_qui_connait_son_crd_remplace_la_case_du_bien() -> None:
    fiche = _fiche_type()
    fiche["credits"] = [{
        "id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:0",
        "capital_restant_du": "150 000",
    }]
    p = _patrimoine(fiche)
    assert p.passif == 150_000.0
    assert p.net == 300_000.0 + 165_000.0 + 20_000.0 + 675_000.0 - 150_000.0


def test_un_credit_rattache_sans_crd_laisse_la_case_du_bien() -> None:
    fiche = _fiche_type()
    fiche["credits"] = [{"id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:0"}]
    assert _patrimoine(fiche).passif == 120_000.0


def test_dette_superieure_aux_actifs_net_negatif() -> None:
    fiche = {"biensImmobiliers": [{"valeur": "100 000", "creditRestant": "250 000"}]}
    p = _patrimoine(fiche)
    assert p.net == -150_000.0
    assert p.renseigne is True


def test_fiche_vide_non_renseignee() -> None:
    p = _patrimoine({})
    assert p.net == 0.0
    assert p.renseigne is False


def test_societe_a_95_pourcent_ecrite_avec_le_signe_comme_l_ecran() -> None:
    """L'écran (`quotePartSociete`) compte 95 % de 2 M, soit 1 900 000."""
    fiche = {"societes": [{"id": "s1", "valorisation": "2 000 000", "parts": "95 %"}]}
    assert _patrimoine(fiche).professionnel == 1_900_000.0


def test_holding_et_filiale_ne_s_additionnent_pas() -> None:
    fiche = {"societes": [
        {"id": "h1", "nature": "holding", "valorisation": "1 000 000", "parts": "100"},
        {"id": "f1", "valorisation": "600 000", "parts": "100", "detenuPar": "h1"},
        {"id": "sci", "valorisation": "400 000", "parts": "95", "detenuPar": "h1",
         "autresDetenteurs": [{"detenuPar": "", "parts": "5"}]},
    ]}
    assert _patrimoine(fiche).professionnel == 1_000_000.0 + 0.0 + 20_000.0


# --- Le bilan imprimé (P1-02, P1-06, P1-10) ----------------------------------


def _imprimer(session, utilisateur, donnees: dict) -> str:
    """Le HTML du bilan d'une personne seule (Wilfried Chauvin, Jules Gauthier)."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from app.services.rapports import bilan
    from tests.factories import completer_fiche_cabinet, make_fiche_patrimoniale, make_personne

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_personne(session, nom="Chauvin", prenom="Wilfried", statut="client")
    session.flush()
    make_fiche_patrimoniale(session, personne, {
        "personne1": {"civilite": "M.", "nom": "Chauvin", "prenom": "Wilfried"},
        "situationMatrimoniale": "Célibataire", **donnees,
    })
    session.flush()
    return bilan.construire_html(donnees_bilan.rassembler(session, utilisateur, personne, au=AU))


def _tableau(html: str, titre: str) -> str:
    """Le tableau qui suit `titre`, espaces insécables ramenées à l'espace."""
    tableau = html.split(titre, 1)[1].split("</table>", 1)[0]
    return tableau.replace("\u202f", " ").replace("\u00a0", " ")


def test_la_dette_d_un_bien_dont_le_credit_ignore_son_crd_s_imprime_sur_le_bien(
    session, utilisateur_dev
) -> None:
    """P1-02 : un crédit rattaché sans CRD ne finance pas le bien (`_passif`) ;
    la case du bien, comptée au net, s'imprime dans la colonne « Restant dû »
    au lieu de renvoyer à un tableau des crédits qui n'en dit rien."""
    html = _imprimer(session, utilisateur_dev, {
        "biensImmobiliers": [{
            "type": "Résidence principale", "description": "RP Chauvin",
            "valeur": "150 000", "creditRestant": "170 000", "attribution": "personne1",
        }],
        "credits": [{"id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:0"}],
    })
    immobilier = _tableau(html, "valorisation, restant dû, loyers par an")
    assert "au tableau des crédits" not in immobilier
    assert "170 000 €" in immobilier


def test_le_credit_qui_connait_son_crd_renvoie_toujours_au_tableau(
    session, utilisateur_dev
) -> None:
    html = _imprimer(session, utilisateur_dev, {
        "biensImmobiliers": [{
            "type": "Résidence principale", "description": "RP Chauvin",
            "valeur": "150 000", "creditRestant": "170 000", "attribution": "personne1",
        }],
        "credits": [{"id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:0",
                     "capital_restant_du": "120 000"}],
    })
    assert "au tableau des crédits" in _tableau(html, "valorisation, restant dû, loyers par an")


def test_titres_detenus_en_direct_impriment_la_part_directe_lue_en_nombre(
    session, utilisateur_dev
) -> None:
    """P1-06 : « 95 % » saisi s'imprimait « 95 % % » ; la SCI détenue à 95 %
    via la holding et 5 % en direct s'imprimait « 100 % » à côté d'une
    quote-part de 5 %."""
    html = _imprimer(session, utilisateur_dev, {"societes": [
        {"id": "h1", "nom": "Garonne Conseil", "forme": "SARL", "nature": "holding",
         "valorisation": "2 000 000", "parts": "95 %"},
        {"id": "sci", "nom": "Gauthier Immobilier", "forme": "Société civile", "valorisation": "400 000",
         "parts": "95", "detenuPar": "h1", "autresDetenteurs": [{"detenuPar": "", "parts": "5"}]},
    ]})
    titres = _tableau(html, "détenus en direct")
    assert "% %" not in titres
    assert ">95 %" in titres
    sci = titres.split("Gauthier Immobilier", 1)[1].split("</tr>", 1)[0]
    assert ">5 %" in sci and "100 %" not in sci
    # La quote-part de Garonne Conseil est 95 % de 2 M, comme l'écran.
    assert "1 900 000 €" in titres


def test_le_sous_titre_du_patrimoine_net_nomme_les_placements_alternatifs() -> None:
    """Le net compte les placements alternatifs, le sous-titre le dit."""
    from app.services.rapports import bilan

    sous_titres = {label: note for label, _, note in bilan._chiffres_cles(SimpleNamespace(
        patrimoine=SimpleNamespace(net=0.0, renseigne=False),
        revenus={"net_recurrent": 0, "lignes": []},
        credits={"taux_endettement_bancaire_pct": None, "seuil_endettement_pct": 35},
        fiche={}, capacite_epargne=None,
    ))}
    assert "placements alternatifs" in sous_titres["Patrimoine net"]
