"""Le bilan signé n'imprime que des saisies, sous les libellés de l'écran
(aucune projection, aucun calcul repris d'une aide de l'écran)."""

import re

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_precaution
from app.services.rapports import formats
from tests.test_rapport_bilan import _chiffres, _paire, _rendre

LIGNE_STATUT = "Statut</td><td class='valeur'>"


def _salaire_net(net: str) -> list[dict]:
    return [{"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
             "montant_net": net}]


FICHE = {
    "liquidites": "40 000", "revenus": _salaire_net("60 000"), "autresCharges": "12 000",
    "placementsFinanciers": [{"type": "Assurance-vie", "encours": "100 000", "bloc": "investie"}],
}


def test_la_precaution_proposee_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Avant : « 30 000 € (proposée : 6 mois de revenus) », statut et jauge
    calculés sur la proposée."""
    html = _rendre(session, utilisateur_dev, FICHE)
    assert _paire(html, "Épargne de précaution souhaitée") == formats.TIRET
    assert "proposée" not in html
    assert LIGNE_STATUT not in html
    assert "Souhaitée" not in html  # la légende de la jauge


def test_une_precaution_saisie_s_imprime_telle_quelle_sans_statut_ni_jauge(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Seule l'épargne de précaution souhaitée s'imprime, sans soustraction.
    40 000 € de disponibilités, 25 000 € souhaités : les deux
    montants, ni statut (« excédentaire ») ni jauge."""
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargnePrecaution": "25 000"})
    assert _paire(html, "Épargne de précaution souhaitée") == "25 000 €"
    assert _paire(html, "Disponibilités bancaires") == "40 000 €"
    assert LIGNE_STATUT not in html
    assert "Souhaitée" not in html  # la légende de la jauge
    assert "xcédentaire" not in html


