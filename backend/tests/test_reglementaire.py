"""Dossier réglementaire : DER, lettre de mission,
KYC, rapport d'adéquation."""

import time
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.db import moteur
from app.erreurs import ErreurApi
from app.models.organisation import Utilisateur
from app.routers.reglementaire import confirmer_signature, refuser_signature
from app.schemas.reglementaire import ConfirmerSignatureCorps
from tests.factories import make_cabinet, make_lead


from app.services.reglementaire import rendre_gabarit


def test_rendre_gabarit_substitue_les_variables() -> None:
    resultat = rendre_gabarit(
        "Bonjour {{ prenom }} {{ nom }}.",
        {"prenom": "Anne", "nom": "Chevalier"},
    )
    assert resultat == "Bonjour Anne Chevalier."


def test_rendre_gabarit_variable_absente_reste_vide() -> None:
    """Politique "on génère toujours, on signale ce qui manque" : une
    variable absente ne bloque jamais le rendu."""
    resultat = rendre_gabarit("Nom : {{ nom }}.", {})
    assert resultat == "Nom : ."


def test_rendre_gabarit_echappe_le_html() -> None:
    resultat = rendre_gabarit("{{ nom }}", {"nom": "<script>alert(1)</script>"})
    assert "<script>" not in resultat
    assert "&lt;script&gt;" in resultat


def test_rendre_gabarit_bloque_l_evasion_sandbox() -> None:
    """Le contenu d'un template vient d'un admin (futur écran
    Administration), pas d'un développeur : jamais de code Python
    arbitraire exécutable, même une tentative d'évasion classique
    (accès aux sous-classes via __class__)."""
    from jinja2.exceptions import SecurityError

    payload = "{{ ''.__class__.__mro__[1].__subclasses__() }}"
    try:
        rendre_gabarit(payload, {})
        raise AssertionError("devait lever SecurityError")
    except SecurityError:
        pass


from app.models.reglementaire import DocumentGenere
from app.services.horloge import aujourdhui_paris
from app.services.reglementaire import finaliser_document
from tests.factories import make_prospect_avec_opportunite





def test_creer_document_du_meme_type_deja_actif_409(
    client: TestClient, session: SessionSql
) -> None:
    """Garde anti-doublon (volet serveur) : le front
    propose "Générer" sans savoir qu'un document du même type est déjà en
    cours. Deux DER actifs pour la même personne, c'est une pile de brouillons
    dans la liste des documents et un doute sur lequel fait foi."""
    personne = make_lead(session)
    premier = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert premier.status_code == 201

    second = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert second.status_code == 409
    assert second.json()["erreur"]["code"] == "document_actif_existant"
    # Un autre type reste libre.
    assert (
        client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "lettre_mission"},
        ).status_code
        == 201
    )


@pytest.mark.parametrize("statut_bloquant", ["brouillon", "finalise", "envoye_signature"])
def test_creer_document_bloque_par_chaque_statut_actif(
    client: TestClient, session: SessionSql, statut_bloquant: str
) -> None:
    personne = make_lead(session)
    session.add(
        DocumentGenere(
            personne_id=personne.id,
            type="der",
            contenu_html="<p>Contenu.</p>",
            statut=statut_bloquant,
        )
    )
    session.flush()
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "document_actif_existant"


@pytest.mark.parametrize("statut_clos", ["refuse", "signe"])
def test_creer_nouvelle_version_apres_document_clos(
    client: TestClient, session: SessionSql, statut_clos: str
) -> None:
    """`refuse` et `signe` sont des fins de course : le front propose
    "nouvelle version" et le serveur ne doit pas la bloquer (un DER signé il y
    a deux ans se refait quand la situation change, un refus se rejoue)."""
    personne = make_lead(session)
    session.add(
        DocumentGenere(
            personne_id=personne.id,
            type="der",
            contenu_html="<p>Contenu.</p>",
            statut=statut_clos,
        )
    )
    session.flush()
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 201


