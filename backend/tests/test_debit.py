"""Débit par compte des routes authentifiées.

`app/admission.py` borne les requêtes EN COURS, pas leur nombre : un script
ou un compte volé tiendrait les dix places et affamerait tous les cabinets.
Le débit compte, par compte et sur 60 s glissantes, lectures et écritures à
part (seuils : 1 500 et 300).
"""

from app import debit
from app.models.organisation import Cabinet
from tests.socle import ID_CABINET_DEV
from tests.conftest import signer_jeton
from tests.factories import make_utilisateur

LECTURE = "/api/v1/moi"
# Une écriture au corps vide : 422, mais le débit passe AVANT la validation
# du corps (dépendance du routeur), elle compte donc comme toute écriture.
ECRITURE = "/api/v1/leads"


def test_la_1501e_lecture_de_la_minute_est_refusee_un_autre_compte_passe(
    client, session
):
    for _ in range(debit.MAX_LECTURES_PAR_COMPTE):
        assert client.get(LECTURE).status_code == 200
    refus = client.get(LECTURE)
    assert refus.status_code == 429
    corps = refus.json()["erreur"]
    assert corps["code"] == "trop_de_requetes"
    assert 1 <= corps["details"]["reessayer_dans_secondes"] <= 61
    assert refus.headers["Retry-After"] == str(corps["details"]["reessayer_dans_secondes"])

    autre = make_utilisateur(
        session, session.get(Cabinet, ID_CABINET_DEV), nom="CHARPENTIER", prenom="Joseph"
    )
    session.flush()
    entetes = {"Authorization": f"Bearer {signer_jeton(sub=autre.id)}"}
    assert client.get(LECTURE, headers=entetes).status_code == 200


def test_la_301e_ecriture_est_refusee_les_lectures_passent_encore(client):
    for _ in range(debit.MAX_ECRITURES_PAR_COMPTE):
        assert client.post(ECRITURE, json={}).status_code == 422
    assert client.post(ECRITURE, json={}).status_code == 429
    # Deux fenêtres : un écran qui s'ouvre ne paie pas les écritures d'un import.
    assert client.get(LECTURE).status_code == 200


def test_la_fenetre_glisse(client, monkeypatch):
    horloge = [1000.0]
    monkeypatch.setattr(debit, "_maintenant", lambda: horloge[0])
    monkeypatch.setattr(debit, "MAX_ECRITURES_PAR_COMPTE", 2)
    assert client.post(ECRITURE, json={}).status_code == 422
    horloge[0] += 30
    assert client.post(ECRITURE, json={}).status_code == 422
    refus = client.post(ECRITURE, json={})
    assert refus.status_code == 429
    # La plus ancienne sort de la fenêtre dans 30 s.
    assert refus.headers["Retry-After"] == "31"
    horloge[0] += 31
    assert client.post(ECRITURE, json={}).status_code == 422


def test_un_evenement_par_fenetre(client, monkeypatch):
    evenements: list[dict] = []
    monkeypatch.setattr(
        debit, "journaliser_evenement", lambda type_, **champs: evenements.append(champs)
    )
    monkeypatch.setattr(debit, "MAX_ECRITURES_PAR_COMPTE", 1)
    client.post(ECRITURE, json={})
    for _ in range(5):
        assert client.post(ECRITURE, json={}).status_code == 429
    assert len(evenements) == 1
    assert evenements[0]["famille"] == "ecriture"


def test_le_balayage_retire_les_fenetres_vides(monkeypatch):
    horloge = [0.0]
    monkeypatch.setattr(debit, "_maintenant", lambda: horloge[0])
    for i in range(debit.SEUIL_BALAYAGE + 1):
        debit._compter(f"compte:{i}", 10)
    horloge[0] += 61
    debit._compter("compte:neuf", 10)
    assert list(debit._fenetres) == ["compte:neuf"]


def test_les_routes_publiques_ne_sont_pas_comptees(client_anonyme, monkeypatch):
    """Le portail de dépôt a son propre débit ; `/health` n'est pas
    une route authentifiée."""
    monkeypatch.setattr(debit, "MAX_LECTURES_PAR_COMPTE", 1)
    for _ in range(3):
        assert client_anonyme.get("/health").status_code == 200
    assert debit._fenetres == {}
