"""Cloche de notifications."""


from app.models.notification import Notification
from tests.factories import make_cabinet, make_utilisateur


def _notif(session, utilisateur, titre="RC pro", lue_le=None):
    n = Notification(
        utilisateur_id=utilisateur.id,
        type="conformite_cabinet",
        titre=titre,
        corps="corps",
        lien="/mon-cabinet",
        cle=f"c:{titre}:perime",
        lue_le=lue_le,
    )
    session.add(n)
    session.flush()
    return n


def test_notifications_de_l_appelant_seulement(client, session, utilisateur_dev):
    autre = make_utilisateur(session, make_cabinet(session), nom="GIRARD", prenom="Sophie")
    mienne = _notif(session, utilisateur_dev)
    _notif(session, autre, titre="Autre")

    corps = client.get("/api/v1/notifications").json()

    assert [e["id"] for e in corps["elements"]] == [str(mienne.id)]
    assert set(corps["elements"][0]) == {"id", "type", "titre", "corps", "lien", "created_at", "lue_le"}
    assert corps["non_lues"] == 1


def test_marquer_lue(client, session, utilisateur_dev):
    n = _notif(session, utilisateur_dev)
    assert client.get("/api/v1/notifications").json()["non_lues"] == 1

    assert client.post(f"/api/v1/notifications/{n.id}/lue").status_code == 200

    corps = client.get("/api/v1/notifications").json()
    assert corps["non_lues"] == 0
    assert corps["elements"][0]["lue_le"] is not None
    assert client.get("/api/v1/notifications?non_lues=true").json()["elements"] == []


def test_notification_d_un_autre_est_introuvable(client, session):
    autre = make_utilisateur(session, make_cabinet(session), nom="GIRARD", prenom="Sophie")
    n = _notif(session, autre)
    assert client.post(f"/api/v1/notifications/{n.id}/lue").status_code == 404


def test_tout_lu(client, session, utilisateur_dev):
    autre = make_utilisateur(session, make_cabinet(session), nom="GIRARD", prenom="Sophie")
    _notif(session, utilisateur_dev, "A")
    _notif(session, utilisateur_dev, "B")
    chez_autre = _notif(session, autre, "C")

    assert client.post("/api/v1/notifications/tout-lu").status_code == 200

    assert client.get("/api/v1/notifications").json()["non_lues"] == 0
    session.refresh(chez_autre)
    assert chez_autre.lue_le is None


def test_cinquante_plus_recentes(client, session, utilisateur_dev):
    for i in range(55):
        _notif(session, utilisateur_dev, f"T{i}")
    corps = client.get("/api/v1/notifications").json()
    assert len(corps["elements"]) == 50
    assert corps["non_lues"] == 55