def test_creer_document_doublon_concurrent_refuse_par_l_index(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Garde anti-doublon, volet concurrence :
    `refuser_doublon_actif` est un SELECT puis un INSERT, deux POST
    simultanés passent tous les deux la garde et créent deux documents actifs
    du même type. L'index unique partiel `uq_document_genere_actif` (0015)
    tranche à l'écriture.

    La fenêtre de concurrence est simulée en neutralisant la garde
    applicative : c'est exactement l'état du perdant, dont le SELECT a eu lieu
    avant que le gagnant ne committe. `_document_actif` (la lecture) n'est pas
    touchée, le chemin d'erreur peut donc toujours retrouver l'existant."""
    personne = make_lead(session)
    session.add(
        DocumentGenere(
            personne_id=personne.id, type="der", contenu_html="<p>Du gagnant.</p>"
        )
    )
    # Commité : l'échec de l'INSERT déclenche un rollback côté service, qui
    # annulerait un simple flush (motif de `test_assureur_slug_existant_409`).
    session.commit()

    monkeypatch.setattr(
        "app.services.reglementaire.refuser_doublon_actif",
        lambda *args, **kwargs: None,
    )
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "document_actif_existant"
    assert reponse.json()["erreur"]["details"]["document_id"]

    # Le perdant n'a rien laissé derrière lui : un seul document actif.
    session.expire_all()
    actifs = session.execute(
        sa.select(sa.func.count())
        .select_from(DocumentGenere)
        .where(
            DocumentGenere.personne_id == personne.id,
            DocumentGenere.type == "der",
            DocumentGenere.statut.in_(("brouillon", "finalise", "envoye_signature")),
        )
    ).scalar_one()
    assert actifs == 1


def test_index_actif_laisse_coexister_les_documents_clos(
    client: TestClient, session: SessionSql
) -> None:
    """L'index de 0015 est partiel : il ne porte que sur les statuts actifs.
    Plusieurs versions closes du même type s'empilent (journal d'audit), et
    une nouvelle version reste créable au-dessus."""
    personne = make_lead(session)
    for statut in ("refuse", "signe", "refuse"):
        session.add(
            DocumentGenere(
                personne_id=personne.id,
                type="der",
                contenu_html="<p>Version close.</p>",
                statut=statut,
            )
        )
    session.commit()
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 201


def test_lister_documents_generes(client: TestClient, session: SessionSql) -> None:
    personne = make_lead(session)
    client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    )
    reponse = client.get(f"/api/v1/personnes/{personne.id}/documents-reglementaires")
    assert reponse.status_code == 200
    types = {e["type"] for e in reponse.json()["elements"]}
    assert types == {"der", "lettre_mission"}


def test_lister_documents_generes_plus_recent_en_premier(
    client: TestClient, session: SessionSql
) -> None:
    """La liste se lit "plus récent en premier" mais le tri
    ne portait que sur `genere_le`, dont le défaut `now()` vaut
    `transaction_timestamp()` : deux documents créés dans la même transaction
    partagent la même valeur et l'ordre devient celui du plan Postgres. Le
    départage se fait sur `id` décroissant, et le test pose `genere_le`
    explicitement plutôt que de s'en remettre à l'horloge transactionnelle."""
    personne = make_lead(session)
    meme_instant = sa.func.now()
    identifiants = sorted(uuid.uuid4() for _ in range(3))
    # Insérés dans l'ordre croissant d'id : sans départage, le plan les rend
    # dans cet ordre-là, l'inverse de l'ordre attendu.
    for identifiant, type_document in zip(
        identifiants, ("der", "lettre_mission", "rapport_lcb_ft")
    ):
        session.add(
            DocumentGenere(
                id=identifiant,
                personne_id=personne.id,
                type=type_document,
                contenu_html="<p>Contenu.</p>",
                genere_le=meme_instant,
            )
        )
    plus_ancien = DocumentGenere(
        personne_id=personne.id,
        type="bilan_patrimonial",
        contenu_html="<p>Contenu.</p>",
        genere_le=sa.func.now() - timedelta(hours=1),
    )
    session.add(plus_ancien)
    session.flush()

    elements = client.get(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires"
    ).json()["elements"]
    assert [e["id"] for e in elements] == [
        *(str(i) for i in reversed(identifiants)),
        str(plus_ancien.id),
    ]


def test_lire_document_genere_par_id(client: TestClient, session: SessionSql) -> None:
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    ).json()
    reponse = client.get(f"/api/v1/documents-reglementaires/{cree['id']}")
    assert reponse.status_code == 200
    assert reponse.json()["type"] == "lettre_mission"


def test_document_genere_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    autre = make_cabinet(session)
    personne = make_lead(session, cabinet_id=autre.id)
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 404


def test_document_du_perimetre_protege_lecture_pdf_et_edition(
    client: TestClient, session: SessionSql
) -> None:
    """`_document_du_perimetre` protège la lecture, l'édition, la
    finalisation, le téléchargement PDF et la signature d'un document déjà
    créé (pas seulement la création, déjà couverte par
    `test_document_genere_hors_perimetre_404`) : hors périmètre, 404 partout,
    jamais 403 ni 200."""
    autre = make_cabinet(session)
    personne = make_lead(session, cabinet_id=autre.id)
    document = DocumentGenere(
        personne_id=personne.id, type="der", contenu_html="<p>Contenu.</p>"
    )
    session.add(document)
    session.flush()

    assert client.get(f"/api/v1/documents-reglementaires/{document.id}").status_code == 404
    assert (
        client.get(f"/api/v1/documents-reglementaires/{document.id}/pdf").status_code
        == 404
    )
    reponse_patch = client.patch(
        f"/api/v1/documents-reglementaires/{document.id}",
        json={"contenu_html": "<p>Tentative.</p>"},
    )
    assert reponse_patch.status_code == 404


def test_editer_contenu_tant_que_brouillon(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Texte rédigé par le CGP.</p>"},
    )
    assert reponse.status_code == 200
    assert reponse.json()["contenu_html"] == "<p>Texte rédigé par le CGP.</p>"


def test_editer_contenu_vide_rejete(client: TestClient, session: SessionSql) -> None:
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "   "},
    )
    assert reponse.status_code == 422


def test_editer_document_finalise_409(client: TestClient, session: SessionSql) -> None:
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id, type="der", contenu_html="figé", statut="finalise"
    )
    session.add(document)
    session.flush()
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{document.id}",
        json={"contenu_html": "tentative de modification"},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "statut_invalide"


def _mock_stockage_documents(monkeypatch) -> dict:
    """Remplace `stockage_documents.enregistrer_pdf`/`lire_pdf` par un
    stockage en mémoire, comme `test_photos.py` mocke `telecharger_photo` au
    niveau routeur : ces tests d'intégration exercent la finalisation et le
    téléchargement, pas le détail du stockage Storage lui-même (déjà couvert
    par `test_stockage_documents.py`)."""
    stockage: dict[uuid.UUID, bytes] = {}

    def faux_enregistrer(document_id: uuid.UUID, contenu: bytes) -> None:
        stockage[document_id] = contenu

    def faux_lire(document_id: uuid.UUID) -> bytes | None:
        return stockage.get(document_id)

    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.enregistrer_pdf", faux_enregistrer
    )
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.lire_pdf", faux_lire
    )
    # Aucun PDF signé rapatrié dans ces tests : la version officielle est la
    # finalisation (`lire_pdf_officiel`).
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.lire_pdf_signe",
        lambda document_id: None,
    )
    return stockage


def test_finaliser_verrouille_le_contenu_et_rend_le_pdf(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<h1>DER</h1><p>Contenu de test.</p>"},
    )
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/finaliser"
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["statut"] == "finalise"
    assert corps["finalise_le"] is not None

    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(cree["id"]))
    assert document.contenu_html == "<h1>DER</h1><p>Contenu de test.</p>"


def test_finaliser_conditionne_son_ecriture_au_contenu_rendu(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le rendu Playwright puis l'upload Storage prennent plusieurs secondes.
    Plutôt qu'un `SELECT ... FOR UPDATE` tenu pendant tout ce temps (qui
    immobilise une connexion du pool sur un appel réseau), la finalisation écrit par UPDATE conditionnel : la précondition
    (statut `brouillon` ET contenu identique à celui qui vient d'être rendu)
    vit dans le `WHERE`, évaluée par Postgres au moment de l'écriture. Aucune
    ressource de base n'est tenue pendant le rendu, et un PATCH concurrent
    fait échouer le `WHERE` au lieu de falsifier le contenu figé."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )

    requetes: list[str] = []

    def capturer(connexion, curseur, requete, parametres, contexte, lot) -> None:
        requetes.append(requete)

    sa.event.listen(moteur, "before_cursor_execute", capturer)
    try:
        reponse = client.post(
            f"/api/v1/documents-reglementaires/{cree['id']}/finaliser"
        )
    finally:
        sa.event.remove(moteur, "before_cursor_execute", capturer)

    assert reponse.status_code == 200
    ecritures = [
        requete
        for requete in requetes
        if requete.strip().startswith("UPDATE document_genere")
        and "statut" in requete.split("WHERE", 1)[-1]
        and "contenu_html" in requete.split("WHERE", 1)[-1]
    ]
    assert ecritures, requetes
    # Aucun verrou de ligne : plus rien n'est tenu pendant le rendu.
    assert not [
        requete
        for requete in requetes
        if "FROM document_genere" in requete and "FOR UPDATE" in requete
    ]


def test_patch_concurrent_pendant_finaliser_ne_modifie_pas_le_contenu(
    session: SessionSql, monkeypatch
) -> None:
    """Le front autosauve en PATCH avec debounce. Le
    CGP tape sa dernière phrase puis clique "Finaliser" avant que le debounce
    n'ait purgé : le PATCH arrive pendant le rendu Playwright, plusieurs
    secondes. Le contenu figé doit rester exactement celui qui a été rendu en
    PDF (valeur probante, `COMMENTAIRE_DOCUMENT_GENERE`) : la finalisation
    sort en 409 plutôt que de figer un texte qu'elle n'a pas rendu.

    Deux sessions liées à la connexion de la fixture (motif de
    `test_finaliser_refuse_apres_commit_concurrent_dans_une_autre_session`) :
    chaque commit y relâche un savepoint, les écritures de l'une sont
    immédiatement visibles à l'autre."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id, type="der", contenu_html="<p>Version rédigée.</p>"
    )
    session.add(document)
    session.commit()
    document_id = document.id

    session_f = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    session_p = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    try:
        document_f = session_f.get(DocumentGenere, document_id)

        def rendre_pdf_avec_patch_concurrent(contenu_html: str) -> bytes:
            document_p = session_p.get(DocumentGenere, document_id)
            document_p.contenu_html = "<p>Falsification.</p>"
            session_p.commit()
            return b"%PDF-factice"

        monkeypatch.setattr(
            "app.services.reglementaire.rendre_pdf", rendre_pdf_avec_patch_concurrent
        )

        with pytest.raises(ErreurApi) as exc_info:
            finaliser_document(session_f, document_f)
        assert exc_info.value.http_status == 409
        assert exc_info.value.code == "statut_invalide"
    finally:
        session_p.close()
        session_f.close()

    session.expire_all()
    relu = session.get(DocumentGenere, document_id)
    # Le document n'a PAS été figé sur un contenu que personne n'a rendu.
    assert relu.statut == "brouillon"
    assert relu.finalise_le is None