def test_une_precaution_saisie_a_zero_vaut_zero(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le client ne garde rien en précaution : la proposée ne remplace pas
    son choix."""
    assert bilan_precaution.synthese({**FICHE, "epargnePrecaution": "0"})["cible"] == 0
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargnePrecaution": "0"})
    assert _paire(html, "Épargne de précaution souhaitée") == "0 €"
    assert LIGNE_STATUT not in html


def test_la_cible_d_une_fiche_d_avant_reste_une_saisie(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """`precautionCibleMode` manuelle : l'écran la reprend dans
    `epargnePrecaution` (`moderniserFiche`), le document la lit à sa place."""
    fiche = {**FICHE, "precautionCibleMode": "manuelle", "precautionCibleManuelle": "40 000"}
    html = _rendre(session, utilisateur_dev, fiche)
    assert _paire(html, "Épargne de précaution souhaitée") == "40 000 €"


def test_plus_de_montant_envisage_aux_objectifs(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"objectifs": [{"libelle": "Préparer la retraite", "horizon": "Long terme",
                            "montant": "50000"}]}
    html = _rendre(session, utilisateur_dev, fiche)
    assert "Préparer la retraite" in html
    assert "Montant envisagé" not in html
    assert "50 000 €" not in html


def test_ni_donations_ni_anciennes_prevoyances(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {
        "donations": [{"donateur": "Les parents", "beneficiaire": "Les enfants",
                       "date": "2020", "montant": "30000"}],
        "prevoyances": [{"couvert": "oui", "assureur": "mutuelle du test", "statut": "a_auditer"}],
        "dispositifsReductions": [{"dispositif": "Pinel", "montant": "3000"}],
    }
    html = _rendre(session, utilisateur_dev, fiche)
    assert "Pinel" in html
    assert "Donations réalisées" not in html and "Les parents" not in html
    assert "mutuelle du test" not in html


def test_ifi_case_decochee_rien_ne_s_imprime(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Case IFI décochée : rien ne s'affiche."""
    fiche = {"biensImmobiliers": [{"type": "Résidence principale", "valeur": "400000"}]}
    html = _rendre(session, utilisateur_dev, fiche)
    assert "Impôt sur la fortune immobilière" not in html
    assert "Non redevable" not in html
    html = _rendre(session, utilisateur_dev, {**fiche, "ifi": True, "ifiMontant": "1 500"})
    assert _paire(html, "Impôt sur la fortune immobilière") == "1 500 €"


def test_la_pension_ne_s_imprime_qu_une_fois(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"personne1": {"pensionRetraiteEstimee": "24000", "ageDepartRetraite": "64",
                           "dateNaissance": "1970-01-01"}}
    html = _rendre(session, utilisateur_dev, fiche)
    assert html.count("pension estimée") == 1
    assert "Pensions estimées" not in html and "Pensions perçues" not in html


def test_les_libelles_de_l_ecran(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    """« Détenteur » (pas « Titulaire »), « Nombre de parts »,
    « Employé à domicile »."""
    fiche = {
        "nbPartsSaisi": "2.5", "salariesDomicile": "3000",
        "biensImmobiliers": [{"type": "Résidence principale", "valeur": "400000"}],
        "placementsFinanciers": [{"type": "Assurance-vie", "encours": "100 000", "bloc": "investie"}],
        "revenus": _salaire_net("60 000"),
    }
    html = _rendre(session, utilisateur_dev, fiche)
    assert "<th>Titulaire</th>" not in html
    assert html.count("<th>Détenteur</th>") >= 3
    assert _paire(html, "Nombre de parts") == "2,5"
    assert "Parts fiscales" not in html
    assert "Employé à domicile" in html and "Salariés à domicile" not in html


def test_des_revenus_du_foyer_negatifs_s_impriment(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un déficit : l'écran et l'imprimé disent le montant, plus un tiret."""
    fiche = {"revenus": [{"id": "r1", "titulaire": "personne1", "categorie": "bnc",
                          "montant_net": "-3900"}]}
    html = _rendre(session, utilisateur_dev, fiche)
    valeur = _paire(html, "Revenus du foyer")
    assert valeur != formats.TIRET and valeur.startswith("−") and "900" in valeur


def test_plus_de_montant_a_reorienter_l_enveloppe_confiee_s_imprime(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """L'outil ne calcule plus de montant à
    réorienter (ni sa base, le patrimoine financier, dans le bloc précaution) ;
    l'enveloppe que le client confie, saisie par le CGP, s'imprime dans les
    moyens d'investissement. Exemple : 100 000 €."""
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargnePrecaution": "30 000",
                                               "epargneDisponibleInvestir": "100000"})
    assert "Montant à réorienter" not in html
    # Plus de ligne « Patrimoine financier » au bloc précaution ; l'agrégat garde
    # son nom dans la cascade du patrimoine.
    assert "Patrimoine financier</td>" not in html
    assert "Épargne à investir aujourd" not in html
    assert _paire(html, "Enveloppe confiée") == "100 000 €"


def test_sans_enveloppe_confiee_un_tiret(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargneDisponibleInvestir": ""})
    assert _paire(html, "Enveloppe confiée") == formats.TIRET


def test_l_imprime_lit_le_total_foyer_saisi_sinon_l_addition(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Monsieur 300 + Madame 200 €/mois, Total
    foyer saisi 1 000 : il prime (1 000 €). Enveloppe 10 000 + 20 000 sans
    total saisi : 30 000 €. Monsieur seul (40 000) : 40 000 €."""
    html = _rendre(session, utilisateur_dev, {
        **FICHE,
        "effortEpargneMensuelPersonne1": "300", "effortEpargneMensuelPersonne2": "200",
        "effortEpargneMensuelFoyer": "1000",
        "epargneDisponibleInvestirPersonne1": "10000", "epargneDisponibleInvestirPersonne2": "20000",
        "epargneDisponibleInvestir": "",
    })
    # Le tableau de l'écran, Monsieur · Madame ·
    # Total foyer (le foyer de `_rendre` : Géraldine, puis Pierre).
    assert _tableau_des_moyens(html) == [
        ["", "Géraldine", "Pierre", "Total foyer"],
        ["Capacité d'épargne mensuelle", "300 €", "200 €", "1 000 €"],
        ["Enveloppe confiée", "10 000 €", "20 000 €", "30 000 €"],
    ]
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargneDisponibleInvestirPersonne1": "40000"})
    assert _tableau_des_moyens(html)[2] == ["Enveloppe confiée", "40 000 €", "-", "40 000 €"]


def _tableau_des_moyens(html: str) -> list[list[str]]:
    """Les cellules du tableau des moyens d'investissement, en clair."""
    bloc = _chiffres(html).split("Moyens d&#x27;investissement")[1].split("</table>")[0]
    lignes = re.findall(r"<tr>(.*?)</tr>", bloc)
    return [[re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", ligne)] for ligne in lignes]


def test_la_part_du_patrimoine_financier_s_imprime_sous_l_enveloppe(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« soit X % du patrimoine financier ·
    indicatif », comme sous le Total foyer de l'écran. 30 000 € confiés sur
    140 000 € de patrimoine financier (100 000 d'assurance-vie, 40 000 de
    liquidités) : 21,4 %, imprimé 21 %. Un foyer sans case de personne garde
    les deux totaux seuls, sous le libellé de l'écran."""
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargneDisponibleInvestir": "30 000"})
    assert _paire(html, "Enveloppe confiée") == "30 000 €"
    assert "Enveloppe confiée : soit 21 % du patrimoine financier · indicatif" in _chiffres(html)
    assert "Montant confié" not in html
    # 500 € sur 140 000 € : 0,36 %, arrondi à 0 : « moins de 1 % » comme l'écran.
    html = _rendre(session, utilisateur_dev, {**FICHE, "epargneDisponibleInvestir": "500"})
    assert "soit moins de 1 % du patrimoine financier" in _chiffres(html)
    # Sans patrimoine financier : pas de part (pas de division par zéro).
    html = _rendre(session, utilisateur_dev, {"epargneDisponibleInvestir": "30 000", "effortEpargneMensuel": "500"})
    assert "du patrimoine financier · indicatif" not in html


def test_la_precision_d_un_objectif_s_imprime_entre_parentheses(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"objectifs": [
        {"libelle": "Financer un projet", "horizon": "Moyen terme (3-8 ans)", "montant": "",
         "precision": "Études des enfants"},
        {"libelle": "Préparer sa retraite", "horizon": "Long terme (> 8 ans)", "montant": ""},
    ]}
    html = _rendre(session, utilisateur_dev, fiche)
    assert "Financer un projet (Études des enfants)" in html
    assert "Préparer sa retraite (" not in html


def test_apercu_la_mensualite_des_quatre_saisies_s_imprime_et_les_charges_suivent_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """200 000 € à 1,5 % sur 240 mois depuis le 2020-03-01, impôt 6 000 €. Le
    document ne doit pas imprimer « Par mois - », une charge d'emprunt nulle et
    6 000 € de charges quand l'écran dit 965 €/mois et 17 581 €/an.
    L'enveloppe confiée (ex-« Épargne à investir aujourd'hui »), plus de
    colonne « Versement par mois » aux disponibilités."""
    fiche = {
        "biensImmobiliers": [{"type": "Résidence principale", "description": "Maison", "valeur": "400000"}],
        "credits": [{"id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:0",
                     "capital_initial": "200000", "taux_nominal_pct": "1.5", "duree_mois": "240",
                     "date_deblocage": "2020-03-01"}],
        "impotRevenu": "6000", "epargneDisponibleInvestir": "20000",
        "placementsFinanciers": [{"type": "Livret A", "bloc": "disponibilites", "encours": "10000",
                                  "versementMensuel": "100"}],
    }
    html = _rendre(session, utilisateur_dev, fiche)

    def nu(texte: str) -> str:
        return re.sub(r"\s", "", texte)

    credits = html.split("Crédits en cours")[1].split("</table>")[0]
    assert "965€" in nu(credits)
    assert nu(_paire(html, "Emprunts")) == "11581€"
    assert nu(_paire(html, "Fiscalité")) == "6000€"
    assert nu(_paire(html, "Total")) == "17581€"
    assert nu(_paire(html, "Enveloppe confiée")) == "20000€"
    assert "Épargne disponible à investir" not in html
    assert "Versement par mois" not in html
    assert "Total des charges courantes" not in html
