"""Les champs ajoutés à la fiche (biens, placements, foyer) survivent à
l'enregistrement.

La fiche est un document libre : aucune migration, aucune liste blanche de
champs par bien ou par placement. Ces tests le tiennent de bout en bout (saisie
envoyée, relue telle quelle) et vérifient que les clés qui portent ces champs sont
PARTAGÉES par le foyer, pour que l'autre membre voie la même chose.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services import bilan_foyer
from tests.factories import make_foyer, make_personne, version_lue

# Roster fictif fermé : Géraldine et Pierre Vasseur.
DONNEES = {
    "biensImmobiliers": [
        {
            "type": "Investissement locatif", "description": "Studio", "valeur": "320000",
            "adresse": "1 rue Exemple", "dateAcquisition": "05/08/2018", "prixAchat": "200000",
            "modeDetention": "sci", "sciDetentrice": "societe:s1",
            "detenteurs": [
                {"nom": "Pierre", "part": "60", "ref": "personne1"},
                {"nom": "Géraldine", "part": "40", "ref": "personne2", "droit": "usufruit"},
            ],
            "loyerAnnuel": "14400", "regimeLocatif": "bic", "taxeFonciere": "1200",
            "chargesCopropriete": "900", "fraisGestion": "700", "autresChargesBien": "100",
        },
    ],
    "placementsFinanciers": [
        {
            "type": "PER individuel", "bloc": "retraite", "etablissement": "Banque Exemple",
            "encours": "100000", "dateOuverture": "01/02/2015", "totalVersements": "80000",
            "versementMensuel": "300", "rendement": "3,2", "partFondsEuros": "60",
        },
        {
            "type": "Assurance-vie", "bloc": "investie", "encours": "50000",
            "clauseBeneficiaire": "personnalisee",
        },
    ],
    "enfants": [
        {"id": "enfant-0", "prenom": "aîné", "anneeNaissance": "2010", "aCharge": True,
         "lien": "enfant", "filiation": "precedente_union", "handicap": True},
    ],
    "donations": [
        {"donateur": "Pierre", "donateurRef": "personne1", "beneficiaire": "aîné",
         "beneficiaireRef": "enfant-0", "date": "01/03/2020", "montant": "30000"},
    ],
    "prevoyances": [
        {"attribution": "personne1", "couvert": "oui", "assureur": "Assureur Exemple",
         "cotisationMensuelle": "85", "deces": True, "incapacite": True,
         "indemnitesJournalieres": "60", "invalidite": False, "statut": "a_auditer"},
    ],
    "epargneDisponibleInvestir": "40000",
    "effortEpargneMensuel": "1500",
    "epargnePrecaution": "20000",
    "commentairePatrimoine": "Contrats d'assurance détenus (Pierre) : multirisque",
}

# Les clés qui portent la note, partagées par les deux membres du foyer.
CLES_PARTAGEES = [
    "biensImmobiliers", "placementsFinanciers", "enfants", "donations", "prevoyances",
    "epargneDisponibleInvestir", "effortEpargneMensuel", "epargnePrecaution",
    "commentairePatrimoine",
]


def _url(personne_id) -> str:
    return f"/api/v1/personnes/{personne_id}/fiche-patrimoniale"


def test_les_champs_de_la_note_sont_relus_tels_qu_ils_ont_ete_saisis(
    session: SessionSql, client: TestClient
) -> None:
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    reponse = client.put(
        _url(pierre.id), json={**version_lue(client, pierre.id), "donnees": DONNEES}
    )
    assert reponse.status_code == 200

    relu = client.get(_url(pierre.id)).json()["donnees"]
    for cle, valeur in DONNEES.items():
        assert relu[cle] == valeur, cle


def test_la_detention_d_un_bien_garde_ses_liens_avec_le_foyer(
    session: SessionSql, client: TestClient
) -> None:
    """Le lien (`ref`), le droit et la société détentrice ne sont pas perdus
    par un aller-retour : un détenteur lié au foyer ne redevient pas du texte."""
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    client.put(_url(pierre.id), json={**version_lue(client, pierre.id), "donnees": DONNEES})

    bien = client.get(_url(pierre.id)).json()["donnees"]["biensImmobiliers"][0]
    assert bien["sciDetentrice"] == "societe:s1"
    assert [d.get("ref") for d in bien["detenteurs"]] == ["personne1", "personne2"]
    assert bien["detenteurs"][1]["droit"] == "usufruit"


def test_les_cles_de_la_note_sont_communes_au_foyer() -> None:
    for cle in CLES_PARTAGEES:
        assert cle in bilan_foyer.CLES_COMMUNES, cle


def test_ecrit_depuis_un_membre_le_conjoint_le_lit(
    session: SessionSql, client: TestClient
) -> None:
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="prospect", nom="Vasseur", prenom="Pierre")
    make_foyer(session, geraldine, pierre)

    reponse = client.put(
        _url(pierre.id), json={**version_lue(client, pierre.id), "donnees": DONNEES}
    )
    assert reponse.status_code == 200

    vu_de_geraldine = client.get(_url(geraldine.id)).json()["donnees"]
    for cle in CLES_PARTAGEES:
        assert vu_de_geraldine[cle] == DONNEES[cle], cle
