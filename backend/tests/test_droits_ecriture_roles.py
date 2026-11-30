"""Les gardes d'écriture par rôle de cabinet.

Défaut corrigé : le responsable conformité modifiait les dossiers des
conseillers, supprimait leurs leads, en créait. Aucune garde
d'écriture ne distinguait son rôle : `conseiller_impose` lui ouvre le cabinet
en lecture, et rien d'autre n'était lu.

La règle : le conseiller (son portefeuille), le titulaire et l'assistante
(le cabinet) écrivent les dossiers ; le responsable conformité les lit, mène
le contrôle LCB-FT et statue sur un gel.
"""

import importlib
import pkgutil
import re
import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

import app.routers as paquet_des_routeurs
from app.auth import ECRITURES_DU_CONTROLE, METHODES_D_ECRITURE, ecriture_du_dossier
from app.main import app
from app.models.crm import Personne
from app.models.organisation import Cabinet, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV
from tests.conftest import signer_jeton
from tests.factories import make_lead, make_utilisateur

ROLES = ("conseiller", "titulaire", "assistante", "responsable_conformite")


@pytest.fixture
def equipe(session: SessionSql) -> dict:
    """Un cabinet, quatre rôles, un dossier : le lead Serge CLEMENT, au
    portefeuille du conseiller."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    conseiller = make_utilisateur(session, cabinet, "conseiller", nom="TESSIER", prenom="Jacques")
    personnes = {
        "conseiller": conseiller,
        "titulaire": make_utilisateur(session, cabinet, "titulaire", nom="MERCIER", prenom="Claude"),
        "assistante": make_utilisateur(session, cabinet, "assistante", nom="VIDAL", prenom="Sylvie"),
        "responsable_conformite": make_utilisateur(
            session, cabinet, "responsable_conformite", nom="DUMAS", prenom="Roger"
        ),
    }
    lead = make_lead(session, conseiller_id=conseiller.id, nom="CLEMENT", prenom="Serge")
    return {"utilisateurs": personnes, "lead": lead}


def _entetes(utilisateur) -> dict:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


# Chaque geste : (méthode, chemin, corps). Le corps n'a pas à être complet :
# la garde tranche AVANT la validation, et pour un rôle qui écrit on vérifie
# seulement que le refus ne vient pas du rôle.
def _gestes(e: dict) -> dict:
    lead = e["lead"].id
    conseiller = e["utilisateurs"]["conseiller"].id
    return {
        "lead_modifier": ("PATCH", f"/api/v1/leads/{lead}", {"ville": "Réécrite"}),
        "lead_creer": (
            "POST", "/api/v1/leads",
            {"nom": "HAMON", "prenom": "Nadine", "telephone": "06 11 22 33 44",
             "conseiller_id": str(conseiller)},
        ),
        "lead_supprimer": ("DELETE", f"/api/v1/personnes/{lead}", None),
        "lead_reassigner": ("PATCH", f"/api/v1/personnes/{lead}/conseiller", {"conseiller_id": None}),
        "prospect_etape": ("PATCH", f"/api/v1/prospects/{lead}/etape", {}),
        "client_fiche": ("PUT", f"/api/v1/personnes/{lead}/fiche-patrimoniale", {}),
        "document_reglementaire": (
            "POST", f"/api/v1/personnes/{lead}/documents-reglementaires", {"type": "der"},
        ),
        "lcbft": ("POST", f"/api/v1/personnes/{lead}/lcbft/evaluation", {}),
        "gel": (
            "POST", f"/api/v1/criblage/correspondances/{uuid.uuid4()}/statut",
            {"statut": "levee", "motif": "Homonyme, date de naissance différente."},
        ),
    }


# True : refusé par le rôle (403 `acces_interdit`). False : jamais refusé par
# le rôle. None : non tranché ici (garde testée ailleurs, cas sans objet).
REFUS = {
    #                          conseiller titulaire assistante resp. conformité
    "lead_modifier":            (False, False, False, True),
    "lead_creer":               (False, False, False, True),
    "lead_supprimer":           (False, False, False, True),
    "lead_reassigner":          (False, False, False, True),
    "prospect_etape":           (False, False, False, True),
    "client_fiche":             (False, False, False, True),
    "document_reglementaire":   (False, False, False, True),
    "lcbft":                    (False, False, False, False),
    "gel":                      (False, False, False, False),
}


@pytest.mark.parametrize("geste", sorted(REFUS))
@pytest.mark.parametrize("role", ROLES)
def test_matrice_role_par_geste_d_ecriture(
    client: TestClient, session: SessionSql, equipe: dict, role: str, geste: str
) -> None:
    attendu = REFUS[geste][ROLES.index(role)]
    if attendu is None:
        pytest.skip("Non tranché par cette matrice.")
    methode, chemin, corps = _gestes(equipe)[geste]
    reponse = client.request(
        methode, chemin, json=corps, headers=_entetes(equipe["utilisateurs"][role])
    )
    refuse = reponse.status_code == 403 and reponse.json()["erreur"]["code"] == "acces_interdit"
    assert refuse is attendu, (role, geste, reponse.status_code, reponse.text[:300])


def test_le_refus_ne_touche_a_rien_et_se_dit_en_clair(
    client: TestClient, session: SessionSql, equipe: dict
) -> None:
    """Le défaut, rejoué : le lead reste tel que le conseiller
    l'a laissé, il reste en base, et le message nomme qui peut."""
    controle = _entetes(equipe["utilisateurs"]["responsable_conformite"])
    lead = equipe["lead"]

    patch = client.patch(
        f"/api/v1/leads/{lead.id}", json={"ville": "modifiée par roger"}, headers=controle
    )
    assert patch.status_code == 403
    assert "conseiller du dossier" in patch.json()["erreur"]["message"]
    assert client.delete(f"/api/v1/personnes/{lead.id}", headers=controle).status_code == 403

    session.expire_all()
    assert session.get(Personne, lead.id).ville != "modifiée par roger"
    # La lecture du cabinet entier reste ouverte.
    assert client.get(f"/api/v1/personnes/{lead.id}/journal", headers=controle).status_code == 200


