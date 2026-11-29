"""Contrôle de la zone « documents ».

Les documents remis au client (bilan patrimonial, DER) comparés aux règles écrites dans le code
(`rapports/formats.py`, commentaires des modules) et à des valeurs calculées à
la main (barème 2026, échéancier d'un prêt amortissable, capitalisation).

Un test rouge est un constat, pas une régression : rien n'est
corrigé ici. Noms du roster seulement."""

import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session as SessionSql

from app.services import bilan_credits
from app.services.rapports import bilan, der, donnees_bilan, formats
from tests.factories import make_fiche_patrimoniale, make_personne
from tests.lisible import lisible

AU = date(2026, 11, 17)


def _n(texte: str) -> str:
    """Les espaces typographiques ramenées à l'espace ordinaire."""
    return texte.replace(" ", " ").replace("\xa0", " ")


def _texte(html: str) -> str:
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", _n(lisible(re.sub(r"<[^>]+>", " ", html))))


# --- 1. Les formats des documents (formats.py) : demi supérieur, insécables --


@pytest.mark.parametrize(
    "valeur, centimes, attendu",
    [
        (Decimal("48500.5"), False, "48 501 €"),
        (Decimal("250.5"), False, "251 €"),
        (Decimal("1234.5"), False, "1 235 €"),
        (Decimal("0.5"), False, "1 €"),
        (Decimal("-201469.4"), False, "−201 469 €"),
        (Decimal("117.6125"), True, "117,61 €"),
        (Decimal("28377.2045"), True, "28 377,20 €"),
        (Decimal("1234567.895"), True, "1 234 567,90 €"),
        (Decimal("999999.5"), False, "1 000 000 €"),
        (0, False, "0 €"),
    ],
)
def test_euros_demi_superieur_et_milliers(valeur, centimes, attendu):
    assert _n(formats.euros(valeur, centimes=centimes)) == attendu


@pytest.mark.parametrize(
    "valeur, decimales, attendu",
    [
        (Decimal("20.19"), 1, "20,2 %"),
        (Decimal("0.125"), 2, "0,13 %"),
        (Decimal("77.88"), 0, "78 %"),
        (Decimal("-15.55"), 1, "−15,6 %"),
        (Decimal("0.4012"), 2, "0,40 %"),
    ],
)
def test_pourcent(valeur, decimales, attendu):
    assert _n(formats.pourcent(valeur, decimales)) == attendu


@pytest.mark.parametrize(
    "jour, attendu",
    [
        (date(2026, 11, 1), "1er novembre 2026"),
        (date(2026, 8, 17), "17 août 2026"),
        (date(2027, 2, 1), "1er février 2027"),
        (date(2026, 12, 31), "31 décembre 2026"),
    ],
)
def test_date_longue(jour, attendu):
    assert formats.date_longue(jour) == attendu


@pytest.mark.parametrize(
    "annees, attendu",
    [(Decimal("7"), "7 ans"), (Decimal("1"), "1 an"), (Decimal("0.5"), "6 mois"),
     (Decimal("6.9999"), "7 ans"), (Decimal("2.25"), "2 ans et 3 mois")],
)
def test_duree(annees, attendu):
    assert formats.duree(annees) == attendu


@pytest.mark.parametrize(
    "nom, attendu",
    [("Ardoise Patrimoine", "d'Ardoise Patrimoine"), ("Évolve", "d'Évolve"),
     ("Hugues MARCHAND", "de Hugues MARCHAND"), ("Harry LEFEBVRE", "de Harry LEFEBVRE"),
     ("Hortense MORVAN", "d'Hortense MORVAN"), ("Yves", "d'Yves")],
)
def test_elision_de(nom, attendu):
    assert formats.de(nom) == attendu


@pytest.mark.parametrize(
    "client, attendu",
    [("Maurice PERRIN", "bilan-patrimonial-maurice-perrin-2026-11-17.pdf"),
     ("Zoé ARNAUD", "bilan-patrimonial-zoe-arnaud-2026-11-17.pdf"),
     ("René DÉSIRÉ", "bilan-patrimonial-rene-desire-2026-11-17.pdf")],
)
def test_nom_de_fichier(client, attendu):
    assert formats.nom_de_fichier("bilan-patrimonial", client, AU) == attendu


@pytest.mark.parametrize(
    "texte, civilite, attendu",
    [("Divorcé(e)", "Mme", "Divorcée"), ("Veuf(ve)", "M.", "Veuf"),
     ("Veuf(ve)", "Mme", "Veuve"), ("Né(e) le", None, "Né(e) le")],
)
def test_accorder(texte, civilite, attendu):
    assert formats.accorder(texte, civilite) == attendu


