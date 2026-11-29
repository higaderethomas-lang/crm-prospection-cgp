"""Zone imprimé : le bilan imprimé dit les mêmes chiffres, sous les mêmes
noms, que l'écran pour le même foyer.

- L'épargne retraite se lit dans le Patrimoine personnel (bloc
« Épargne retraite » de `placementsFinanciers`), comme l'écran ; l'imprimé
ne dit pas « - » pour un PER de 15 000 € à 200 €/mois.
- La colonne « Net imposable » d'un loyer, et le total la somme. Au réel,
le loyer brut, ses frais réels dans leur colonne (pas le net de charges).
- La ligne « Total foyer » des plafonds PER, seulement pour un couple
soumis à imposition commune (mutualisation, CGI art. 163 quatervicies).
- L'agrégat des actifs financiers s'appelle « Patrimoine financier », comme
l'écran.
- Un libellé vide ou égal à la catégorie ne se répète pas.
- Les années avant le départ, une valeur par personne, nommée.
"""

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_retraite
from app.services.rapports import formats
from tests.test_rapport_bilan import _TITRE_PLAFONDS, _bilan_dense, _chiffres, _paire, _rendre

PREMIER, SECOND = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


def _per(attribution: str, encours: str, versement: str = "") -> dict:
    return {"bloc": "retraite", "type": "PER individuel", "etablissement": "Abeille",
            "encours": encours, "versementMensuel": versement,
            "versementsReguliers": "oui" if versement else "", "attribution": attribution}


# --- Le calcul --------------------------------------------------------------


def test_l_epargne_retraite_se_lit_dans_le_patrimoine_personnel() -> None:
    """Foyer de test : le PER du second (15 000 €, 200 €/mois) est une
    ligne du bloc retraite de `placementsFinanciers`, attribuée par identité.
    L'assurance-vie du premier (50 €/mois) n'est pas de l'épargne retraite."""
    fiche = {"placementsFinanciers": [
        _per(f"personne:{SECOND}", "15000", "200"),
        {"bloc": "investie", "type": "Assurance-vie", "encours": "32000",
         "versementMensuel": "50", "attribution": f"personne:{PREMIER}"},
    ]}
    synthese = bilan_retraite.synthese(fiche, {"net_recurrent": 90000}, membres=[PREMIER, SECOND])

    assert synthese["encours_retraite"] == 15000.0
    assert synthese["versement_mensuel_actuel"] == 200.0
    assert synthese["par_titulaire"]["personne2"]["encours_retraite"] == 15000.0
    assert synthese["par_titulaire"]["personne2"]["versement_mensuel"] == 200.0
    assert synthese["par_titulaire"]["personne1"]["encours_retraite"] == 0.0


def test_un_per_commun_compte_une_fois_au_foyer() -> None:
    fiche = {"placementsFinanciers": [_per("Commun", "10000", "100"), _per("personne1", "5000")]}
    synthese = bilan_retraite.synthese(fiche, {"net_recurrent": 60000})

    assert synthese["encours_retraite"] == 15000.0
    assert synthese["versement_mensuel_actuel"] == 100.0
    # La vue par personne le montre chez chacun.
    assert synthese["par_titulaire"]["personne1"]["encours_retraite"] == 15000.0
    assert synthese["par_titulaire"]["personne2"]["encours_retraite"] == 10000.0


def test_le_per_d_un_enfant_n_est_pas_celui_des_parents() -> None:
    """Un contrat d'enfant ne se lit jamais chez un adulte."""
    fiche = {"placementsFinanciers": [_per("enfant:e1", "8000", "50")]}
    synthese = bilan_retraite.synthese(fiche, {"net_recurrent": 60000})

    assert synthese["encours_retraite"] == 0.0
    assert synthese["versement_mensuel_actuel"] == 0.0
    assert synthese["par_titulaire"]["personne1"]["produits"] == []


def test_l_ancienne_liste_de_produits_que_l_ecran_ne_montre_plus_ne_compte_pas() -> None:
    """`retraiteProduits` (bloc 9.2 d'avant) n'a plus d'écran : il ne s'imprime
    pas un chiffre que le conseiller ne voit nulle part (règle 7)."""
    fiche = {"retraiteProduits": [{"titulaire": "personne1", "encours": "62 000",
                                   "versement_mensuel": "300"}]}
    synthese = bilan_retraite.synthese(fiche, {"net_recurrent": 60000})

    assert synthese["encours_retraite"] == 0.0
    assert synthese["par_titulaire"]["personne1"]["produits"] == []


# --- L'imprimé --------------------------------------------------------------


def _dense_sans_ancien_per() -> dict:
    donnees = _bilan_dense()
    del donnees["retraiteProduits"]
    donnees["placementsFinanciers"] = [
        p for p in donnees["placementsFinanciers"] if p["type"] != "PER"
    ]
    return donnees