def test_finaliser_refuse_apres_commit_concurrent_dans_une_autre_session(
    session: SessionSql, monkeypatch
) -> None:
    """Deux requêtes `finaliser` concurrentes : la seconde a chargé le
    document à `brouillon` avant que la première ne committe `finalise`. Elle
    ne doit jamais refinaliser (double rendu, `finalise_le` écrasé). La lecture
    Python peut être périmée - c'est le `WHERE statut = 'brouillon'` de
    l'UPDATE conditionnel qui tranche, et il rend 409.

    Deux sessions distinctes (deux identity maps), liées à la même connexion
    que la fixture `session` : chaque commit y relâche un savepoint sur la
    transaction externe partagée, donc les écritures de l'une sont
    immédiatement visibles à l'autre - deux requêtes HTTP concurrentes
    simulées sans sortir de l'isolation de test."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id, type="der", contenu_html="<p>Contenu.</p>"
    )
    session.add(document)
    session.commit()
    document_id = document.id

    # `join_transaction_mode="create_savepoint"`, comme la fixture `session`
    # elle-même (conftest.py). Les savepoints s'imbriquent : relâcher celui
    # d'une session extérieure détruit ceux ouverts après. La session qui
    # committe est donc toujours la plus intérieure, et elle est refermée
    # avant que l'extérieure ne reprenne la main.
    session_a = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    session_b = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    try:
        # Chaque session charge le document tôt, comme le fait
        # `_document_du_perimetre` avant d'appeler `finaliser_document`.
        document_a = session_a.get(DocumentGenere, document_id)
        document_b = session_b.get(DocumentGenere, document_id)

        finaliser_document(session_b, document_b)
        session_b.close()

        with pytest.raises(ErreurApi) as exc_info:
            finaliser_document(session_a, document_a)
        assert exc_info.value.http_status == 409
        assert exc_info.value.code == "statut_invalide"
    finally:
        session_b.close()
        session_a.close()


def test_finaliser_perdant_ne_televerse_aucun_pdf(
    session: SessionSql, monkeypatch
) -> None:
    """La clé Storage est partagée (`{id}.pdf`,
    `x-upsert`). Tant que l'upload précédait l'UPDATE conditionnel, le perdant
    d'une finalisation concurrente écrasait le PDF du gagnant avant de sortir
    en 409 : le document restait `finalise` sur le contenu du gagnant, mais
    c'est le PDF du perdant qui était servi au téléchargement : un document à valeur
    probante dont le PDF ne correspond pas au contenu figé.

    L'upload a lieu APRÈS l'UPDATE gagnant : le perdant n'écrit rien.

    Deux sessions liées à la connexion de la fixture, même motif que
    `test_finaliser_refuse_apres_commit_concurrent_dans_une_autre_session`."""
    televersements: list[tuple[uuid.UUID, bytes]] = []

    def faux_enregistrer(document_id: uuid.UUID, contenu: bytes) -> None:
        televersements.append((document_id, contenu))

    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.enregistrer_pdf", faux_enregistrer
    )
    monkeypatch.setattr(
        "app.services.reglementaire.rendre_pdf",
        lambda contenu_html: b"%PDF-" + contenu_html.encode(),
    )

    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id, type="der", contenu_html="<p>Contenu.</p>"
    )
    session.add(document)
    session.commit()
    document_id = document.id

    session_a = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    session_b = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    try:
        document_a = session_a.get(DocumentGenere, document_id)
        document_b = session_b.get(DocumentGenere, document_id)

        finaliser_document(session_b, document_b)
        session_b.close()

        with pytest.raises(ErreurApi) as exc_info:
            finaliser_document(session_a, document_a)
        assert exc_info.value.http_status == 409
    finally:
        session_b.close()
        session_a.close()

    assert televersements == [(document_id, b"%PDF-<p>Contenu.</p>")]


def test_finaliser_deux_fois_409(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Texte.</p>"},
    )
    assert client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/finaliser"
    ).status_code == 200
    seconde = client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    assert seconde.status_code == 409


def test_finaliser_contenu_sans_texte_visible_refuse(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un éditeur riche laisse volontiers un paragraphe vide (`<p><br></p>`,
    `&nbsp;`) : le PATCH le laisse passer (chaîne non vide au sens Pydantic),
    la finalisation non - le PDF serait blanc."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id, type="der", contenu_html="<p><br></p><p>&nbsp;</p>"
    )
    session.add(document)
    session.flush()
    reponse = client.post(f"/api/v1/documents-reglementaires/{document.id}/finaliser")
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_finaliser_echec_storage_ne_committe_pas_le_statut(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """`enregistrer_pdf` est appelé AVANT le commit du
    statut/`finalise_le` : un échec Storage (timeout, panne, mauvaise config)
    ne doit jamais laisser un document `finalise` en base sans PDF stocké
    (bloqué en permanence : aucune route ne repasse un document en
    `brouillon`)."""
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )

    def enregistrer_pdf_echoue(document_id: uuid.UUID, contenu: bytes) -> None:
        raise RuntimeError("Panne Storage simulée")

    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.enregistrer_pdf",
        enregistrer_pdf_echoue,
    )
    reponse = client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    # `_erreur_interne_avec_cors` (app/main.py) capture l'exception et rend un
    # 500 normalisé, plutôt que de la laisser remonter au client de test.
    assert reponse.status_code == 500

    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(cree["id"]))
    assert document.statut == "brouillon"
    assert document.finalise_le is None

    # Le document est resté `brouillon` : un `finaliser` ultérieur réussi
    # doit encore pouvoir avoir lieu, pas bloqué par l'échec précédent.
    _mock_stockage_documents(monkeypatch)
    reponse = client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "finalise"


def test_editer_apres_finalisation_ne_touche_pas_le_pdf_deja_rendu(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le PATCH est déjà refusé en 409 après finalisation (Tâche 5) : ce
    test verrouille explicitement que contenu_html reste identique après
    une tentative, gardant la valeur probante du document signé."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Version signée.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Tentative de falsification.</p>"},
    )
    relu = client.get(f"/api/v1/documents-reglementaires/{cree['id']}").json()
    assert relu["contenu_html"] == "<p>Version signée.</p>"


def test_telecharger_le_pdf_apres_finalisation(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    reponse = client.get(f"/api/v1/documents-reglementaires/{cree['id']}/pdf")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "application/pdf"
    assert reponse.content[:4] == b"%PDF"


def test_le_pdf_porte_le_nom_du_document_et_de_son_client(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """« der-<client>-<date>.pdf », et non « document.pdf ».

    La route servait son PDF sans `Content-Disposition` : tant que le front
    l'ouvrait dans un onglet, personne ne le voyait. Depuis qu'il le télécharge
    (`lib/telechargement.ts`), tous les documents d'un client
    tomberaient sous le même nom de repli dans le dossier du conseiller.
    """
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")

    reponse = client.get(f"/api/v1/documents-reglementaires/{cree['id']}/pdf")

    assert reponse.status_code == 200
    disposition = reponse.headers["content-disposition"]
    assert disposition.startswith("attachment; ")
    assert "filename=\"der-" in disposition
    # Le nom du client, translittéré : ces fichiers voyagent en pièce jointe.
    assert _translitterer_pour_test(personne) in disposition


def _translitterer_pour_test(personne) -> str:
    from app.services.rapports.formats import _translitterer
    from app.services.personnes import nom_affichage_py

    return _translitterer(nom_affichage_py(personne.prenom, personne.nom))


def test_le_pdf_signe_remplace_la_finalisation_au_telechargement(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le signé remplace la finalisation : c'est la version la plus
    officielle. Dès qu'un PDF signé est rapatrié du
    prestataire, c'est lui que la route sert, et le nom l'annonce."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.lire_pdf_signe",
        lambda document_id: b"%PDF-signe",
    )

    reponse = client.get(f"/api/v1/documents-reglementaires/{cree['id']}/pdf")

    assert reponse.status_code == 200
    assert reponse.content == b"%PDF-signe"
    disposition = reponse.headers["content-disposition"]
    assert 'filename="der-' in disposition
    assert disposition.endswith('-signe.pdf"')


def test_telecharger_le_pdf_avant_finalisation_404(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.get(f"/api/v1/documents-reglementaires/{cree['id']}/pdf")
    assert reponse.status_code == 404
    assert "pas encore finalisé" in reponse.json()["erreur"]["message"]


def test_pdf_absent_d_un_document_finalise_ne_dit_pas_brouillon(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un document FINALISÉ dont le fichier a disparu du coffre ne se dit
    pas « pas encore finalisé ».

    Mesuré sur la fiche client : la ligne affichait « DER - Signé le
    09 août 2026 » et le clic rendait « PDF non disponible : document pas
    encore finalisé. » Un document signé est nécessairement finalisé : le
    conseiller partait chercher un brouillon qui n'existe pas.
    `lire_pdf_officiel` rend `None` pour deux causes, la route n'en
    retenait qu'une. En local la cause était un artefact de seed ; en
    production, c'est un objet perdu, et le message doit le dire."""
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id,
        type="der",
        contenu_html="<p>Contenu.</p>",
        statut="signe",
        finalise_le=datetime(2026, 8, 9, 10, 0, tzinfo=timezone.utc),
        signe_le=date(2026, 8, 9),
    )
    session.add(document)
    session.flush()
    # Le coffre répond, mais l'objet n'y est pas : ni panne (503), ni
    # brouillon.
    monkeypatch.setattr(
        "app.services.stockage_documents.lire_pdf_officiel", lambda _id: None
    )

    reponse = client.get(f"/api/v1/documents-reglementaires/{document.id}/pdf")

    assert reponse.status_code == 404
    message = reponse.json()["erreur"]["message"]
    assert "pas encore finalisé" not in message
    assert "n'est plus dans le coffre" in message


