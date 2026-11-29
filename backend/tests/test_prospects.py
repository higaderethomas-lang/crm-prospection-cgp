"""Tests des écrans Prospects et Pipe."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import Opportunite, Personne
from app.models.emails import EmailProgramme
from app.models.organisation import Utilisateur
from tests.socle import ID_CABINET_DEV, ID_RESEAU_DEV, ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_cabinet,
    make_conformite_cochee,
    make_fiche_patrimoniale,
    make_lead,
    make_prospect_avec_opportunite,
    make_utilisateur,
)
import pytest

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")

CHAMPS_ELEMENT = {
    # Type de personne : « physique » ou « morale ». L'écran dit SOCIÉTÉ à la
    # place d'un prénom absent, et marque la ligne d'un symbole d'entreprise.
    "nature",
    "statut",
    "id",
    "civilite",
    "nom",
    "prenom",
    "telephone",
    "email",
    "conseiller_id",
    "conseiller_nom",
    "etape",
    "date_prochain_rdv",
    "heure_prochain_rdv",
    "opportunite_id",
    # Le business potentiel saisi, agrégé (quatre montants).
    "potentiel",
    "statut_opportunite",
    "profil",
    "photo_url",
    "rdv_manque",
    "issue_perte",
    "commentaire_perte",
    "date_relance",
    "derogation_conformite",
    "peut_ecrire",
    # Le foyer est nommé comme sur la fiche.
    "membres_foyer",
    "created_at",
    "updated_at",
}
DEMAIN = aujourdhui_paris() + timedelta(days=1)
HIER = aujourdhui_paris() - timedelta(days=1)
# Le rendez-vous qu'on marque manqué : atteint, donc du jour au plus tard
# (un rendez-vous futur est refusé en `rdv_a_venir`).
AUJOURDHUI = aujourdhui_paris()


def _rendez_vous(session: SessionSql, opportunite_id: uuid.UUID) -> list[RendezVous]:
    return list(
        session.execute(
            sa.select(RendezVous).where(RendezVous.opportunite_id == opportunite_id)
        ).scalars()
    )


# --- 5.1 liste ---------------------------------------------------------------


def test_liste_sert_les_objectifs_du_bilan(
    session: SessionSql, client: TestClient
) -> None:
    """`objectifs` se pose au BILAN et non sur la colonne `personne.objectifs` :
    la colonne n'a jamais été écrite par un écran, elle est un vestige. Détail du chemin :
    `tests/test_profil_objectifs_source.py`."""
    personne, _ = make_prospect_avec_opportunite(session)
    session.flush()
    make_fiche_patrimoniale(
        session,
        personne,
        {"objectifs": ["Préparation retraite", "Transmission"]},
    )

    profil = client.get("/api/v1/prospects").json()["elements"][0]["profil"]
    assert profil == {"objectifs": ["Préparation retraite", "Transmission"]}


def test_liste_profil_vide_par_defaut(
    session: SessionSql, client: TestClient
) -> None:
    make_prospect_avec_opportunite(session)
    profil = client.get("/api/v1/prospects").json()["elements"][0]["profil"]
    assert profil == {"objectifs": []}


def test_liste_forme_element(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=date(2026, 8, 21)
    )

    reponse = client.get("/api/v1/prospects")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["total"] == 1
    assert corps["page"] == 1
    assert corps["par_page"] == 25
    element = corps["elements"][0]
    assert set(element) == CHAMPS_ELEMENT
    assert element["id"] == str(personne.id)
    assert element["nom"] == "CHEVALIER"
    assert element["prenom"] == "Anne"
    assert element["conseiller_id"] == str(ID_UTILISATEUR_DEV)
    assert element["conseiller_nom"] == "Compte DÉVELOPPEMENT"
    assert element["etape"] == "r1"
    assert element["date_prochain_rdv"] == "2026-08-21"
    assert element["opportunite_id"] == str(opportunite.id)
    # ISO 8601 UTC suffixé Z, jamais un décalage numérique.
    assert element["created_at"].endswith("Z")
    assert element["updated_at"].endswith("Z")


def test_liste_inclut_les_perdus_sans_etape(
    session: SessionSql, client: TestClient
) -> None:
    make_prospect_avec_opportunite(session, nom="Perdu", statut_opportunite="perdue")
    elements = client.get("/api/v1/prospects").json()["elements"]
    assert len(elements) == 1
    assert elements[0]["etape"] is None
    assert elements[0]["opportunite_id"] is None
    assert elements[0]["date_prochain_rdv"] is None


def test_liste_exclut_leads_et_clients(session: SessionSql, client: TestClient) -> None:
    make_lead(session)
    personne, _ = make_prospect_avec_opportunite(session, nom="Client")
    personne.statut = "client"
    session.flush()
    assert client.get("/api/v1/prospects").json()["total"] == 0


def test_liste_perimetre(session: SessionSql, client: TestClient) -> None:
    autre = make_cabinet(session)
    make_prospect_avec_opportunite(session, cabinet_id=autre.id, nom="Invisible")
    make_prospect_avec_opportunite(session, nom="Visible")
    noms = [e["nom"] for e in client.get("/api/v1/prospects").json()["elements"]]
    assert noms == ["VISIBLE"]


def test_liste_filtre_etape(session: SessionSql, client: TestClient) -> None:
    make_prospect_avec_opportunite(session, etape="r0", nom="Zero")
    make_prospect_avec_opportunite(session, etape="r1", nom="Un")
    elements = client.get("/api/v1/prospects?etape=r1").json()["elements"]
    assert [e["nom"] for e in elements] == ["UN"]
    assert client.get("/api/v1/prospects?etape=pas_une_etape").status_code == 400


def test_liste_recherche(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, nom="Chevalier", prenom="Anne")
    personne.email = "a.chevalier@exemple.com"
    session.flush()
    make_prospect_avec_opportunite(session, nom="Durand", prenom="Luc")
    for motif in ("cheval", "ANNE", "a.chevalier@exemple.com"):
        elements = client.get(f"/api/v1/prospects?recherche={motif}").json()["elements"]
        assert [e["nom"] for e in elements] == ["CHEVALIER"], motif


def test_liste_filtres_equipe(session: SessionSql, client: TestClient) -> None:
    autre_conseiller = make_utilisateur(session)
    make_prospect_avec_opportunite(session, nom="Sien", conseiller_id=autre_conseiller.id)
    make_prospect_avec_opportunite(session, nom="Mien")
    assert client.get("/api/v1/prospects").json()["total"] == 2
    elements = client.get(
        f"/api/v1/prospects?conseiller_id={autre_conseiller.id}"
    ).json()["elements"]
    assert [e["nom"] for e in elements] == ["SIEN"]
    assert client.get(f"/api/v1/prospects?cabinet_id={ID_CABINET_DEV}").json()["total"] == 2
    assert client.get(f"/api/v1/prospects?reseau_id={ID_RESEAU_DEV}").json()["total"] == 2
    # Réseau inconnu ou hors périmètre : 404.
    assert client.get(f"/api/v1/prospects?reseau_id={uuid.uuid4()}").status_code == 404


def test_liste_tri_defaut_dernier_ajout_et_pagination(
    session: SessionSql, client: TestClient
) -> None:
    """Le défaut est le DERNIER AJOUT : une fiche qu'on vient de créer doit
    apparaître en premier, pas au milieu de la page. L'alphabet rangeait la fiche neuve à
    sa lettre, donc n'importe
    où, et sur une liste paginée souvent hors de la première page.

    Les `created_at` sont posés à la main : `server_default=now()` est
    l'horodatage de TRANSACTION, et les trois lignes d'un même test le
    partageraient.
    """
    for nom, jour in (("Lambert", 10), ("Guillot", 11), ("Boyer", 12)):
        personne, _ = make_prospect_avec_opportunite(session, nom=nom)
        personne.created_at = datetime(2026, 8, jour, 9, 0, tzinfo=timezone.utc)
    session.flush()

    corps = client.get("/api/v1/prospects?par_page=2").json()
    assert corps["total"] == 3
    assert [e["nom"] for e in corps["elements"]] == ["BOYER", "GUILLOT"]
    page2 = client.get("/api/v1/prospects?par_page=2&page=2").json()
    assert [e["nom"] for e in page2["elements"]] == ["LAMBERT"]


def test_liste_le_tri_par_nom_reste_a_un_clic(
    session: SessionSql, client: TestClient
) -> None:
    """Changer le défaut ne retire rien : l'alphabet reste accessible, et
    c'est ce qui rend le changement sans perte. `SortableHead` efface le tri
    au troisième clic, ce qui redonne le dernier ajout."""
    for nom, jour in (("Lambert", 10), ("Guillot", 11), ("Boyer", 12)):
        personne, _ = make_prospect_avec_opportunite(session, nom=nom)
        personne.created_at = datetime(2026, 8, jour, 9, 0, tzinfo=timezone.utc)
    session.flush()

    par_nom = client.get("/api/v1/prospects?tri=nom&ordre=asc").json()["elements"]
    assert [e["nom"] for e in par_nom] == ["BOYER", "GUILLOT", "LAMBERT"]
    ancien = client.get("/api/v1/prospects?tri=created_at&ordre=asc").json()
    assert [e["nom"] for e in ancien["elements"]] == ["LAMBERT", "GUILLOT", "BOYER"]


def test_liste_tri_etape_suit_l_ordre_du_pipe(
    session: SessionSql, client: TestClient
) -> None:
    make_prospect_avec_opportunite(session, nom="Un", etape="r1")
    make_prospect_avec_opportunite(session, nom="Moins", etape="r_moins_1")
    make_prospect_avec_opportunite(session, nom="Zero", etape="r0")
    elements = client.get("/api/v1/prospects?tri=etape&ordre=asc").json()["elements"]
    assert [e["etape"] for e in elements] == ["r_moins_1", "r0", "r1"]


def test_liste_champs_triables(session: SessionSql, client: TestClient) -> None:
    """Toute la liste blanche des tris s'exécute, dans les deux sens."""
    personne, _ = make_prospect_avec_opportunite(session, date_prochain_rdv=DEMAIN)
    for champ in (
        "prenom",
        "nom",
        "telephone",
        "conseiller_nom",
        "etape",
        "date_prochain_rdv",
    ):
        for sens in ("asc", "desc"):
            reponse = client.get(f"/api/v1/prospects?tri={champ}&ordre={sens}")
            assert reponse.status_code == 200, (champ, sens)
            assert reponse.json()["total"] == 1


def test_liste_tri_inconnu_400(client: TestClient) -> None:
    reponse = client.get("/api/v1/prospects?tri=mot_de_passe")
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"
    assert client.get("/api/v1/prospects?ordre=alphabetique").status_code == 400


# --- 5.2 kanban --------------------------------------------------------------


# --- 5.3 promotion -----------------------------------------------------------


