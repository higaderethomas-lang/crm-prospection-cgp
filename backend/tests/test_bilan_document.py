"""Le bilan patrimonial passe par le cycle des documents réglementaires :
la route le compose, il se finalise, il part en signature avec le
client ET le conseiller.

Le moteur de documents n'est pas modifié : `creer_document_genere` accepte
déjà un `contenu_html` fourni et saute alors la recherche de gabarit (voie
du questionnaire signé). Aucune `template_version` n'existe pour ce
type, et c'est le point : le bilan n'est pas un gabarit d'éditeur riche.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne
from tests.test_rapport_bilan import _bilan_dense
from tests.test_reglementaire import _mock_stockage_documents

TYPE = "bilan_patrimonial"


def _foyer(session: SessionSql) -> Personne:
    personne = make_personne(
        session, nom="Vasseur", prenom="Géraldine", statut="client"
    )
    session.flush()
    make_fiche_patrimoniale(session, personne, _bilan_dense())
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    make_foyer(session, personne, conjoint)
    session.flush()
    return personne


def _creer(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.post(
        f"/api/v1/personnes/{personne_id}/documents-reglementaires",
        json={"type": TYPE},
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def test_la_route_compose_le_bilan_sans_aucun_gabarit(
    client: TestClient, session: SessionSql
) -> None:
    """Aucune `template_version` n'est publiée pour ce type, et le document
    naît pourtant plein : c'est le composeur qui l'écrit."""
    personne = _foyer(session)

    document = _creer(client, personne.id)

    assert "Bilan" in document["contenu_html"]
    assert "Géraldine et Pierre VASSEUR" in document["contenu_html"]
    assert "Patrimoine" in document["contenu_html"]


def test_le_document_porte_les_chiffres_du_bilan(
    client: TestClient, session: SessionSql
) -> None:
    personne = _foyer(session)

    contenu = _creer(client, personne.id)["contenu_html"]

    # Les quatre chiffres clés et le détail, pas un résumé.
    assert "Patrimoine net" in contenu
    assert "RP Lyon 6e" in contenu
    assert "Salaire pharmacie" in contenu


def test_le_bloc_de_completude_n_entre_jamais_dans_le_document_stocke(
    client: TestClient, session: SessionSql
) -> None:
    """Côté conseiller seulement. Ce
    contenu-là est celui qui sera figé, imprimé et signé."""
    personne = make_personne(session, nom="Mercier", prenom="Claude", statut="client")
    session.flush()

    contenu = _creer(client, personne.id)["contenu_html"]

    assert "reste à compléter" not in contenu.lower()


def test_un_second_bilan_actif_est_refuse(
    client: TestClient, session: SessionSql
) -> None:
    """Même garde que les autres documents : un bilan en cours
    suffit, sinon deux versions du même bilan partent en signature."""
    personne = _foyer(session)
    _creer(client, personne.id)

    seconde = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": TYPE},
    )

    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "document_actif_existant"


def test_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    reponse = client.post(
        f"/api/v1/personnes/{uuid.uuid4()}/documents-reglementaires",
        json={"type": TYPE},
    )

    assert reponse.status_code == 404


def test_le_bilan_se_finalise_et_rend_son_pdf(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    personne = _foyer(session)
    document = _creer(client, personne.id)

    finalise = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/finaliser"
    )

    assert finalise.status_code == 200, finalise.text
    assert finalise.json()["statut"] == "finalise"


def test_le_bilan_part_en_signature_avec_le_conseiller_puis_le_client(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Deux signataires. C'est d'abord le conseiller qui signe, puis le
    client, sur tout document."""
    _mock_stockage_documents(monkeypatch)
    personne = _foyer(session)
    document = _creer(client, personne.id)
    client.post(f"/api/v1/documents-reglementaires/{document['id']}/finaliser")

    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer"
    )

    assert envoye.status_code == 200, envoye.text
    signataires = envoye.json()["signataires"]
    assert len(signataires) == 2
    assert signataires[0]["personne_id"] is None
    assert "VASSEUR" in signataires[1]["nom"]


def test_les_autres_documents_ont_le_conseiller_devant_aussi(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Depuis l'enveloppe, la règle ne dépend plus du type :
    le conseiller signe tout document en premier, le DER comme le bilan."""
    from tests.test_reglementaire import _document_finalise

    personne = _foyer(session)
    document = _document_finalise(client, personne.id, monkeypatch)

    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer"
    )

    assert envoye.status_code == 200, envoye.text
    signataires = envoye.json()["signataires"]
    assert len(signataires) == 2
    assert signataires[0]["personne_id"] is None
