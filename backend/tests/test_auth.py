"""Authentification : connexion par email et mot de passe, vérification du
jeton de session HS256 sur toute l'API (`app/auth.py`, `app/routers/auth.py`)."""

import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.auth import hacher_mot_de_passe, verifier_mot_de_passe
from app.models.organisation import Utilisateur
from tests.conftest import SECRET_JWT_DE_TEST, signer_jeton
from tests.factories import make_utilisateur
from tests.socle import ID_CABINET_DEV

# Une vraie route montée : la vérification passe par la protection globale
# de `app/main.py`.
CHEMIN_PROTEGE = "/api/v1/leads"
MOT_DE_PASSE = "Un-mot-de-passe-solide"


def _appel(client_anonyme: TestClient, jeton: str):
    return client_anonyme.get(CHEMIN_PROTEGE, headers={"Authorization": f"Bearer {jeton}"})


def _assert_non_authentifie(reponse) -> None:
    assert reponse.status_code == 401, reponse.text
    assert reponse.json()["erreur"]["code"] == "non_authentifie"


def _compte(session: SessionSql, **champs) -> Utilisateur:
    from app.models.organisation import Cabinet

    utilisateur = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(MOT_DE_PASSE)
    for champ, valeur in champs.items():
        setattr(utilisateur, champ, valeur)
    session.flush()
    return utilisateur


def _connexion(client_anonyme: TestClient, email: str, mot_de_passe: str = MOT_DE_PASSE):
    return client_anonyme.post(
        "/api/v1/auth/connexion", json={"email": email, "mot_de_passe": mot_de_passe}
    )


# --- Empreinte du mot de passe ------------------------------------------------


def test_empreinte_scrypt_salee_et_verifiable() -> None:
    a, b = hacher_mot_de_passe("secret-123"), hacher_mot_de_passe("secret-123")
    assert a != b and a.startswith("scrypt$")
    assert verifier_mot_de_passe("secret-123", a)
    assert not verifier_mot_de_passe("secret-124", a)


def test_empreinte_absente_ou_illisible_vaut_refus() -> None:
    assert not verifier_mot_de_passe("x", None)
    assert not verifier_mot_de_passe("x", "")
    assert not verifier_mot_de_passe("x", "pas-une-empreinte")
    assert not verifier_mot_de_passe("x", "bcrypt$1$2$3$4$5")


# --- Connexion ----------------------------------------------------------------