def test_pdf_storage_indisponible_ne_sort_pas_en_500(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Stockage des fichiers en maintenance. `GET /pdf`
    d'un document parfaitement finalisé rendait un 500 `erreur_interne` sans
    détail : le front ne pouvait pas distinguer "pas encore finalisé" (404)
    de "réessaie dans deux minutes"."""
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id,
        type="der",
        contenu_html="<p>Contenu.</p>",
        statut="finalise",
    )
    session.add(document)
    session.flush()

    def get_en_panne(*_args, **_kwargs):
        raise PermissionError("disque illisible")

    monkeypatch.setattr("app.services.stockage_fichiers.telecharger", get_en_panne)
    reponse = client.get(f"/api/v1/documents-reglementaires/{document.id}/pdf")
    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "stockage_indisponible"


def test_finaliser_storage_indisponible_sort_en_503(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Même panne côté écriture : le document reste `brouillon`, la
    finalisation est rejouable."""
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )

    def post_en_panne(*_args, **_kwargs):
        raise OSError("disque plein")

    monkeypatch.setattr("app.services.reglementaire.rendre_pdf", lambda _: b"%PDF")
    monkeypatch.setattr("app.services.stockage_fichiers.televerser", post_en_panne)
    reponse = client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "stockage_indisponible"

    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(cree["id"]))
    assert document.statut == "brouillon"
    assert document.finalise_le is None


