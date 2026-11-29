"""Un contrat au nom d'un enfant.

L'écran écrit `enfant:<id>` dans l'attribution d'un bien ou d'un placement
(assurance-vie d'un mineur). Le bilan imprimé ne casse pas, compte le contrat
au patrimoine du foyer, le nomme par le prénom de l'enfant et ne le lit jamais
comme l'un des deux adultes.

Personnages du roster fictif fermé : Basile AUBERT, Agnes COLIN.
"""

from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_revenus
from app.services.rapports import bilan, donnees_bilan
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

AU = date(2026, 11, 24)


def _fiche() -> dict:
    return {
        "personne1": {"nom": "AUBERT", "prenom": "Basile"},
        "personne2": {"nom": "", "prenom": ""},
        "enfants": [
            {"id": "e1", "prenom": "henri", "anneeNaissance": "2015-04-02", "aCharge": True},
        ],
        "biensImmobiliers": [
            {"type": "Résidence secondaire", "description": "Studio", "valeur": "120 000",
             "creditRestant": "", "attribution": "enfant:e1"},
        ],
        "placementsFinanciers": [
            {"type": "Assurance-vie", "etablissement": "Assureur Exemple", "encours": "15 000",
             "bloc": "investie", "attribution": "enfant:e1"},
            # Un enfant retiré de la fiche : le contrat reste au foyer, sans nom.
            {"type": "Livret A", "etablissement": "Banque Exemple", "encours": "3 000",
             "bloc": "disponibilites", "attribution": "enfant:parti"},
        ],
    }


def _tableau(html: str, entetes: str) -> str:
    """Le tableau dont la ligne d'en-têtes commence par `entetes`."""
    debut = html.index(entetes)
    return html[debut:html.index("</table>", debut)]


def test_un_contrat_d_enfant_n_est_jamais_lu_comme_un_adulte() -> None:
    assert bilan_revenus.titulaire_depuis_attribution("enfant:e1", ["b", "a"]) == "foyer"


def test_le_bilan_imprime_nomme_l_enfant_et_compte_son_contrat(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    basile = make_personne(session, nom="AUBERT", prenom="Basile", statut="client")
    agnes = make_personne(session, nom="COLIN", prenom="Agnes", statut="prospect")
    make_foyer(session, basile, agnes)
    make_fiche_patrimoniale(session, basile, _fiche())
    session.flush()

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)
    html = bilan.construire_html(donnees)

    # Compté au patrimoine du foyer.
    assert donnees.patrimoine.immobilier == 120_000
    assert donnees.patrimoine.financier >= 18_000
    immobilier = _tableau(html, "<th>Bien</th><th>Type</th><th>Détenteur</th>")
    supports = _tableau(html, "<th>Type</th><th>Établissement</th><th>Détenteur</th><th>Ouverture</th>")
    disponibilites = _tableau(html, "<th>Type</th><th>Établissement</th><th>Détenteur</th><th>Montant</th>")
    assert "Henri" in immobilier
    assert "Henri" in supports
    for section in (immobilier, supports, disponibilites):
        assert "Basile" not in section
        assert "Agnes" not in section
    assert "Enfant" in disponibilites
