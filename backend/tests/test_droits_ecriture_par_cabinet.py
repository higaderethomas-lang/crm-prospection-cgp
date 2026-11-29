"""Le droit d'écrire un dossier se lit sur le rattachement AU CABINET DU
DOSSIER.

Le piège : `conseiller_impose`, en écriture, rendrait un seul booléen pour
l'utilisateur entier. Responsable conformité du cabinet A et titulaire (ou
assistante) du cabinet B, il écrirait tout A : le rôle de B ouvrirait
l'écriture de A. Même chose pour un conseiller de A titulaire de B, qui
écrirait les portefeuilles de ses confrères de A.

La règle, cabinet par cabinet :

- titulaire ou assistante du cabinet : le cabinet entier ;
- conseiller du cabinet (cumul conformité ou non) : son portefeuille et les
  non attribués ;
- responsable conformité du cabinet, sans autre rôle : rien.

Chaque rôle se teste en lecture ET en écriture : la lecture du cabinet A
reste ouverte au responsable conformité de A.
"""

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Cabinet, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV
from tests.conftest import signer_jeton
from tests.factories import (
    make_cabinet,
    make_lead,
    make_utilisateur,
)


def _entetes(utilisateur) -> dict:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


def _rattacher(session: SessionSql, utilisateur, cabinet, role: str, **cumuls) -> None:
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur.id, cabinet_id=cabinet.id, role=role, **cumuls
        )
    )
    session.flush()


@pytest.fixture
def deux_cabinets(session: SessionSql) -> dict:
    """Cabinet A (celui du dev) : Cyril PICARD, conseiller, porte Jules
    GAUTHIER ; un lead non attribué, Jacques RENAUD. Cabinet B : Jordan ROLLAND,
    conseiller, porte Denis TEXIER. Basile AUBERT, l'utilisateur à deux casquettes, est posé par
    chaque test."""
    cabinet_a = session.get(Cabinet, ID_CABINET_DEV)
    cabinet_b = make_cabinet(session, nom="Cabinet Sorel")
    confrere_a = make_utilisateur(session, cabinet_a, "conseiller", nom="PICARD", prenom="Cyril")
    conseiller_b = make_utilisateur(session, cabinet_b, "conseiller", nom="ROLLAND", prenom="Jordan")
    client_a = make_lead(session, cabinet_a.id, confrere_a.id, nom="GAUTHIER", prenom="Jules")
    libre_a = make_lead(session, cabinet_a.id, None, nom="RENAUD", prenom="Jacques")
    client_b = make_lead(session, cabinet_b.id, conseiller_b.id, nom="TEXIER", prenom="Denis")
    return {
        "a": cabinet_a, "b": cabinet_b,
        "confrere_a": confrere_a, "conseiller_b": conseiller_b,
        "client_a": client_a, "libre_a": libre_a, "client_b": client_b,
    }


def _ackman(session: SessionSql, e: dict, role_a: str, role_b: str, **cumuls_a):
    aubert = make_utilisateur(session, None, nom="AUBERT", prenom="Basile")
    _rattacher(session, aubert, e["a"], role_a, **cumuls_a)
    _rattacher(session, aubert, e["b"], role_b)
    return aubert


def _gestes_sur(e: dict, cote: str) -> list[tuple]:
    personne = e[f"client_{cote}"]
    return [
        ("PATCH", f"/api/v1/leads/{personne.id}", {"ville": "Réécrite"}),
        ("PATCH", f"/api/v1/personnes/{personne.id}/conseiller", {"conseiller_id": None}),
        ("DELETE", f"/api/v1/personnes/{personne.id}", None),
    ]


def _ville(session: SessionSql, personne) -> str | None:
    session.expire_all()
    return session.get(Personne, personne.id).ville


