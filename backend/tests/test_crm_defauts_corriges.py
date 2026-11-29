"""Défauts corrigés du CRM, côté serveur : un test par défaut."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.organisation import Cabinet
from app.routers import leads as routeur_leads
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.conftest import signer_jeton
from tests.factories import (
    make_cabinet,
    make_lead,
    make_prospect_avec_opportunite,
    make_utilisateur,
)


def test_rdv_futur_ne_peut_pas_etre_manque(
    client: TestClient, session: SessionSql
) -> None:
    demain = aujourdhui_paris() + timedelta(days=1)
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=demain
    )
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="bilan_patrimonial",
        date_prevue=demain,
        statut="planifie",
    )
    session.add(rdv)
    session.flush()

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show", json={"motif": "sans_nouvelle"}
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "rdv_a_venir"
    session.expire_all()
    assert rdv.statut == "planifie"
    assert opportunite.date_prochain_rdv == demain


def test_lead_manuel_sans_moyen_de_contact_refuse(client: TestClient) -> None:
    reponse = client.post("/api/v1/leads", json={"nom": "Guillot", "prenom": "Bruno"})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    # Un email suffit, comme à l'import.
    reponse = client.post(
        "/api/v1/leads", json={"nom": "Favre", "email": "e.favre@exemple.fr"}
    )
    assert reponse.status_code == 201


def test_telephone_saisi_controle(client: TestClient, session: SessionSql) -> None:
    for valeur in ("abc", "12", "06 12 ab 56 78"):
        reponse = client.post("/api/v1/leads", json={"nom": "Favre", "telephone": valeur})
        assert reponse.status_code == 422, valeur
        assert "telephone" in reponse.json()["erreur"]["details"], valeur
    for valeur in ("06 12 34 56 78", "+33 6 12 34 56 78", "(0)6.12.34.56.78"):
        reponse = client.post("/api/v1/leads", json={"nom": "Favre", "telephone": valeur})
        assert reponse.status_code == 201, valeur
    lead = make_lead(session, nom="Favre")
    assert (
        client.patch(f"/api/v1/leads/{lead.id}", json={"telephone": "abc"}).status_code
        == 422
    )
    # Le blanc efface, il ne se refuse pas.
    assert (
        client.patch(f"/api/v1/leads/{lead.id}", json={"telephone": "  "}).json()[
            "telephone"
        ]
        is None
    )
    reponse = client.post(
        "/api/v1/prospects",
        json={"nom": "Favre", "prenom": "Emile", "telephone": "abc"},
    )
    assert reponse.status_code == 422


def test_un_numero_importe_inchange_ne_bloque_pas_l_enregistrement(
    client: TestClient, session: SessionSql
) -> None:
    """L'import ne contrôle pas le téléphone, et le tiroir renvoie tous ses
    champs : contrôler la valeur INCHANGÉE rendait le lead inenregistrable."""
    lead = make_lead(session, nom="Favre", telephone="0612345678, 0712345678")
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"telephone": "0612345678, 0712345678", "titre_poste": "Dir"},
    )
    assert reponse.status_code == 200, reponse.text


def test_relance_passee_refusee_seulement_quand_elle_change(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="a_rappeler")
    hier = (aujourdhui_paris() - timedelta(days=1)).isoformat()
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"date_relance": hier})
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "date_passee"
    # Le jour même reste permis.
    aujourd_hui = aujourdhui_paris().isoformat()
    assert (
        client.patch(f"/api/v1/leads/{lead.id}", json={"date_relance": aujourd_hui})
        .status_code
        == 200
    )
    # Une relance déjà échue en base se réenregistre telle quelle.
    lead.date_relance = aujourdhui_paris() - timedelta(days=3)
    session.flush()
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"date_relance": lead.date_relance.isoformat(), "titre_poste": "Dir"},
    )
    assert reponse.status_code == 200


def test_memes_champs_de_recherche_sur_leads_et_prospects(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, nom="Favre", telephone="06 55 55 55 59")
    prospect, _ = make_prospect_avec_opportunite(session, nom="Tellier")
    prospect.telephone = "06 77 77 77 71"
    session.flush()

    trouves = client.get("/api/v1/leads", params={"recherche": lead.email}).json()
    assert [e["id"] for e in trouves["elements"]] == [str(lead.id)]
    trouves = client.get(
        "/api/v1/prospects", params={"recherche": "06 77 77 77 71"}
    ).json()
    assert str(prospect.id) in [e["id"] for e in trouves["elements"]]


def test_nom_efface_message_propre(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"nom": ""})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["message"] == "Le nom ne peut pas être effacé."


def test_moi_dit_si_l_utilisateur_est_borne_a_son_portefeuille(
    client: TestClient, session: SessionSql
) -> None:
    assert client.get("/api/v1/moi").json()["borne_au_portefeuille"] is False
    conseillere = make_utilisateur(session, cabinet=make_cabinet(session))
    reponse = client.get(
        "/api/v1/moi",
        headers={"Authorization": f"Bearer {signer_jeton(sub=conseillere.id)}"},
    )
    assert reponse.json()["borne_au_portefeuille"] is True


def test_referentiel_conseillers_sans_assistante(
    client: TestClient, session: SessionSql
) -> None:
    cabinet_dev = session.get(Cabinet, ID_CABINET_DEV)
    make_utilisateur(session, cabinet=cabinet_dev, role="assistante", nom="Assistante")
    make_utilisateur(
        session, cabinet=cabinet_dev, role="responsable_conformite", nom="Conformite"
    )
    make_utilisateur(session, cabinet=cabinet_dev, role="titulaire", nom="Titulaire")
    make_utilisateur(session, cabinet=cabinet_dev, nom="Conseiller")
    noms = {e["nom"] for e in client.get("/api/v1/referentiel/conseillers").json()["elements"]}
    assert {"Titulaire", "Conseiller"} <= noms
    assert not {"Assistante", "Conformite"} & noms


def test_photos_de_l_import_bornees_dans_le_temps(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Passé le budget, les photos suivantes ne sont plus demandées et la
    ligne entre sans (le cas « échec de téléchargement » de l'import)."""
    appels: list[str] = []

    def lent(personne_id, url_source):
        appels.append(url_source)
        return f"/api/v1/personnes/{personne_id}/photo"

    horloge = iter([0.0, 1.0, 31.0, 32.0])
    monkeypatch.setattr(routeur_leads, "telecharger_et_enregistrer", lent)
    monkeypatch.setattr(routeur_leads, "monotonic", lambda: next(horloge))
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [
                {"nom": f"Photo {i}", "telephone": f"06 55 55 55 6{i}",
                 "photo_url": f"https://media.licdn.com/{i}.jpg"}
                for i in range(3)
            ],
        },
    )
    assert reponse.status_code == 201
    assert reponse.json()["nb_importes"] == 3
    assert appels == ["https://media.licdn.com/0.jpg"]
