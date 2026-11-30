"""DER et lettre de mission « à mettre à jour » après un changement de statut
du cabinet : un signal calculé à la lecture, jamais un blocage."""

from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet
from app.models.reglementaire import DocumentGenere
from app.services.documents_a_mettre_a_jour import est_a_mettre_a_jour
from tests.factories import make_personne
from tests.socle import ID_CABINET_DEV
from tests.test_enveloppe_signature import _document, prestataire, stockage_muet  # noqa: F401
from tests.test_suivi_signatures import _envoyer, foyer  # noqa: F401
from tests.test_mail_manuel import boite_connectee, envoyeur, google_configure  # noqa: F401

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")

SUIVI = "/api/v1/signatures/suivi"
IL_Y_A_10_JOURS = date.today() - timedelta(days=10)


def _changer_statut(session: SessionSql, quand: datetime) -> None:
    session.execute(
        sa.update(Cabinet).where(Cabinet.id == ID_CABINET_DEV).values(statuts_modifies_le=quand)
    )
    session.flush()


def _signer(session: SessionSql, document_id: str, le: date | None) -> None:
    session.execute(
        sa.update(DocumentGenere)
        .where(DocumentGenere.id == document_id)
        .values(statut="signe", signe_le=le)
    )
    session.flush()


def _element(client: TestClient, personne_id, document_id: str) -> dict:
    r = client.get(f"/api/v1/personnes/{personne_id}/documents-reglementaires")
    assert r.status_code == 200, r.text
    return {e["id"]: e for e in r.json()["elements"]}[document_id]


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def test_der_signe_puis_cif_coche(client: TestClient, session: SessionSql) -> None:
    personne = make_personne(session)
    session.commit()
    der = _document(client, personne.id, "der")
    lettre = _document(client, personne.id, "lettre_mission")
    _signer(session, der, IL_Y_A_10_JOURS)
    _signer(session, lettre, IL_Y_A_10_JOURS)
    assert _element(client, personne.id, der)["a_mettre_a_jour"] is False
    _changer_statut(session, _maintenant())
    assert _element(client, personne.id, der)["a_mettre_a_jour"] is True
    assert _element(client, personne.id, lettre)["a_mettre_a_jour"] is True
    # La lecture à l'unité dit la même chose.
    assert client.get(f"/api/v1/documents-reglementaires/{der}").json()["a_mettre_a_jour"] is True


def test_der_signe_apres_changement(client: TestClient, session: SessionSql) -> None:
    personne = make_personne(session)
    session.commit()
    _changer_statut(session, _maintenant() - timedelta(days=20))
    der = _document(client, personne.id, "der")
    _signer(session, der, IL_Y_A_10_JOURS)
    assert _element(client, personne.id, der)["a_mettre_a_jour"] is False


def test_signe_le_jour_du_changement_pas_signale(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_personne(session)
    session.commit()
    der = _document(client, personne.id, "der")
    _signer(session, der, date.today())
    _changer_statut(session, _maintenant())
    assert _element(client, personne.id, der)["a_mettre_a_jour"] is False


def test_sans_signe_le_repli_sur_la_finalisation() -> None:
    changement = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    # Finalisé 22h30 UTC le 28 = 23h30 à Paris le 28 : avant le 30.
    assert est_a_mettre_a_jour(
        "der", "signe", None, datetime(2026, 11, 28, 22, 30, tzinfo=timezone.utc), changement
    )
    # Finalisé le 29 à 23h30 UTC = 00h30 le 30 à Paris : même jour, pas signalé.
    assert not est_a_mettre_a_jour(
        "der", "signe", None, datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc), changement
    )
    assert not est_a_mettre_a_jour("der", "signe", None, None, changement)


def test_jamais_sans_changement_de_statut_ni_hors_signe() -> None:
    avant = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    assert not est_a_mettre_a_jour("der", "signe", date(2026, 1, 1), None, None)
    assert not est_a_mettre_a_jour("der", "finalise", date(2026, 1, 1), None, avant)
    assert not est_a_mettre_a_jour("bilan_patrimonial", "signe", date(2026, 1, 1), None, avant)


def test_rapport_lcb_ft_jamais(client: TestClient, session: SessionSql) -> None:
    personne = make_personne(session)
    session.commit()
    lcb = _document(client, personne.id, "rapport_lcb_ft")
    _signer(session, lcb, IL_Y_A_10_JOURS)
    _changer_statut(session, _maintenant())
    assert _element(client, personne.id, lcb)["a_mettre_a_jour"] is False


def test_envoi_signature_non_bloque(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire  # noqa: F811
) -> None:
    personne, _ = foyer
    ancien = _document(client, personne.id, "der")
    _signer(session, ancien, IL_Y_A_10_JOURS)
    _changer_statut(session, _maintenant())
    assert _element(client, personne.id, ancien)["a_mettre_a_jour"] is True
    # Un nouveau DER se génère et part en signature quand même.
    der, _, enveloppe_id = _envoyer(client, foyer)
    assert enveloppe_id


def test_suivi_signatures_liste_a_mettre_a_jour(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_personne(session)
    session.commit()
    der = _document(client, personne.id, "der")
    lcb = _document(client, personne.id, "rapport_lcb_ft")
    recent = _document(client, personne.id, "lettre_mission")
    _signer(session, der, IL_Y_A_10_JOURS)
    _signer(session, lcb, IL_Y_A_10_JOURS)
    _signer(session, recent, IL_Y_A_10_JOURS)
    _changer_statut(session, _maintenant())
    _signer(session, recent, date.today())  # signée le jour même : pas signalée

    r = client.get(SUIVI, params={"vue": "a_mettre_a_jour"})
    assert r.status_code == 200, r.text
    ids = {e["document_id"]: e for e in r.json()["elements"]}
    assert set(ids) == {der}
    assert ids[der]["a_mettre_a_jour"] is True
    # Le drapeau se lit aussi dans la vue des signées.
    signees = {e["document_id"]: e for e in client.get(SUIVI, params={"vue": "signees"}).json()["elements"]}
    assert signees[der]["a_mettre_a_jour"] is True
    assert signees[lcb]["a_mettre_a_jour"] is False
