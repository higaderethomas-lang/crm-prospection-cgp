"""Fixtures de test.

Base dédiée : `crm_prospection_tests` (port 5440, `docker compose up -d` à la
racine du projet). Le schéma y est posé par `alembic upgrade head` au début
de la session de tests, avec le socle (réseau, cabinet et compte de dev).

Chaque test tourne dans une transaction annulée à la fin : rien n'est jamais
commité. `join_transaction_mode` en savepoint fait qu'un `session.commit()`
du code testé relâche un point de sauvegarde au lieu de valider la
transaction externe.

Authentification : les jetons sont signés ici avec le `JWT_SECRET` de test,
du même moule que ceux de `POST /auth/connexion` (`app/auth.py`).
"""

import os
import tempfile
import time
import uuid
from collections.abc import Iterator

import jwt

SECRET_JWT_DE_TEST = "secret-de-test-uniquement-0123456789-abcdefghijklmnop"

# L'environnement doit être posé avant tout import de l'app :
# `app.config.reglages` est construit à l'import, et les variables
# d'environnement priment sur le `.env` local.
os.environ["DATABASE_URL"] = os.environ.get(
    "DATABASE_URL_TESTS",
    "postgresql+psycopg://crm:crm@localhost:5440/crm_prospection_tests",
)
os.environ["JWT_SECRET"] = SECRET_JWT_DE_TEST
os.environ["STOCKAGE_DOSSIER"] = tempfile.mkdtemp(prefix="crm-prospection-tests-")
# Clé de chiffrement des secrets (Fernet), générée par session de test.
from cryptography.fernet import Fernet  # noqa: E402

os.environ["CLE_CHIFFREMENT_SECRETS"] = Fernet.generate_key().decode()

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session as SessionSql  # noqa: E402

from app.db import moteur, obtenir_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models.organisation import Cabinet, Utilisateur  # noqa: E402
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV, assurer_socle_dev  # noqa: E402
from app.main import AUTHENTIFIE  # noqa: E402
from tests import routes_retirees  # noqa: E402

# Les deux gestes retirés de l'API servie, montés pour les seuls tests du cycle
# de signature (`tests/routes_retirees.py`).
app.include_router(routes_retirees.router, prefix="/api/v1", dependencies=AUTHENTIFIE)

# Le `.env` d'un poste peut porter de vraies clés Google : une suite de tests
# ne doit jamais pouvoir armer un client réel.
from app.config import reglages  # noqa: E402

for _champ in (
    "google_client_id", "google_client_secret", "google_redirect_uri", "mistral_api_key",
):
    setattr(reglages, _champ, None)


def pytest_sessionstart(session: pytest.Session) -> None:
    """Pose le schéma sur la base de tests (idempotent)."""
    if hasattr(session.config, "workerinput"):
        return  # worker xdist : le contrôleur l'a déjà fait.
    from alembic import command
    from alembic.config import Config

    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Sans fichier ini : `alembic/env.py` ne rejoue alors pas `fileConfig`, qui
    # désactiverait les loggers de l'app pour toute la session de tests.
    configuration = Config()
    configuration.set_main_option("script_location", os.path.join(racine, "alembic"))
    command.upgrade(configuration, "head")
    # Le socle (réseau, cabinet, compte de dev) est commité une fois : sinon
    # chaque test l'insère dans sa transaction et les workers xdist se
    # bloquent les uns les autres sur la même clé.
    from app.db import Session

    from tests.factories import completer_fiche_cabinet

    with Session() as amorce:
        assurer_socle_dev(amorce)
        # La fiche réglementaire aussi : la fixture `client` la repose à chaque
        # test, et une valeur déjà en place n'émet plus d'UPDATE (sinon deux
        # workers se disputent le verrou de la ligne `cabinet`).
        completer_fiche_cabinet(amorce, amorce.get(Cabinet, ID_CABINET_DEV))
        amorce.commit()


@pytest.fixture(autouse=True)
def debit_repart_de_zero():
    """Le débit par compte (`app/debit.py`) compte en mémoire du process :
    chaque test part d'une fenêtre vide."""
    from app import debit

    debit.vider()
    yield
    debit.vider()


