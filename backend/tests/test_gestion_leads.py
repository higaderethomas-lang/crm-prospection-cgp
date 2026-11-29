"""Gestion des leads et règles de phoning (migration 0216) :
pot commun, attribution, clôture du mois, reprise depuis le pot, opposition
par empreinte, information RGPD, purge."""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Cabinet
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services import pot_commun
from app.services.appels_lead import _ajouter_mois
from app.services.horloge import aujourdhui_paris
from tests.conftest import signer_jeton
from tests.factories import (
    make_lead,
    make_prospect_avec_opportunite,
    make_utilisateur,
)

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")

DANS_DIX_JOURS = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
DANS_CINQ_MOIS = (datetime.now(timezone.utc) + timedelta(days=150)).isoformat()


def _conseiller(session: SessionSql, prenom: str = "Pascal", nom: str = "LAMBERT"):
    return make_utilisateur(
        session, cabinet=session.get(Cabinet, ID_CABINET_DEV), prenom=prenom, nom=nom
    )


def _entetes(utilisateur) -> dict:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


def _ids(client: TestClient, vue: str) -> set[str]:
    reponse = client.get("/api/v1/leads", params={"vue": vue, "par_page": 100})
    assert reponse.status_code == 200, reponse.text
    return {e["id"] for e in reponse.json()["elements"]}


# --- Vues ---------------------------------------------------------------------


def test_vues_mes_leads_pot_commun_attribues(client: TestClient, session: SessionSql) -> None:
    autre = _conseiller(session)
    a_moi = make_lead(session)
    au_pot = make_lead(session, conseiller_id=None)
    a_lui = make_lead(session, conseiller_id=autre.id)
    assert _ids(client, "mes_leads") == {str(a_moi.id)}
    assert _ids(client, "pot_commun") == {str(au_pot.id)}
    assert _ids(client, "attribues") == {str(a_moi.id), str(a_lui.id)}


# --- Attribution ----------------------------------------------------------------


# --- Clôture du mois -------------------------------------------------------------


def test_trois_mois_sans_action_part_au_pot(session: SessionSql) -> None:
    jour = aujourdhui_paris()
    oublie = make_lead(session, statut_lead="a_rappeler")
    oublie.date_relance = jour + timedelta(days=5)
    oublie.statut_lead_depuis = datetime.now(timezone.utc) - timedelta(days=100)
    session.flush()
    assert pot_commun.appliquer_regle_des_trois_mois(session, [ID_CABINET_DEV], jour) == 1
    session.refresh(oublie)
    assert oublie.conseiller_id is None


# --- Reprise depuis le pot ----------------------------------------------------------


def _appeler(client, lead, **corps):
    reponse = client.post(f"/api/v1/leads/{lead.id}/appels", json=corps)
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def test_rdv_depuis_le_pot_entre_au_portefeuille(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, conseiller_id=None)
    corps = _appeler(client, lead, resultat="rdv", date_prevue=DANS_DIX_JOURS)
    assert corps["conseiller_id"] == str(ID_UTILISATEUR_DEV)


def test_relance_proche_depuis_le_pot_entre_au_portefeuille(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, conseiller_id=None)
    corps = _appeler(
        client, lead, resultat="a_relancer", date_prevue=DANS_DIX_JOURS, commentaire="Rappeler"
    )
    assert corps["conseiller_id"] == str(ID_UTILISATEUR_DEV)


def test_relance_lointaine_reste_au_pot(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, conseiller_id=None)
    corps = _appeler(
        client, lead, resultat="a_relancer", date_prevue=DANS_CINQ_MOIS, commentaire="Plus tard"
    )
    assert corps["conseiller_id"] is None


def test_injoignable_reste_au_pot(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, conseiller_id=None)
    assert _appeler(client, lead, resultat="pas_de_reponse")["conseiller_id"] is None


# --- RGPD ---------------------------------------------------------------------------


def test_information_rgpd_datee_au_premier_oui(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    corps = _appeler(client, lead, resultat="rdv", date_prevue=DANS_DIX_JOURS, info_donnee=True)
    assert corps["info_donnee_le"] is not None


def test_information_rgpd_non_cochee(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    assert _appeler(client, lead, resultat="pas_de_reponse", info_donnee=True)["info_donnee_le"] is None


def test_opposition_bloque_le_numero_partout(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, telephone="06 11 22 33 44")
    _appeler(client, lead, resultat="opposition")
    assert pot_commun.numero_en_opposition(session, "+33 6 11 22 33 44")

    creation = client.post("/api/v1/leads", json={"nom": "Tessier", "telephone": "+33611223344"})
    assert creation.status_code == 409
    assert creation.json()["erreur"]["code"] == "numero_en_opposition"

    autre = make_lead(session, telephone="07 00 00 00 01")
    patch = client.patch(f"/api/v1/leads/{autre.id}", json={"telephone": "0611223344"})
    assert patch.status_code == 409

    # Un numéro opposé dont le lead n'existe plus (purgé) : seule l'empreinte
    # l'arrête, pas la détection de doublons.
    pot_commun.enregistrer_opposition(session, "06 99 88 77 66")
    import_ = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [
                {"nom": "Tessier", "telephone": "06.99.88.77.66"},
                {"nom": "Guillot", "telephone": "06 55 44 33 22"},
            ],
        },
    )
    assert import_.status_code == 201, import_.text
    assert import_.json()["nb_importes"] == 1
    assert import_.json()["nb_oppositions_ecartees"] == 1