def _document_finalise(client: TestClient, personne_id: uuid.UUID, monkeypatch) -> dict:
    _mock_stockage_documents(monkeypatch)
    cree = client.post(
        f"/api/v1/personnes/{personne_id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")
    return cree


def test_envoyer_en_signature(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer"
    )
    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "envoye_signature"


def test_envoyer_en_signature_avant_finalisation_409(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer"
    )
    assert reponse.status_code == 409


def test_confirmer_signature_repli_manuel(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer")
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/confirmer",
        json={"date_signature": aujourdhui_paris().isoformat()},
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["statut"] == "signe"
    assert corps["signe_le"] == aujourdhui_paris().isoformat()


def test_confirmer_signature_date_future_refusee(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Rien n'encadrait `date_signature`, une date en
    2099 était acceptée telle quelle. Sur un document à valeur probante, une
    date de signature qui n'est pas encore arrivée est une incohérence
    d'audit. Le repo borne déjà ses dates ailleurs (`date_passee` dans
    `prospects.py`)."""
    # **Demain a l'heure de Paris**. `refuser_date_future`
    # (`services/horloge.py`) lit l'heure de Paris ; `date.today() + 1 jour` en
    # fuseau runner tombait sur le jour meme a Paris entre 22h UTC et minuit, et
    # le serveur acceptait (200) une date que ce test veut voir refusee.
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer")
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/confirmer",
        json={
            "date_signature": (aujourdhui_paris() + timedelta(days=1)).isoformat()
        },
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"

    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(cree["id"]))
    assert document.statut == "envoye_signature"
    assert document.signe_le is None


def test_confirmer_signature_sans_envoi_prealable_409(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/confirmer",
        json={"date_signature": "2026-08-11"},
    )
    assert reponse.status_code == 409


def test_refuser_signature(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer")
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/refuser"
    )
    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "refuse"


def test_refuser_signature_sans_envoi_prealable_409(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/refuser"
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "statut_invalide"


def test_confirmer_et_refuser_concurrents_ne_produisent_pas_un_etat_mixte(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Double-clic, onglet dupliqué, ou deux CGP du
    même cabinet sur la même fiche. Les deux requêtes lisent
    `envoye_signature`, les deux passent leur check, la dernière écrit : on
    obtenait `statut = "refuse"` AVEC `signe_le` renseigné, un état que le
    modèle d'états interdit et qu'aucune lecture ne peut plus démêler. La
    seconde transition doit sortir en 409, jamais écraser la première."""
    personne = make_lead(session)
    document = DocumentGenere(
        personne_id=personne.id,
        type="der",
        contenu_html="<p>Contenu.</p>",
        statut="envoye_signature",
    )
    session.add(document)
    session.commit()
    document_id = document.id

    # Le refus est la session extérieure, la confirmation l'intérieure : sur
    # une connexion partagée, relâcher un savepoint extérieur détruit ceux
    # ouverts après (cf. `test_finaliser_refuse_apres_commit_concurrent...`).
    session_refus = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    session_confirmation = SessionSql(
        bind=session.connection(), join_transaction_mode="create_savepoint"
    )
    try:
        # Les deux requêtes ont chargé le document à `envoye_signature` avant
        # que l'autre n'écrive (identity maps distinctes, comme deux workers).
        document_refus = session_refus.get(DocumentGenere, document_id)
        session_confirmation.get(DocumentGenere, document_id)

        confirmer_signature(
            document_id,
            ConfirmerSignatureCorps(date_signature=aujourdhui_paris()),
            session_confirmation,
            utilisateur_dev,
        )
        session_confirmation.close()

        with pytest.raises(ErreurApi) as exc_info:
            refuser_signature(document_id, session_refus, utilisateur_dev)
        assert exc_info.value.http_status == 409
        assert exc_info.value.code == "statut_invalide"

        session_refus.refresh(document_refus)
        assert document_refus.statut == "signe"
        assert document_refus.signe_le == aujourdhui_paris()
    finally:
        session_confirmation.close()
        session_refus.close()


def test_envoyer_en_signature_deux_fois_409(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    cree = _document_finalise(client, personne.id, monkeypatch)
    assert (
        client.post(
            f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer"
        ).status_code
        == 200
    )
    seconde = client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/signature/envoyer"
    )
    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "statut_invalide"




# ---------------------------------------------------------------------------
# La liste des documents attendus (migration 0109)
#
# Deux types s'ajoutent, aucun ne part. Ce que ces tests verrouillent, c'est
# la règle qui a commandé toute la migration : un document généré est
# opposable, et la production en a déjà généré. Un type retiré de
# la liste ATTENDUE garde ses documents lisibles.
# ---------------------------------------------------------------------------


def test_le_bilan_patrimonial_est_un_document_de_la_personne(
    client: TestClient, session: SessionSql
) -> None:
    """« Bilan patrimonial mis en page et signé » : il vaut pour la
    personne, quel que soit ce qu'elle achète. Aucune variable de rendu n'a
    été ajoutée pour lui, `fiche` expose déjà le bilan résolu du foyer."""
    personne, _ = make_prospect_avec_opportunite(session)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["type"] == "bilan_patrimonial"


def test_les_documents_s_impriment_a_la_file_et_jamais_en_parallele(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un seul Chromium à la fois, quel que soit le nombre de demandes.

    Mesuré : `rendre_pdf` relançait un driver Playwright complet
    par document, 172 des 302 ms d'un rendu, et laissait quatre documents
    simultanés se disputer les cœurs. La box de production a **2 vCPU partagés
    avec cinq autres services**, et un seul PDF en vol
    suffisait à faire décrocher une route de liste à 1,2 s.

    Le driver est désormais tenu par un fil unique, qui est aussi la file
    d'attente : quatre documents s'y suivent. Après correction, un document seul
    passe de 283 à 103 ms de médiane, et quatre simultanés de 0,71 à 0,41 s de
    mur.

    Le navigateur, lui, n'est pas mis en réserve : `_imprimer` en lance un par
    document et le referme, parce que deux documents servis ici appartiennent à
    deux clients différents. C'est l'isolation d'aujourd'hui, gardée telle
    quelle ; la campagne n'a pas su borner la fuite d'un processus partagé.
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from app.services import reglementaire

    verrou = threading.Lock()
    en_cours = 0
    pic = 0

    # `pw` en premier argument : le driver est passé au
    # rendu au lieu d'être posé sur le fil (`threading.local`), pour que
    # l'atelier puisse être remplacé sans laisser un handle mort derrière lui.
    def _lent(pw, page_complete: str) -> bytes:
        nonlocal en_cours, pic
        with verrou:
            en_cours += 1
            pic = max(pic, en_cours)
        time.sleep(0.05)
        with verrou:
            en_cours -= 1
        return b"%PDF-fix37"

    monkeypatch.setattr(reglementaire, "_imprimer", _lent)
    with ThreadPoolExecutor(max_workers=4) as demandeurs:
        rendus = [
            futur.result()
            for futur in [
                demandeurs.submit(reglementaire.rendre_pdf, f"<p>{rang}</p>")
                for rang in range(4)
            ]
        ]

    assert rendus == [b"%PDF-fix37"] * 4
    assert pic == 1