def test_promotion_effets(session: SessionSql, client: TestClient) -> None:
    lead = make_lead(session, statut_lead="rdv_pris", archive=True)
    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": "2026-09-10", "etape": "r0"},
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert set(element) == CHAMPS_ELEMENT
    assert element["etape"] == "r0"
    assert element["date_prochain_rdv"] == "2026-09-10"

    session.refresh(lead)
    assert lead.statut == "prospect"
    # Dernier état du funnel d'appel, conservé ; l'archivage est levé.
    assert lead.statut_lead == "rdv_pris"
    assert lead.archive is False

    opportunite = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == lead.id)
    ).scalar_one()
    assert opportunite.statut == "en_cours"
    assert opportunite.etape == "r0"
    assert opportunite.conseiller_id == lead.conseiller_id
    assert opportunite.date_prochain_rdv == date(2026, 9, 10)

    rdv = _rendez_vous(session, opportunite.id)
    assert len(rdv) == 1
    assert rdv[0].type == "bilan_patrimonial"
    assert rdv[0].statut == "planifie"
    assert rdv[0].date_prevue == date(2026, 9, 10)


def test_promotion_accepte_une_date_passee(
    session: SessionSql, client: TestClient
) -> None:
    lead = make_lead(session, statut_lead="rdv_pris")
    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": HIER.isoformat(), "etape": "r_moins_1"},
    )
    assert reponse.status_code == 200


def test_promotion_depuis_un_autre_statut_de_lead(
    session: SessionSql, client: TestClient
) -> None:
    """`statut_lead = rdv_pris` N'EST PLUS UNE PRÉCONDITION : la
    promotion le POSE. Elle refusait tout lead qui n'était pas déjà passé par
    le select de la liste, ce qui faisait de la conversion depuis la fiche un
    cul-de-sac. Détail de l'état final : `test_conversion_lead_depuis_la_fiche`.
    """
    lead = make_lead(session, statut_lead="a_rappeler")
    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": DEMAIN.isoformat(), "etape": "r_moins_1"},
    )
    assert reponse.status_code == 200
    session.refresh(lead)
    assert lead.statut == "prospect"
    assert lead.statut_lead == "rdv_pris"
    # Scopé à la personne du test : la base partagée peut porter un seed
    # (seed_demo), un comptage global serait faux par construction.
    assert (
        session.execute(
            sa.select(sa.func.count())
            .select_from(Opportunite)
            .where(Opportunite.personne_id == lead.id)
        ).scalar_one()
        == 1
    )


def test_promotion_deja_prospect(session: SessionSql, client: TestClient) -> None:
    lead = make_lead(session, statut_lead="rdv_pris")
    corps = {"date_rdv": DEMAIN.isoformat(), "etape": "r_moins_1"}
    assert client.post(f"/api/v1/leads/{lead.id}/promotion", json=corps).status_code == 200
    seconde = client.post(f"/api/v1/leads/{lead.id}/promotion", json=corps)
    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "deja_prospect"
    # Unicité de l'opportunité en cours : la seconde promotion n'en crée pas.
    opportunites = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == lead.id)
    ).scalars()
    assert len(list(opportunites)) == 1


def test_promotion_concurrente_409(session: SessionSql, client: TestClient) -> None:
    """Deux promotions simultanées du même lead : l'index d'unicité tranche en
    409, il ne remonte pas en 500."""
    lead = make_lead(session, statut_lead="rdv_pris")
    session.add(
        Opportunite(
            personne_id=lead.id,
            conseiller_id=lead.conseiller_id,
            etape="r_moins_1",
            statut="en_cours",
        )
    )
    session.commit()

    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": DEMAIN.isoformat(), "etape": "r0"},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "deja_prospect"
    opportunites = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == lead.id)
    ).scalars()
    assert len(list(opportunites)) == 1
    assert session.get(Personne, lead.id).statut == "lead"


def test_promotion_hors_perimetre_404(session: SessionSql, client: TestClient) -> None:
    autre = make_cabinet(session)
    lead = make_lead(session, cabinet_id=autre.id, statut_lead="rdv_pris")
    corps = {"date_rdv": DEMAIN.isoformat(), "etape": "r_moins_1"}
    reponse = client.post(f"/api/v1/leads/{lead.id}/promotion", json=corps)
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"
    assert client.post(f"/api/v1/leads/{uuid.uuid4()}/promotion", json=corps).status_code == 404


# --- 5.4 changement d'étape --------------------------------------------------


def test_etape_avancee_effets(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    make_conformite_cochee(session, opportunite)

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
        },
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["etape"] == "r1"
    assert element["date_prochain_rdv"] == DEMAIN.isoformat()

    session.refresh(opportunite)
    assert opportunite.etape == "r1"
    assert opportunite.date_prochain_rdv == DEMAIN

    # Sans ligne planifiée à honorer (aucun rendez-vous préexistant), l'avancée
    # crée aussi la ligne honorée de l'étape quittée.
    rdv = _rendez_vous(session, opportunite.id)
    assert len(rdv) == 2
    par_type = {r.type: r for r in rdv}
    assert set(par_type) == {"bilan_patrimonial", "strategie"}
    assert par_type["strategie"].statut == "planifie"
    assert par_type["strategie"].auteur_id == utilisateur_dev.id


def test_etape_recul(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 200
    assert reponse.json()["etape"] == "r0"


def test_etape_avancee_sans_conformite(
    session: SessionSql, client: TestClient
) -> None:
    """Le passage d'étape ne fait plus QUE le
    rendez-vous. La modale n'a plus ni bloc business potentiel ni bloc
    conformité, donc le conseiller n'a plus la case qui satisfaisait ces
    gardes ni le moyen de les forcer : elles ne protégeaient plus rien, elles
    bloquaient seulement. Un contrôle porte sur les clients, pas sur les
    prospects : mieux vaut une conformité remplie au fil de l'eau qu'un pipe
    bloqué.

    Le potentiel nul ET la checklist vierge passent donc tous les deux, dans
    la même requête : c'est la même garde métier qui tombe."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r1", "date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 200
    assert reponse.json()["etape"] == "r1"
    session.refresh(opportunite)
    assert opportunite.etape == "r1"
    assert opportunite.date_prochain_rdv == DEMAIN


def test_etape_drapeaux_de_l_ancien_front_ignores(
    session: SessionSql, client: TestClient
) -> None:
    """Un front encore déployé envoie `potentiel_confirme` et
    `forcer_conformite` : le corps les accepte et n'en fait plus rien. Une
    montée de version ne doit pas rendre 422 sur les onglets déjà ouverts."""
    personne, _ = make_prospect_avec_opportunite(session, etape="r0")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": False,
            "forcer_conformite": True,
        },
    )
    assert reponse.status_code == 200


def test_etape_date_passee(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": HIER.isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "date_passee"
    assert _rendez_vous(session, opportunite.id) == []


def test_etape_date_du_jour_acceptee(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": aujourdhui_paris().isoformat()},
    )
    assert reponse.status_code == 200


def test_etape_non_adjacente(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r_moins_1")
    for cible in ("r1", "r_moins_1"):
        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/etape",
            json={
                "etape_cible": cible,
                "date_rdv": DEMAIN.isoformat(),
                "potentiel_confirme": True,
            },
        )
        assert reponse.status_code == 409, cible
        assert reponse.json()["erreur"]["code"] == "etape_invalide", cible


def test_etape_pas_de_pipe(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, statut_opportunite="signee")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_pipe"


def test_etape_hors_perimetre_404(session: SessionSql, client: TestClient) -> None:
    autre = make_cabinet(session)
    personne, _ = make_prospect_avec_opportunite(session, cabinet_id=autre.id)
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 404


def test_etape_cible_inconnue_422(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r42", "date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_avancee_honore_le_rendez_vous_quitte_et_porte_le_commentaire(
    session: SessionSql, client: TestClient
) -> None:
    """Avancer veut dire que le rendez-vous de l'étape quittée a eu lieu : il
    passe honoré, daté du jour, et reçoit le compte rendu. Celui de l'étape
    cible est planifié et vierge : le commentaire décrit ce qui s'est dit, pas
    ce qui reste à faire.

    Le rendez-vous quitté est daté DU JOUR : c'est le cas
    normal (le conseiller avance après l'entretien), et seul un rendez-vous
    dont la date est arrivée peut être dit honoré."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=aujourdhui_paris()
    )
    make_conformite_cochee(session, opportunite)
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="bilan_patrimonial",
            date_prevue=aujourdhui_paris(),
            statut="planifie",
        )
    )
    session.flush()

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
            "commentaire": "  Bilan fait, cherche à préparer sa retraite.  ",
        },
    )

    assert reponse.status_code == 200
    session.expire_all()
    par_type = {r.type: r for r in _rendez_vous(session, opportunite.id)}
    quitte = par_type["bilan_patrimonial"]
    assert quitte.statut == "honore"
    assert quitte.date_realisee == aujourdhui_paris()
    assert quitte.commentaire == "Bilan fait, cherche à préparer sa retraite."
    cible = par_type["strategie"]
    assert cible.statut == "planifie"
    assert cible.commentaire is None


def test_avancee_sans_commentaire_honore_quand_meme(
    session: SessionSql, client: TestClient
) -> None:
    """Le commentaire est facultatif : son absence ne doit
    pas empêcher le rendez-vous quitté de passer honoré."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=aujourdhui_paris()
    )
    make_conformite_cochee(session, opportunite)
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="bilan_patrimonial",
            date_prevue=aujourdhui_paris(),
            statut="planifie",
        )
    )
    session.flush()

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
        },
    )

    assert reponse.status_code == 200
    session.expire_all()
    quitte = {r.type: r for r in _rendez_vous(session, opportunite.id)}[
        "bilan_patrimonial"
    ]
    assert quitte.statut == "honore"
    assert quitte.commentaire is None


def test_avancee_sans_ligne_planifiee_cree_la_ligne_honoree(
    session: SessionSql, client: TestClient
) -> None:
    """Un prospect créé sans date de rendez-vous n'a aucune ligne à
    honorer : le rendez-vous a bien eu lieu, il manquait sa trace."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    make_conformite_cochee(session, opportunite)

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
            "commentaire": "Bilan fait au téléphone.",
        },
    )

    assert reponse.status_code == 200
    session.expire_all()
    par_type = {r.type: r for r in _rendez_vous(session, opportunite.id)}
    assert set(par_type) == {"bilan_patrimonial", "strategie"}
    creee = par_type["bilan_patrimonial"]
    assert creee.statut == "honore"
    assert creee.date_prevue == aujourdhui_paris()
    assert creee.date_realisee == aujourdhui_paris()
    assert creee.commentaire == "Bilan fait au téléphone."