def test_le_cumul_responsable_conformite_garde_les_ecritures_du_role(
    client: TestClient, session: SessionSql, equipe: dict
) -> None:
    """Le drapeau `responsable_conformite` d'un conseiller ajoute le pilotage, il ne
    retire pas son portefeuille."""
    conseiller = equipe["utilisateurs"]["conseiller"]
    session.execute(
        sa.update(UtilisateurCabinet)
        .where(UtilisateurCabinet.utilisateur_id == conseiller.id)
        .values(responsable_conformite=True)
    )
    session.flush()
    reponse = client.patch(
        f"/api/v1/leads/{equipe['lead'].id}",
        json={"ville": "Revue"},
        headers=_entetes(conseiller),
    )
    assert reponse.status_code == 200, reponse.text


def test_moi_sert_la_capacite_d_ecriture(client: TestClient, equipe: dict) -> None:
    """Le front lit la capacité, il ne recopie pas la règle."""
    for role in ROLES:
        moi = client.get("/api/v1/moi", headers=_entetes(equipe["utilisateurs"][role])).json()
        assert moi["ecrit_les_dossiers"] is (role != "responsable_conformite"), role
        # Sans portefeuille, le tableau de bord est celui du cabinet.
        assert moi["porte_un_portefeuille"] is (role in ("conseiller", "titulaire")), role


# ─── Refus par défaut : toute écriture d'un routeur du dossier est gardée ───

#: Les modules dont le routeur porte la garde. En retirer un rend ce test
#: rouge : c'est la vérification « en cassant » de la garde de routeur.
ROUTEURS_GARDES = {
    "analyse_rdv", "conformite_etapes", "depot", "enveloppes_signature", "fiche_patrimoniale",
    "fiche_personne", "leads", "mails", "potentiels", "prospects", "reglementaire",
    "relance_apres_rdv", "relance_proposee", "suivi_signatures",
}


def _porte_la_garde(dependances) -> bool:
    return any(d.dependency is ecriture_du_dossier for d in dependances)


def _routeurs_gardes() -> dict:
    gardes = {}
    for info in pkgutil.iter_modules(paquet_des_routeurs.__path__):
        module = importlib.import_module(f"app.routers.{info.name}")
        routeur = getattr(module, "router", None)
        if routeur is not None and _porte_la_garde(routeur.dependencies):
            gardes[info.name] = routeur
    return gardes


