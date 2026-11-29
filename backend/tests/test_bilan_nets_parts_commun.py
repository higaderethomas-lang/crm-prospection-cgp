"""Règles de calcul et d'affichage du bilan.

1. Un net estimé depuis un brut seul (fiche d'avant) : un tiret, compté nulle
   part, à l'écran comme à l'imprimé. Seuls les nets saisis comptent.
2. Le nombre de parts imprimé se recalcule avec la règle de l'écran ; rien
   de stocké n'est réécrit.
3. (corpus `tools/cas_reference_bilan.json`) Le capital restant dû saisi d'un
   crédit terminé vaut 0.
4. Le titulaire commun d'un crédit, d'un bien ou d'un placement se dit
   « Commun » ; la clé stockée reste `foyer`. Un revenu du foyer aussi :
   « Foyer » ne se dit plus.
"""

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_credits, bilan_precaution, bilan_revenus, parametres_bilan
from app.services.rapports import bilan, donnees_bilan, formats
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne
from tests.test_rapport_bilan import AU, _chiffre, _paire, _rendre, _rendre_hors_foyer

P = parametres_bilan.defauts()


def _salaire_brut(brut: str = "60000", titulaire: str = "personne1") -> dict:
    return {"id": "r1", "titulaire": titulaire, "categorie": "traitements_salaires",
            "libelle": "Salaire", "montant_brut": brut}


# --- 1. Le net estimé ne compte nulle part ---------------------------------


def test_1_un_net_estime_vaut_zero_et_reste_marque() -> None:
    """46 800 € avant (60 000 € bruts moins 22 % de cotisations)."""
    revenus = bilan_revenus.synthese({"revenus": [_salaire_brut()]}, P)
    [ligne] = revenus["lignes"]
    assert (ligne["net"], ligne["net_estime"]) == (0.0, True)
    assert revenus["foyer"]["net"] == 0.0
    assert revenus["net_recurrent"] == 0.0


def test_1_l_impot_estime_garde_le_brut() -> None:
    """Gardé : l'imposable estimé (écran seul, jamais imprimé) part du net estimé
    depuis le brut (60 000 x 78 % - 10 %), sans lequel l'escalier de l'impôt
    perdrait le salaire."""
    [ligne] = bilan_revenus.synthese({"revenus": [_salaire_brut()]}, P)["lignes"]
    assert round(ligne["imposable"]) == 42120


def test_1_un_loyer_au_seul_brut_ne_compte_pas_a_70_pour_cent() -> None:
    """Un foncier saisi au seul brut (fiche d'avant) ne compte pas aux
    loyers bruts retenus à 70 % par la méthode bancaire ; un loyer remonté d'un
    bien, si."""
    fiche = {"revenus": [{"id": "r1", "titulaire": "foyer", "categorie": "fonciers",
                          "montant_brut": "10000"}]}
    assert bilan_revenus.synthese(fiche, P)["brut_locatif"] == 0.0
    bien = {"biensImmobiliers": [{"type": "Investissement locatif", "description": "T2",
                                  "loyerAnnuel": "12000", "attribution": "personne1"}]}
    assert bilan_revenus.synthese(bien, P)["brut_locatif"] == 12000.0


def test_1_sans_net_saisi_l_endettement_et_la_precaution_disent_ce_qui_manque() -> None:
    """Les lecteurs du net récurrent : aucun taux d'endettement, aucune
    précaution proposée sur un revenu estimé (« Manque » plutôt qu'un chiffre)."""
    fiche = {"revenus": [_salaire_brut()],
             "credits": [{"id": "c1", "type": "auto", "titulaire": "personne1", "mensualite": "500"}]}
    revenus = bilan_revenus.synthese(fiche, P)
    credits = bilan_credits.synthese(fiche, revenus, P)
    assert credits["taux_endettement_pct"] is None
    assert credits["taux_endettement_bancaire_pct"] is None
    assert bilan_precaution.cible_proposee(revenus["net_recurrent"], 6) is None