def test_avancee_apres_un_lapin_ne_recouvre_pas_le_lapin(
    session: SessionSql, client: TestClient
) -> None:
    """Le rendez-vous manqué est un événement à tracer :
    une avancée ultérieure ne doit jamais le requalifier en honoré. Le
    rendez-vous qui a fini par avoir lieu reçoit sa propre ligne."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    make_conformite_cochee(session, opportunite)
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="bilan_patrimonial",
            date_prevue=HIER,
            statut="non_honore",
            motif_non_honore="sans_nouvelle",
        )
    )
    session.flush()

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
            "commentaire": "Rattrapé la semaine suivante.",
        },
    )

    assert reponse.status_code == 200
    session.expire_all()
    lignes = _rendez_vous(session, opportunite.id)
    lapins = [r for r in lignes if r.statut == "non_honore"]
    assert len(lapins) == 1
    assert lapins[0].motif_non_honore == "sans_nouvelle"
    assert lapins[0].commentaire is None
    honores = [r for r in lignes if r.statut == "honore"]
    assert len(honores) == 1
    assert honores[0].commentaire == "Rattrapé la semaine suivante."


def test_avancee_apres_un_lapin_avec_une_vieille_planifiee_ne_la_ressuscite_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Cas discriminant : une vieille ligne `planifie` du
    même type que le lapin existe aussi, plus ancienne que lui. Filtrer sur
    statut=planifie avant de trier retrouverait cette vieille ligne et la
    ressusciterait en honorée ; seule "la dernière ligne, honorée seulement
    si elle est encore planifie" doit gouverner, ici le lapin, plus récent."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    make_conformite_cochee(session, opportunite)
    vieille_planifiee = RendezVous(
        opportunite_id=opportunite.id,
        type="bilan_patrimonial",
        date_prevue=HIER,
        statut="planifie",
        # Posé explicitement : la fixture savepoint donne le même now()
        # transactionnel à toutes les lignes d'un test, alors qu'en réel
        # chaque geste écrit sa ligne dans sa propre transaction.
        created_at=sa.func.now() - timedelta(hours=2),
    )
    lapin = RendezVous(
        opportunite_id=opportunite.id,
        type="bilan_patrimonial",
        date_prevue=HIER,
        statut="non_honore",
        motif_non_honore="sans_nouvelle",
        created_at=sa.func.now() - timedelta(hours=1),
    )
    session.add_all([vieille_planifiee, lapin])
    session.flush()
    id_vieille_planifiee = vieille_planifiee.id
    id_lapin = lapin.id

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
            "commentaire": "Rattrapé la semaine suivante.",
        },
    )

    assert reponse.status_code == 200
    session.expire_all()
    lignes = _rendez_vous(session, opportunite.id)
    assert len(lignes) == 4
    par_id = {r.id: r for r in lignes}
    # La vieille ligne planifiée n'a jamais été touchée : ni honorée, ni
    # commentée.
    assert par_id[id_vieille_planifiee].statut == "planifie"
    assert par_id[id_vieille_planifiee].commentaire is None
    assert par_id[id_lapin].statut == "non_honore"
    assert par_id[id_lapin].motif_non_honore == "sans_nouvelle"
    nouvelles_honorees = [
        r
        for r in lignes
        if r.statut == "honore" and r.id not in (id_vieille_planifiee, id_lapin)
    ]
    assert len(nouvelles_honorees) == 1
    assert nouvelles_honorees[0].commentaire == "Rattrapé la semaine suivante."


def test_recul_ne_change_aucun_statut_et_commente_la_ligne_creee(
    session: SessionSql, client: TestClient
) -> None:
    """Reculer s'explique, mais le rendez-vous quitté n'a pas eu lieu : rien
    ne passe honoré et le commentaire documente la décision, sur la ligne
    nouvellement créée."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=DEMAIN,
            statut="planifie",
        )
    )
    session.flush()

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r0",
            "date_rdv": DEMAIN.isoformat(),
            "commentaire": "Bilan à refaire, situation incomplète.",
        },
    )

    assert reponse.status_code == 200
    session.expire_all()
    rdv = _rendez_vous(session, opportunite.id)
    assert len(rdv) == 2
    par_type = {r.type: r for r in rdv}
    assert par_type["strategie"].statut == "planifie"
    assert par_type["strategie"].commentaire is None
    assert par_type["bilan_patrimonial"].commentaire == (
        "Bilan à refaire, situation incomplète."
    )


def test_avancee_sans_commentaire_apres_recul_garde_le_motif_du_recul(
    session: SessionSql, client: TestClient
) -> None:
    """Une saisie blanche vaut absence, pas effacement :
    le motif posé par un recul ne doit pas disparaître si l'avancée qui suit,
    sur la même ligne, ne saisit rien."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    make_conformite_cochee(session, opportunite)

    # Le recul repose le R0 AUJOURD'HUI et non demain : la ré-avancée qui suit
    # doit pouvoir l'honorer, ce qu'un rendez-vous encore à venir interdit.
    # Ce que ce test mesure est le commentaire, pas la date.
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r0",
            "date_rdv": aujourdhui_paris().isoformat(),
            "commentaire": "Bilan à refaire, situation incomplète.",
        },
    )
    assert reponse.status_code == 200

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
        },
    )
    assert reponse.status_code == 200

    session.expire_all()
    quitte = {r.type: r for r in _rendez_vous(session, opportunite.id)}[
        "bilan_patrimonial"
    ]
    assert quitte.statut == "honore"
    assert quitte.commentaire == "Bilan à refaire, situation incomplète."


def test_avancee_n_honore_pas_un_rendez_vous_encore_a_venir(
    session: SessionSql, client: TestClient
) -> None:
    """Défaut corrigé : un R0 du 15 septembre s'affichait
    « Honoré » le 7, parce que l'avancée marquait la ligne quittée sans
    regarder sa date. L'historique de la fiche disait qu'un entretien avait eu
    lieu huit jours avant qu'il ait lieu, et un contrôle y aurait lu la même
    chose.

    RIEN NE BLOQUE : le conseiller qui prépare son pipe en avance avance quand
    même (les gardes du passage d'étape ne bloquent plus). Le rendez-vous quitté passe
    `annule` - il ne se tiendra pas, puisqu'on est passé à la suite - et non
    `planifie`, qui en laisserait DEUX à venir sur la même personne.

    Le lendemain se lit au jour du TEST, pas à l'import : après
    minuit, la constante `DEMAIN` vaut aujourd'hui, et un rendez-vous du jour
    n'est plus « à venir »."""
    demain = aujourdhui_paris() + timedelta(days=1)
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=demain
    )
    make_conformite_cochee(session, opportunite)
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="bilan_patrimonial",
            date_prevue=demain,
            statut="planifie",
        )
    )
    session.flush()

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r1", "date_rdv": demain.isoformat()},
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    par_type = {r.type: r for r in _rendez_vous(session, opportunite.id)}
    quitte = par_type["bilan_patrimonial"]
    assert quitte.statut == "annule"
    assert quitte.date_realisee is None
    # Un seul rendez-vous à venir, celui de l'étape cible.
    planifies = [
        r for r in _rendez_vous(session, opportunite.id) if r.statut == "planifie"
    ]
    assert [r.type for r in planifies] == ["strategie"]


def _avancer_r0_du_jour_a(
    session: SessionSql,
    client: TestClient,
    monkeypatch: Any,
    heure_rdv: time | None,
    heure_avancee: time,
) -> RendezVous:
    """Un R0 posé AUJOURD'HUI à `heure_rdv`, quitté par une avancée faite à
    `heure_avancee` (heure de Paris) : rend la ligne quittée."""
    from app.routers import prospects as routeur

    aujourd_hui = aujourdhui_paris()
    monkeypatch.setattr(
        routeur,
        "maintenant_paris",
        lambda: datetime.combine(aujourd_hui, heure_avancee),
    )
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=aujourd_hui
    )
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="bilan_patrimonial",
            date_prevue=aujourd_hui,
            heure_prevue=heure_rdv,
            statut="planifie",
        )
    )
    session.flush()

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r1", "date_rdv": DEMAIN.isoformat()},
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    return {r.type: r for r in _rendez_vous(session, opportunite.id)}["bilan_patrimonial"]


def test_avancee_n_honore_pas_un_rendez_vous_du_jour_dont_l_heure_n_est_pas_passee(
    session: SessionSql, client: TestClient, monkeypatch: Any
) -> None:
    """Un R0 posé à 16 h, quitté à 3 h 10 le jour même, s'affichait
    « Honoré ». La garde comparait autrefois le
    JOUR seulement : un rendez-vous du jour passait pour tenu quelle que soit
    son heure. Même sort qu'un rendez-vous d'un jour à venir : `annule`."""
    quitte = _avancer_r0_du_jour_a(session, client, monkeypatch, time(16, 0), time(3, 10))

    assert quitte.statut == "annule"
    assert quitte.date_realisee is None


def test_avancee_honore_un_rendez_vous_du_jour_dont_l_heure_est_passee(
    session: SessionSql, client: TestClient, monkeypatch: Any
) -> None:
    """L'autre côté de la borne : à 17 h, le R0 de 16 h a eu lieu."""
    quitte = _avancer_r0_du_jour_a(session, client, monkeypatch, time(16, 0), time(17, 0))

    assert quitte.statut == "honore"
    assert quitte.date_realisee == aujourdhui_paris()


def test_avancee_honore_un_rendez_vous_du_jour_sans_heure(
    session: SessionSql, client: TestClient, monkeypatch: Any
) -> None:
    """Sans heure, rien ne dit qu'il n'a pas eu lieu : le jour suffit, comme
    avant."""
    quitte = _avancer_r0_du_jour_a(session, client, monkeypatch, None, time(3, 10))

    assert quitte.statut == "honore"


def test_commentaire_trop_long_refuse(
    session: SessionSql, client: TestClient
) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r0",
            "date_rdv": DEMAIN.isoformat(),
            # Borne relevée à 4000 caractères.
            "commentaire": "x" * 4001,
        },
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


# --- 5.5 création directe ----------------------------------------------------


def test_creation_prospect(session: SessionSql, client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/prospects",
        json={
            "civilite": "Mme",
            "prenom": "Catherine",
            "nom": "Blanc",
            "email": "c.blanc@exemple.com",
            "telephone": "06 55 66 77 88",
            "ville": "Lyon",
            "code_postal": "69003",
            "profession": "Chirurgienne",
            "origine": "recommandation",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "date_rdv": "2026-09-15",
            "notes_objectifs": "Préparer la retraite.",
        },
    )
    assert reponse.status_code == 201
    element = reponse.json()
    assert set(element) == CHAMPS_ELEMENT
    assert element["civilite"] == "Mme"
    assert element["nom"] == "BLANC"
    assert element["etape"] == "r_moins_1"
    assert element["date_prochain_rdv"] == "2026-09-15"

    personne = session.get(Personne, uuid.UUID(element["id"]))
    assert personne is not None
    assert personne.statut == "prospect"
    # Jamais passée par le funnel d'appel : exclue des stats de prospection.
    assert personne.statut_lead is None
    assert personne.cabinet_id == ID_CABINET_DEV
    assert personne.ville == "Lyon"
    assert personne.notes_objectifs == "Préparer la retraite."

    opportunite = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == personne.id)
    ).scalar_one()
    assert opportunite.etape == "r_moins_1"
    assert opportunite.statut == "en_cours"
    rdv = _rendez_vous(session, opportunite.id)
    assert [r.type for r in rdv] == ["presentation"]
    assert rdv[0].date_prevue == date(2026, 9, 15)