def test_rgpd_par_defaut_a_la_creation(client: TestClient, session: SessionSql) -> None:
    corps = client.post("/api/v1/leads", json={"nom": "Bertin", "telephone": "06 98 76 54 32"}).json()
    jour = aujourdhui_paris()
    assert corps["base_legale"] == pot_commun.BASE_LEGALE_PAR_DEFAUT
    assert corps["date_collecte"] == jour.isoformat()
    assert corps["date_purge"] == _ajouter_mois(jour, 36).isoformat()


def test_normalisation_du_numero() -> None:
    attendu = pot_commun.empreinte_telephone("06 12 34 56 78")
    for forme in ("+33 6 12 34 56 78", "0033612345678", "06.12.34.56.78", "33612345678"):
        assert pot_commun.empreinte_telephone(forme) == attendu
    assert pot_commun.empreinte_telephone(None) is None
    assert pot_commun.empreinte_telephone("  ") is None


def test_purge_des_leads_echus(session: SessionSql) -> None:
    jour = aujourdhui_paris()
    echu = make_lead(session, nom="Sorel", prenom="Gilles")
    echu.date_purge = jour - timedelta(days=1)
    vivant = make_lead(session, nom="Dumas")
    vivant.date_purge = jour + timedelta(days=30)
    prospect, _ = make_prospect_avec_opportunite(session)
    prospect.date_purge = jour - timedelta(days=1)
    session.flush()

    assert pot_commun.purger_leads_echus(session, jour) == 1
    for p in (echu, vivant, prospect):
        session.refresh(p)
    assert echu.nom == pot_commun.LIBELLE_DONNEES_PURGEES
    assert echu.prenom is None and echu.telephone is None and echu.email is None
    assert echu.archive is True
    assert vivant.nom == "DUMAS"
    assert prospect.nom != pot_commun.LIBELLE_DONNEES_PURGEES
    # Une seconde passe ne retouche rien.
    assert pot_commun.purger_leads_echus(session, jour) == 0


def test_rgpd_par_defaut_ne_remplace_rien() -> None:
    p = Personne(base_legale="Consentement", date_collecte=date(2025, 1, 31))
    pot_commun.poser_rgpd_par_defaut(p, date(2026, 11, 20))
    assert p.base_legale == "Consentement"
    assert p.date_purge == date(2028, 1, 31)


# --- Gardes de rôle et de reprise -----------------------------------------------


def test_une_assistante_ne_reprend_pas_un_lead_du_pot(
    client: TestClient, session: SessionSql
) -> None:
    assistante = make_utilisateur(
        session, cabinet=session.get(Cabinet, ID_CABINET_DEV), role="assistante",
        prenom="Ivan", nom="CARON",
    )
    lead = make_lead(session, conseiller_id=None)
    reponse = client.post(
        f"/api/v1/leads/{lead.id}/appels",
        json={"resultat": "rdv", "date_prevue": DANS_DIX_JOURS},
        headers=_entetes(assistante),
    )
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["conseiller_id"] is None


def test_opposition_par_la_fiche_garde_l_empreinte(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, telephone="06 44 33 22 11")
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"statut_lead": "opposition"})
    assert reponse.status_code == 200, reponse.text
    assert pot_commun.numero_en_opposition(session, "0644332211")


def test_annuler_une_opposition_libere_le_numero(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, telephone="06 12 12 12 12")
    _appeler(client, lead, resultat="opposition")
    assert pot_commun.numero_en_opposition(session, "06 12 12 12 12")
    assert client.delete(f"/api/v1/leads/{lead.id}/appels/dernier").status_code == 200
    assert not pot_commun.numero_en_opposition(session, "06 12 12 12 12")


def test_la_purge_efface_aussi_adresse_et_commentaires(session: SessionSql) -> None:
    from app.models.activite import AppelLead
    from tests.factories import make_appel_lead

    jour = aujourdhui_paris()
    lead = make_lead(session, nom="Picard")
    lead.ville = "Nantes"
    lead.notes_objectifs = "Parle de sa fille"
    lead.date_purge = jour
    appel = make_appel_lead(session, lead, "a_relancer", commentaire="Cyril rappelle lundi")
    session.flush()
    assert pot_commun.purger_leads_echus(session, jour) == 1
    session.refresh(lead)
    session.refresh(appel)
    assert lead.ville is None and lead.notes_objectifs is None
    assert session.get(AppelLead, appel.id).commentaire is None
