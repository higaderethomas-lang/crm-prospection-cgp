"""Réassignation du conseiller d'une personne.

Né en production : les personnes importées sans conseiller n'appartenaient
à personne, et seul le drawer des LEADS savait réassigner (PATCH du lead,
restreint au statut lead). Les prospects du pipe et les clients n'avaient
aucun chemin applicatif : le dashboard scopé conseiller restait vide.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from tests.socle import ID_UTILISATEUR_DEV
from tests.factories import (
    make_cabinet,
    make_lead,
    make_prospect_avec_opportunite,
    make_utilisateur,
)


def _reassigner(client: TestClient, personne_id, conseiller_id):
    return client.patch(
        f"/api/v1/personnes/{personne_id}/conseiller",
        json={"conseiller_id": str(conseiller_id) if conseiller_id else None},
    )


def test_prospect_reassigne(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session, nom="Boyer")
    personne.conseiller_id = None
    session.flush()

    reponse = _reassigner(client, personne.id, ID_UTILISATEUR_DEV)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["conseiller_id"] == str(ID_UTILISATEUR_DEV)
    assert corps["conseiller_nom"]
    session.expire_all()
    assert session.get(Personne, personne.id).conseiller_id == ID_UTILISATEUR_DEV


def test_client_et_lead_reassignes_aussi(
    client: TestClient, session: SessionSql
) -> None:
    """Le chemin vaut pour TOUT statut : la fiche est partagée."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert")
    personne.statut = "client"
    lead = make_lead(session, nom="Fabre")
    session.flush()

    for cible in (personne, lead):
        reponse = _reassigner(client, cible.id, ID_UTILISATEUR_DEV)
        assert reponse.status_code == 200, reponse.text


def test_reassignation_realigne_l_opportunite_en_cours(
    client: TestClient, session: SessionSql
) -> None:
    """`opportunite.conseiller_id` restait figé sur
    l'ancien conseiller (kanban et filtres d'équipe le lisent). Le PATCH
    réaligne les opportunités EN COURS de la personne ; une opportunité
    close est de l'histoire, elle ne bouge pas."""
    from app.models.crm import Opportunite
    from tests.socle import ID_CABINET_DEV
    from tests.factories import make_utilisateur as _make_utilisateur

    personne, en_cours = make_prospect_avec_opportunite(session, nom="Marchand")
    perdue = Opportunite(
        personne_id=personne.id,
        conseiller_id=ID_UTILISATEUR_DEV,
        etape="r0",
        statut="perdue",
    )
    session.add(perdue)
    session.flush()

    from app.models.organisation import Cabinet

    cabinet_dev = session.get(Cabinet, ID_CABINET_DEV)
    nouveau = _make_utilisateur(session, cabinet=cabinet_dev, nom="Nouveau")
    reponse = _reassigner(client, personne.id, nouveau.id)
    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert session.get(Opportunite, en_cours.id).conseiller_id == nouveau.id
    assert session.get(Opportunite, perdue.id).conseiller_id == ID_UTILISATEUR_DEV


def test_desassignation_par_null(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session, nom="Guillot")
    reponse = _reassigner(client, personne.id, None)
    assert reponse.status_code == 200
    assert reponse.json()["conseiller_id"] is None
    session.expire_all()
    assert session.get(Personne, personne.id).conseiller_id is None