def test_creation_prospect_sans_date_rdv(
    session: SessionSql, client: TestClient
) -> None:
    reponse = client.post(
        "/api/v1/prospects", json={"prenom": "Luc", "nom": "Durand"}
    )
    assert reponse.status_code == 201
    element = reponse.json()
    assert element["date_prochain_rdv"] is None
    opportunite = session.execute(
        sa.select(Opportunite).where(
            Opportunite.personne_id == uuid.UUID(element["id"])
        )
    ).scalar_one()
    assert _rendez_vous(session, opportunite.id) == []


def test_creation_prospect_choisit_son_etape_d_entree(
    session: SessionSql, client: TestClient
) -> None:
    """À la création d'un prospect, le conseiller choisit l'étape d'entrée
    (on peut arriver directement en R0). Le rendez-vous créé suit l'étape
    choisie, comme à la promotion d'un lead : les deux portes du pipe posent
    le même objet."""
    reponse = client.post(
        "/api/v1/prospects",
        json={
            "prenom": "Henri", "nom": "BERTIN",
            "etape": "r0", "date_rdv": "2026-09-15",
        },
    )
    assert reponse.status_code == 201
    element = reponse.json()
    assert element["etape"] == "r0"

    opportunite = session.execute(
        sa.select(Opportunite).where(
            Opportunite.personne_id == uuid.UUID(element["id"])
        )
    ).scalar_one()
    assert opportunite.etape == "r0"
    assert [r.type for r in _rendez_vous(session, opportunite.id)] == [
        "bilan_patrimonial"
    ]


def test_creation_prospect_etape_hors_valeurs(client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "Pascal", "nom": "LAMBERT", "etape": "r3"},
    )
    assert reponse.status_code == 422
    assert "etape" in reponse.json()["erreur"]["details"]


def test_creation_prospect_civilite_hors_valeurs(client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "Luc", "nom": "Durand", "civilite": "Monsieur"},
    )
    assert reponse.status_code == 422
    assert "civilite" in reponse.json()["erreur"]["details"]


def test_creation_prospect_nom_requis(client: TestClient) -> None:
    reponse = client.post("/api/v1/prospects", json={"prenom": "Luc"})
    assert reponse.status_code == 422
    assert "nom" in reponse.json()["erreur"]["details"]


def test_creation_prospect_nom_ou_prenom_vide_422(client: TestClient) -> None:
    for corps in (
        {"prenom": "Luc", "nom": ""},
        {"prenom": "", "nom": "Durand"},
        {"prenom": "Luc", "nom": "   "},
    ):
        reponse = client.post("/api/v1/prospects", json=corps)
        assert reponse.status_code == 422, corps
        assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_creation_prospect_conseiller_invisible_404_sans_ecriture(
    session: SessionSql, client: TestClient
) -> None:
    """Conseiller inexistant ou hors périmètre : 404 avant toute écriture."""
    autre = make_cabinet(session)
    etranger = make_utilisateur(session, cabinet=autre)
    for conseiller_id in (uuid.uuid4(), etranger.id):
        reponse = client.post(
            "/api/v1/prospects",
            json={
                "prenom": "Luc",
                "nom": "Durand",
                "conseiller_id": str(conseiller_id),
            },
        )
        assert reponse.status_code == 404, conseiller_id
        assert reponse.json()["erreur"]["code"] == "introuvable", conseiller_id
    assert (
        session.execute(
            sa.select(sa.func.count()).select_from(Personne).where(Personne.nom == "Durand")
        ).scalar_one()
        == 0
    )


def test_creation_prospect_cabinet_hors_perimetre(
    session: SessionSql, client: TestClient
) -> None:
    autre = make_cabinet(session)
    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "Luc", "nom": "Durand", "cabinet_id": str(autre.id)},
    )
    assert reponse.status_code == 404


# --- 5.8 perte ---------------------------------------------------------------


def test_perte_motif_requis_422(session: SessionSql, client: TestClient) -> None:
    """Le motif est requis et fermé : une taxonomie remplace le texte
    libre."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    reste = {"issue": "definitive", "commentaire": "Sans suite."}
    for corps in (
        dict(reste),
        {"motif": "Parti chez un concurrent", **reste},
        {"motif": None, **reste},
    ):
        reponse = client.patch(f"/api/v1/prospects/{personne.id}/perte", json=corps)
        assert reponse.status_code == 422, corps
        assert reponse.json()["erreur"]["code"] == "champs_invalides", corps
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"


def test_perte_issue_requise_422(session: SessionSql, client: TestClient) -> None:
    """L'issue est requise et fermée (definitive
    ou report), rien n'est écrit sans elle."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    reste = {"motif": "autre", "commentaire": "Sans suite."}
    for corps in (
        dict(reste),
        {"issue": None, **reste},
        {"issue": "abandon", **reste},
    ):
        reponse = client.patch(f"/api/v1/prospects/{personne.id}/perte", json=corps)
        assert reponse.status_code == 422, corps
        assert reponse.json()["erreur"]["code"] == "champs_invalides", corps
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"
    assert opportunite.issue_perte is None
    assert opportunite.commentaire_perte is None


def test_perte_commentaire_requis_422(session: SessionSql, client: TestClient) -> None:
    """Le commentaire est requis, non vide après
    rognage des espaces, borné à 2000 caractères."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    reste = {"motif": "autre", "issue": "definitive"}
    for corps in (
        dict(reste),
        {"commentaire": None, **reste},
        {"commentaire": "", **reste},
        {"commentaire": "   ", **reste},
        {"commentaire": "x" * 2001, **reste},
    ):
        reponse = client.patch(f"/api/v1/prospects/{personne.id}/perte", json=corps)
        assert reponse.status_code == 422, corps
        assert reponse.json()["erreur"]["code"] == "champs_invalides", corps
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"
    assert opportunite.commentaire_perte is None


def test_liste_expose_la_perte_des_seuls_perdus(
    session: SessionSql, client: TestClient
) -> None:
    """`issue_perte` et `commentaire_perte` sont exposés
    sur les lignes perdues, nuls sur les lignes du pipe et sur les pertes
    historiques, antérieures aux champs."""
    equipe = make_utilisateur(session)
    make_prospect_avec_opportunite(session, nom="Actif", conseiller_id=equipe.id)
    make_prospect_avec_opportunite(
        session, nom="Historique", statut_opportunite="perdue", conseiller_id=equipe.id
    )
    recent, _ = make_prospect_avec_opportunite(
        session, nom="Recent", conseiller_id=equipe.id
    )
    assert (
        client.patch(
            f"/api/v1/prospects/{recent.id}/perte",
            json={
                "motif": "autre",
                "issue": "definitive",
                "commentaire": "Ne souhaite plus être contacté.",
            },
        ).status_code
        == 204
    )

    par_nom = {
        e["nom"]: e
        for e in client.get(f"/api/v1/prospects?conseiller_id={equipe.id}").json()[
            "elements"
        ]
    }
    assert par_nom["ACTIF"]["issue_perte"] is None
    assert par_nom["ACTIF"]["commentaire_perte"] is None
    assert par_nom["HISTORIQUE"]["issue_perte"] is None
    assert par_nom["HISTORIQUE"]["commentaire_perte"] is None
    assert par_nom["RECENT"]["issue_perte"] == "definitive"
    assert par_nom["RECENT"]["commentaire_perte"] == "Ne souhaite plus être contacté."

    perdus = client.get(
        f"/api/v1/prospects?perdus=true&conseiller_id={equipe.id}"
    ).json()["elements"]
    assert {e["nom"] for e in perdus} == {"HISTORIQUE", "RECENT"}


def test_perte_hors_cible_jusqu_a_r0(session: SessionSql, client: TestClient) -> None:
    """Hors cible n'a de sens qu'en début de pipe (jusqu'à la fin de
    R-1 ou R0, on ne va pas en R1 avec quelqu'un hors cible)."""
    for etape in ("r_moins_1", "r0"):
        personne, opportunite = make_prospect_avec_opportunite(session, etape=etape)
        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/perte",
            json={
                "motif": "hors_cible",
                "issue": "definitive",
                "commentaire": "Aucun patrimoine à placer.",
            },
        )
        assert reponse.status_code == 204, etape
        session.refresh(opportunite)
        assert opportunite.motif_perte == "hors_cible", etape


def test_perte_hors_cible_apres_r0_409(
    session: SessionSql, client: TestClient
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/perte",
        json={
            "motif": "hors_cible",
            "issue": "definitive",
            "commentaire": "Aucun patrimoine à placer.",
        },
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "motif_invalide"
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"
    assert opportunite.motif_perte is None
    assert opportunite.issue_perte is None
    assert opportunite.commentaire_perte is None


def test_perte_puis_pas_de_pipe(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    corps = {"motif": "autre", "issue": "definitive", "commentaire": "Sans suite."}
    assert (
        client.patch(f"/api/v1/prospects/{personne.id}/perte", json=corps).status_code
        == 204
    )
    seconde = client.patch(f"/api/v1/prospects/{personne.id}/perte", json=corps)
    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "pas_de_pipe"


def test_perte_puis_promotion_impossible(
    session: SessionSql, client: TestClient
) -> None:
    lead = make_lead(session, statut_lead="rdv_pris")
    corps = {"date_rdv": DEMAIN.isoformat(), "etape": "r_moins_1"}
    assert client.post(f"/api/v1/leads/{lead.id}/promotion", json=corps).status_code == 200
    assert (
        client.patch(
            f"/api/v1/prospects/{lead.id}/perte",
            json={
                "motif": "autre",
                "issue": "report",
                "commentaire": "À revoir dans six mois.",
            },
        ).status_code
        == 204
    )
    reponse = client.post(f"/api/v1/leads/{lead.id}/promotion", json=corps)
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "deja_prospect"


def test_perte_hors_perimetre_404(session: SessionSql, client: TestClient) -> None:
    autre = make_cabinet(session)
    personne, _ = make_prospect_avec_opportunite(session, cabinet_id=autre.id)
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/perte",
        json={"motif": "autre", "issue": "definitive", "commentaire": "Sans suite."},
    )
    assert reponse.status_code == 404


# ---------------------------------------------------------------------------
# POST /prospects/{id}/rdv/report
# ---------------------------------------------------------------------------


def test_report_rdv(client: TestClient, session: SessionSql) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=DEMAIN,
            statut="planifie",
        )
    )
    session.flush()

    nouvelle_date = DEMAIN + timedelta(days=14)
    corps = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": nouvelle_date.isoformat()},
    )
    assert corps.status_code == 200
    assert corps.json()["date_prochain_rdv"] == nouvelle_date.isoformat()

    session.expire_all()
    assert opportunite.date_prochain_rdv == nouvelle_date
    rdvs = sorted(_rendez_vous(session, opportunite.id), key=lambda r: r.created_at)
    assert [r.statut for r in rdvs] == ["reporte", "planifie"]
    assert rdvs[-1].type == "strategie"
    assert rdvs[-1].date_prevue == nouvelle_date
    # L'étape n'a pas bougé et aucune estimation parasite n'a été écrite.
    assert opportunite.etape == "r1"