@pytest.fixture(autouse=True)
def cle_mistral_hors_base(monkeypatch):
    """La clé Mistral se lit en base par une session propre (services sans
    session de requête) : sans ce garde, la suite lirait la clé posée par
    l'écran Réglages sur la base de développement du poste, et un test qui
    simule « aucune clé » verrait une clé réelle. Les tests de la résolution
    le défont (`tests/test_cle_mistral.py`)."""
    from app.services import cle_mistral

    monkeypatch.setattr(cle_mistral, "cle_en_base", lambda: (False, None))
    monkeypatch.setattr(cle_mistral, "signaler_cle_refusee", lambda *_cle: None)


@pytest.fixture
def sans_cle_mistral_en_base(session):
    """Retire, DANS la transaction du test (annulée à la fin), la clé Mistral
    posée par l'écran Réglages sur la base de développement : les tests de la
    clé partent d'une table vide sans toucher à la vraie ligne."""
    import sqlalchemy as sa

    from app.models.plateforme import ParametrePlateforme

    session.execute(sa.delete(ParametrePlateforme).where(ParametrePlateforme.service == "mistral"))
    session.flush()


@pytest.fixture(autouse=True)
def journal_ia_hors_base(monkeypatch):
    """La porte de l'IA écrit son journal et lit son coût du jour par une
    session propre : sous ce garde, le journal va dans une liste (rendue au
    test), le coût du jour vaut zéro et la mémoire des lectures repart vide,
    pour qu'une lecture d'un test ne serve pas au suivant. Aucun test
    n'appelle Mistral en vrai : la clé est nulle (plus haut) et les tests de
    lecture branchent un `httpx.MockTransport`."""
    from app.services.ia import journal, memoire

    appels: list = []
    monkeypatch.setattr(journal, "recepteur", appels.append)
    monkeypatch.setattr(journal, "cout_du_jour", lambda *_: 0.0)
    memoire.LECTURES.vider()
    journal.oublier_le_cout_lu()
    yield appels
    memoire.LECTURES.vider()
    journal.oublier_le_cout_lu()


@pytest.fixture(autouse=True)
def orias_hors_reseau(monkeypatch):
    """Aucun test n'interroge le vrai registre de l'ORIAS : la validation
    d'une attestation ORIAS le lit au geste, et une coupure vaut un ORIAS
    muet (rien n'est bloqué)."""
    import httpx

    from app.services import registre_orias

    def _coupe(requete):
        raise httpx.ConnectError("réseau interdit pendant les tests", request=requete)

    monkeypatch.setattr(registre_orias, "TRANSPORT", httpx.MockTransport(_coupe))


@pytest.fixture(autouse=True)
def yousign_hors_reseau(monkeypatch):
    """Aucun test n'ouvre de vraie session Yousign : `tests/faux_yousign.brancher`
    remplace la session par un faux, tout autre chemin échoue bruyamment."""
    from app.services import signature_yousign

    def _reseau_interdit(email, mot_de_passe):
        raise AssertionError("Session Yousign réelle ouverte pendant un test.")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _reseau_interdit)


def signer_jeton(
    sub: uuid.UUID | str = ID_UTILISATEUR_DEV,
    expire_dans: int = 3600,
    secret: str = SECRET_JWT_DE_TEST,
    **claims: object,
) -> str:
    """Jeton de session du même moule que `app.auth.emettre_jeton`. Les
    claims passés en kwargs remplacent les valeurs par défaut."""
    maintenant = int(time.time())
    charge = {
        "sub": str(sub),
        "iat": maintenant,
        "exp": maintenant + expire_dans,
        "doit_changer_mdp": False,
    } | claims
    return jwt.encode(charge, secret, algorithm="HS256")


@pytest.fixture
def session() -> Iterator[SessionSql]:
    connexion = moteur.connect()
    transaction = connexion.begin()
    session = SessionSql(bind=connexion, join_transaction_mode="create_savepoint")
    assurer_socle_dev(session)
    yield session
    session.close()
    transaction.rollback()
    connexion.close()


