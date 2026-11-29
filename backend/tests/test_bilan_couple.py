"""Le bilan patrimonial d'un COUPLE, quelle que soit la porte.

Cas du couple Basile AUBERT et Agnes COLIN : depuis la fiche de Basile,
le bloc d'Agnes imprimerait « Nom et prénom - … Téléphone - Courriel - » alors
que sa fiche portait les deux ; depuis celle d'Agnes, « Revenus nets du foyer
0 € » et « Capacité d'épargne −23 162 € », le revenu de Basile disparu.

Cause : le document lirait les deux blocs d'état civil de la fiche OUVERTE.
Le premier est celui de la personne, le second (« Personne 2 ») n'est plus
saisi depuis que le conjoint a sa propre fiche. Chaque membre
s'imprime donc depuis SA ligne, et les colonnes de sa ligne CRM
comblent ce que son bilan n'a pas encore.

Personnages du roster fictif fermé : Basile AUBERT, Agnes COLIN.
"""

import copy
from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import bilan, donnees_bilan
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

AU = date(2026, 10, 19)


def _bilan_de_bill() -> dict:
    return {
        "personne1": {
            "nom": "AUBERT", "prenom": "Basile", "revenuAnnuel": "250 000",
            "telephone": "06 11 22 33 44",
        },
        "personne2": {"nom": "", "prenom": ""},
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "Maison",
             "valeur": "850 000", "creditRestant": "320 000",
             "attribution": "Commun"},
        ],
        "chargesEmprunt": "23 160",
        # La capacité d'épargne est définie avec le client.
        "effortEpargneMensuel": "1 500",
        # Le `revenuAnnuel` de l'état civil ne se projette pas ; les revenus du
        # foyer se saisissent ligne à ligne.
        "revenus": [
            {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
             "libelle": "Salaire", "montant_brut": "250 000"},
            {"id": "r2", "titulaire": "personne2", "categorie": "traitements_salaires",
             "libelle": "Salaire", "montant_brut": "40 000"},
        ],
    }


def _couple(session: SessionSql, fiche_abby: dict | None = None):
    basile = make_personne(session, nom="AUBERT", prenom="Basile", statut="client")
    agnes = make_personne(session, nom="COLIN", prenom="Agnes", statut="prospect")
    agnes.telephone = "06 98 76 54 32"
    agnes.email = "agnes.colin@exemple.fr"
    agnes.entreprise = "Pershing Square"
    make_foyer(session, basile, agnes)
    make_fiche_patrimoniale(session, basile, _bilan_de_bill())
    if fiche_abby is not None:
        make_fiche_patrimoniale(session, agnes, fiche_abby)
    session.flush()
    return basile, agnes


def test_les_revenus_et_la_capacite_sont_les_memes_des_deux_portes(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    basile, agnes = _couple(
        session, {"personne1": {"nom": "COLIN", "prenom": "Agnes", "revenuAnnuel": "40 000"}}
    )

    par_bill = donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)
    par_abby = donnees_bilan.rassembler(session, utilisateur_dev, agnes, au=AU)

    assert par_bill.revenus["foyer"]["brut"] == 290_000
    assert par_abby.revenus["foyer"]["brut"] == 290_000
    assert par_bill.revenus["net_recurrent"] == par_abby.revenus["net_recurrent"]
    assert par_bill.capacite_epargne == par_abby.capacite_epargne
    assert par_abby.capacite_epargne > 0


def test_chaque_membre_s_imprime_depuis_sa_fiche(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Agnes n'a jamais enregistré son bilan : ses colonnes CRM (téléphone,
    e-mail) font foi plutôt qu'un tiret, sur les deux documents."""
    basile, agnes = _couple(session)

    for porte in (basile, agnes):
        html = bilan.construire_html(
            donnees_bilan.rassembler(session, utilisateur_dev, porte, au=AU)
        )
        etat_civil = html[html.index("Nom et prénom"):]
        assert "06 98 76 54 32" in etat_civil, porte.prenom
        assert "agnes.colin@exemple.fr" in etat_civil, porte.prenom
        # L'entreprise du lead tient lieu d'employeur.
        assert "Pershing Square" in etat_civil, porte.prenom
        assert "Agnes COLIN" in etat_civil, porte.prenom
        assert "Basile AUBERT" in etat_civil, porte.prenom
        assert "06 11 22 33 44" in etat_civil, porte.prenom


