"""Période de « CRM & prospection » : les listes
Leads, Prospects et Pipe suivent la période choisie à l'écran.

- Leads : date d'arrivée du lead (`created_at`, comme la tuile du haut).
- Prospects et Pipe : entrée dans le pipe (création de l'opportunité), pas
  la création de la fiche, souvent un lead bien plus ancien.
- Sans borne (« Tout ») : rien n'est filtré, la vue d'avant.

Chaque test isole sa population par un conseiller dédié : les comptes ne
dépendent pas de la base partagée."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet
from tests.socle import ID_CABINET_DEV
from tests.factories import (
    make_lead,
    make_personne,
    make_prospect_avec_opportunite,
    make_utilisateur,
)

AOUT = "date_debut=2026-08-01&date_fin=2026-08-31"
JUILLET_ = datetime(2026, 7, 15, 10, 0, tzinfo=timezone.utc)
AOUT_ = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)


def _conseiller(session: SessionSql):
    return make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))


def test_leads_filtres_par_date_d_arrivee(client: TestClient, session: SessionSql) -> None:
    conseiller = _conseiller(session)
    ancien = make_lead(session, conseiller_id=conseiller.id, created_at=JUILLET_)
    recent = make_lead(session, conseiller_id=conseiller.id, created_at=AOUT_)

    base = f"/api/v1/leads?conseiller_id={conseiller.id}"
    tous = {e["id"] for e in client.get(base).json()["elements"]}
    assert tous == {str(ancien.id), str(recent.id)}

    corps = client.get(f"{base}&{AOUT}").json()
    assert corps["total"] == 1
    assert [e["id"] for e in corps["elements"]] == [str(recent.id)]


def test_prospects_filtres_par_entree_dans_le_pipe(
    client: TestClient, session: SessionSql
) -> None:
    """Fiche créée en juillet (le lead), dossier ouvert en août : le prospect
    est un prospect d'août."""
    conseiller = _conseiller(session)
    entre_en_aout, opp_aout = make_prospect_avec_opportunite(
        session, conseiller_id=conseiller.id
    )
    entre_en_aout.created_at = JUILLET_
    opp_aout.created_at = AOUT_
    entre_en_juillet, opp_juillet = make_prospect_avec_opportunite(
        session, conseiller_id=conseiller.id
    )
    entre_en_juillet.created_at = AOUT_
    opp_juillet.created_at = JUILLET_
    session.flush()

    base = f"/api/v1/prospects?conseiller_id={conseiller.id}"
    corps = client.get(f"{base}&{AOUT}").json()
    assert [e["id"] for e in corps["elements"]] == [str(entre_en_aout.id)]
    assert corps["total"] == 1


def test_prospects_perdu_lu_par_l_entree_de_sa_derniere_sortie(
    client: TestClient, session: SessionSql
) -> None:
    """Un perdu n'a plus d'opportunité `en_cours` : la période lit l'entrée
    de la dernière opportunité sortie, celle que la liste expose."""
    conseiller = _conseiller(session)
    perdu, opp = make_prospect_avec_opportunite(
        session, conseiller_id=conseiller.id, statut_opportunite="perdue"
    )
    opp.created_at = AOUT_
    session.flush()

    base = f"/api/v1/prospects?conseiller_id={conseiller.id}&perdus=true"
    assert [e["id"] for e in client.get(f"{base}&{AOUT}").json()["elements"]] == [
        str(perdu.id)
    ]
    juillet = "date_debut=2026-07-01&date_fin=2026-07-31"
    assert client.get(f"{base}&{juillet}").json()["total"] == 0


def test_prospects_hors_pipe_garde_par_tout_ecarte_par_une_periode(
    client: TestClient, session: SessionSql
) -> None:
    """Jamais entré dans le pipe : pas de date d'entrée. « Tout » le montre,
    une période choisie l'écarte."""
    conseiller = _conseiller(session)
    jamais = make_personne(session, conseiller_id=conseiller.id)

    base = f"/api/v1/prospects?conseiller_id={conseiller.id}&hors_pipe=true"
    assert [e["id"] for e in client.get(base).json()["elements"]] == [str(jamais.id)]
    assert client.get(f"{base}&{AOUT}").json()["total"] == 0