@pytest.fixture
def utilisateur_dev(session: SessionSql) -> Utilisateur:
    """L'utilisateur du socle de dev, celui dont `client` signe les jetons."""
    return assurer_socle_dev(session)


@pytest.fixture
def cabinet_dev_niveau_1(session: SessionSql) -> Cabinet:
    """Le cabinet de dev au niveau de conseil 1, dans la transaction du test
    (`cadre_conseil.nom_rapport`)."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    cabinet.niveau_conseil = 1
    session.flush()
    return cabinet


@pytest.fixture
def client(session: SessionSql) -> Iterator[TestClient]:
    """Client HTTP authentifié, branché sur la session du test.

    La fiche réglementaire du cabinet de dev est complétée au passage : le
    DER se refuse sur une fiche incomplète (409 `cabinet_incomplet`), et la
    suite crée des DER partout. Les tests du
    blocage lui-même (`test_fiche_cabinet.py`) vident la fiche."""
    from tests.factories import completer_fiche_cabinet

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    app.dependency_overrides[obtenir_session] = lambda: session
    yield TestClient(app, headers={"Authorization": f"Bearer {signer_jeton()}"})
    app.dependency_overrides.clear()


@pytest.fixture
def cabinet_dev_vierge(session: SessionSql) -> None:
    """Le cabinet de dev ne porte que ce que le test y pose : les personnes
    déjà là passent dans un cabinet de quarantaine, sans conseiller, le temps
    de la transaction du test. Opt-in (`pytestmark`)."""
    import sqlalchemy as sa

    from app.models.crm import Personne
    from tests.factories import make_cabinet

    quarantaine = make_cabinet(session, nom="Quarantaine des seeds")
    session.execute(
        sa.update(Personne)
        .where(Personne.cabinet_id == ID_CABINET_DEV)
        .values(cabinet_id=quarantaine.id, conseiller_id=None)
    )
    session.flush()


@pytest.fixture
def registre_vierge(session: SessionSql) -> None:
    """Le miroir du registre des gels ne porte que ce que le test importe :
    les quatre tables du criblage sont vidées dans la transaction du test.
    Opt-in (`pytestmark`) : les modules du criblage seulement."""
    import sqlalchemy as sa

    from app.models.criblage import (
        CriblageCorrespondance,
        GelAvoirsImport,
        GelAvoirsNom,
        GelAvoirsRegistre,
    )

    for table in (CriblageCorrespondance, GelAvoirsNom, GelAvoirsRegistre, GelAvoirsImport):
        session.execute(sa.delete(table))
    session.flush()


@pytest.fixture
def client_anonyme(session: SessionSql) -> Iterator[TestClient]:
    app.dependency_overrides[obtenir_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def jour_metier_fige(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Le jour métier ne change pas PENDANT un test : une suite qui passe
    minuit ne doit pas rendre de rouges. Figé sur `horloge` et sur les modules
    qui ont importé `aujourdhui_paris` directement. `test_horloge.py`, dont
    l'horloge est le sujet, est exempté ; un `monkeypatch` de test l'emporte."""
    if request.node.module.__name__.endswith("test_horloge"):
        return

    import sys

    from app.services import horloge

    vrai = horloge.aujourdhui_paris
    jour = vrai()

    def fige(maintenant=None):  # noqa: ANN001, ANN202 - meme signature que l'originale
        # Avec un argument, ce n'est plus une horloge : `aujourdhui_paris(x)`
        # convertit un instant donné en jour de Paris, rien à figer.
        return jour if maintenant is None else vrai(maintenant)

    monkeypatch.setattr(horloge, "aujourdhui_paris", fige)
    # Les deux côtés : modules de l'app ET modules de test.
    for nom, module in list(sys.modules.items()):
        if not (nom.startswith("app.") or nom.startswith("tests.") or nom == "conftest"):
            continue
        if getattr(module, "aujourdhui_paris", None) is vrai:
            monkeypatch.setattr(module, "aujourdhui_paris", fige)