def test_le_per_du_patrimoine_s_imprime_dans_le_bloc_retraite(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _dense_sans_ancien_per()
    donnees["placementsFinanciers"].append(_per("personne2", "15 000", "200"))

    html = _rendre(session, utilisateur_dev, donnees)

    assert _paire(html, "Épargne retraite constituée") == "15 000 €"
    assert _paire(html, "Versements mensuels en cours") == "200 €"


def test_un_per_sans_versement_saisi_ne_signe_pas_zero(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _dense_sans_ancien_per()
    donnees["placementsFinanciers"].append(_per("personne2", "15 000"))

    html = _rendre(session, utilisateur_dev, donnees)

    assert _paire(html, "Épargne retraite constituée") == "15 000 €"
    assert _paire(html, "Versements mensuels en cours") == formats.TIRET


# --- Le net imposable d'un loyer --------------------------------------------


def test_un_loyer_au_reel_s_imprime_brut_ses_frais_a_cote_et_le_total_le_somme(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {
        "biensImmobiliers": [{"type": "Investissement locatif", "description": "T2 Villeurbanne",
                              "valeur": "250 000", "loyerAnnuel": "15000",
                              "regimeFiscalLoyers": "reel", "chargesDeductibles": "8000",
                              "attribution": "Commun"}],
        "revenus": [{"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
                     "montant_net": "45000"}],
    }
    html = _chiffres(_rendre(session, utilisateur_dev, fiche))
    tableau = html.split("Revenus annuels")[1].split("</table>")[0]

    assert "15 000 €" in tableau
    assert "7 000 €" not in tableau
    assert "60 000 €" in tableau.split("Total")[1]
    # Les 8 000 € de frais réels du bien, dans leur colonne et au total.
    assert "Frais réels</th>" in tableau
    assert "8 000 €" in tableau.split("Total")[1]
    # Le régime du bien, nommé comme l'écran (il imprimait « - »).
    assert "<td class='gauche'>Réel</td>" in tableau


def test_au_micro_le_loyer_dit_son_abattement(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Au micro, la colonne porte les loyers déclarés (comme le salaire avant
    ses 10 %) ; l'abattement se lit dans la colonne Régime, comme à l'écran."""
    fiche = {"biensImmobiliers": [{"type": "Investissement locatif", "description": "T2",
                                   "valeur": "250 000", "loyerAnnuel": "12000",
                                   "regimeFiscalLoyers": "micro", "attribution": "Commun"}]}
    html = _chiffres(_rendre(session, utilisateur_dev, fiche))
    tableau = html.split("Revenus annuels")[1].split("</table>")[0]

    assert "12 000 €" in tableau
    # Insécable avant « % » (charte), rendue en espace par `_chiffres`.
    assert "<td class='gauche'>Micro-foncier (30 %)</td>" in tableau


# --- Le total des plafonds PER ----------------------------------------------


def _avec_plafonds(situation: str) -> dict:
    donnees = _bilan_dense()
    donnees["situationMatrimoniale"] = situation
    donnees["plafondsRetraiteAnnees"] = {"2026": "4 000", "2025": "3 500", "2023": "2 000"}
    donnees["plafondsRetraiteAnneesDeclarant2"] = {"2026": "1 000"}
    return donnees


def _tableau_plafonds(html: str) -> str:
    return _chiffres(html).split(_TITRE_PLAFONDS)[1].split("</table>")[0]


def test_un_couple_marie_imprime_le_total_du_foyer_comme_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, _avec_plafonds("Marié(e)"))
    tableau = _tableau_plafonds(html)

    assert "Total foyer" in tableau
    assert "10 500 €" in tableau
    assert "sans cumul du foyer" not in html


def test_un_couple_en_cohabitation_n_a_pas_de_total(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Deux foyers fiscaux : pas de mutualisation des plafonds, pas de total."""
    html = _rendre(session, utilisateur_dev, _avec_plafonds("Cohabitation"))
    tableau = _tableau_plafonds(html)

    assert "Total foyer" not in tableau
    assert "10 500 €" not in tableau


# --- Le nom de l'agrégat -----------------------------------------------------


def test_l_agregat_s_appelle_patrimoine_financier(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "Épargne financière" not in html
    assert "Patrimoine financier" in html


# --- Libellé et catégorie ----------------------------------------------------


def test_un_libelle_vide_ou_egal_a_la_categorie_ne_se_repete_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"revenus": [
        {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
         "montant_net": "45000"},
        {"id": "r2", "titulaire": "personne2", "categorie": "traitements_salaires",
         "libelle": "Traitements et salaires", "montant_net": "38000"},
    ]}
    html = _chiffres(_rendre(session, utilisateur_dev, fiche))
    tableau = html.split("Revenus annuels")[1].split("</table>")[0]

    assert tableau.count("Traitements et salaires") == 2
    assert "Traitements et salaires</td><td class='gauche'>Traitements et salaires" not in tableau
    assert f"<td class='gauche'>{formats.TIRET}</td><td class='gauche'>Traitements et salaires" in tableau


# --- Les années avant le départ ----------------------------------------------


def test_les_annees_avant_le_depart_se_disent_par_personne(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Géraldine 54 ans, Pierre 56 ans, départ à 64 ans : 10 et 8."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert _paire(html, "Années avant le départ (Géraldine VASSEUR)") == "10"
    assert _paire(html, "Années avant le départ (Pierre VASSEUR)") == "8"
    assert "Années avant le départ</td>" not in _chiffres(html)


def test_une_personne_sans_age_de_depart_garde_sa_ligne(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _bilan_dense()
    donnees["retraiteDroits"][1]["age_depart_souhaite"] = ""
    html = _rendre(session, utilisateur_dev, donnees)

    assert _paire(html, "Années avant le départ (Géraldine VASSEUR)") == "10"
    assert _paire(html, "Années avant le départ (Pierre VASSEUR)") == formats.TIRET
