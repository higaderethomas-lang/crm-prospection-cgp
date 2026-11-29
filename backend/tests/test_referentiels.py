"""Tests des référentiels de dépannage."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.auth import utilisateur_courant
from app.main import app
from app.models.organisation import Cabinet, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV, ID_RESEAU_DEV
from tests.factories import make_cabinet, make_reseau, make_utilisateur


# Pas de test "base vide" : la base de dev est partagée (données commitées
# par les sessions et le seed), l'assertion serait fausse par construction.
# L'exclusion des inactifs et le tri sont couverts par le test ci-dessus.


def test_conseillers_perimetre_et_forme(
    session: SessionSql, client: TestClient
) -> None:
    make_utilisateur(session, cabinet=None, nom="Zorro", prenom="Diego")  # non rattaché
    autre_cabinet = make_cabinet(session)
    make_utilisateur(session, cabinet=autre_cabinet, nom="Horslimite", prenom="Ana")

    reponse = client.get("/api/v1/referentiel/conseillers")
    assert reponse.status_code == 200
    corps = reponse.json()
    noms = [element["nom"] for element in corps["elements"]]
    assert "Zorro" not in noms
    assert "Horslimite" not in noms
    assert "Développement" in noms  # utilisateur de dev, rattaché au cabinet dev

    element = next(e for e in corps["elements"] if e["nom"] == "Développement")
    assert set(element.keys()) == {"id", "nom", "prenom", "cabinet_ids"}
    assert element["cabinet_ids"] == [str(ID_CABINET_DEV)]


def test_conseillers_exclut_les_inactifs(
    session: SessionSql, client: TestClient
) -> None:
    make_utilisateur(session, nom="Inactif", prenom="Paul", actif=False)
    reponse = client.get("/api/v1/referentiel/conseillers")
    noms = [element["nom"] for element in reponse.json()["elements"]]
    assert "Inactif" not in noms


def test_conseillers_deduplique_multi_cabinet(
    session: SessionSql, client: TestClient
) -> None:
    # Périmètre admin_groupe : les deux cabinets sont visibles, donc c'est bien
    # la déduplication de l'endpoint qui est testée, pas un hors périmètre.
    cabinet_dev = session.get(Cabinet, ID_CABINET_DEV)
    autre_cabinet = make_cabinet(session, reseau=make_reseau(session))
    utilisateur = make_utilisateur(session, cabinet=cabinet_dev, nom="Double")
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur.id, cabinet_id=autre_cabinet.id, role="conseiller"
        )
    )
    session.flush()
    admin = make_utilisateur(session, cabinet=None, role_global="admin_groupe")
    app.dependency_overrides[utilisateur_courant] = lambda: admin
    try:
        reponse = client.get("/api/v1/referentiel/conseillers")
    finally:
        del app.dependency_overrides[utilisateur_courant]
    corps = reponse.json()
    elements = [e for e in corps["elements"] if e["nom"] == "Double"]
    assert len(elements) == 1
    assert set(elements[0]["cabinet_ids"]) == {str(cabinet_dev.id), str(autre_cabinet.id)}


def test_conseillers_admin_groupe_voit_tout(
    session: SessionSql, client: TestClient
) -> None:
    autre_cabinet = make_cabinet(session)
    make_utilisateur(session, cabinet=autre_cabinet, nom="Ailleurs", prenom="Théo")
    make_utilisateur(session, cabinet=None, nom="SansCabinet", prenom="Lea")
    admin = make_utilisateur(session, cabinet=None, role_global="admin_groupe")
    app.dependency_overrides[utilisateur_courant] = lambda: admin
    try:
        reponse = client.get("/api/v1/referentiel/conseillers")
    finally:
        del app.dependency_overrides[utilisateur_courant]
    noms = [element["nom"] for element in reponse.json()["elements"]]
    assert "Ailleurs" in noms
    # rattaché à aucun cabinet : invisible même pour l'admin.
    assert "SansCabinet" not in noms


def test_un_conseiller_borne_a_son_portefeuille_ne_se_voit_proposer_que_lui(
    session: SessionSql, client: TestClient
) -> None:
    """Défaut corrigé : la conseillère avait, sur
    `/conformite`, des filtres conseiller qui ne pouvaient rien rendre -
    choisir un confrère rendait 0 partout, puisque son périmètre est son
    seul portefeuille. La barre se limite à elle."""
    cabinet_dev = session.get(Cabinet, ID_CABINET_DEV)
    confrere = make_utilisateur(session, cabinet=cabinet_dev, nom="Renaud", prenom="Jacques")
    conseiller = make_utilisateur(
        session, cabinet=cabinet_dev, nom="Tessier", prenom="Jacques"
    )
    app.dependency_overrides[utilisateur_courant] = lambda: conseiller
    try:
        elements = client.get("/api/v1/referentiel/conseillers").json()["elements"]
    finally:
        del app.dependency_overrides[utilisateur_courant]
    assert [e["id"] for e in elements] == [str(conseiller.id)]
    assert str(confrere.id) not in {e["id"] for e in elements}


def test_conseillers_anonyme_401(client_anonyme: TestClient) -> None:
    reponse = client_anonyme.get("/api/v1/referentiel/conseillers")
    assert reponse.status_code == 401


def test_cabinets_perimetre_et_forme(session: SessionSql, client: TestClient) -> None:
    hors_perimetre = make_cabinet(session)
    reponse = client.get("/api/v1/referentiel/cabinets")
    corps = reponse.json()
    ids = [element["id"] for element in corps["elements"]]
    assert str(hors_perimetre.id) not in ids
    assert str(ID_CABINET_DEV) in ids
    element = next(e for e in corps["elements"] if e["id"] == str(ID_CABINET_DEV))
    assert element == {
        "id": str(ID_CABINET_DEV),
        "nom": "Cabinet de développement",
        "reseau_id": str(ID_RESEAU_DEV),
        # Le compte de dev y est titulaire : il crée pour tout le cabinet.
        "ecriture": "cabinet",
    }


def test_reseaux_perimetre_et_forme(session: SessionSql, client: TestClient) -> None:
    autre_reseau = make_reseau(session)
    make_cabinet(session, reseau=autre_reseau)
    reponse = client.get("/api/v1/referentiel/reseaux")
    corps = reponse.json()
    ids = [element["id"] for element in corps["elements"]]
    assert str(autre_reseau.id) not in ids
    assert str(ID_RESEAU_DEV) in ids
    element = next(e for e in corps["elements"] if e["id"] == str(ID_RESEAU_DEV))
    assert element == {"id": str(ID_RESEAU_DEV), "nom": "Réseau de développement"}


def test_reseaux_responsable_voit_son_reseau_sans_cabinet(
    session: SessionSql, client: TestClient
) -> None:
    """Périmètre responsable_reseau (branche la plus complexe d'auth.py) :
    un réseau tout neuf, sans cabinet, doit rester visible pour son
    responsable."""
    responsable = make_utilisateur(
        session, cabinet=None, role_global="responsable_reseau"
    )
    reseau_sans_cabinet = make_reseau(session, responsable_id=responsable.id)
    autre_reseau = make_reseau(session)
    make_cabinet(session, reseau=autre_reseau)

    app.dependency_overrides[utilisateur_courant] = lambda: responsable
    try:
        reponse = client.get("/api/v1/referentiel/reseaux")
    finally:
        del app.dependency_overrides[utilisateur_courant]
    ids = [element["id"] for element in reponse.json()["elements"]]
    assert str(reseau_sans_cabinet.id) in ids
    assert str(autre_reseau.id) not in ids


def test_cabinets_exclut_les_inactifs(session: SessionSql, client: TestClient) -> None:
    inactif = Cabinet(nom="Cabinet fermé", reseau_id=ID_RESEAU_DEV, statut="inactif")
    session.add(inactif)
    session.flush()
    reponse = client.get("/api/v1/referentiel/cabinets")
    ids = [element["id"] for element in reponse.json()["elements"]]
    assert str(inactif.id) not in ids
    assert str(ID_CABINET_DEV) in ids


def test_moi_expose_le_role_groupe(session: SessionSql, client: TestClient) -> None:
    """Le front décide sur cette réponse ce qu'il montre de l'administration
    financière. Sans elle il l'affichait à tout le monde, et le
    refus n'arrivait qu'au premier enregistrement."""
    admin = make_utilisateur(session, role_global="admin_groupe")
    app.dependency_overrides[utilisateur_courant] = lambda: admin
    try:
        reponse = client.get("/api/v1/moi")
    finally:
        del app.dependency_overrides[utilisateur_courant]
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["id"] == str(admin.id)
    assert corps["email"] == admin.email
    assert corps["role_global"] == "admin_groupe"


def test_moi_sans_role_groupe(session: SessionSql, client: TestClient) -> None:
    """Un conseiller n'a pas de rôle groupe : `null`, jamais une chaîne vide,
    le front teste l'égalité à "admin_groupe"."""
    reponse = client.get("/api/v1/moi")
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["role_global"] is None


def test_moi_expose_le_telephone(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Le téléphone du CGP connecté sort de /moi, pour
    la signature des mails composés côté front (process de vente). Nul tant
    que personne ne l'a saisi : le front omet alors la ligne."""
    reponse = client.get("/api/v1/moi")
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["telephone"] is None

    utilisateur_dev.telephone = "06 12 34 56 78"
    session.flush()
    reponse = client.get("/api/v1/moi")
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["telephone"] == "06 12 34 56 78"


def test_moi_expose_la_photo_de_la_signature(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """L'avatar de l'en-tête porte la photo du conseiller. Elle vient de sa
    SIGNATURE de mail : lui
    en demander une seconde serait lui faire déposer deux fois le même
    fichier. Nulle sans signature : l'en-tête retombe sur les initiales."""
    assert client.get("/api/v1/moi").json()["photo_url"] is None

    utilisateur_dev.signature_structuree = {
        "nom": "Serge CLEMENT",
        "photo_url": "https://crm.test/api/v1/images-signature/abc",
    }
    session.flush()
    assert (
        client.get("/api/v1/moi").json()["photo_url"]
        == "https://crm.test/api/v1/images-signature/abc"
    )


def test_moi_photo_vide_vaut_photo_absente(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Le formulaire de signature écrit "" quand le champ n'est pas rempli.
    Servir cette chaîne telle quelle poserait un `src=""`, que certains
    navigateurs résolvent en rechargeant la page courante."""
    utilisateur_dev.signature_structuree = {"nom": "Serge CLEMENT", "photo_url": ""}
    session.flush()
    assert client.get("/api/v1/moi").json()["photo_url"] is None