def test_1_imprime_les_revenus_nets_au_tiret_sans_net_saisi(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La tuile « Revenus nets du foyer » et « Revenus du foyer » de la
    situation fiscale : un tiret, plus 46 800 € estimés."""
    html = _rendre(session, utilisateur_dev, {"revenus": [_salaire_brut()]})
    assert _chiffre(html, "Revenus nets du foyer") == formats.TIRET
    assert _paire(html, "Revenus du foyer") == formats.TIRET
    assert "46 800" not in html.replace(" ", " ").replace(" ", " ")


def test_1_imprime_les_seuls_nets_saisis(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"revenus": [
        _salaire_brut(),
        {"id": "r2", "titulaire": "personne1", "categorie": "rcm_interets",
         "libelle": "Intérêts", "montant_net": "1 000"},
    ]}
    html = _rendre(session, utilisateur_dev, fiche)
    assert _chiffre(html, "Revenus nets du foyer") == formats.euros(1000)


# --- 2. Le nombre de parts imprimé se recalcule ----------------------------


def test_2_le_handicap_du_declarant_coche_sur_une_fiche_d_avant_s_imprime(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le `nbParts` stocké (2) est celui d'avant la case : l'imprimé recalcule
    comme l'écran (« Nombre de parts (calculé) » : 2,5)."""
    fiche = {"situationMatrimoniale": "Marié(e)", "nbParts": "2",
             "personne1": {"nom": "Vasseur", "prenom": "Géraldine", "handicap": True}}
    assert _paire(_rendre(session, utilisateur_dev, fiche), "Nombre de parts") == "2,5"


def test_2_hors_foyer_le_conjoint_handicape_saisi_sur_la_fiche(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"situationMatrimoniale": "Marié(e)", "nbParts": "2",
             "personne2": {"nom": "Lambert", "prenom": "Pascal", "handicap": True}}
    assert _paire(_rendre_hors_foyer(session, utilisateur_dev, fiche), "Nombre de parts") == "2,5"


def test_2_en_foyer_le_handicap_du_conjoint_vit_sur_sa_fiche(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """En foyer, la case du conjoint est sur SA fiche ; l'écran
    la lit là (`handicapDuConjoint`), l'imprimé aussi (son état civil)."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from tests.factories import completer_fiche_cabinet

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    porteuse = make_personne(session, nom="Vasseur", prenom="Géraldine", statut="client")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    session.flush()
    make_fiche_patrimoniale(session, porteuse, {"situationMatrimoniale": "Marié(e)", "nbParts": "2"})
    make_fiche_patrimoniale(session, conjoint, {"personne1": {"prenom": "Pierre", "handicap": True}})
    make_foyer(session, porteuse, conjoint)
    session.flush()
    html = bilan.construire_html(donnees_bilan.rassembler(session, utilisateur_dev, porteuse, au=AU))
    assert _paire(html, "Nombre de parts") == "2,5"


def test_2_les_parts_saisies_depuis_l_avis_priment(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"situationMatrimoniale": "Marié(e)", "nbParts": "2", "nbPartsSaisi": "3,5"}
    assert _paire(_rendre(session, utilisateur_dev, fiche), "Nombre de parts") == "3,5"


def test_2_rien_de_saisi_imprime_un_tiret_et_non_une_part(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Sans situation, sans avis ni parts d'avant, le recalcul ne
    s'imprime pas (« 1 » serait un chiffre que personne n'a saisi)."""
    assert _paire(_rendre(session, utilisateur_dev, {}), "Nombre de parts") == formats.TIRET
    # Le `nbParts` que l'écran écrit à chaque sauvegarde n'est pas une saisie.
    assert _paire(_rendre(session, utilisateur_dev, {"nbParts": "1"}), "Nombre de parts") == formats.TIRET
    # Le handicap seul est une saisie : 1,5.
    fiche = {"nbParts": "1", "personne1": {"prenom": "Géraldine", "handicap": True}}
    assert _paire(_rendre(session, utilisateur_dev, fiche), "Nombre de parts") == "1,5"


def test_1_la_barre_des_revenus_nets_imprimee_est_un_tiret_sans_net_saisi(
    monkeypatch, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Comme la tuile : sans net saisi, la barre « Revenus nets » ne dit pas
    « 0 € » à côté des charges."""
    from app.services.rapports import graphiques

    vues: list[list] = []
    vraie = graphiques.barres_horizontales

    def espion(lignes, *a, **k):
        vues.append(lignes)
        return vraie(lignes, *a, **k)

    monkeypatch.setattr(graphiques, "barres_horizontales", espion)
    fiche = {"revenus": [_salaire_brut()], "taxeFonciere": "1 200"}
    _rendre(session, utilisateur_dev, fiche)
    barres = [l for lignes in vues for l in lignes if l[0] == "Revenus nets"]
    assert barres and all(montant is None for _, montant, _ in barres)


# --- 4. Le titulaire commun se dit « Commun » ------------------------------


def test_4_le_referentiel_nomme_le_titulaire_commun_d_un_credit_commun() -> None:
    """La clé stockée reste `foyer` ; « Les deux » avant."""
    assert dict(bilan_credits.TITULAIRES)["foyer"] == "Commun"


def test_4_imprime_commun_pour_un_actif_un_credit_et_un_revenu(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« Commun » sur un bien, un placement et un crédit communs, comme l'écran,
    et sur un revenu du foyer (fonciers, capitaux) : le tableau
    des revenus imprimé ne dit pas « Foyer »."""
    fiche = {
        "biensImmobiliers": [{"type": "Résidence principale", "description": "Maison",
                              "valeur": "300000", "attribution": "Commun"}],
        "placementsFinanciers": [{"type": "Assurance-vie", "etablissement": "Haubert AM",
                                  "encours": "50000", "bloc": "investie", "attribution": "Commun"}],
        "credits": [{"id": "c1", "type": "auto", "libelle": "Voiture", "titulaire": "foyer",
                     "mensualite": "300"}],
        "revenus": [{"id": "r1", "titulaire": "foyer", "categorie": "rcm_interets",
                     "libelle": "Intérêts", "montant_net": "1000"}],
    }
    html = _rendre(session, utilisateur_dev, fiche)
    for repere in ("Maison", "Haubert AM", "Voiture"):
        rangee = html.split(repere)[0].rsplit("<tr", 1)[-1] + html.split(repere)[1].split("</tr>", 1)[0]
        assert "<td>Commun</td>" in rangee and "Foyer" not in rangee, repere
    interets = html.split("Intérêts")[0].rsplit("<tr", 1)[-1]
    assert "<td>Commun</td>" in interets and "Foyer" not in interets
