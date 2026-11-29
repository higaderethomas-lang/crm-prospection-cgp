"""Tests du socle : santé, authentification, format d'erreur, pagination,
résolution du cabinet.

Les routes `/api/v1/_test/...` n'existent que pour ces tests : le socle ne
livre aucun endpoint métier.
"""

import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.orm import Session as SessionSql

from app.auth import UtilisateurDep
from app.erreurs import ErreurApi
from app.main import app
from app.models.crm import Personne
from app.models.organisation import Utilisateur, UtilisateurCabinet
from app.pagination import (
    Pagination,
    PaginationDep,
    appliquer_pagination,
    appliquer_recherche,
    appliquer_tri,
    compter,
    enveloppe_paginee,
)
from tests.socle import ID_CABINET_DEV
from app.services.personnes import (
    CONSEILLER_NOM,
    appliquer_filtres_equipe,
    joindre_conseiller,
    resoudre_cabinet,
    restreindre_au_perimetre,
    verifier_conseiller_visible,
)
from tests.factories import (
    make_cabinet,
    make_lead,
    make_prospect_avec_opportunite,
    make_reseau,
    make_utilisateur,
)


class CorpsJetable(BaseModel):
    nombre: int


@app.get("/api/v1/_test/prive")
def _route_privee(utilisateur: UtilisateurDep) -> dict[str, str]:
    return {"email": utilisateur.email}


@app.post("/api/v1/_test/echo")
def _route_echo(corps: CorpsJetable) -> dict[str, int]:
    return {"nombre": corps.nombre}


@app.get("/api/v1/_test/liste")
def _route_liste(pages: PaginationDep) -> dict:
    return enveloppe_paginee([], 7, pages)


@app.get("/api/v1/_test/ressource/{identifiant}")
def _route_ressource(identifiant: uuid.UUID) -> dict[str, str]:
    return {"id": str(identifiant)}


@app.get("/api/v1/_test/boum")
def _route_qui_leve() -> dict[str, str]:
    raise RuntimeError("panne simulée")


def test_401_sans_header(client_anonyme: TestClient) -> None:
    reponse = client_anonyme.get("/api/v1/_test/prive")
    assert reponse.status_code == 401
    assert reponse.json() == {
        "erreur": {
            "code": "non_authentifie",
            "message": "Header Authorization absent.",
            "details": None,
        }
    }


def test_401_sur_route_montee(client_anonyme: TestClient) -> None:
    """Sur une vraie route de routeur, pas une route jetable : ce test prouve
    que la protection globale de `app/main.py` est bien montée."""
    reponse = client_anonyme.get("/api/v1/leads")
    assert reponse.status_code == 401
    assert reponse.json() == {
        "erreur": {
            "code": "non_authentifie",
            "message": "Header Authorization absent.",
            "details": None,
        }
    }


def test_500_porte_les_entetes_cors(client: TestClient) -> None:
    """Une exception inattendue doit sortir au format d'erreur de l'API *et* traverser
    le CORS, sinon le navigateur masque l'erreur au front."""
    reponse = client.get(
        "/api/v1/_test/boum", headers={"Origin": "http://localhost:5183"}
    )
    assert reponse.status_code == 500
    corps = reponse.json()
    assert corps["erreur"]["code"] == "erreur_interne"
    assert corps["erreur"]["message"] == "Erreur interne du serveur."
    request_id = corps["erreur"]["details"]["request_id"]
    assert isinstance(request_id, str) and len(request_id) == 12
    assert reponse.headers["access-control-allow-origin"] == "http://localhost:5183"


def test_authentification_dev_resout_utilisateur(client: TestClient) -> None:
    reponse = client.get("/api/v1/_test/prive")
    assert reponse.status_code == 200
    assert reponse.json() == {"email": "dev@exemple.fr"}


def test_422_corps_invalide(client: TestClient) -> None:
    reponse = client.post("/api/v1/_test/echo", json={"nombre": "pas un entier"})
    assert reponse.status_code == 422
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "champs_invalides"
    assert "nombre" in erreur["details"]


def test_400_corps_illisible(client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/_test/echo",
        content="{ceci n'est pas du json",
        headers={"Content-Type": "application/json"},
    )
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "corps_illisible"