# --- 2. Les helpers du bilan imprimé ---------------------------------------


@pytest.mark.parametrize(
    "valeur, attendu",
    [("2014-05-05", "05/05/2014"), ("05/05/2014", "05/05/2014"), ("vers 1970", "vers 1970")],
)
def test_jour_mois_annee(valeur, attendu):
    assert bilan._jour_mois_annee(valeur) == attendu


@pytest.mark.parametrize(
    "valeur, attendu", [("2045-03-15", "03/2045"), ("2029-01-10", "01/2029"), ("", formats.TIRET)]
)
def test_mois_et_annee(valeur, attendu):
    assert bilan._mois_et_annee(valeur) == attendu


@pytest.mark.parametrize(
    "valeur, attendu",
    [("1234.5", "1 235 €"), ("-20000", formats.TIRET), ("", formats.TIRET), ("30000.5", "30 001 €")],
)
def test_montant_saisi(valeur, attendu):
    assert _n(bilan._montant(valeur)) == attendu


def _legende(montants: list[float]) -> list[int]:
    donnees = SimpleNamespace(patrimoine=SimpleNamespace(
        poches=tuple(bilan.Poche(libelle=f"Poche {i}", montant=m) for i, m in enumerate(montants))
    ))
    html = bilan._bloc_repartition(donnees).html
    return [int(x) for x in re.findall(r"legende-poids'>(\d+)", _n(html))]


@pytest.mark.parametrize(
    "montants",
    [
        [380000, 107950],  # PERRIN : 78 + 22
        [1450000, 22950],  # CHAUVIN : 98 + 2
        [63000, 12000, 480000],  # LAMPERT : 11,35 / 2,16 / 86,49
        [100, 100, 100],  # trois poches égales
    ],
)
def test_legende_du_bilan_somme_cent(montants):
    """L'anneau est plein : ses parts somment 100 (« 33 + 33 + 33 sous un
    anneau plein se verrait »)."""
    assert sum(_legende(montants)) == 100


# --- 3. Les échéanciers imprimés (bloc crédits du bilan) -------------------


@pytest.mark.parametrize(
    "capital, taux, periodicite, echeances, attendu",
    [
        (250000, 3.2, "mensuelle", 300, 1212),  # PERRIN : 1 211,68 €
        (20000, 4, "trimestrielle", 16, 1359),  # HAMON : 1 358,90 € / trimestre
        (120000, 0, "mensuelle", 240, 500),  # prêt à taux zéro
    ],
)
def test_echeance_amortissable(capital, taux, periodicite, echeances, attendu):
    m = bilan_credits.mensualite_amortissable(
        capital, bilan_credits.taux_de_periode(taux, periodicite), echeances
    )
    assert round(m) == attendu


@pytest.mark.parametrize(
    "capital, taux, periodicite, echeances, payees, attendu",
    [
        (250000, 3.2, "mensuelle", 300, 80, 201469),  # PERRIN au 17/11/2026
        (20000, 4, "trimestrielle", 16, 7, 11640),  # HAMON au 17/11/2026
        (120000, 0, "mensuelle", 240, 60, 90000),
    ],
)
def test_capital_restant_du(capital, taux, periodicite, echeances, payees, attendu):
    crd = bilan_credits.capital_restant_du(
        capital, bilan_credits.taux_de_periode(taux, periodicite), echeances, payees
    )
    assert round(crd) == attendu




# --- 5. DER et rapport de conseil : textes composés -----------------------


def _html_section(section) -> str:
    return "".join(b.html for b in section.blocs)


@pytest.mark.parametrize(
    "nom, attendu",
    [("Ardoise Patrimoine", "auprès d'Ardoise Patrimoine"), ("Bellerive Gestion", "auprès de Bellerive Gestion")],
)
def test_der_mise_a_jour_elide_le_nom_du_cabinet(nom, attendu):
    donnees = SimpleNamespace(cabinet=SimpleNamespace(nom_usage=nom))
    assert attendu in _texte(_html_section(der._section_mise_a_jour(donnees)))


# --- 6. Le bilan imprimé de bout en bout (base de tests) -------------------


def _rendre(session: SessionSql, utilisateur, prenom: str, nom: str, donnees: dict) -> str:
    personne = make_personne(session, prenom=prenom, nom=nom)
    make_fiche_patrimoniale(session, personne, donnees)
    return _texte(bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur, personne, au=AU), travail=True
    ))