def test_report_rdv_date_passee_409(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session, date_prochain_rdv=DEMAIN)
    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": HIER.isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "date_passee"


def test_report_rdv_sans_pipe_409(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.post(
        f"/api/v1/prospects/{lead.id}/rdv/report",
        json={"date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_pipe"


# ---------------------------------------------------------------------------
# POST /prospects/{id}/rdv/no-show
# ---------------------------------------------------------------------------


def _prospect_avec_rdv_planifie(
    session: SessionSql, **kwargs: Any
) -> tuple[Personne, Opportunite]:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=AUJOURDHUI, **kwargs
    )
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=AUJOURDHUI,
            statut="planifie",
            # Posé explicitement : la fixture savepoint donne le même now()
            # transactionnel à toutes les lignes d'un test, alors qu'en réel
            # chaque geste écrit sa ligne dans sa propre transaction. Sans
            # cela, le tri par created_at du badge rdv_manque est aléatoire.
            created_at=sa.func.now() - timedelta(hours=1),
        )
    )
    session.flush()
    return personne, opportunite


def test_no_show_effets(client: TestClient, session: SessionSql) -> None:
    """Le lapin est un événement sur le rendez-vous, pas une sortie du pipe :
    le prospect reste à son étape, le RDV passe non_honore avec son motif."""
    personne, opportunite = _prospect_avec_rdv_planifie(session)
    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["rdv_manque"] is True
    assert corps["date_prochain_rdv"] is None
    assert corps["etape"] == "r1"

    session.expire_all()
    assert opportunite.statut == "en_cours"
    assert opportunite.date_prochain_rdv is None
    rdvs = _rendez_vous(session, opportunite.id)
    assert [r.statut for r in rdvs] == ["non_honore"]
    assert rdvs[0].motif_non_honore == "sans_nouvelle"
    # Pas d'estimation parasite : l'étape n'a pas bougé.


def test_no_show_sans_rdv_planifie_409(
    client: TestClient, session: SessionSql
) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_rdv"


def test_no_show_sans_pipe_409(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.post(
        f"/api/v1/prospects/{lead.id}/rdv/no-show", json={"motif": "sans_nouvelle"}
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_pipe"


def test_no_show_motif_requis_et_ferme_422(
    client: TestClient, session: SessionSql
) -> None:
    personne, _ = _prospect_avec_rdv_planifie(session)
    for corps in ({}, {"motif": "il pleuvait"}):
        reponse = client.post(
            f"/api/v1/prospects/{personne.id}/rdv/no-show", json=corps
        )
        assert reponse.status_code == 422, corps
        assert reponse.json()["erreur"]["code"] == "champs_invalides", corps


def test_no_show_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    autre = make_cabinet(session)
    personne, _ = _prospect_avec_rdv_planifie(session, cabinet_id=autre.id)
    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )
    assert reponse.status_code == 404


def test_report_apres_no_show_replanifie(
    client: TestClient, session: SessionSql
) -> None:
    """Sans ligne planifiée à reporter (cas post-lapin), le
    report écrit directement la nouvelle ligne. C'est le chemin de
    replanification après un lapin ; le badge rdv_manque retombe."""
    personne, opportunite = _prospect_avec_rdv_planifie(session)
    assert (
        client.post(
            f"/api/v1/prospects/{personne.id}/rdv/no-show",
            json={"motif": "report_demande"},
        ).status_code
        == 200
    )
    nouvelle_date = DEMAIN + timedelta(days=7)
    corps = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": nouvelle_date.isoformat()},
    )
    assert corps.status_code == 200
    assert corps.json()["date_prochain_rdv"] == nouvelle_date.isoformat()
    assert corps.json()["rdv_manque"] is False

    session.expire_all()
    rdvs = sorted(_rendez_vous(session, opportunite.id), key=lambda r: r.created_at)
    # La ligne non honorée n'est pas requalifiée : le lapin reste dans
    # l'historique, la nouvelle ligne planifiée arrive à côté.
    assert [r.statut for r in rdvs] == ["non_honore", "planifie"]
    assert rdvs[-1].date_prevue == nouvelle_date


def test_rdv_manque_absent_par_defaut(client: TestClient, session: SessionSql) -> None:
    make_prospect_avec_opportunite(session, date_prochain_rdv=DEMAIN)
    elements = client.get("/api/v1/prospects").json()["elements"]
    assert [e["rdv_manque"] for e in elements] == [False]


def test_no_show_apres_report_409(client: TestClient, session: SessionSql) -> None:
    """M7 : la dernière ligne d'historique est `reporte` (le RDV a été
    déplacé, pas manqué). `_dernier_rdv_planifie` rend None, la route
    répond 409 `pas_de_rdv` - jamais requalifier une ligne d'une étape passée.
    Seul le cas `non_honore` était testé (`test_double_no_show_409`)."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=DEMAIN,
            statut="reporte",
            created_at=sa.func.now() - timedelta(hours=1),
        )
    )
    session.flush()

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_rdv"
    session.expire_all()
    assert [r.statut for r in _rendez_vous(session, opportunite.id)] == ["reporte"]


def test_dernier_rdv_departage_sur_la_date_a_created_at_egal(
    client: TestClient, session: SessionSql
) -> None:
    """À `created_at` égal (deux lignes écrites dans
    la même transaction), le départage se faisait sur `id`, qui vaut
    `gen_random_uuid()` : le "dernier" rendez-vous était tiré au hasard. Le
    départage porte maintenant sur `date_prevue`, une vraie clé métier.

    Les identifiants sont posés à l'envers de l'ordre attendu : sans le
    départage sur la date, `id.desc()` désigne le mauvais rendez-vous."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    petit, grand = sorted(uuid.uuid4() for _ in range(2))
    meme_instant = sa.func.now() - timedelta(hours=1)
    session.add_all([
        # Le plus récent au sens métier (date la plus lointaine) porte le
        # PLUS PETIT identifiant.
        RendezVous(
            id=petit,
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=AUJOURDHUI,
            statut="planifie",
            created_at=meme_instant,
        ),
        RendezVous(
            id=grand,
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=AUJOURDHUI - timedelta(days=7),
            statut="planifie",
            created_at=meme_instant,
        ),
    ])
    session.flush()

    assert (
        client.post(
            f"/api/v1/prospects/{personne.id}/rdv/no-show",
            json={"motif": "sans_nouvelle"},
        ).status_code
        == 200
    )
    session.expire_all()
    marques = {
        r.id: r.statut for r in _rendez_vous(session, opportunite.id)
    }
    assert marques[petit] == "non_honore"
    assert marques[grand] == "planifie"


def test_no_show_puis_report_ne_requalifie_pas_l_historique(
    client: TestClient, session: SessionSql
) -> None:
    """Une ligne planifiée résiduelle d'une étape déjà quittée n'est
    atteignable qu'après un recul (l'avancée honore
    désormais la sienne) ; montée ici directement. Le no-show et le report
    post-lapin ne doivent toucher que le DERNIER rendez-vous, jamais cette
    ligne."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=DEMAIN
    )
    session.add_all([
        RendezVous(
            opportunite_id=opportunite.id, type="presentation",
            date_prevue=HIER, statut="planifie",
            created_at=sa.func.now() - timedelta(hours=2),
        ),
        RendezVous(
            opportunite_id=opportunite.id, type="bilan_patrimonial",
            date_prevue=AUJOURDHUI, statut="planifie",
            created_at=sa.func.now() - timedelta(hours=1),
        ),
    ])
    session.flush()

    assert (
        client.post(
            f"/api/v1/prospects/{personne.id}/rdv/no-show",
            json={"motif": "sans_nouvelle"},
        ).status_code
        == 200
    )
    nouvelle_date = DEMAIN + timedelta(days=7)
    assert (
        client.post(
            f"/api/v1/prospects/{personne.id}/rdv/report",
            json={"date_rdv": nouvelle_date.isoformat()},
        ).status_code
        == 200
    )

    session.expire_all()
    rdvs = sorted(_rendez_vous(session, opportunite.id), key=lambda r: r.created_at)
    # La ligne presentation de l'étape passée est intacte : ni non_honore au
    # no-show, ni reporte au report.
    assert [(r.type, r.statut) for r in rdvs] == [
        ("presentation", "planifie"),
        ("bilan_patrimonial", "non_honore"),
        ("bilan_patrimonial", "planifie"),
    ]
    assert rdvs[0].motif_non_honore is None


def test_double_no_show_409(client: TestClient, session: SessionSql) -> None:
    """Deux no-shows successifs (double-clic, kanban non rafraîchi) : le
    second tombe en 409 pas_de_rdv, il ne marque pas la ligne planifiée
    résiduelle d'une étape passée (atteignable seulement après un recul :
    l'avancée l'honore)."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=DEMAIN
    )
    session.add_all([
        RendezVous(
            opportunite_id=opportunite.id, type="presentation",
            date_prevue=HIER, statut="planifie",
            created_at=sa.func.now() - timedelta(hours=2),
        ),
        RendezVous(
            opportunite_id=opportunite.id, type="bilan_patrimonial",
            date_prevue=AUJOURDHUI, statut="planifie",
            created_at=sa.func.now() - timedelta(hours=1),
        ),
    ])
    session.flush()

    assert (
        client.post(
            f"/api/v1/prospects/{personne.id}/rdv/no-show",
            json={"motif": "sans_nouvelle"},
        ).status_code
        == 200
    )
    second = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )
    assert second.status_code == 409
    assert second.json()["erreur"]["code"] == "pas_de_rdv"
    session.expire_all()
    presentation = [
        r for r in _rendez_vous(session, opportunite.id) if r.type == "presentation"
    ]
    assert [(r.statut, r.motif_non_honore) for r in presentation] == [
        ("planifie", None)
    ]