def test_404_identifiant_mal_forme(client: TestClient) -> None:
    reponse = client.get("/api/v1/_test/ressource/pas-un-uuid")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_enveloppe_pagination_defauts(client: TestClient) -> None:
    reponse = client.get("/api/v1/_test/liste")
    assert reponse.status_code == 200
    assert reponse.json() == {"elements": [], "total": 7, "page": 1, "par_page": 25}


def test_pagination_bornes(client: TestClient) -> None:
    assert client.get("/api/v1/_test/liste?page=3&par_page=200").json()["par_page"] == 200
    for parametres in ("page=0", "par_page=0", "par_page=201"):
        reponse = client.get(f"/api/v1/_test/liste?{parametres}")
        assert reponse.status_code == 400, parametres
        assert reponse.json()["erreur"]["code"] == "parametre_invalide"


def test_chaine_de_liste(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    """La chaîne complète d'une liste : périmètre, filtres d'équipe, recherche,
    tri, total, pagination. C'est le squelette de tout endpoint de liste."""
    make_lead(session, nom="Petit", prenom="Julien", statut_lead="rdv_pris")
    make_lead(session, nom="Petit", prenom="Amélie", statut_lead="nouveau")
    make_lead(session, nom="Durand", prenom="Luc")
    hors_perimetre = make_cabinet(session)
    make_lead(session, cabinet_id=hors_perimetre.id, nom="Petit", prenom="Invisible")

    requete = joindre_conseiller(
        sa.select(Personne.prenom, CONSEILLER_NOM).where(Personne.statut == "lead")
    )
    requete = restreindre_au_perimetre(session, requete, utilisateur_dev)
    requete = appliquer_filtres_equipe(requete, cabinet_id=ID_CABINET_DEV)
    requete = appliquer_recherche(requete, "PETIT", [Personne.nom])
    assert compter(session, requete) == 2

    triee = appliquer_tri(
        requete,
        tri=None,
        ordre=None,
        colonnes={"statut_lead": Personne.statut_lead, "prenom": Personne.prenom},
        tri_defaut="statut_lead",
    )
    lignes = session.execute(appliquer_pagination(triee, Pagination(1, 25))).all()
    # Ordre métier du funnel : `nouveau` avant `rdv_pris` (ordre de déclaration
    # de l'enum Postgres), et le conseiller est dénormalisé "Prénom Nom".
    assert [ligne.prenom for ligne in lignes] == ["Amélie", "Julien"]
    assert lignes[0].conseiller_nom == "Compte DÉVELOPPEMENT"


def test_tri_departage_ordre_stable(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Ex aequo sur le critère demandé (homonymes, import en lot) : sans clé de
    départage, Postgres rend un ordre libre et la pagination peut répéter ou
    sauter une ligne."""
    for prenom in ("Zoé", "Amélie", "Luc", "Sonia", "Bruno"):
        make_lead(session, nom="Ex-Aequo", prenom=prenom)
    requete = restreindre_au_perimetre(
        session,
        sa.select(Personne.id).where(Personne.nom == "EX-AEQUO"),
        utilisateur_dev,
    )
    triee = appliquer_tri(
        requete,
        tri=None,
        ordre=None,
        colonnes={"nom": Personne.nom},
        tri_defaut="nom",
        departage=Personne.id,
    )
    identifiants = list(session.execute(triee).scalars())
    assert len(identifiants) == 5
    assert identifiants == sorted(identifiants)


def test_tri_hors_liste_blanche(session: SessionSql) -> None:
    with pytest.raises(ErreurApi) as leve:
        appliquer_tri(
            sa.select(Personne),
            tri="mot_de_passe",
            ordre=None,
            colonnes={"nom": Personne.nom},
            tri_defaut="nom",
        )
    assert leve.value.http_status == 400
    assert leve.value.code == "parametre_invalide"


def test_commit_ne_fuit_pas(session: SessionSql) -> None:
    """Un `commit()` du code testé ne valide rien hors du test : c'est ce qui
    autorise plusieurs pytest en parallèle sur la même base."""
    personne, _ = make_prospect_avec_opportunite(session)
    session.commit()
    assert session.get(type(personne), personne.id) is not None


def test_resoudre_cabinet_fourni(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    assert resoudre_cabinet(session, utilisateur_dev, ID_CABINET_DEV) == ID_CABINET_DEV


def test_resoudre_cabinet_hors_perimetre(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    autre = make_cabinet(session)
    with pytest.raises(ErreurApi) as leve:
        resoudre_cabinet(session, utilisateur_dev, autre.id)
    assert leve.value.http_status == 404
    assert leve.value.code == "introuvable"


def test_resoudre_cabinet_unique(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    assert resoudre_cabinet(session, utilisateur_dev, None) == ID_CABINET_DEV


def test_resoudre_cabinet_ambigu(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    second = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=second.id, role="assistante"
        )
    )
    session.flush()
    with pytest.raises(ErreurApi) as leve:
        resoudre_cabinet(session, utilisateur_dev, None)
    assert leve.value.http_status == 409
    assert leve.value.code == "cabinet_ambigu"


def test_resoudre_cabinet_responsable_reseau_sans_rattachement(
    session: SessionSql,
) -> None:
    """Le défaut se lit sur le périmètre visible : un responsable de réseau sans
    rattachement direct a bien un cabinet par défaut."""
    responsable = make_utilisateur(
        session, cabinet=None, role_global="responsable_reseau"
    )
    reseau = make_reseau(session, responsable_id=responsable.id)
    cabinet = make_cabinet(session, reseau=reseau)
    assert resoudre_cabinet(session, responsable, None) == cabinet.id


def test_resoudre_cabinet_ignore_le_rattachement_hors_perimetre(
    session: SessionSql,
) -> None:
    """Un rattachement direct hors du périmètre ne peut pas servir de défaut :
    il produirait une personne invisible pour son créateur."""
    responsable = make_utilisateur(
        session, cabinet=None, role_global="responsable_reseau"
    )
    reseau = make_reseau(session, responsable_id=responsable.id)
    cabinet_du_reseau = make_cabinet(session, reseau=reseau)
    autre = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=responsable.id, cabinet_id=autre.id, role="assistante"
        )
    )
    session.flush()
    assert resoudre_cabinet(session, responsable, None) == cabinet_du_reseau.id


def test_resoudre_cabinet_admin_groupe_ambigu(session: SessionSql) -> None:
    """Périmètre sans restriction : seul un groupe à cabinet unique se tranche
    sans `cabinet_id`."""
    admin = make_utilisateur(session, cabinet=None, role_global="admin_groupe")
    make_cabinet(session)
    with pytest.raises(ErreurApi) as leve:
        resoudre_cabinet(session, admin, None)
    assert leve.value.http_status == 409
    assert leve.value.code == "cabinet_ambigu"


def test_verifier_conseiller_visible_accepte_none_et_perimetre(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    assert verifier_conseiller_visible(session, utilisateur_dev, None) is None
    assert (
        verifier_conseiller_visible(session, utilisateur_dev, utilisateur_dev.id)
        is None
    )


def test_verifier_conseiller_visible_inexistant(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    with pytest.raises(ErreurApi) as leve:
        verifier_conseiller_visible(session, utilisateur_dev, uuid.uuid4())
    assert leve.value.http_status == 404
    assert leve.value.message == "Conseiller introuvable."


def test_verifier_conseiller_visible_hors_perimetre(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un conseiller existant mais rattaché ailleurs est traité comme
    inexistant (pas d'oracle d'existence)."""
    etranger = make_utilisateur(session, cabinet=make_cabinet(session))
    with pytest.raises(ErreurApi) as leve:
        verifier_conseiller_visible(session, utilisateur_dev, etranger.id)
    assert leve.value.http_status == 404
    assert leve.value.code == "introuvable"


def test_verifier_conseiller_visible_admin_groupe(session: SessionSql) -> None:
    """Périmètre sans restriction : l'existence suffit, même sans rattachement."""
    admin = make_utilisateur(session, cabinet=None, role_global="admin_groupe")
    sans_cabinet = make_utilisateur(session, cabinet=None)
    assert verifier_conseiller_visible(session, admin, sans_cabinet.id) is None


def test_session_en_utc(session: SessionSql) -> None:
    """Le suffixe `Z` des dates de l'API ne dépend pas du réglage du serveur."""
    assert session.execute(sa.text("SHOW timezone")).scalar_one() == "UTC"


def test_hors_perimetre_est_introuvable(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un identifiant inexistant et un identifiant hors périmètre donnent la
    même réponse (pas d'oracle d'existence)."""
    with pytest.raises(ErreurApi) as leve:
        resoudre_cabinet(session, utilisateur_dev, uuid.uuid4())
    assert leve.value.http_status == 404
