"""La convention de réception-transmission d'ordres (RTO), composée : réservée
aux cabinets CIF, adressée au client personne physique ou à la société qu'un
représentant engage, et facultative (elle ne figure pas parmi les documents
attendus de l'enveloppe de conformité client)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import convention_rto, donnees_convention_rto
from tests.factories import make_personne
from tests.lisible import lisible
from tests.test_enveloppe_signature import (  # noqa: F401  (fixtures partagées)
    _document,
    couple,
    stockage_muet,
)
from tests.test_rapport_lettre_mission import AU, _cabinet

BAREME = [
    {"libelle": "Ordre de souscription", "montant": "0,50 % du montant, minimum 30 €"},
    {"libelle": "Ordre de rachat", "montant": "25 € par ordre"},
]

CIF = {
    "agrement_cif": True,
    "agrement_coa": False,
    "association_cif": "cncef",
    "numero_adherent_cif": "CIF-4521",
    "conseil_cif_independant": False,
    "rto_remuneration": "aucune",
    "rto_bareme": [],
}


def _rendre(session: SessionSql, utilisateur: Utilisateur, personne=None, **sur) -> str:
    _cabinet(session, **{**CIF, **sur})
    personne = personne or make_personne(session, prenom="Henri", nom="Bertin")
    return convention_rto.construire_html(
        donnees_convention_rto.rassembler(session, utilisateur, personne, au=AU)
    )


def test_rto_cabinet_cif(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    html = _rendre(session, utilisateur_dev)
    texte = lisible(html)
    assert "Convention de réception-transmission d'ordres" in texte
    assert "Henri BERTIN" in texte
    assert "réception et transmission d'ordres" in texte
    assert "L. 541-1, II" in texte
    assert "I, 2°" not in texte
    assert "parts ou actions d'organismes de placement collectif" in texte
    # Le contenu d'un ordre.
    for element in ("identité du client", "sens de l'opération", "instrument",
                    "quantité ou le montant", "signature"):
        assert element in texte
    assert "cinq (5) ans" in texte
    assert "Médiateur de l'AMF" in texte
    assert "17 place de la Bourse, 75082 Paris Cedex 02" in texte
    assert "Au titre de la réception-transmission d'ordres" in texte
    assert "ne reçoit aucun fonds" in texte
    # Pas de rémunération propre : pas de barème.
    assert "Annexe" not in texte
    assert "Aucune rémunération spécifique" in texte
    assert "None" not in html
    derniere = html.split("<article")[-1]
    assert derniere.count("signature-ligne") == 2


def test_rto_honoraires_imprime_le_bareme_en_annexe(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    texte = lisible(_rendre(
        session, utilisateur_dev, rto_remuneration="honoraires", rto_bareme=BAREME
    ))
    assert "Annexe : barème de rémunération" in texte
    assert "Ordre de souscription" in texte
    assert "0,50 % du montant, minimum 30 €" in texte
    assert "Ordre de rachat" in texte
    assert "Aucune rémunération spécifique" not in texte


def test_rto_personne_morale(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    dirigeant = make_personne(session, prenom="Denis", nom="Texier")
    societe = make_personne(session, prenom="", nom="Manufacture Vercors", nature="morale")
    societe.dirigeant_id = dirigeant.id
    session.flush()
    texte = lisible(_rendre(session, utilisateur_dev, personne=societe))
    assert "Manufacture Vercors" in texte
    assert "Représenté par" in texte
    assert "Denis TEXIER" in texte
    assert "Je soussigné(e) Denis TEXIER, représentant légal de Manufacture Vercors" in texte


def test_rto_refusee_sans_cif(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, agrement_cif=False)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "convention_rto"},
    )
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "statut_cif_requis"
    assert "réservée aux cabinets CIF" in reponse.json()["erreur"]["message"]


def test_rto_composee_par_l_api(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "convention_rto"},
    )
    assert reponse.status_code == 201, reponse.text
    assert "réception et transmission d'ordres" in lisible(reponse.json()["contenu_html"])


def test_rto_hors_attendus(
    client, session, couple, stockage_muet, utilisateur_dev  # noqa: F811
) -> None:
    """Un foyer sans RTO n'est pas incomplet : la convention est facultative,
    elle se propose parmi les autres documents une fois finalisée."""
    personne, _ = couple
    _cabinet(session, **CIF)
    r = client.get(f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats")
    assert r.status_code == 200, r.text
    assert {a["type"] for a in r.json()["attendus"]} == {"der", "bilan_patrimonial"}
    assert r.json()["autres"] == []

    rto = _document(client, personne.id, "convention_rto")
    r = client.get(f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats")
    assert {a["type"] for a in r.json()["attendus"]} == {"der", "bilan_patrimonial"}
    assert rto in [a["document_id"] for a in r.json()["autres"]]
