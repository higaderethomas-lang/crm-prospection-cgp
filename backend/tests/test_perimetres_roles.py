"""Qui voit quoi : le périmètre de chaque rôle, de bout en bout.

Deux réseaux, trois cabinets et une personne de chaque rôle :

- R1 (référente GAILLARD) : cabinet A (titulaire BERTIN, conseillers
  LAMBERT et TESSIER, assistante COLLET, responsable conformité ETIENNE),
  cabinet B (titulaire DUMAS, conseiller MARCHAND) ;
- R2 (référente SAUVAGE) : cabinet C (titulaire SOREL, conseiller SIMONET) ;
- le Master MERCIER.

Chaque porteur de portefeuille a un lead, un prospect en pipe (rendez-vous
planifié) et un second prospect en R0. Le cabinet A porte en plus un
prospect NON ATTRIBUÉ et un lead non attribué.

Règles lues : `auth.py` et `services/personnes.py` (périmètre).
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.auth import utilisateur_courant
from app.main import app
from app.models.crm import Personne
from app.models.organisation import Cabinet, Reseau, Utilisateur
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_cabinet,
    make_lead,
    make_prospect_avec_opportunite,
    make_rendez_vous,
    make_reseau,
    make_utilisateur,
)

AUJOURDHUI = aujourdhui_paris()


@dataclass
class Porteur:
    """Un porteur de portefeuille et ses trois dossiers."""

    utilisateur: Utilisateur
    cabinet: str
    lead: Personne | None = None
    prospect: Personne | None = None
    client: Personne | None = None

    @property
    def personnes(self) -> set[uuid.UUID]:
        return {p.id for p in (self.lead, self.prospect, self.client) if p is not None}


@dataclass
class Monde:
    reseaux: dict[str, Reseau] = field(default_factory=dict)
    cabinets: dict[str, Cabinet] = field(default_factory=dict)
    utilisateurs: dict[str, Utilisateur] = field(default_factory=dict)
    porteurs: dict[str, Porteur] = field(default_factory=dict)
    non_attribue: Personne | None = None
    lead_non_attribue: Personne | None = None

    def personnes_du_cabinet(self, *cabinets: str) -> set[uuid.UUID]:
        ids: set[uuid.UUID] = set()
        for p in self.porteurs.values():
            if p.cabinet in cabinets:
                ids |= p.personnes
        if "A" in cabinets:
            ids |= {self.non_attribue.id, self.lead_non_attribue.id}
        return ids

    @property
    def toutes(self) -> set[uuid.UUID]:
        return self.personnes_du_cabinet("A", "B", "C")


# Qui porte quoi : (cle, nom, prenom, cabinet, role).
PORTEURS = [
    ("titA", "BERTIN", "Henri", "A", "titulaire"),
    ("c1", "LAMBERT", "Pascal", "A", "conseiller"),
    ("c2", "TESSIER", "Jacques", "A", "conseiller"),
    ("titB", "DUMAS", "Roger", "B", "titulaire"),
    ("c3", "MARCHAND", "Hervé", "B", "conseiller"),
    ("titC", "SOREL", "Gilles", "C", "titulaire"),
    ("c4", "SIMONET", "Joseph", "C", "conseiller"),
]

# Les personnes des dossiers : un nom de roster par personne, jamais réutilisé.
NOMS_DOSSIERS = {
    "titA": (("AUBERT", "Basile"), ("BERKOWITZ", "Bruce"), ("BENOIT", "Pascal")),
    "c1": (("BONNET", "Anthony"), ("BARBIER", "Lydie"), ("BRUN", "Michael")),
    "c2": (("CARRET", "Patrick"), ("CHARPENTIER", "Joseph"), ("COLIN", "Agnes")),
    "titB": (("DAMODARAN", "Aswath"), ("DOUCET", "Denis"), ("DROUET", "Denis")),
    "c3": (("DESCHAMPS", "Samuel"), ("HUBERT", "Denis"), ("ELLIS", "Charles")),
    "titC": (("FAVRE", "Emile"), ("FERRAND", "Karine"), ("GABELLI", "Mario")),
    "c4": (("GAUTHIER", "Jules"), ("GIRAUD", "Kenneth"), ("HOBSON", "Mellody")),
}


def _email(session: SessionSql, personne: Personne) -> None:
    personne.email = f"{uuid.uuid4().hex[:10]}@exemple.test"
    session.flush()


@pytest.fixture
def monde(session: SessionSql) -> Monde:
    m = Monde()
    m.utilisateurs["admin"] = make_utilisateur(
        session, role_global="admin_groupe", nom="MERCIER", prenom="Claude"
    )
    m.utilisateurs["resp1"] = make_utilisateur(
        session, role_global="responsable_reseau", nom="GAILLARD", prenom="Elodie"
    )
    m.utilisateurs["resp2"] = make_utilisateur(
        session, role_global="responsable_reseau", nom="SAUVAGE", prenom="Martine"
    )
    m.reseaux["R1"] = make_reseau(session, nom="Réseau Exemple Un", responsable_id=m.utilisateurs["resp1"].id)
    m.reseaux["R2"] = make_reseau(session, nom="Réseau Exemple Deux", responsable_id=m.utilisateurs["resp2"].id)
    m.cabinets["A"] = make_cabinet(session, m.reseaux["R1"], nom="Cabinet Exemple A")
    m.cabinets["B"] = make_cabinet(session, m.reseaux["R1"], nom="Cabinet Exemple B")
    m.cabinets["C"] = make_cabinet(session, m.reseaux["R2"], nom="Cabinet Exemple C")
    m.utilisateurs["assA"] = make_utilisateur(
        session, m.cabinets["A"], role="assistante", nom="COLLET", prenom="Katia"
    )
    m.utilisateurs["rcA"] = make_utilisateur(
        session, m.cabinets["A"], role="responsable_conformite", nom="ETIENNE", prenom="Maud"
    )
    for cle, nom, prenom, cab, role in PORTEURS:
        u = make_utilisateur(session, m.cabinets[cab], role=role, nom=nom, prenom=prenom)
        m.utilisateurs[cle] = u
        p = Porteur(utilisateur=u, cabinet=cab)
        (nl, pl), (np_, pp_), (nc, pc) = NOMS_DOSSIERS[cle]
        cabinet_id = m.cabinets[cab].id
        p.lead = make_lead(session, cabinet_id=cabinet_id, conseiller_id=u.id, nom=nl, prenom=pl)
        p.prospect, opp = make_prospect_avec_opportunite(
            session, etape="r1", cabinet_id=cabinet_id, conseiller_id=u.id, nom=np_, prenom=pp_,
            date_prochain_rdv=AUJOURDHUI + timedelta(days=2),
        )
        make_rendez_vous(session, opp, type="strategie", date_prevue=AUJOURDHUI + timedelta(days=2))
        p.client, _ = make_prospect_avec_opportunite(
            session, etape="r0", cabinet_id=cabinet_id, conseiller_id=u.id, nom=nc, prenom=pc,
        )
        for personne in (p.lead, p.prospect, p.client):
            _email(session, personne)
        m.porteurs[cle] = p
    # Le prospect non attribué du cabinet A.
    m.non_attribue, _ = make_prospect_avec_opportunite(
        session, etape="r0", cabinet_id=m.cabinets["A"].id, conseiller_id=None,
        nom="HAMON", prenom="Nadine",
    )
    _email(session, m.non_attribue)
    m.lead_non_attribue = make_lead(
        session, cabinet_id=m.cabinets["A"].id, conseiller_id=None, nom="PICARD", prenom="Cyril"
    )
    _email(session, m.lead_non_attribue)
    for u in m.utilisateurs.values():
        u.email = f"{uuid.uuid4().hex[:10]}@exemple.test"
    session.flush()
    return m


def visibles(m: Monde, role: str) -> set[uuid.UUID]:
    """Les personnes du monde que `role` voit, par la table des périmètres."""
    if role == "admin":
        return m.toutes
    if role == "resp1":
        return m.personnes_du_cabinet("A", "B")
    if role == "resp2":
        return m.personnes_du_cabinet("C")
    if role in ("titA", "assA", "rcA"):
        return m.personnes_du_cabinet("A")
    if role == "titB":
        return m.personnes_du_cabinet("B")
    if role == "titC":
        return m.personnes_du_cabinet("C")
    if role in ("c1", "c2"):
        return m.porteurs[role].personnes | {m.non_attribue.id, m.lead_non_attribue.id}
    if role in ("c3", "c4"):
        return m.porteurs[role].personnes
    raise AssertionError(role)


ROLES = ["admin", "resp1", "resp2", "titA", "assA", "rcA", "c1", "c2", "titB", "c3", "titC", "c4"]


@pytest.fixture
def en_tant_que(client: TestClient, monde: Monde) -> Iterator:
    def poser(role: str) -> TestClient:
        utilisateur = monde.utilisateurs[role]
        app.dependency_overrides[utilisateur_courant] = lambda: utilisateur
        return client

    yield poser
    app.dependency_overrides.pop(utilisateur_courant, None)


def _ids_du_monde(m: Monde, ids: list[str]) -> set[uuid.UUID]:
    return {uuid.UUID(i) for i in ids} & m.toutes


def _leads(m: Monde) -> set[uuid.UUID]:
    return {p.lead.id for p in m.porteurs.values()} | {m.lead_non_attribue.id}


def _prospects(m: Monde) -> set[uuid.UUID]:
    return {p.prospect.id for p in m.porteurs.values()} | _en_r0(m)


def _en_r0(m: Monde) -> set[uuid.UUID]:
    return {p.client.id for p in m.porteurs.values()} | {m.non_attribue.id}


def _avec_rdv(m: Monde) -> set[uuid.UUID]:
    return {p.prospect.id for p in m.porteurs.values()}


# ── 1. Listes : exactement le périmètre, ni plus ni moins ─────────────────

LISTES = {
    "/api/v1/leads": (lambda r: [e["id"] for e in r["elements"]], _leads),
    "/api/v1/prospects": (lambda r: [e["id"] for e in r["elements"]], _prospects),
}


@pytest.mark.parametrize("route", list(LISTES))
@pytest.mark.parametrize("role", ROLES)
def test_liste_rend_exactement_le_perimetre(en_tant_que, monde: Monde, role: str, route: str) -> None:
    extraire, population = LISTES[route]
    reponse = en_tant_que(role).get(route, params={"par_page": 100})
    assert reponse.status_code == 200, reponse.text
    vus = _ids_du_monde(monde, extraire(reponse.json()))
    assert vus == visibles(monde, role) & population(monde)


@pytest.mark.parametrize("role", ROLES)
def test_recherche_globale_ne_trouve_que_le_perimetre(en_tant_que, monde: Monde, role: str) -> None:
    c = en_tant_que(role)
    trouves: set[uuid.UUID] = set()
    for nom in [n for triple in NOMS_DOSSIERS.values() for n, _ in triple] + ["HAMON", "PICARD"]:
        r = c.get("/api/v1/crm/recherche", params={"q": nom})
        assert r.status_code == 200
        trouves |= _ids_du_monde(monde, [e["id"] for e in r.json()["elements"]])
    assert trouves == visibles(monde, role)


# ── 2. Détail par identifiant : 404 hors périmètre ─────────────────────────

# Pour chaque rôle, le dossier le plus PROCHE qu'il ne doit pas voir :
# le confrère de bureau, le cabinet voisin du même réseau, l'autre réseau.
CIBLE_INVISIBLE = {
    "resp1": "titC", "resp2": "titA", "titA": "titB", "assA": "titB", "rcA": "c3",
    "c1": "c2", "c2": "c1", "titB": "c1", "c3": "titB", "titC": "titA", "c4": "titC",
}

DETAILS_PERSONNE = [
    "/api/v1/personnes/{p}/fiche-patrimoniale",
    "/api/v1/personnes/{p}/rendez-vous",
    "/api/v1/personnes/{p}/journal",
    "/api/v1/personnes/{p}/pieces",
    "/api/v1/personnes/{p}/documents-reglementaires",
    "/api/v1/personnes/{p}/interactions",
    "/api/v1/personnes/{p}/lcbft",
    "/api/v1/personnes/{p}/foyer",
    "/api/v1/personnes/{p}/societes",
    "/api/v1/personnes/{p}/bilan-patrimonial/apercu",
]


@pytest.mark.parametrize("route", DETAILS_PERSONNE)
@pytest.mark.parametrize("role", list(CIBLE_INVISIBLE))
def test_detail_hors_perimetre_rend_404(en_tant_que, monde: Monde, role: str, route: str) -> None:
    cible = monde.porteurs[CIBLE_INVISIBLE[role]]
    assert cible.client.id not in visibles(monde, role)
    url = route.format(p=cible.client.id)
    r = en_tant_que(role).get(url)
    assert r.status_code == 404, (url, r.status_code, r.text[:200])


# ── 3. Agenda ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "role, cible", [("assA", "c3"), ("c1", "c2"), ("titB", "c1"), ("resp2", "c1")]
)
def test_agenda_d_un_confrere_hors_perimetre_rend_404(en_tant_que, monde: Monde, role: str, cible: str) -> None:
    r = en_tant_que(role).get(
        "/api/v1/agenda/creneaux",
        params={"du": AUJOURDHUI.isoformat(), "au": AUJOURDHUI.isoformat(),
                "conseiller_id": str(monde.utilisateurs[cible].id)},
    )
    assert r.status_code == 404, r.text


# ── 4. Compteurs ────────────────────────

LEADS_ATTENDUS = {
    "admin": None, "resp1": 6, "resp2": 2, "titA": 4, "assA": 4, "rcA": 4,
    "c1": 2, "c2": 2, "titB": 2, "c3": 1, "titC": 2, "c4": 1,
}


@pytest.mark.parametrize("role", [r for r in LEADS_ATTENDUS if r != "admin"])
def test_compteur_de_leads_sur_le_perimetre(en_tant_que, monde: Monde, role: str) -> None:
    r = en_tant_que(role).get("/api/v1/crm/stats/prospection")
    assert r.status_code == 200, r.text
    assert r.json()["leads"] == LEADS_ATTENDUS[role]


# ── 6. Pièces du dossier ───────────────────────────────────────────────────

def _piece(session: SessionSql, personne: Personne) -> uuid.UUID:
    from app.models.reglementaire import PieceDossier

    piece = PieceDossier(
        personne_id=personne.id, type="rib", nom_fichier="rib-exemple.pdf",
        chemin_stockage=f"perimetres/{uuid.uuid4()}.pdf", taille_octets=10, mime="application/pdf",
    )
    session.add(piece)
    session.flush()
    return piece.id


@pytest.mark.parametrize(
    "methode, route, corps",
    [
        ("get", "/api/v1/pieces/{x}/contenu", None),
        ("patch", "/api/v1/pieces/{x}/type", {"type_piece": "piece_identite"}),
        ("delete", "/api/v1/pieces/{x}", None),
    ],
)
@pytest.mark.parametrize("role", ["c1", "titB", "resp2", "assA"])
def test_piece_hors_perimetre_rend_404(
    en_tant_que, session: SessionSql, monde: Monde, role: str, methode: str, route: str, corps
) -> None:
    cible = {"c1": "c2", "titB": "titA", "resp2": "c1", "assA": "c3"}[role]
    piece_id = _piece(session, monde.porteurs[cible].client)
    c = en_tant_que(role)
    url = route.format(x=piece_id)
    r = c.request(methode.upper(), url, json=corps) if corps else getattr(c, methode)(url)
    assert r.status_code == 404, (url, r.status_code, r.text[:200])


@pytest.mark.parametrize("role", ["c1", "titA", "assA", "rcA", "resp1"])
def test_pieces_d_un_dossier_visible_se_listent(en_tant_que, session: SessionSql, monde: Monde, role: str) -> None:
    piece_id = _piece(session, monde.porteurs["c1"].client)
    r = en_tant_que(role).get(f"/api/v1/personnes/{monde.porteurs['c1'].client.id}/pieces")
    assert r.status_code == 200, r.text
    assert str(piece_id) in {e["id"] for e in r.json()["elements"]}


# ── 7. Référentiels de la barre d'équipe ───────────────────────────────────

REFERENTIEL_ATTENDU = {
    "resp1": {"titA", "c1", "c2", "titB", "c3"},
    "resp2": {"titC", "c4"},
    "titA": {"titA", "c1", "c2"},
    "assA": {"titA", "c1", "c2"},
    "titB": {"titB", "c3"},
    "c4": None,  # borné : au plus lui-même
}


@pytest.mark.parametrize("role", list(REFERENTIEL_ATTENDU))
def test_referentiel_conseillers_borne_au_perimetre(en_tant_que, monde: Monde, role: str) -> None:
    r = en_tant_que(role).get("/api/v1/referentiel/conseillers")
    assert r.status_code == 200, r.text
    corps = r.json()
    ids = {e["id"] for e in (corps["elements"] if isinstance(corps, dict) else corps)}
    nos = {cle: str(u.id) for cle, u in monde.utilisateurs.items()}
    vus = {cle for cle, i in nos.items() if i in ids}
    attendu = REFERENTIEL_ATTENDU[role]
    if attendu is None:
        assert vus <= {role}
    else:
        assert vus == attendu


@pytest.mark.parametrize(
    "role, attendus", [("resp1", {"A", "B"}), ("resp2", {"C"}), ("titA", {"A"}), ("c3", {"B"})]
)
def test_referentiel_cabinets_borne_au_perimetre(en_tant_que, monde: Monde, role: str, attendus: set[str]) -> None:
    r = en_tant_que(role).get("/api/v1/referentiel/cabinets")
    corps = r.json()
    ids = {e["id"] for e in (corps["elements"] if isinstance(corps, dict) else corps)}
    assert {k for k, c in monde.cabinets.items() if str(c.id) in ids} == attendus