def test_dernier_rdv_departage_la_ligne_planifiee_a_egalite(
    session: SessionSql, client: TestClient
) -> None:
    """Deux lignes écrites dans la même transaction (avancée quand l'étape
    quittée n'a pas de ligne planifiée) : même `created_at` transactionnel, et
    même `date_prevue` si le rendez-vous cible est fixé au jour même.
    L'identifiant de la ligne honorée est posé volontairement au-dessus de
    celui de la ligne planifiée : sans rang de statut, le départage sur `id`
    désigne la ligne honorée, `_dernier_rdv_planifie` renvoie None et le
    no-show répond 409 à tort."""
    aujourd_hui = aujourdhui_paris()
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", date_prochain_rdv=aujourd_hui
    )
    session.add_all(
        [
            RendezVous(
                id=uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff"),
                opportunite_id=opportunite.id,
                type="presentation",
                date_prevue=aujourd_hui,
                statut="honore",
            ),
            RendezVous(
                id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
                opportunite_id=opportunite.id,
                type="bilan_patrimonial",
                date_prevue=aujourd_hui,
                statut="planifie",
            ),
        ]
    )
    session.flush()

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )

    assert reponse.status_code == 200
    session.expire_all()
    statuts = {r.type: r.statut for r in _rendez_vous(session, opportunite.id)}
    assert statuts == {
        "presentation": "honore",
        "bilan_patrimonial": "non_honore",
    }


def test_no_show_apres_une_avancee_du_jour_vise_la_ligne_planifiee(
    session: SessionSql, client: TestClient
) -> None:
    """Le même départage, mais produit par le chemin réel au lieu d'être
    fabriqué : le test voisin pose ses deux lignes à la main avec des UUID
    truqués, il prouve l'ORDER BY, pas que l'avancée crée bien la situation. Ici
    l'avancée écrit elle-même les deux lignes dans sa transaction (aucune
    ligne pour l'étape quittée, rendez-vous cible fixé au jour même) : si
    `created_at` venait à diverger, le rang de statut deviendrait du code mort
    sans que rien ne le signale."""
    aujourd_hui = aujourdhui_paris()
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    make_conformite_cochee(session, opportunite)

    avancee = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": aujourd_hui.isoformat(),
            "potentiel_confirme": True,
        },
    )
    assert avancee.status_code == 200
    session.expire_all()
    lignes = _rendez_vous(session, opportunite.id)
    # La prémisse du rang de statut : même transaction, donc même `created_at`,
    # et même `date_prevue` puisque le rendez-vous cible est au jour même.
    assert len({r.created_at for r in lignes}) == 1
    assert {r.date_prevue for r in lignes} == {aujourd_hui}

    no_show = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )

    assert no_show.status_code == 200
    session.expire_all()
    statuts = {r.type: r.statut for r in _rendez_vous(session, opportunite.id)}
    assert statuts == {
        "bilan_patrimonial": "honore",
        "strategie": "non_honore",
    }


# ---------------------------------------------------------------------------
# Perdus : filtre de la liste et réactivation
# ---------------------------------------------------------------------------


def test_conjoint_cree_depuis_un_foyer_n_est_pas_perdu(
    client: TestClient, session: SessionSql
) -> None:
    """Défaut corrigé : la fiche créée pour un conjoint apparaissait dans
    les perdus.

    Cause racine : le classement « perdu » se déduisait de l'ABSENCE
    d'opportunité en cours. Le conjoint créé depuis un foyer n'a
    aucune opportunité du tout, il tombait donc dans le même sac. Une
    personne sans opportunité n'est pas perdue : elle n'a pas encore
    d'affaire. Le filtre lit désormais la PRÉSENCE d'une opportunité perdue.
    """
    titulaire, _ = make_prospect_avec_opportunite(
        session, nom="VASSEUR", prenom="Géraldine"
    )
    cree = client.post(
        f"/api/v1/personnes/{titulaire.id}/foyer/conjoint",
        json={"civilite": "M.", "nom": "VASSEUR", "prenom": "Pierre"},
    )
    assert cree.status_code == 201
    conjoint_id = cree.json()["personne_id"]

    perdus = client.get("/api/v1/prospects?perdus=true").json()
    assert [e["nom"] for e in perdus["elements"]] == []

    tous = {e["id"]: e for e in client.get("/api/v1/prospects").json()["elements"]}
    conjoint = tous[conjoint_id]
    # Il reste dans la liste des prospects : c'est un contact du foyer, pas un
    # fantôme. Ce qui change, c'est qu'il ne porte plus aucune marque de perte.
    assert conjoint["etape"] is None
    assert conjoint["statut_opportunite"] is None
    assert conjoint["issue_perte"] is None
    assert conjoint["commentaire_perte"] is None
    # Le titulaire, lui, est bien dans le pipe.
    assert tous[str(titulaire.id)]["statut_opportunite"] == "en_cours"


def test_liste_filtre_perdus(client: TestClient, session: SessionSql) -> None:
    equipe = make_utilisateur(session)
    make_prospect_avec_opportunite(session, nom="Actif", conseiller_id=equipe.id)
    make_prospect_avec_opportunite(
        session, nom="Perdu", statut_opportunite="perdue", conseiller_id=equipe.id
    )

    corps = client.get(
        f"/api/v1/prospects?perdus=true&conseiller_id={equipe.id}"
    ).json()
    assert [e["nom"] for e in corps["elements"]] == ["PERDU"]
    assert corps["elements"][0]["etape"] is None

    tous = client.get(f"/api/v1/prospects?conseiller_id={equipe.id}").json()
    assert tous["total"] == 2


def test_reactivation_remet_le_prospect_dans_le_pipe(
    client: TestClient, session: SessionSql
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", statut_opportunite="perdue"
    )
    opportunite.motif_perte = "autre"
    opportunite.issue_perte = "report"
    opportunite.commentaire_perte = "À revoir dans six mois."
    session.flush()

    reponse = client.post(f"/api/v1/prospects/{personne.id}/reactivation")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["etape"] == "r1"

    session.expire_all()
    assert opportunite.statut == "en_cours"
    assert opportunite.motif_perte is None
    # L'issue et le commentaire s'effacent avec le motif, la
    # réactivation annule la perte entière.
    assert opportunite.issue_perte is None
    assert opportunite.commentaire_perte is None


def test_reactivation_sans_perte_409(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    reponse = client.post(f"/api/v1/prospects/{personne.id}/reactivation")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "deja_en_cours"


def test_reactivation_personne_sans_opportunite_409(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = client.post(f"/api/v1/prospects/{lead.id}/reactivation")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_pipe"


# ---------------------------------------------------------------------------
# Mise en pause : un prospect qui demande à être rappelé plus tard n'est pas
# perdu. La pause exige une date de relance, qui pose une relance dans
# l'agenda.
# ---------------------------------------------------------------------------

RELANCE = aujourdhui_paris() + timedelta(days=90)


def test_pause_date_relance_obligatoire_422(
    client: TestClient, session: SessionSql
) -> None:
    """La date est obligatoire : sans elle, rien n'est écrit."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    reponse = client.patch(f"/api/v1/prospects/{personne.id}/pause", json={})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"


def test_pause_date_relance_passee_409(
    client: TestClient, session: SessionSql
) -> None:
    """Même garde que le rendez-vous : on ne programme pas une
    relance dans le passé, elle n'apparaîtrait jamais dans l'agenda."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": HIER.isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "date_passee"
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"


def test_pause_sans_pipe_409(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(
        session, statut_opportunite="perdue"
    )
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": RELANCE.isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_pipe"


def test_filtre_en_pause_distinct_des_perdus(
    client: TestClient, session: SessionSql
) -> None:
    """Deux sorties du pipe voisines, deux populations disjointes : un mis en
    pause n'est pas un perdu, et réciproquement."""
    equipe = make_utilisateur(session)
    make_prospect_avec_opportunite(session, nom="MARCHAND", conseiller_id=equipe.id)
    make_prospect_avec_opportunite(
        session, nom="LAMBERT", statut_opportunite="perdue", conseiller_id=equipe.id
    )
    en_pause, _ = make_prospect_avec_opportunite(
        session, nom="DUMAS", conseiller_id=equipe.id
    )
    client.patch(
        f"/api/v1/prospects/{en_pause.id}/pause",
        json={"date_relance": RELANCE.isoformat()},
    )

    pauses = client.get(
        f"/api/v1/prospects?en_pause=true&conseiller_id={equipe.id}"
    ).json()
    assert [e["nom"] for e in pauses["elements"]] == ["DUMAS"]
    perdus = client.get(
        f"/api/v1/prospects?perdus=true&conseiller_id={equipe.id}"
    ).json()
    assert [e["nom"] for e in perdus["elements"]] == ["LAMBERT"]
    tous = client.get(f"/api/v1/prospects?conseiller_id={equipe.id}").json()
    assert tous["total"] == 3


def test_reprise_de_pause_remet_dans_le_pipe(
    client: TestClient, session: SessionSql
) -> None:
    """La sortie de pause est le même geste que la
    réactivation d'une perte : un seul mécanisme pour deux sorties."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": RELANCE.isoformat()},
    )

    reponse = client.post(f"/api/v1/prospects/{personne.id}/reactivation")
    assert reponse.status_code == 200
    assert reponse.json()["etape"] == "r1"
    assert reponse.json()["statut_opportunite"] == "en_cours"

    session.expire_all()
    assert opportunite.statut == "en_cours"
    # La date de relance s'efface avec la pause : le prospect est repris, il
    # n'attend plus.
    assert opportunite.date_relance is None


def _relances(session: SessionSql, opportunite_id: uuid.UUID) -> list[RendezVous]:
    """Les lignes d'agenda de type appel de l'opportunité : la relance écrite
    par la pause, et rien d'autre dans ces tests."""
    session.expire_all()
    return [rdv for rdv in _rendez_vous(session, opportunite_id) if rdv.type == "appel"]


def test_reprise_annule_la_relance_dans_l_agenda(
    client: TestClient, session: SessionSql
) -> None:
    """Défaut corrigé : la reprise effaçait `date_relance` et
    laissait la relance `planifie`. Le prospect était repris, mais l'appel du
    15 novembre restait dans la fiche et repartait dans l'agenda : le
    conseiller se voyait rappeler de relancer quelqu'un qu'il avait déjà
    repris. La relance n'aura pas lieu, la reprise la referme.

    Elle n'est pas supprimée : la ligne d'agenda est la SEULE trace durable de
    l'épisode de pause (`date_relance` s'efface, le statut de l'opportunité
    s'écrase), et un compte rendu a pu y être écrit."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": RELANCE.isoformat()},
    )

    client.post(f"/api/v1/prospects/{personne.id}/reactivation")

    relances = _relances(session, opportunite.id)
    assert [(r.date_prevue, r.statut) for r in relances] == [(RELANCE, "annule")]
    # L'historique de la fiche garde la ligne, annulée : le passé de la
    # pause reste lisible.
    fiche = client.get(f"/api/v1/personnes/{personne.id}/rendez-vous").json()
    assert [(e["type"], e["statut"]) for e in fiche["elements"]] == [
        ("appel", "annule")
    ]


def test_reprise_ne_reecrit_pas_une_relance_deja_honoree(
    client: TestClient, session: SessionSql
) -> None:
    """Une relance honorée est un FAIT : l'appel a eu lieu, la reprise en est
    souvent la conséquence directe. Même garde que `_rendez_vous_a_honorer`
    et `_dernier_rdv_planifie` : seule une ligne encore
    `planifie` se referme, jamais une ligne déjà qualifiée.

    Le scénario est celui d'une relance dont la date est PASSÉE : la pause
    interdit une date d'hier, le temps, lui, ne se laisse pas interdire."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", statut_opportunite="en_pause"
    )
    opportunite.date_relance = HIER
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="appel",
            date_prevue=HIER,
            statut="honore",
            date_realisee=HIER,
        )
    )
    session.flush()

    reponse = client.post(f"/api/v1/prospects/{personne.id}/reactivation")
    assert reponse.status_code == 200

    relances = _relances(session, opportunite.id)
    assert [(r.statut, r.date_realisee) for r in relances] == [("honore", HIER)]