def _ligne(tit, cat, net, regime=None, recurrent=True, libelle=""):
    return {"id": f"{cat}-{tit}-{net}", "titulaire": tit, "categorie": cat, "regime": regime,
            "libelle": libelle, "montant_net": str(net), "periodicite": "annuelle",
            "recurrent": recurrent, "abattement": "auto"}


FICHE_LAMPERT = {
    "personne1": {"civilite": "M.", "nom": "LAMPERT", "prenom": "Edmond", "dateNaissance": "1972-01-01",
                  "nationalite": "Française", "statutPro": "Dirigeant(e) de société"},
    "personne2": {"civilite": "Mme", "nom": "KIEFFER", "prenom": "Sandrine", "dateNaissance": "1974-12-31",
                  "nationalite": "Française", "statutPro": "Profession libérale"},
    "situationMatrimoniale": "Marié(e)", "regimeMatrimonial": "Séparation de biens", "nbParts": "3",
    "enfants": [{"prenom": "Zoé", "anneeNaissance": "2012-01-01", "aCharge": True, "lien": "enfant"}],
    "revenus": [_ligne("personne1", "traitements_salaires", 95000), _ligne("personne2", "bnc", 60000, "micro_bnc"),
                _ligne("personne1", "traitements_salaires", 15000, None, False, "Prime exceptionnelle")],
    "societes": [{"nom": "Ardèche Équipements", "forme": "SAS", "valorisation": "1200000", "parts": "40"}],
    "placementsFinanciers": [{"type": "Compte courant", "libelle": "Compte joint", "encours": "15000"},
                             {"type": "PER individuel", "libelle": "PER", "encours": "48000"},
                             {"type": "Crypto-actifs", "libelle": "Bitcoin", "encours": "12000"}],
    "autresCharges": "6000", "effortEpargneMensuel": "0", "impotRevenu": "21400",
    # La TMI imprimée est celle saisie depuis l'avis.
    "tmi": "30%",
}


class TestBilanDuCoupleConjointSurLaFiche:
    """Marié, conjointe saisie sur la fiche (pas au CRM) : le cas que
    `_etat_civil_des_membres` garde pour « Personne 2 »."""

    @pytest.fixture
    def texte(self, session, utilisateur_dev):
        return _rendre(session, utilisateur_dev, "Edmond", "Lampert", FICHE_LAMPERT)

    def test_chiffres_cles(self, texte):
        assert "Patrimoine net 555 000 €" in texte
        assert "Revenus nets du foyer 155 000 €" in texte  # 95 000 + 60 000 (BNC net), hors prime
        assert "Revenus du foyer 170 000 €" in texte  # avant abattements, prime comprise
        assert "Tranche marginale d'imposition 30 %" in texte

    def test_accords_et_dates(self, texte):
        assert "Mariés" in texte
        assert "Née le 31/12/1974" in texte

    def test_date_de_l_enfant_au_format_du_document(self, texte):
        """`_jour_mois_annee` : « une date de naissance ISO sur un document remis
        au client se lit comme une clé de base de données »."""
        assert "Zoé (01/01/2012)" in texte

    def test_le_revenu_de_la_conjointe_est_le_sien(self, texte):
        """« personne1 n'est pas un nom. Le document nomme les gens. » Le BNC de
        Sandrine ne s'imprime pas au « Foyer ». Le détenteur
        en première colonne, devant le libellé et la catégorie."""
        assert re.search(r"Sandrine [^€]{0,80}?Bénéfices non commerciaux \(BNC\)", texte)

    def test_capacite_d_epargne_zero_est_une_reponse(self, texte):
        """« 0 » est une réponse. Saisi à 0 €/mois, il ne
        s'imprime pas comme une case vide."""
        assert "Capacité d'épargne mensuelle 0 €" in texte

    def test_pas_de_note_d_astérisque_sans_ligne_estimee(self, texte):
        assert "€*" not in texte
        assert "* Net estimé" not in texte

    def test_legende_somme_cent(self, texte):
        parts = [int(x) for x in re.findall(r"(?:Patrimoine financier|Placements alternatifs|Titres de sociétés) (\d+) %", texte)[:3]]
        assert sum(parts) == 100, parts