def test_conseiller_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    """Même garde que les filtres d'équipe (verifier_conseiller_visible) :
    un conseiller d'un autre réseau ne s'affecte pas en silence."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Tessier")
    # make_cabinet sans réseau explicite : nouveau réseau, donc hors du
    # périmètre du compte de dev.
    autre_cabinet = make_cabinet(session, nom="Cabinet Ailleurs")
    etranger = make_utilisateur(session, cabinet=autre_cabinet, nom="Ailleurs")

    reponse = _reassigner(client, personne.id, etranger.id)
    assert reponse.status_code == 404


def test_conseiller_d_un_autre_cabinet_refuse(
    client: TestClient, session: SessionSql
) -> None:
    """Un responsable de réseau (deux cabinets
    visibles) pouvait affecter une personne du cabinet A à un conseiller
    rattaché au seul cabinet B : le conseiller devenait invisible de son
    propre client (le périmètre lit le cabinet de la personne). Le
    conseiller doit être rattaché au cabinet de la personne."""
    from app.auth import utilisateur_courant
    from app.main import app
    from tests.factories import make_reseau

    responsable = make_utilisateur(
        session, cabinet=None, role_global="responsable_reseau", nom="Chef"
    )
    reseau = make_reseau(session, responsable_id=responsable.id)
    cabinet_a = make_cabinet(session, reseau=reseau, nom="Cabinet A")
    cabinet_b = make_cabinet(session, reseau=reseau, nom="Cabinet B")
    personne, _ = make_prospect_avec_opportunite(
        session, nom="Mercier", cabinet_id=cabinet_a.id, conseiller_id=None
    )
    conseiller_b = make_utilisateur(session, cabinet=cabinet_b, nom="Voisin")

    app.dependency_overrides[utilisateur_courant] = lambda: responsable
    try:
        reponse = _reassigner(client, personne.id, conseiller_b.id)
    finally:
        del app.dependency_overrides[utilisateur_courant]
    assert reponse.status_code == 409, reponse.text
    assert reponse.json()["erreur"]["code"] == "conseiller_hors_cabinet"
    session.expire_all()
    assert session.get(Personne, personne.id).conseiller_id is None


def test_conseiller_du_meme_cabinet_accepte(
    client: TestClient, session: SessionSql
) -> None:
    """Intra-cabinet : rien ne change, l'affectation passe."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    personne, _ = make_prospect_avec_opportunite(session, nom="Clement")
    cabinet_dev = session.get(Cabinet, ID_CABINET_DEV)
    collegue = make_utilisateur(session, cabinet=cabinet_dev, nom="Collègue")

    reponse = _reassigner(client, personne.id, collegue.id)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["conseiller_id"] == str(collegue.id)


def test_personne_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    autre_cabinet = make_cabinet(session, nom="Cabinet Lointain")
    ailleurs = make_lead(session, nom="Loin", cabinet_id=autre_cabinet.id, conseiller_id=None)
    reponse = _reassigner(client, ailleurs.id, ID_UTILISATEUR_DEV)
    assert reponse.status_code == 404


def test_patch_lead_meme_garde_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    """Le PATCH du lead rejoint celui de la personne : la garde d'affectation
    est COMMUNE (`valider_conseiller_pour_personne`), le drawer des leads ne
    peut pas non plus affecter un conseiller d'un cabinet voisin."""

    lead = make_lead(session, nom="Zeller", conseiller_id=None)
    autre_cabinet = make_cabinet(session, nom="Cabinet Voisin")
    voisin = make_utilisateur(session, cabinet=autre_cabinet, nom="Voisin")
    session.flush()

    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"conseiller_id": str(voisin.id)}
    )
    # Hors périmètre du compte dev mono-cabinet : 404 de visibilité.
    assert reponse.status_code == 404

    # Et la garde CABINET elle-même, en périmètre multi-cabinets
    # (responsable de réseau) : même 409 que pour la personne, la garde est
    # commune.
    from app.auth import utilisateur_courant
    from app.main import app
    from tests.factories import make_reseau

    responsable = make_utilisateur(
        session, cabinet=None, role_global="responsable_reseau", nom="Chef"
    )
    reseau = make_reseau(session, responsable_id=responsable.id)
    cabinet_a = make_cabinet(session, reseau=reseau, nom="Cabinet Lead A")
    cabinet_b = make_cabinet(session, reseau=reseau, nom="Cabinet Lead B")
    lead_reseau = make_lead(
        session, nom="Renaud", cabinet_id=cabinet_a.id, conseiller_id=None
    )
    conseiller_b = make_utilisateur(session, cabinet=cabinet_b, nom="Delaville")
    session.flush()

    app.dependency_overrides[utilisateur_courant] = lambda: responsable
    try:
        reponse = client.patch(
            f"/api/v1/leads/{lead_reseau.id}",
            json={"conseiller_id": str(conseiller_b.id)},
        )
    finally:
        del app.dependency_overrides[utilisateur_courant]
    assert reponse.status_code == 409, reponse.text
    assert reponse.json()["erreur"]["code"] == "conseiller_hors_cabinet"