def test_reprise_garde_le_debrief_ecrit_sur_la_relance(
    client: TestClient, session: SessionSql
) -> None:
    """Le conseiller a passé l'appel et écrit son compte rendu depuis la fiche
    sans que rien ne requalifie la ligne : elle est encore `planifie`,
    et elle porte un texte. La reprise la referme sans le perdre - argument
    décisif contre la suppression pure et simple de la ligne."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": RELANCE.isoformat()},
    )
    relance = _relances(session, opportunite.id)[0]
    client.patch(
        f"/api/v1/rendez-vous/{relance.id}",
        json={"commentaire": "Rappelé plus tôt que prévu, il repart avec nous."},
    )

    client.post(f"/api/v1/prospects/{personne.id}/reactivation")

    relances = _relances(session, opportunite.id)
    assert [(r.statut, r.commentaire) for r in relances] == [
        ("annule", "Rappelé plus tôt que prévu, il repart avec nous.")
    ]


def test_perte_refusee_sur_un_prospect_en_pause(
    client: TestClient, session: SessionSql
) -> None:
    """Chemin de la perte : marquer perdu exige une
    opportunité `en_cours`. Un prospect en pause passe donc forcément
    par la reprise, qui annule sa relance : aucune relance ne survit par ce
    chemin, et il n'y a rien à corriger côté perte. Le jour où la perte
    accepterait une opportunité en pause, ce test tombe et rappelle qu'elle
    devra refermer la relance elle aussi."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    client.patch(
        f"/api/v1/prospects/{personne.id}/pause",
        json={"date_relance": RELANCE.isoformat()},
    )

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/perte",
        json={
            "motif": "pas_interesse",
            "issue": "definitive",
            "commentaire": "Ne donne plus signe de vie.",
        },
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "pas_de_pipe"

    session.expire_all()
    assert opportunite.statut == "en_pause"
    assert [r.statut for r in _relances(session, opportunite.id)] == ["planifie"]


# ---------------------------------------------------------------------------
# GET /personnes/{id}/rendez-vous
# ---------------------------------------------------------------------------


def test_liste_rendez_vous_de_la_personne(
    client: TestClient, session: SessionSql
) -> None:
    """Première lecture de la table `rendez_vous` (longtemps écrite sans être
    affichée) : l'historique des RDV dans la fiche prospect."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    session.add_all([
        RendezVous(
            opportunite_id=opportunite.id, type="presentation",
            date_prevue=date(2026, 7, 1), statut="reporte",
        ),
        RendezVous(
            opportunite_id=opportunite.id, type="strategie",
            date_prevue=date(2026, 8, 20), statut="non_honore",
            motif_non_honore="prevenu_dernier_moment",
        ),
    ])
    session.flush()

    corps = client.get(f"/api/v1/personnes/{personne.id}/rendez-vous").json()
    assert [e["type"] for e in corps["elements"]] == ["strategie", "presentation"]
    element = corps["elements"][0]
    assert set(element) == {
        "id", "type", "date_prevue", "heure_prevue", "statut", "motif_non_honore",
        "commentaire", "titre", "created_at",
    }
    assert element["date_prevue"] == "2026-08-20"
    assert element["statut"] == "non_honore"
    assert element["motif_non_honore"] == "prevenu_dernier_moment"
    assert corps["elements"][1]["motif_non_honore"] is None


def test_liste_rendez_vous_personne_sans_rdv(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    corps = client.get(f"/api/v1/personnes/{lead.id}/rendez-vous").json()
    assert corps == {"elements": []}


def test_liste_rendez_vous_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    autre = make_cabinet(session)
    personne, _ = make_prospect_avec_opportunite(session, cabinet_id=autre.id)
    reponse = client.get(f"/api/v1/personnes/{personne.id}/rendez-vous")
    assert reponse.status_code == 404


def test_historique_expose_le_commentaire(
    session: SessionSql, client: TestClient
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=DEMAIN,
            statut="honore",
            commentaire="Client rassuré sur la liquidité.",
        )
    )
    session.flush()

    reponse = client.get(f"/api/v1/personnes/{personne.id}/rendez-vous")

    assert reponse.status_code == 200
    element = reponse.json()["elements"][0]
    assert element["commentaire"] == "Client rassuré sur la liquidité."


def test_modifier_le_commentaire_d_un_rendez_vous(
    session: SessionSql, client: TestClient
) -> None:
    """Le CGP complète son compte rendu au calme après le rendez-vous, et une
    faute de frappe n'est pas définitive."""
    _, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="strategie",
        date_prevue=DEMAIN,
        statut="honore",
        commentaire="Note trop courte",
    )
    session.add(rdv)
    session.flush()

    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}",
        json={"commentaire": "  Note complétée après coup.  "},
    )

    assert reponse.status_code == 200
    assert reponse.json()["commentaire"] == "Note complétée après coup."
    session.expire_all()
    assert rdv.commentaire == "Note complétée après coup."


def test_effacer_le_commentaire_d_un_rendez_vous(
    session: SessionSql, client: TestClient
) -> None:
    _, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="strategie",
        date_prevue=DEMAIN,
        statut="honore",
        commentaire="À effacer",
    )
    session.add(rdv)
    session.flush()

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"commentaire": None})

    assert reponse.status_code == 200
    assert reponse.json()["commentaire"] is None
    session.expire_all()
    assert rdv.commentaire is None


def test_corps_vide_ne_touche_pas_au_commentaire(
    session: SessionSql, client: TestClient
) -> None:
    """`{}` = champ non fourni : contrairement à `{"commentaire": null}`, ça
    ne doit rien effacer."""
    _, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="strategie",
        date_prevue=DEMAIN,
        statut="honore",
        commentaire="Intact",
    )
    session.add(rdv)
    session.flush()

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={})

    assert reponse.status_code == 200
    assert reponse.json()["commentaire"] == "Intact"
    session.expire_all()
    assert rdv.commentaire == "Intact"


def test_modifier_une_saisie_blanche_efface_le_commentaire(
    session: SessionSql, client: TestClient
) -> None:
    """Contrairement à `{}`, une saisie blanche EST un geste explicite :
    elle efface le commentaire."""
    _, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="strategie",
        date_prevue=DEMAIN,
        statut="honore",
        commentaire="À effacer",
    )
    session.add(rdv)
    session.flush()

    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"commentaire": "   "}
    )

    assert reponse.status_code == 200
    assert reponse.json()["commentaire"] is None
    session.expire_all()
    assert rdv.commentaire is None


def test_modifier_un_commentaire_hors_perimetre_404(
    session: SessionSql, client: TestClient
) -> None:
    autre = make_cabinet(session)
    _, opportunite = make_prospect_avec_opportunite(session, cabinet_id=autre.id)
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="presentation",
        date_prevue=DEMAIN,
        statut="planifie",
        commentaire="Intact",
    )
    session.add(rdv)
    session.flush()

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"commentaire": "vu"})

    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"
    session.expire_all()
    assert rdv.commentaire == "Intact"
    inexistant = client.patch(
        f"/api/v1/rendez-vous/{uuid.uuid4()}", json={"commentaire": "vu"}
    )
    assert inexistant.status_code == 404


def test_modifier_un_commentaire_trop_long_refuse(
    session: SessionSql, client: TestClient
) -> None:
    _, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type="strategie",
        date_prevue=DEMAIN,
        statut="honore",
    )
    session.add(rdv)
    session.flush()

    # 4000 passe, 4001 est refusé.
    assert client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"commentaire": "x" * 4000}
    ).status_code == 200
    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"commentaire": "x" * 4001}
    )

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


# Heure optionnelle des rendez-vous
# ---------------------------------------------------------------------------


def test_promotion_pose_l_heure_du_rendez_vous(
    session: SessionSql, client: TestClient
) -> None:
    """L'heure se choisit avec la date, en
    option, et suit le rendez-vous (opportunité et ligne d'historique)."""
    lead = make_lead(session, statut_lead="rdv_pris")

    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": "2026-09-10", "etape": "r0", "heure_rdv": "14:30"},
    )

    assert reponse.status_code == 200
    assert reponse.json()["heure_prochain_rdv"] == "14:30:00"
    opportunite = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == lead.id)
    ).scalar_one()
    assert opportunite.heure_prochain_rdv == time(14, 30)
    assert _rendez_vous(session, opportunite.id)[0].heure_prevue == time(14, 30)


def test_promotion_sans_heure(session: SessionSql, client: TestClient) -> None:
    lead = make_lead(session, statut_lead="rdv_pris")

    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": "2026-09-10", "etape": "r0"},
    )

    assert reponse.status_code == 200
    assert reponse.json()["heure_prochain_rdv"] is None


def test_changement_etape_pose_l_heure(
    session: SessionSql, client: TestClient
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r_moins_1", date_prochain_rdv=DEMAIN
    )
    opportunite.heure_prochain_rdv = time(9, 0)

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r0", "date_rdv": DEMAIN.isoformat(),
            "heure_rdv": "15:00", "potentiel_confirme": True,
        },
    )

    assert reponse.status_code == 200
    assert reponse.json()["heure_prochain_rdv"] == "15:00:00"
    session.expire_all()
    assert opportunite.heure_prochain_rdv == time(15, 0)
    planifies = [
        r for r in _rendez_vous(session, opportunite.id) if r.statut == "planifie"
    ]
    assert [r.heure_prevue for r in planifies] == [time(15, 0)]