def test_un_credit_qui_ne_connait_pas_son_crd_laisse_la_dette_du_bien(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un crédit rattaché à la maison mais sans date de déblocage ne
    sait pas calculer son capital restant dû. Il compterait 0 au passif ET
    éteignait les 320 000 EUR saisis sur le bien : patrimoine net gonflé
    d'autant. Règle (jumelle du front, `passifDuBilan`) : un bien n'est
    financé par le bloc crédits que si l'un des crédits qui le désignent
    CONNAÎT son capital restant dû (saisi, ou calculable : capital, durée,
    taux et date de déblocage lisible)."""
    basile = make_personne(session, nom="AUBERT", prenom="Basile", statut="client")
    fiche = _bilan_de_bill()
    fiche["credits"] = [
        {"id": "c1", "type": "immo_rp", "bien_id": "bien:0",
         "nature": "amortissable", "periodicite": "mensuelle",
         "capital_initial": "400 000", "taux_nominal_pct": "1,5",
         "duree_mois": "240", "date_deblocage": ""},
    ]
    make_fiche_patrimoniale(session, basile, fiche)
    session.flush()

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)

    assert donnees.patrimoine.passif == 320_000.0

    fiche = copy.deepcopy(fiche)
    fiche["credits"][0]["date_deblocage"] = "2020-01-01"
    make_fiche_patrimoniale(session, basile, fiche)
    session.expire_all()
    donnees = donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)
    assert donnees.patrimoine.passif == donnees.credits["passif_total"]


def test_aucun_montant_negatif_ne_s_imprime(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un objectif « -20 000 » ne s'imprime pas « −20 000 € », ni des
    personnes à charge « -3 » telles quelles. Une saisie négative est une
    faute de frappe : le document dit « non renseigné », jamais un chiffre
    signé au client."""
    basile = make_personne(session, nom="AUBERT", prenom="Basile", statut="client")
    fiche = _bilan_de_bill()
    fiche["objectifs"] = [
        {"id": "o1", "libelle": "Transmettre", "horizon": "", "montant": "-20 000"},
    ]
    fiche["personnesACharge"] = "-3"
    fiche["revenuFiscalReference"] = "-5 000"
    # « Revenus du foyer » remplace le RFR au bilan.
    fiche["revenusFoyer"] = "-5 000"
    make_fiche_patrimoniale(session, basile, fiche)
    session.flush()

    html = bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)
    )

    assert "−20 000" not in html and "−20 000" not in html
    assert "-3" not in html[html.index("Personnes à charge"):][:200]
    assert "−5" not in html[html.index("Revenus du foyer"):][:200]
    assert "Revenu fiscal de référence" not in html


def test_personnes_a_charge_zero_ne_contredit_pas_les_enfants_a_charge(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le « 0 » posé par défaut par l'écran ne s'imprime pas à côté de
    deux enfants à charge. Un zéro qui contredit la liste des enfants n'a
    pas été saisi : il s'imprime « - ». Un nul aussi (nul n'est pas zéro)."""
    basile = make_personne(session, nom="AUBERT", prenom="Basile", statut="client")
    fiche = _bilan_de_bill()
    fiche["enfants"] = [
        {"prenom": "Damien", "anneeNaissance": "2008", "aCharge": True},
        {"prenom": "Viviane", "anneeNaissance": "2012", "aCharge": True},
    ]
    fiche["personnesACharge"] = "0"
    make_fiche_patrimoniale(session, basile, fiche)
    session.flush()

    html = bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)
    )
    personnes = html[html.index("Personnes à charge"):][:200]

    assert ">0<" not in personnes.replace(" ", "")
