"""Une adresse du cabinet n'est jamais l'adresse d'un client. Refus à
l'écriture, mail annulé à l'envoi."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.envoyer_emails import envoyer_emails_dus
from app.models.crm import Personne
from app.models.emails import EmailProgramme
from app.models.organisation import Cabinet, Utilisateur
from app.models.reglementaire import PieceDossier
from app.routers import depot
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from tests.factories import (
    make_fiche_patrimoniale,
    make_lead,
    make_personne,
    make_utilisateur,
    version_lue,
)
from tests.test_envoyer_emails import (
    EnvoyeurQuiPart,
    _compte_google_actif,
    _purger_la_table,
)

ADRESSE_CONTACT = "contact@cabinet-marchand.test"
ADRESSE_RECLAMATIONS = "reclamations@cabinet-marchand.test"


def _piece(session: SessionSql, personne) -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne.id,
        type="autre",
        nom_fichier="piece.pdf",
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10,
        mime="application/pdf",
    )
    session.add(piece)
    session.flush()
    return piece




# --- 3. L'avis plus ancien ----------------------------------------------------


# --- 2. L'adresse du cabinet --------------------------------------------------


def _adresses_du_cabinet_dev(session: SessionSql) -> Cabinet:
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    cabinet.email = ADRESSE_CONTACT
    cabinet.reclamation_email = ADRESSE_RECLAMATIONS
    session.flush()
    return cabinet


def test_creer_un_lead_avec_l_email_d_un_utilisateur_actif(
    client: TestClient, session: SessionSql
) -> None:
    conseiller = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    reponse = client.post(
        "/api/v1/leads",
        json={"nom": "Tessier", "prenom": "Jacques", "email": f"  {conseiller.email.upper()} "},
    )
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "email_adresse_du_cabinet"


def test_creer_un_prospect_avec_l_adresse_du_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    """Même refus à la création d'un prospect (troisième porte d'écriture de
    l'e-mail d'une personne) : rien n'est écrit."""
    _adresses_du_cabinet_dev(session)
    avant = session.scalar(sa.select(sa.func.count()).select_from(Personne))
    reponse = client.post(
        "/api/v1/prospects",
        json={"nom": "Tessier", "prenom": "Jacques", "email": ADRESSE_CONTACT},
    )
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "email_adresse_du_cabinet"
    assert session.scalar(sa.select(sa.func.count()).select_from(Personne)) == avant

def test_l_email_d_un_utilisateur_inactif_n_est_plus_celui_du_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    parti = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV), actif=False)
    reponse = client.post(
        "/api/v1/leads", json={"nom": "Tessier", "prenom": "Jacques", "email": parti.email}
    )
    assert reponse.status_code == 201, reponse.text


def test_modifier_un_lead_avec_l_adresse_de_reclamation(
    client: TestClient, session: SessionSql
) -> None:
    _adresses_du_cabinet_dev(session)
    lead = make_lead(session, nom="Tessier", prenom="Jacques")
    avant = lead.email
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"email": ADRESSE_RECLAMATIONS})
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "email_adresse_du_cabinet"
    session.expire_all()
    assert lead.email == avant


def test_la_fiche_ne_pose_pas_l_adresse_de_contact_du_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    _adresses_du_cabinet_dev(session)
    personne = make_lead(session, nom="Tessier", prenom="Jacques")
    avant = personne.email
    corps = {**version_lue(client, personne.id), "donnees": {"personne1": {"email": ADRESSE_CONTACT}}}
    reponse = client.put(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale", json=corps)
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "email_adresse_du_cabinet"
    session.expire_all()
    assert personne.email == avant


def test_un_bilan_inchange_qui_porte_l_adresse_du_cabinet_s_enregistre(
    client: TestClient, session: SessionSql
) -> None:
    """Stock d'avant : le bilan porte déjà l'adresse du cabinet et la colonne
    est vide. Le conseiller qui retouche un autre champ n'est pas bloqué ; le
    miroir, lui, ne pose pas l'adresse."""
    _adresses_du_cabinet_dev(session)
    personne = make_lead(session, nom="Tessier", prenom="Jacques")
    personne.email = None
    make_fiche_patrimoniale(session, personne, {"personne1": {"email": ADRESSE_CONTACT}})
    corps = {
        **version_lue(client, personne.id),
        "donnees": {"personne1": {"email": ADRESSE_CONTACT, "profession": "Gérant"}},
    }
    reponse = client.put(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale", json=corps)
    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert personne.email is None


def test_le_conjoint_cree_avec_l_adresse_du_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    _adresses_du_cabinet_dev(session)
    personne = make_personne(session, statut="client", nom="Guillot", prenom="Bruno")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/foyer/conjoint",
        json={"nom": "Guillot", "prenom": "Anne", "email": ADRESSE_CONTACT},
    )
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "email_adresse_du_cabinet"


def test_une_relance_vers_l_adresse_du_cabinet_ne_part_pas(
    session: SessionSql, caplog
) -> None:
    _purger_la_table(session)
    _adresses_du_cabinet_dev(session)
    personne = make_personne(session, statut="client", nom="Marchand", prenom="Hervé")
    expediteur = _compte_google_actif(session)
    ligne = EmailProgramme(
        personne_id=personne.id,
        type="relance_signature",
        destinataire="Contact@Cabinet-Marchand.test",
        sujet="Relance",
        corps="Corps",
        envoyer_le=datetime.now(timezone.utc) - timedelta(minutes=5),
        statut="en_attente",
        expediteur_id=expediteur.id,
    )
    session.add(ligne)
    session.flush()

    envoyeur = EnvoyeurQuiPart()
    with caplog.at_level(logging.WARNING):
        bilan = envoyer_emails_dus(session, envoyeur)

    assert ligne.statut == "annule"
    assert envoyeur.envoyes == []
    assert bilan["annules"] == 1 and bilan["envoyes"] == 0
    assert any(
        getattr(r, "evenement", {}).get("type") == "email_vers_adresse_du_cabinet"
        for r in caplog.records
    )


def test_une_relance_vers_le_client_part(session: SessionSql) -> None:
    _purger_la_table(session)
    _adresses_du_cabinet_dev(session)
    personne = make_personne(session, statut="client", nom="Marchand", prenom="Hervé")
    expediteur = _compte_google_actif(session)
    session.add(EmailProgramme(
        personne_id=personne.id, type="relance_signature", destinataire=personne.email,
        sujet="Relance", corps="Corps",
        envoyer_le=datetime.now(timezone.utc) - timedelta(minutes=5),
        statut="en_attente", expediteur_id=expediteur.id,
    ))
    session.flush()
    envoyeur = EnvoyeurQuiPart()
    assert envoyer_emails_dus(session, envoyeur)["envoyes"] == 1


def test_le_portail_refuse_l_adresse_du_cabinet(
    client_anonyme: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le client qui recopie l'adresse de son conseiller lit pourquoi ; rien
    ne s'écrit sur sa fiche."""
    from app.routers.depot import GardeParIp
    from app.services import lien_depot

    monkeypatch.setattr(depot, "garde_ip", GardeParIp())
    _adresses_du_cabinet_dev(session)
    personne = make_personne(session, nom="Tessier", prenom="Jacques")
    avant = personne.email
    _, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    reponse = client_anonyme.post(
        f"/api/v1/depot/{jeton}/formulaire",
        json={"coordonnees": {"email": ADRESSE_CONTACT, "telephone": "0600000000"}},
    )
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["code"] == "email_adresse_du_cabinet"
    session.expire_all()
    assert personne.email == avant
