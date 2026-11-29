"""La fiche du conjoint créée
depuis l'union naît pré-remplie de l'adresse, de la résidence fiscale et de
la nationalité du porteur. Jamais par-dessus une saisie : ce que l'onglet du
conjoint a saisi à son nom (`personne2`) l'emporte.

Sans cela, la fiche du conjoint naîtrait presque vide : la création ne
recopierait que la situation, le régime et l'état civil saisi chez le
conjoint ; rien du porteur.

Personnages du roster fictif fermé : Patrick Fabre, Géraldine Vasseur.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Personne
from tests.factories import make_fiche_patrimoniale, make_personne


def _creer(client: TestClient, personne_id: uuid.UUID, **corps) -> uuid.UUID:
    reponse = client.post(
        f"/api/v1/personnes/{personne_id}/foyer/conjoint",
        json={"civilite": "Mme", "nom": "VASSEUR", "prenom": "Géraldine", **corps},
    )
    assert reponse.status_code == 201, reponse.text
    return uuid.UUID(reponse.json()["personne_id"])


def _personne1(session: SessionSql, personne_id: uuid.UUID) -> dict:
    session.expire_all()
    fiche = session.get(FichePatrimoniale, personne_id)
    return (fiche.donnees if fiche is not None else {}).get("personne1") or {}


def test_le_conjoint_reprend_nationalite_residence_fiscale_et_adresse(
    session: SessionSql, client: TestClient
):
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    donnees = {
        "situationMatrimoniale": "Marié(e)",
        "adresse": "12 rue des Lilas",
        "codePostal": "69003",
        "ville": "Lyon",
        "personne1": {
            "prenom": "Patrick", "nom": "Fabre",
            "nationalite": "Belge", "residenceFiscale": "ue_eee",
        },
    }
    make_fiche_patrimoniale(session, patrick, dict(donnees))
    session.commit()

    conjoint_id = _creer(client, patrick.id)

    personne1 = _personne1(session, conjoint_id)
    assert personne1["nationalite"] == "Belge"
    assert personne1["residenceFiscale"] == "ue_eee"
    conjoint = session.get(Personne, conjoint_id)
    assert (conjoint.adresse, conjoint.code_postal, conjoint.ville) == (
        "12 rue des Lilas", "69003", "Lyon",
    )
    # Le bilan du porteur n'est pas touché.
    assert session.get(FichePatrimoniale, patrick.id).donnees == donnees


def test_une_saisie_chez_le_conjoint_n_est_jamais_ecrasee(
    session: SessionSql, client: TestClient
):
    """La résidence fiscale choisie dans l'onglet du conjoint reste la sienne.
    La nationalité laissée à la valeur par défaut de l'écran (« Française »,
    que tout bloc jamais touché porte) cède à celle du porteur."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    make_fiche_patrimoniale(session, patrick, {
        "situationMatrimoniale": "Marié(e)",
        "personne1": {"nationalite": "Belge", "residenceFiscale": "ue_eee"},
        "personne2": {
            "prenom": "Géraldine", "nom": "VASSEUR",
            "nationalite": "Française", "residenceFiscale": "hors_ue",
            "profession": "Analyste",
        },
    })
    session.commit()

    personne1 = _personne1(session, _creer(client, patrick.id))

    assert personne1["residenceFiscale"] == "hors_ue"
    assert personne1["nationalite"] == "Belge"
    assert personne1["profession"] == "Analyste"


def test_l_adresse_du_crm_du_porteur_a_defaut_de_bilan(
    session: SessionSql, client: TestClient
):
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    patrick.adresse, patrick.code_postal, patrick.ville = "3 quai Rambaud", "69002", "Lyon"
    session.commit()

    conjoint = session.get(Personne, _creer(client, patrick.id))

    assert (conjoint.adresse, conjoint.code_postal, conjoint.ville) == (
        "3 quai Rambaud", "69002", "Lyon",
    )
    # Rien d'autre à reprendre : pas de ligne de bilan créée pour rien.
    assert session.get(FichePatrimoniale, conjoint.id) is None


def test_l_adresse_vient_d_une_seule_source(session: SessionSql, client: TestClient):
    """Le bilan porte la rue seule : la ville du CRM ne s'y mélange pas."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    patrick.ville = "Lyon"
    make_fiche_patrimoniale(session, patrick, {"adresse": "12 rue des Lilas"})
    session.commit()

    conjoint = session.get(Personne, _creer(client, patrick.id))

    assert (conjoint.adresse, conjoint.code_postal, conjoint.ville) == (
        "12 rue des Lilas", None, None,
    )


def test_rien_a_reprendre_d_un_porteur_vide(session: SessionSql, client: TestClient):
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    make_fiche_patrimoniale(session, patrick, {"personne1": {"residenceFiscale": ""}})
    session.commit()

    conjoint = session.get(Personne, _creer(client, patrick.id))

    assert conjoint.adresse is None
    assert session.get(FichePatrimoniale, conjoint.id) is None