FICHE_PABRAI = {
    "personne1": {"civilite": "M.", "nom": "PERRIN", "prenom": "Maurice", "dateNaissance": "1981-04-02",
                  "nationalite": "Française", "statutPro": "Salarié(e)"},
    "situationMatrimoniale": "Célibataire", "nbParts": "1",
    "revenus": [_ligne("personne1", "traitements_salaires", 72000)],
    "biensImmobiliers": [{"type": "Appartement", "description": "Résidence principale", "valeur": "380000",
                          "usage": "Résidence principale"}],
    "credits": [{"id": "c1", "type": "immo_rp", "libelle": "Prêt RP", "titulaire": "personne1", "bien_id": "bien:0",
                 "capital_initial": "250000", "taux_nominal_pct": "3.2", "duree_mois": "300",
                 "date_deblocage": "2020-03-15", "periodicite": "mensuelle", "nature": "amortissable"}],
    "placementsFinanciers": [{"type": "Livret A", "libelle": "Livret A", "encours": "22950"},
                             {"type": "Assurance-vie", "libelle": "AV Abeille", "encours": "85000"}],
    "taxeFonciere": "1450", "effortEpargneMensuel": "1200", "impotRevenu": "9870",
}


class TestBilanDuSalarieEndette:
    @pytest.fixture
    def texte(self, session, utilisateur_dev):
        return _rendre(session, utilisateur_dev, "Maurice", "Perrin", FICHE_PABRAI)

    def test_synthese(self, texte):
        assert "Patrimoine net 286 481 €" in texte
        assert "Capacité d'épargne 1 200 €" in texte
        # Calcul de sensibilisation, hors du document signé.
        assert "Taux d'endettement" not in texte

    def test_credit(self, texte):
        # Libellé généré, capital emprunté, plus de colonne Échéance ; la
        # mensualité se lit une fois, par mois. Calculée des quatre données
        # saisies, elle s'imprime.
        assert "Prêt résidence principale" in texte
        # Début et durée saisis ; une
        # personne seule n'a pas de colonne Titulaire.
        assert "250 000 € 03/2020 300 mois 3,20 % 03/2045 201 469 € 1 212 € Total" in texte

    def test_precaution_et_reorientation(self, texte):
        # La proposée (36 000 €) ne s'imprime plus, ni de montant à
        # réorienter.
        assert "proposée" not in texte
        assert "Montant à réorienter" not in texte
        # Sans âge de départ saisi, les 19 ans venaient de
        # l'âge par défaut du réglage (64) ; un réglage n'est pas une saisie.
        assert "Années avant le départ" not in texte

    def test_capacite_d_epargne_une_seule_dans_le_document(self, session, utilisateur_dev):
        """« Capacité d'épargne : DÉFINIE AVEC LE CLIENT, pas calculée ».
        Avec une pension estimée, la section retraite imprimait une
        « Capacité d'épargne actuelle » face à l'effort d'épargne ; l'effort
        a été retiré, et la seconde capacité avec lui : une seule, celle de la synthèse."""
        fiche = {**FICHE_PABRAI, "retraitePensions": [
            {"titulaire": "personne1", "montant_net_annuel": "24000", "source": "saisie_cgp"}]}
        texte = _rendre(session, utilisateur_dev, "Maurice", "Perrin", fiche)
        assert "Capacité d'épargne 1 200 €" in texte
        assert "Capacité d'épargne actuelle" not in texte


@pytest.mark.skip(reason=(
    "Question produit ouverte : où se saisit la pension d'un retraité ? La section "
    "retraite lit « Pensions de retraite » (retraitePensions), le tableau des revenus "
    "la catégorie pensions_retraites ; reprendre l'une dans l'autre est un choix produit."
))
def test_retraite_pension_percue_reprise_des_revenus(session, utilisateur_dev):
    """Foyer entièrement retraité : « ses pensions, sans projection ».
    La pension déclarée dans « Revenus » est celle qu'il perçoit."""
    fiche = {
        "personne1": {"civilite": "M.", "nom": "CHAUVIN", "prenom": "Wilfried", "dateNaissance": "1950-08-01",
                      "nationalite": "Française", "statutPro": "Retraité(e)"},
        "situationMatrimoniale": "Veuf(ve)", "nbParts": "1",
        "revenus": [_ligne("personne1", "pensions_retraites", 42000)],
        "placementsFinanciers": [{"type": "Livret A", "libelle": "Livret A", "encours": "22950"}],
        "effortEpargneMensuel": "0", "impotRevenu": "7650",
    }
    texte = _rendre(session, utilisateur_dev, "Wilfried", "Chauvin", fiche)
    assert "Veuf" in texte
    assert "Pensions perçues 42 000 €" in texte