def test_changement_etape_sans_heure_efface_l_ancienne(
    session: SessionSql, client: TestClient
) -> None:
    """L'heure est écrasée avec la date (même sémantique de scalaire) : un
    changement d'étape sans heure ne traîne pas celle du rendez-vous quitté."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r_moins_1", date_prochain_rdv=DEMAIN
    )
    opportunite.heure_prochain_rdv = time(9, 0)

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r0", "date_rdv": DEMAIN.isoformat(),
            "potentiel_confirme": True,
        },
    )

    assert reponse.status_code == 200
    assert reponse.json()["heure_prochain_rdv"] is None
    session.expire_all()
    assert opportunite.heure_prochain_rdv is None


def test_report_pose_l_heure(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    session.add(
        RendezVous(
            opportunite_id=opportunite.id, type="strategie",
            date_prevue=DEMAIN, statut="planifie", heure_prevue=time(9, 0),
        )
    )
    session.flush()

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": DEMAIN.isoformat(), "heure_rdv": "10:15"},
    )

    assert reponse.status_code == 200
    assert reponse.json()["heure_prochain_rdv"] == "10:15:00"
    session.expire_all()
    assert opportunite.heure_prochain_rdv == time(10, 15)
    par_statut = {r.statut: r for r in _rendez_vous(session, opportunite.id)}
    assert par_statut["planifie"].heure_prevue == time(10, 15)
    # La ligne reportée garde son heure d'origine : c'est de l'historique.
    assert par_statut["reporte"].heure_prevue == time(9, 0)


def test_no_show_efface_l_heure(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    opportunite.heure_prochain_rdv = time(9, 0)
    session.add(
        RendezVous(
            opportunite_id=opportunite.id, type="strategie",
            date_prevue=AUJOURDHUI, statut="planifie", heure_prevue=time(9, 0),
        )
    )
    session.flush()

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )

    assert reponse.status_code == 200
    session.expire_all()
    assert opportunite.heure_prochain_rdv is None


# Déduction du cabinet depuis le conseiller : un compte
# multi-cabinets (admin, responsable) créait un 409 cabinet_ambigu dès que
# le formulaire n'envoyait pas de cabinet ; si le conseiller désigné n'est
# rattaché qu'à un seul cabinet visible, ce cabinet est le rattachement.


def _rattacher_dev_a_un_second_cabinet(session: SessionSql, utilisateur_dev):
    from app.models.organisation import UtilisateurCabinet

    autre = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=autre.id, role="conseiller"
        )
    )
    session.flush()
    # Rendu au lieu d'être requêté ensuite au hasard : sur une base seedée,
    # une requête "premier cabinet actif != ID_CABINET_DEV" peut retomber sur
    # un cabinet posé par seed_demo plutôt que sur celui que ce test vient de
    # créer et de rattacher.
    return autre


def test_creation_prospect_cabinet_deduit_du_conseiller(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    _rattacher_dev_a_un_second_cabinet(session, utilisateur_dev)
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))

    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "Luc", "nom": "Roy", "conseiller_id": str(conseiller.id)},
    )

    assert reponse.status_code == 201, reponse.text
    personne = session.get(Personne, uuid.UUID(reponse.json()["id"]))
    assert personne.cabinet_id == ID_CABINET_DEV


def test_creation_prospect_sans_conseiller_reste_ambigue(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    _rattacher_dev_a_un_second_cabinet(session, utilisateur_dev)

    reponse = client.post("/api/v1/prospects", json={"prenom": "Luc", "nom": "Roy"})

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "cabinet_ambigu"


def test_un_cabinet_desactive_ne_rend_pas_la_creation_ambigue(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Défaut corrigé : le rattachement à un cabinet DÉSACTIVÉ rendait
    la création impossible depuis l'écran.

    `/referentiel/cabinets` ne sert que les cabinets actifs : le front en
    voyait donc UN et cachait son sélecteur, pendant que le périmètre en
    comptait DEUX et rendait 409 `cabinet_ambigu`. Cul-de-sac complet, sans
    même un champ pour trancher.

    Un cabinet désactivé ne reçoit plus de créations (règle déjà tenue pour la déduction
    depuis le conseiller) : il ne
    compte donc pas non plus dans l'ambiguïté. Le référentiel et le défaut
    comptent enfin la même chose."""
    autre = _rattacher_dev_a_un_second_cabinet(session, utilisateur_dev)
    # Le second cabinet ferme : il reste visible (ses dossiers aussi), mais
    # il n'est plus une cible de création.
    autre.statut = "inactif"
    session.flush()

    reponse = client.post("/api/v1/prospects", json={"prenom": "Luc", "nom": "Roy"})

    assert reponse.status_code == 201, reponse.text
    personne = session.get(Personne, uuid.UUID(reponse.json()["id"]))
    assert personne.cabinet_id == ID_CABINET_DEV


def test_creation_prospect_conseiller_multi_cabinets_reste_ambigue(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Le conseiller rattaché à plusieurs cabinets visibles ne tranche rien :
    l'ambiguïté demeure, le 409 aussi."""
    from app.models.organisation import Cabinet, UtilisateurCabinet
    from tests.socle import ID_CABINET_DEV

    autre = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=autre.id, role="conseiller"
        )
    )
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    session.add(
        UtilisateurCabinet(
            utilisateur_id=conseiller.id, cabinet_id=autre.id, role="conseiller"
        )
    )
    session.flush()

    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "Luc", "nom": "Roy", "conseiller_id": str(conseiller.id)},
    )

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "cabinet_ambigu"


def test_creation_prospect_directe_avec_heure(
    session: SessionSql, client: TestClient
) -> None:
    reponse = client.post(
        "/api/v1/prospects",
        json={
            "prenom": "Luc", "nom": "Roy",
            "date_rdv": DEMAIN.isoformat(), "heure_rdv": "09:30",
        },
    )

    assert reponse.status_code == 201
    assert reponse.json()["heure_prochain_rdv"] == "09:30:00"


def test_creation_prospect_heure_sans_date_refusee(
    session: SessionSql, client: TestClient
) -> None:
    """Une heure sans date ne désigne aucun rendez-vous : 422 plutôt qu'un
    silence qui la perdrait."""
    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "Luc", "nom": "Roy", "heure_rdv": "09:30"},
    )

    assert reponse.status_code == 422


def test_liste_rendez_vous_expose_l_heure(
    session: SessionSql, client: TestClient
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    session.add(
        RendezVous(
            opportunite_id=opportunite.id, type="strategie",
            date_prevue=DEMAIN, statut="planifie", heure_prevue=time(14, 30),
        )
    )
    session.flush()

    element = client.get(
        f"/api/v1/personnes/{personne.id}/rendez-vous"
    ).json()["elements"][0]
    assert element["heure_prevue"] == "14:30:00"


# POST /personnes/{id}/rendez-vous
# ---------------------------------------------------------------------------


def test_journal_affiche_le_rendez_vous_hors_pipe(
    client: TestClient, session: SessionSql
) -> None:
    """Le journal de la fiche libelle le rendez-vous libre par son
    type, sans le préfixe d'étape des rendez-vous du pipe."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    session.add(
        RendezVous(
            opportunite_id=opportunite.id, type="appel",
            date_prevue=HIER, statut="honore",
        )
    )
    session.flush()

    corps = client.get(f"/api/v1/personnes/{personne.id}/journal").json()
    libelles = [e["libelle"] for e in corps["elements"] if e["type"] == "rdv"]
    assert libelles == ["Appel (honoré)"]


# ---------------------------------------------------------------------------
# Un RDV hors pipe ne touche jamais la logique du pipe :
# report, no-show, badge rdv_manque et réactivation ne lisent que les types
# d'étape.
# ---------------------------------------------------------------------------


def test_no_show_ignore_le_rdv_hors_pipe(
    client: TestClient, session: SessionSql
) -> None:
    """Un appel honoré consigné après le RDV planifié du pipe ne doit pas
    faire répondre 409 pas_de_rdv au lapin : le RDV du pipe est bien là."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN
    )
    pipe = RendezVous(
        opportunite_id=opportunite.id, type="strategie",
        date_prevue=AUJOURDHUI, statut="planifie",
        created_at=sa.func.now() - timedelta(hours=2),
    )
    appel = RendezVous(
        opportunite_id=opportunite.id, type="appel",
        date_prevue=HIER, statut="honore",
        created_at=sa.func.now() - timedelta(hours=1),
    )
    session.add_all([pipe, appel])
    session.flush()

    reponse = client.post(
        f"/api/v1/prospects/{personne.id}/rdv/no-show",
        json={"motif": "sans_nouvelle"},
    )
    assert reponse.status_code == 200
    assert reponse.json()["rdv_manque"] is True

    session.expire_all()
    assert pipe.statut == "non_honore"
    assert pipe.motif_non_honore == "sans_nouvelle"
    assert appel.statut == "honore"
    assert appel.motif_non_honore is None


def test_badge_rdv_manque_survit_a_un_appel_honore(
    client: TestClient, session: SessionSql
) -> None:
    """Le badge lapin lit le dernier RDV DU PIPE : un appel honoré
    consigné après le lapin ne l'efface pas."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", nom="BadgeLapinAppel"
    )
    session.add_all([
        RendezVous(
            opportunite_id=opportunite.id, type="strategie",
            date_prevue=HIER, statut="non_honore",
            created_at=sa.func.now() - timedelta(hours=2),
        ),
        RendezVous(
            opportunite_id=opportunite.id, type="appel",
            date_prevue=HIER, statut="honore",
            created_at=sa.func.now() - timedelta(hours=1),
        ),
    ])
    session.flush()

    corps = client.get("/api/v1/prospects?recherche=BadgeLapinAppel").json()
    assert [e["rdv_manque"] for e in corps["elements"]] == [True]


def test_reactivation_ignore_le_rdv_hors_pipe(
    client: TestClient, session: SessionSql
) -> None:
    """La réactivation fait revivre le rappel du RDV DU PIPE, jamais
    celui d'un appel consigné entre-temps."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", statut_opportunite="perdue"
    )
    pipe = RendezVous(
        opportunite_id=opportunite.id, type="strategie",
        date_prevue=DEMAIN + timedelta(days=7), statut="planifie",
        created_at=sa.func.now() - timedelta(hours=2),
    )
    appel = RendezVous(
        opportunite_id=opportunite.id, type="appel",
        date_prevue=DEMAIN + timedelta(days=20), statut="planifie",
        created_at=sa.func.now() - timedelta(hours=1),
    )
    session.add_all([pipe, appel])
    session.flush()

    reponse = client.post(f"/api/v1/prospects/{personne.id}/reactivation")
    assert reponse.status_code == 200

    rappels = list(
        session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "rappel_veille",
                EmailProgramme.statut == "en_attente",
            )
        ).scalars()
    )
    assert [r.rendez_vous_id for r in rappels] == [pipe.id]


# ---------------------------------------------------------------------------
# GET /crm/rendez-vous-a-venir
# ---------------------------------------------------------------------------