def test_les_routeurs_du_dossier_portent_la_garde() -> None:
    assert set(_routeurs_gardes()) == ROUTEURS_GARDES


def test_chaque_exemption_nomme_une_route_existante() -> None:
    """Une exemption qui ne correspond plus à rien ouvrirait, le jour où la
    route revient sous un autre verbe, un trou que personne ne verrait."""
    existantes = {
        (methode.upper(), chemin.removeprefix("/api/v1"))
        for chemin, operations in app.openapi()["paths"].items()
        for methode in operations
    }
    assert ECRITURES_DU_CONTROLE <= existantes, ECRITURES_DU_CONTROLE - existantes


def test_le_responsable_conformite_est_refuse_sur_toute_ecriture_gardee(
    client: TestClient, equipe: dict
) -> None:
    """Toutes les routes d'écriture des routeurs gardés, une à une, avec des
    identifiants inventés : le refus tombe avant toute lecture de la cible."""
    controle = _entetes(equipe["utilisateurs"]["responsable_conformite"])
    jouees = 0
    for routeur in _routeurs_gardes().values():
        for route in routeur.routes:
            for methode in sorted(route.methods & METHODES_D_ECRITURE):
                if (methode, route.path) in ECRITURES_DU_CONTROLE:
                    continue
                chemin = "/api/v1" + route.path
                concret = re.sub(r"\{[^}]+\}", lambda _: str(uuid.uuid4()), chemin)
                reponse = client.request(methode, concret, json={}, headers=controle)
                assert reponse.status_code == 403, (methode, chemin, reponse.status_code)
                assert reponse.json()["erreur"]["code"] == "acces_interdit"
                jouees += 1
    # Plancher abaissé avec le retrait des routes sans écran (extraction).
    assert jouees > 50


# ─── Le cumul responsable conformité sur un conseiller ───
#
# Défaut corrigé : serge, conseiller qui cumule la conformité, ne voyait rien du
# cabinet (fiche 404, `/conformite` vide, `borne_au_portefeuille: true`) :
# `conseiller_impose` ne lisait que le rôle du rattachement, jamais le drapeau.
# La règle : le responsable conformité lit le
# cabinet entier ; le cumul ne retire rien au conseiller, qui écrit son
# portefeuille, et seulement lui.


@pytest.fixture
def cumul(session: SessionSql, equipe: dict) -> dict:
    """Le conseiller de CLEMENT cumule la conformité ; un confrère, Hervé
    MARCHAND, porte Patrick FABRE."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    conseiller = equipe["utilisateurs"]["conseiller"]
    session.execute(
        sa.update(UtilisateurCabinet)
        .where(UtilisateurCabinet.utilisateur_id == conseiller.id)
        .values(responsable_conformite=True)
    )
    confrere = make_utilisateur(session, cabinet, "conseiller", nom="MARCHAND", prenom="Hervé")
    client_du_confrere = make_lead(session, conseiller_id=confrere.id, nom="FABRE", prenom="Patrick")
    session.flush()
    return {"moi": conseiller, "confrere": confrere, "client_du_confrere": client_du_confrere}


@pytest.mark.parametrize("forme", ["cumul", "role"])
def test_le_responsable_conformite_lit_le_cabinet_entier(
    client: TestClient, equipe: dict, cumul: dict, forme: str
) -> None:
    """Les deux formes du rôle, la même lecture : la fiche et le journal du
    confrère, `/moi`, la barre de filtres. Rouge sur la forme `cumul`
    avant la correction."""
    lecteur = cumul["moi"] if forme == "cumul" else equipe["utilisateurs"]["responsable_conformite"]
    entetes = _entetes(lecteur)
    autrui = cumul["client_du_confrere"].id
    assert client.get(f"/api/v1/personnes/{autrui}/fiche-patrimoniale", headers=entetes).status_code == 200
    assert client.get(f"/api/v1/personnes/{autrui}/journal", headers=entetes).status_code == 200
    assert client.get("/api/v1/moi", headers=entetes).json()["borne_au_portefeuille"] is False
    conseillers = client.get("/api/v1/referentiel/conseillers", headers=entetes).json()["elements"]
    assert str(cumul["confrere"].id) in {c["id"] for c in conseillers}


def test_le_cumul_n_ecrit_pas_le_dossier_d_un_confrere(
    client: TestClient, session: SessionSql, cumul: dict
) -> None:
    """Lire le cabinet n'ouvre pas l'écriture du portefeuille d'un confrère :
    son périmètre d'ÉCRITURE reste celui du conseiller, donc le
    404 du périmètre, comme pour tout conseiller, et rien n'a bougé. Rouge
    avant la correction pour une autre raison (404 en lecture aussi), rouge si la
    lecture du cabinet ouvrait l'écriture (200)."""
    entetes = _entetes(cumul["moi"])
    autrui = cumul["client_du_confrere"]
    gestes = [
        ("PATCH", f"/api/v1/leads/{autrui.id}", {"ville": "Réécrite"}),
        ("DELETE", f"/api/v1/personnes/{autrui.id}", None),
        ("PATCH", f"/api/v1/personnes/{autrui.id}/conseiller", {"conseiller_id": None}),
    ]
    for methode, chemin, corps in gestes:
        reponse = client.request(methode, chemin, json=corps, headers=entetes)
        assert reponse.status_code == 404, (methode, chemin, reponse.status_code, reponse.text[:200])
    session.expire_all()
    assert session.get(Personne, autrui.id).ville != "Réécrite"
    assert session.get(Personne, autrui.id).conseiller_id == cumul["confrere"].id


