"""La conversion d'un lead en prospect, ouverte depuis la FICHE.

Le bouton « Business » de la fiche d'un lead ouvre le formulaire complet ;
sans conversion, l'enregistrement rendrait 409 `pas_de_pipe` (« Cette
personne n'est ni un prospect ni un client. ») et le seul chemin serait de
passer le statut à « RDV pris » dans la LISTE, puis « Planifier RDV » en
bout de ligne.

Le geste aboutit là où le conseiller le tente. La conversion se fait par la
MÊME porte que la liste - la promotion - et non par un second endpoint qui
divergerait : elle POSE « RDV pris » au lieu de l'exiger.

CE QUE CES TESTS GARDENT : le chemin court (fiche) et le chemin long (liste)
laissent le MÊME état final. Un état parallèle serait pire que le cul-de-sac
qu'on referme - le funnel d'appel compte les `rdv_pris`
(`services/personnes.py`), et un prospect converti resté « nouveau » y
manquerait sans que personne ne le voie.
"""

import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import Opportunite, Personne
from app.services.horloge import aujourdhui_paris
from tests.factories import make_lead

DEMAIN = aujourdhui_paris() + timedelta(days=1)


def _opportunite(session: SessionSql, personne_id: uuid.UUID) -> Opportunite:
    return session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == personne_id)
    ).scalar_one()


def _rendez_vous(session: SessionSql, opportunite_id: uuid.UUID) -> list[RendezVous]:
    return list(
        session.execute(
            sa.select(RendezVous).where(RendezVous.opportunite_id == opportunite_id)
        ).scalars()
    )


def _promouvoir(client: TestClient, personne: Personne, etape: str = "r_moins_1"):
    return client.post(
        f"/api/v1/leads/{personne.id}/promotion",
        json={"date_rdv": DEMAIN.isoformat(), "heure_rdv": "10:00", "etape": etape},
    )


def test_un_lead_nouveau_se_convertit(session: SessionSql, client: TestClient) -> None:
    """Le cas du défaut : la fiche d'un lead qui n'est jamais passé par la
    liste. C'est l'état de tout lead importé qu'on ouvre pour la première
    fois."""
    lead = make_lead(session, statut_lead="nouveau")

    reponse = _promouvoir(client, lead)

    assert reponse.status_code == 200
    session.refresh(lead)
    assert lead.statut == "prospect"
    # POSÉ, plus exigé : la promotion EST la prise de rendez-vous.
    assert lead.statut_lead == "rdv_pris"
    assert lead.statut_lead_depuis is not None
    assert lead.archive is False
    opportunite = _opportunite(session, lead.id)
    assert opportunite.statut == "en_cours"
    assert opportunite.etape == "r_moins_1"
    assert opportunite.date_prochain_rdv == DEMAIN
    assert len(_rendez_vous(session, opportunite.id)) == 1


def test_meme_etat_final_que_le_chemin_de_la_liste(
    session: SessionSql, client: TestClient
) -> None:
    """LA GARDE CENTRALE. Deux leads identiques, deux chemins : la liste
    (statut « RDV pris » puis « Planifier RDV ») et la fiche (promotion
    directe). Tout ce qui distingue leur état final serait une divergence
    invisible, celle qui se paye trois écrans plus loin."""
    par_la_liste = make_lead(
        session, statut_lead="nouveau", nom="Lambert", prenom="Pascal"
    )
    par_la_fiche = make_lead(session, statut_lead="nouveau", nom="Renaud", prenom="Jacques")

    # Chemin de la liste : le select de statut, puis le bouton de bout de
    # ligne (`LeadStatusSelect` puis `PlanifierRDVModal`).
    assert client.patch(
        f"/api/v1/leads/{par_la_liste.id}", json={"statut_lead": "rdv_pris"}
    ).status_code == 200
    assert _promouvoir(client, par_la_liste).status_code == 200
    # Chemin de la fiche : un seul appel.
    assert _promouvoir(client, par_la_fiche).status_code == 200

    session.refresh(par_la_liste)
    session.refresh(par_la_fiche)
    champs = ("statut", "statut_lead", "archive", "date_relance")
    for champ in champs:
        assert getattr(par_la_liste, champ) == getattr(par_la_fiche, champ), champ
    assert par_la_liste.statut_lead_depuis is not None
    assert par_la_fiche.statut_lead_depuis is not None

    gauche = _opportunite(session, par_la_liste.id)
    droite = _opportunite(session, par_la_fiche.id)
    for champ in ("statut", "etape", "date_prochain_rdv", "heure_prochain_rdv"):
        assert getattr(gauche, champ) == getattr(droite, champ), champ
    rdv_gauche = _rendez_vous(session, gauche.id)
    rdv_droite = _rendez_vous(session, droite.id)
    assert len(rdv_gauche) == len(rdv_droite) == 1
    for champ in ("type", "statut", "date_prevue", "heure_prevue"):
        assert getattr(rdv_gauche[0], champ) == getattr(rdv_droite[0], champ), champ


def test_la_conversion_purge_la_relance_du_lead_a_rappeler(
    session: SessionSql, client: TestClient
) -> None:
    """Quitter « à rappeler » purge la relance : sans ça la file « À
    rappeler aujourd'hui » garderait un faux positif à vie. La conversion par
    la fiche saute le PATCH qui le faisait, elle doit donc le faire."""
    lead = make_lead(session, statut_lead="a_rappeler")
    assert client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"statut_lead": "a_rappeler", "date_relance": DEMAIN.isoformat()},
    ).status_code == 200
    session.refresh(lead)
    assert lead.date_relance is not None

    assert _promouvoir(client, lead).status_code == 200

    session.refresh(lead)
    assert lead.statut_lead == "rdv_pris"
    assert lead.date_relance is None


def test_le_refus_subsiste_sur_une_personne_deja_convertie(
    session: SessionSql, client: TestClient
) -> None:
    """Le seul refus qui reste à ce geste, et il doit rester : deux
    conversions concurrentes n'ouvrent pas deux opportunités."""
    lead = make_lead(session, statut_lead="nouveau")
    assert _promouvoir(client, lead).status_code == 200

    seconde = _promouvoir(client, lead)

    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "deja_prospect"
    assert (
        session.execute(
            sa.select(sa.func.count())
            .select_from(Opportunite)
            .where(Opportunite.personne_id == lead.id)
        ).scalar_one()
        == 1
    )


def test_un_lead_archive_se_convertit_desarchive(
    session: SessionSql, client: TestClient
) -> None:
    """Un lead classé « pas intéressé » est archivé. Le conseiller qui
    rouvre sa fiche et lui saisit un business dit qu'il l'a rappelé : la
    conversion le désarchive, comme elle le fait déjà d'un lead archivé resté
    `rdv_pris`. Sinon il entrerait archivé dans le pipe, donc invisible."""
    lead = make_lead(session, statut_lead="pas_interesse", archive=True)

    assert _promouvoir(client, lead).status_code == 200

    session.refresh(lead)
    assert lead.statut == "prospect"
    assert lead.archive is False
    assert lead.statut_lead == "rdv_pris"