def test_connexion_reussie_rend_un_jeton_qui_ouvre_l_api(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    compte = _compte(session)
    reponse = _connexion(client_anonyme, compte.email.upper())
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    claims = jwt.decode(corps["jeton"], SECRET_JWT_DE_TEST, algorithms=["HS256"])
    assert claims["sub"] == str(compte.id)
    assert claims["doit_changer_mdp"] is False
    assert claims["exp"] - claims["iat"] == 12 * 3600
    expire_le = datetime.fromisoformat(corps["expire_le"].replace("Z", "+00:00"))
    assert abs(expire_le.timestamp() - claims["exp"]) < 1
    assert _appel(client_anonyme, corps["jeton"]).status_code == 200


def test_mauvais_mot_de_passe_401_identifiants_invalides(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    compte = _compte(session)
    reponse = _connexion(client_anonyme, compte.email, "pas-le-bon")
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "identifiants_invalides"


def test_email_inconnu_meme_reponse(client_anonyme: TestClient) -> None:
    reponse = _connexion(client_anonyme, "personne@exemple.fr")
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "identifiants_invalides"


def test_compte_inactif_ou_sans_mot_de_passe_refuse(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    inactif = _compte(session, actif=False)
    sans_mdp = _compte(session, mot_de_passe_hash=None)
    for compte in (inactif, sans_mdp):
        reponse = _connexion(client_anonyme, compte.email)
        assert reponse.status_code == 401
        assert reponse.json()["erreur"]["code"] == "identifiants_invalides"


def test_connexion_doit_changer_mdp_n_ouvre_que_le_changement(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    compte = _compte(session, doit_changer_mdp=True)
    reponse = _connexion(client_anonyme, compte.email)
    assert reponse.status_code == 200
    jeton = reponse.json()["jeton"]
    assert jwt.decode(jeton, SECRET_JWT_DE_TEST, algorithms=["HS256"])["doit_changer_mdp"]
    bloque = _appel(client_anonyme, jeton)
    assert bloque.status_code == 403
    assert bloque.json()["erreur"]["code"] == "mot_de_passe_a_changer"
    change = client_anonyme.post(
        "/api/v1/mot-de-passe/changement",
        json={"ancien": MOT_DE_PASSE, "nouveau": "Un-nouveau-mot-de-passe"},
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert change.status_code == 204, change.text
    session.refresh(compte)
    assert compte.doit_changer_mdp is False
    # Nouvelle connexion : le jeton ouvre tout.
    reponse = _connexion(client_anonyme, compte.email, "Un-nouveau-mot-de-passe")
    assert reponse.status_code == 200
    assert _appel(client_anonyme, reponse.json()["jeton"]).status_code == 200


# --- Vérification du jeton ------------------------------------------------------


def test_200_jeton_valide(client: TestClient) -> None:
    assert client.get(CHEMIN_PROTEGE).status_code == 200


def test_health_public_sans_jeton(client_anonyme: TestClient) -> None:
    reponse = client_anonyme.get("/health")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok"}


def test_401_sans_header(client_anonyme: TestClient) -> None:
    _assert_non_authentifie(client_anonyme.get(CHEMIN_PROTEGE))


def test_401_header_mal_forme(client_anonyme: TestClient) -> None:
    reponse = client_anonyme.get(CHEMIN_PROTEGE, headers={"Authorization": "Basic abc"})
    _assert_non_authentifie(reponse)


def test_401_jeton_expire(client_anonyme: TestClient) -> None:
    _assert_non_authentifie(_appel(client_anonyme, signer_jeton(expire_dans=-60)))


def test_401_signature_etrangere(client_anonyme: TestClient) -> None:
    jeton = signer_jeton(secret="un-autre-secret-de-plus-de-trente-deux-caracteres")
    _assert_non_authentifie(_appel(client_anonyme, jeton))


def test_401_algorithme_none(client_anonyme: TestClient) -> None:
    charge = {"sub": str(uuid.uuid4()), "iat": int(time.time()), "exp": int(time.time()) + 60}
    jeton = jwt.encode(charge, None, algorithm="none")
    _assert_non_authentifie(_appel(client_anonyme, jeton))


def test_401_jeton_sans_iat(client_anonyme: TestClient) -> None:
    charge = {"sub": str(uuid.uuid4()), "exp": int(time.time()) + 60}
    jeton = jwt.encode(charge, SECRET_JWT_DE_TEST, algorithm="HS256")
    _assert_non_authentifie(_appel(client_anonyme, jeton))


def test_401_sub_pas_un_uuid(client_anonyme: TestClient) -> None:
    _assert_non_authentifie(_appel(client_anonyme, signer_jeton(sub="pas-un-uuid")))


def test_401_sub_inconnu(client_anonyme: TestClient) -> None:
    reponse = _appel(client_anonyme, signer_jeton(sub=uuid.uuid4()))
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "compte_non_provisionne"


def test_401_utilisateur_inactif(client_anonyme: TestClient, session: SessionSql) -> None:
    inactif = make_utilisateur(session, actif=False)
    reponse = _appel(client_anonyme, signer_jeton(sub=inactif.id))
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "compte_non_provisionne"


def test_401_jeton_revoque(
    client_anonyme: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    utilisateur_dev.jetons_invalides_avant = datetime.now(timezone.utc)
    session.flush()
    _assert_non_authentifie(_appel(client_anonyme, signer_jeton(iat=int(time.time()) - 60)))


def test_200_jeton_emis_apres_revocation(
    client_anonyme: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    utilisateur_dev.jetons_invalides_avant = datetime.now(timezone.utc) - timedelta(minutes=5)
    session.flush()
    assert _appel(client_anonyme, signer_jeton()).status_code == 200


def test_401_jeton_emis_a_la_seconde_exacte_de_la_coupure(
    client_anonyme: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    borne = datetime.now(timezone.utc)
    utilisateur_dev.jetons_invalides_avant = borne
    session.flush()
    _assert_non_authentifie(_appel(client_anonyme, signer_jeton(iat=int(borne.timestamp()))))
