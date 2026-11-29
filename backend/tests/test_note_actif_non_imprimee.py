"""La note du CGP sur un actif.

L'écran écrit `note` sur une ligne de `biensImmobiliers[]`,
`placementsFinanciers[]` ou `titresAttribues[]`. C'est un aide-mémoire
interne : jamais repris dans le bilan signé ni dans son aperçu de travail.

Personnage du roster fictif fermé : Basile AUBERT.
"""

from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import bilan, donnees_bilan
from tests.factories import make_fiche_patrimoniale, make_personne

AU = date(2026, 11, 25)
NOTES = ("Note-bien-interne", "Note-support-interne", "Note-titre-interne")


def test_la_note_d_un_actif_n_est_jamais_imprimee(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    basile = make_personne(session, nom="AUBERT", prenom="Basile", statut="client")
    make_fiche_patrimoniale(session, basile, {
        "personne1": {"nom": "AUBERT", "prenom": "Basile"},
        "biensImmobiliers": [
            {"type": "Investissement locatif", "description": "Studio", "valeur": "120 000",
             "creditRestant": "", "attribution": "Commun", "note": NOTES[0]},
        ],
        "placementsFinanciers": [
            {"type": "Assurance-vie", "etablissement": "Assureur Exemple", "encours": "15 000",
             "bloc": "investie", "attribution": "Commun", "note": NOTES[1]},
        ],
        "titresAttribues": [
            {"id": "t1", "type": "AGA", "societe": "Pershing", "nombre": "10",
             "valeur": "5 000", "attribution": "Commun", "note": NOTES[2]},
        ],
    })
    session.flush()

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, basile, au=AU)
    signe = bilan.construire_html(donnees)
    travail = bilan.construire_html(donnees, travail=True)

    # Les actifs sont bien imprimés, sans leur note.
    assert "Studio" in signe and "Assureur Exemple" in signe and "Pershing" in signe
    for html in (signe, travail):
        for note in NOTES:
            assert note not in html