def test_le_cumul_ne_cree_pas_dans_le_portefeuille_d_un_confrere(
    client: TestClient, session: SessionSql, cumul: dict
) -> None:
    """Le confrère est offert dans les sélecteurs (lecture du
    cabinet) ; un lead créé à son nom passait, puis la relecture rendait
    404. L'affectation hors portefeuille est refusée avant toute écriture,
    l'affectation à soi passe."""
    entetes = _entetes(cumul["moi"])
    corps = {"nom": "SIMONET", "prenom": "Joseph", "telephone": "06 11 22 33 44"}
    # Compté AVANT : le jeu de démonstration (seed_demo) porte déjà un SIMONET ;
    # l'assertion porte sur ce que le refus n'a pas créé.
    simonet = sa.select(sa.func.count()).select_from(Personne).where(Personne.nom == "SIMONET")
    avant = session.execute(simonet).scalar_one()
    refus = client.post(
        "/api/v1/leads", json={**corps, "conseiller_id": str(cumul["confrere"].id)},
        headers=entetes,
    )
    assert refus.status_code == 403, refus.text
    assert refus.json()["erreur"]["code"] == "acces_interdit"
    assert session.execute(simonet).scalar_one() == avant
    accepte = client.post(
        "/api/v1/leads", json={**corps, "conseiller_id": str(cumul["moi"].id)},
        headers=entetes,
    )
    assert accepte.status_code == 201, accepte.text


def test_le_cumul_garde_le_controle_sur_le_cabinet(
    client: TestClient, cumul: dict
) -> None:
    """Le contrôle LCB-FT, geste du responsable conformité, s'ouvre sur le
    dossier du confrère : le refus, s'il y en a un, ne vient ni du rôle ni du
    périmètre."""
    reponse = client.post(
        f"/api/v1/personnes/{cumul['client_du_confrere'].id}/lcbft/evaluation",
        json={}, headers=_entetes(cumul["moi"]),
    )
    assert reponse.status_code not in (403, 404), reponse.text[:300]


def test_un_conseiller_sans_cumul_reste_borne_a_son_portefeuille(
    client: TestClient, session: SessionSql, cumul: dict
) -> None:
    session.execute(
        sa.update(UtilisateurCabinet)
        .where(UtilisateurCabinet.utilisateur_id == cumul["moi"].id)
        .values(responsable_conformite=False)
    )
    session.flush()
    reponse = client.get(
        f"/api/v1/personnes/{cumul['client_du_confrere'].id}/fiche-patrimoniale",
        headers=_entetes(cumul["moi"]),
    )
    assert reponse.status_code == 404