@pytest.mark.parametrize("role_b", ["titulaire", "assistante"])
def test_le_responsable_conformite_de_a_n_ecrit_pas_a_par_son_role_dans_b(
    client: TestClient, session: SessionSql, deux_cabinets: dict, role_b: str
) -> None:
    """Le rôle de B n'ouvre pas l'écriture de A. Le
    dossier de A se lit (contrôle), il ne se réécrit pas : 404 du périmètre
    d'écriture, et rien n'a bougé."""
    e = deux_cabinets
    aubert = _ackman(session, e, "responsable_conformite", role_b)
    entetes = _entetes(aubert)

    # Lecture de A : ouverte, c'est le contrôle.
    assert client.get(
        f"/api/v1/personnes/{e['client_a'].id}/fiche-patrimoniale", headers=entetes
    ).status_code == 200
    assert client.get(
        f"/api/v1/personnes/{e['client_a'].id}/journal", headers=entetes
    ).status_code == 200

    for methode, chemin, corps in _gestes_sur(e, "a"):
        reponse = client.request(methode, chemin, json=corps, headers=entetes)
        assert reponse.status_code == 404, (methode, chemin, reponse.status_code, reponse.text[:200])
    # Même le non attribué de A : la conformité seule n'écrit rien.
    reponse = client.delete(f"/api/v1/personnes/{e['libre_a'].id}", headers=entetes)
    assert reponse.status_code == 404, reponse.text[:200]

    assert _ville(session, e["client_a"]) != "Réécrite"
    assert session.get(Personne, e["client_a"].id).conseiller_id == e["confrere_a"].id
    assert session.get(Personne, e["libre_a"].id) is not None

    # B s'écrit en entier, portefeuille du conseiller de B compris.
    reponse = client.patch(
        f"/api/v1/leads/{e['client_b'].id}", json={"ville": "Revue"}, headers=entetes
    )
    assert reponse.status_code == 200, reponse.text[:200]
    reponse = client.patch(
        f"/api/v1/personnes/{e['client_b'].id}/conseiller",
        json={"conseiller_id": str(e["conseiller_b"].id)}, headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text[:200]


def test_le_responsable_conformite_de_a_ne_cree_pas_dans_a(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    """Créer un lead dans A, même sans conseiller : refusé avant toute
    écriture (403, une capacité sur un cabinet visible). Dans B, accepté."""
    e = deux_cabinets
    aubert = _ackman(session, e, "responsable_conformite", "titulaire")
    corps = {"nom": "BOYER", "prenom": "Jacques", "telephone": "06 11 22 33 44"}
    refus = client.post(
        "/api/v1/leads", json={**corps, "cabinet_id": str(e["a"].id)}, headers=_entetes(aubert)
    )
    assert refus.status_code == 403, refus.text
    assert refus.json()["erreur"]["code"] == "acces_interdit"
    assert session.execute(
        sa.select(sa.func.count()).select_from(Personne).where(Personne.nom == "BOYER")
    ).scalar_one() == 0
    accepte = client.post(
        "/api/v1/leads",
        json={**corps, "cabinet_id": str(e["b"].id), "conseiller_id": str(e["conseiller_b"].id)},
        headers=_entetes(aubert),
    )
    assert accepte.status_code == 201, accepte.text


def test_le_conseiller_de_a_titulaire_de_b_n_ecrit_que_son_portefeuille_dans_a(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    """Conseiller de A (cumul conformité : il LIT tout A) et titulaire de B :
    dans A, son portefeuille et les non attribués ; le portefeuille de son
    confrère de A rend 404, l'affectation à ce confrère 403. Dans B, tout."""
    e = deux_cabinets
    aubert = _ackman(session, e, "conseiller", "titulaire", responsable_conformite=True)
    entetes = _entetes(aubert)
    sien = make_lead(session, e["a"].id, aubert.id, nom="GUILLOT", prenom="Bruno")

    assert client.get(
        f"/api/v1/personnes/{e['client_a'].id}/fiche-patrimoniale", headers=entetes
    ).status_code == 200
    for methode, chemin, corps in _gestes_sur(e, "a"):
        reponse = client.request(methode, chemin, json=corps, headers=entetes)
        assert reponse.status_code == 404, (methode, chemin, reponse.status_code, reponse.text[:200])

    assert client.patch(
        f"/api/v1/leads/{sien.id}", json={"ville": "Revue"}, headers=entetes
    ).status_code == 200
    # Le non attribué de A : il le prend, à lui seul.
    refus = client.patch(
        f"/api/v1/personnes/{e['libre_a'].id}/conseiller",
        json={"conseiller_id": str(e["confrere_a"].id)}, headers=entetes,
    )
    assert refus.status_code == 403, refus.text[:200]
    assert client.patch(
        f"/api/v1/personnes/{e['libre_a'].id}/conseiller",
        json={"conseiller_id": str(aubert.id)}, headers=entetes,
    ).status_code == 200
    # Création dans A au nom du confrère : 403 ; à son nom : 201.
    corps = {"nom": "BOYER", "prenom": "Jacques", "telephone": "06 11 22 33 44",
             "cabinet_id": str(e["a"].id)}
    refus = client.post(
        "/api/v1/leads", json={**corps, "conseiller_id": str(e["confrere_a"].id)}, headers=entetes
    )
    assert refus.status_code == 403, refus.text
    assert client.post(
        "/api/v1/leads", json={**corps, "conseiller_id": str(aubert.id)}, headers=entetes
    ).status_code == 201

    # B : titulaire, il écrit le portefeuille de son conseiller.
    for methode, chemin, corps in _gestes_sur(e, "b")[:2]:
        reponse = client.request(methode, chemin, json=corps, headers=entetes)
        assert reponse.status_code == 200, (methode, chemin, reponse.status_code, reponse.text[:200])

    assert _ville(session, e["client_a"]) != "Réécrite"
    assert session.get(Personne, e["client_a"].id).conseiller_id == e["confrere_a"].id


def test_le_responsable_conformite_de_a_conseiller_de_b(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    """L'autre sens : le rôle le plus large l'emporte pour la CAPACITÉ (il
    écrit, `/moi` le dit), pas pour le cabinet A, où il n'écrit rien."""
    e = deux_cabinets
    aubert = _ackman(session, e, "responsable_conformite", "conseiller")
    entetes = _entetes(aubert)
    assert client.get("/api/v1/moi", headers=entetes).json()["ecrit_les_dossiers"] is True
    reponse = client.delete(f"/api/v1/personnes/{e['libre_a'].id}", headers=entetes)
    assert reponse.status_code == 404, reponse.text[:200]
    sien = make_lead(session, e["b"].id, aubert.id, nom="GUILLOT", prenom="Bruno")
    assert client.delete(f"/api/v1/personnes/{sien.id}", headers=entetes).status_code == 204
    # Le portefeuille de son confrère de B, lui, ne s'écrit pas.
    reponse = client.patch(
        f"/api/v1/leads/{e['client_b'].id}", json={"ville": "Réécrite"}, headers=entetes
    )
    assert reponse.status_code == 404, reponse.text[:200]


def test_un_role_simple_ecrit_comme_avant(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    """Non-régression : un titulaire d'un seul cabinet écrit tout son
    cabinet, un conseiller d'un seul cabinet son portefeuille."""
    e = deux_cabinets
    titulaire_a = make_utilisateur(session, e["a"], "titulaire", nom="SOREL", prenom="Gilles")
    reponse = client.patch(
        f"/api/v1/leads/{e['client_a'].id}", json={"ville": "Revue"},
        headers=_entetes(titulaire_a),
    )
    assert reponse.status_code == 200, reponse.text[:200]
    reponse = client.patch(
        f"/api/v1/leads/{e['client_a'].id}", json={"ville": "Revue bis"},
        headers=_entetes(e["confrere_a"]),
    )
    assert reponse.status_code == 200, reponse.text[:200]
    reponse = client.patch(
        f"/api/v1/leads/{e['client_b'].id}", json={"ville": "Réécrite"},
        headers=_entetes(e["confrere_a"]),
    )
    assert reponse.status_code == 404


# ─── Le signal « peut écrire » servi sur la fiche ───
#
# Un conseiller qui cumule la conformité lit la fiche d'un confrère
# et ne doit pas y voir des boutons d'écriture qui échoueraient en 404 :
# la capacité globale de `/moi` ne suffit pas. La fiche (personne, société)
# sert `peut_ecrire`, calculé par les fonctions de la garde.


def _peut_ecrire_fiche(client: TestClient, utilisateur, personne) -> bool:
    reponse = client.get(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale", headers=_entetes(utilisateur)
    )
    assert reponse.status_code == 200, reponse.text[:200]
    return reponse.json()["peut_ecrire"]


def test_la_fiche_dit_si_le_lecteur_peut_l_ecrire(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    e = deux_cabinets
    aubert = _ackman(session, e, "conseiller", "titulaire", responsable_conformite=True)
    sien = make_lead(session, e["a"].id, aubert.id, nom="GUILLOT", prenom="Bruno")
    controleur = make_utilisateur(session, e["a"], "responsable_conformite", nom="DUMAS", prenom="Roger")
    titulaire_a = make_utilisateur(session, e["a"], "titulaire", nom="SOREL", prenom="Gilles")

    assert _peut_ecrire_fiche(client, aubert, sien) is True
    assert _peut_ecrire_fiche(client, aubert, e["libre_a"]) is True
    assert _peut_ecrire_fiche(client, aubert, e["client_a"]) is False
    assert _peut_ecrire_fiche(client, aubert, e["client_b"]) is True
    assert _peut_ecrire_fiche(client, e["confrere_a"], e["client_a"]) is True
    assert _peut_ecrire_fiche(client, controleur, e["client_a"]) is False
    assert _peut_ecrire_fiche(client, titulaire_a, e["client_a"]) is True


def test_la_fiche_societe_sert_le_meme_signal(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    """La fiche société lit la même route (`fiche-patrimoniale` de la
    personne morale) : même signal, sans route à elle."""
    e = deux_cabinets
    societe = Personne(
        cabinet_id=e["a"].id, conseiller_id=e["confrere_a"].id, statut="prospect",
        nature="morale", nom="Bellerive Gestion", dirigeant_id=e["client_a"].id,
    )
    session.add(societe)
    session.flush()
    aubert = _ackman(session, e, "conseiller", "titulaire", responsable_conformite=True)
    assert _peut_ecrire_fiche(client, aubert, societe) is False
    assert _peut_ecrire_fiche(client, e["confrere_a"], societe) is True


# ─── Le même signal, par ligne, dans les listes du CRM ───
#
# Le conseiller qui cumule la
# conformité (serge) lit tout son cabinet ; le tiroir de lead, le statut de
# ligne, le bouton Business et les cartes du pipe ne doivent pas lui offrir
# l'écriture sur les dossiers des confrères, refusée ensuite en 404 « Lead
# introuvable. ». Chaque ligne de `/leads`, `/prospects` et `/crm/kanban`
# sert `peut_ecrire`, calculé par le `where` de la garde.


def _peut_ecrire_par_nom(elements: list[dict]) -> dict[str, bool]:
    return {element["nom"]: element["peut_ecrire"] for element in elements}


# ─── Le référentiel des cabinets dit où l'on crée ───
#
# Les trois modales de création ne proposent pas tout cabinet VISIBLE : le
# responsable conformité de A, titulaire de B, se verrait offrir A en premier
# et prendrait 403. `ecriture` dit, cabinet par cabinet, ce que la garde
# accepterait ; l'écran filtre son menu dessus.


def _ecritures(client: TestClient, utilisateur) -> dict:
    elements = client.get("/api/v1/referentiel/cabinets", headers=_entetes(utilisateur)).json()
    return {e["id"]: e["ecriture"] for e in elements["elements"]}


@pytest.mark.parametrize(
    "role_a, role_b, attendu_a, attendu_b",
    [
        ("responsable_conformite", "titulaire", None, "cabinet"),
        ("responsable_conformite", "assistante", None, "cabinet"),
        ("conseiller", "titulaire", "portefeuille", "cabinet"),
        ("responsable_conformite", "conseiller", None, "portefeuille"),
    ],
)
def test_le_referentiel_des_cabinets_sert_le_droit_de_creer(
    client: TestClient, session: SessionSql, deux_cabinets: dict,
    role_a: str, role_b: str, attendu_a, attendu_b,
) -> None:
    e = deux_cabinets
    aubert = _ackman(session, e, role_a, role_b)
    ecritures = _ecritures(client, aubert)
    assert ecritures[str(e["a"].id)] == attendu_a
    assert ecritures[str(e["b"].id)] == attendu_b


def test_un_role_groupe_cree_partout_ou_il_voit(
    client: TestClient, session: SessionSql, deux_cabinets: dict
) -> None:
    admin = make_utilisateur(session, None, role_global="admin_groupe", nom="BOYER", prenom="Jacques")
    ecritures = _ecritures(client, admin)
    assert ecritures[str(deux_cabinets["a"].id)] == "cabinet"
    assert ecritures[str(deux_cabinets["b"].id)] == "cabinet"


