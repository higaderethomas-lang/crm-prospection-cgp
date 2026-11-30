"""Clé Mistral de l'installation, réservée à l'admin groupe et au titulaire
d'un cabinet. Aucun appel réel : la vérification de la clé est simulée."""

import logging
from datetime import datetime, timezone

import httpx
import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app.config import reglages
from app.models.organisation import UtilisateurCabinet
from app.models.plateforme import ParametrePlateforme
from app.services import chiffrement

pytestmark = pytest.mark.usefixtures("sans_cle_mistral_en_base")


@pytest.fixture(autouse=True)
def cle_chiffrement_posee(monkeypatch):
    monkeypatch.setattr(
        reglages, "cle_chiffrement_secrets", Fernet.generate_key().decode()
    )


@pytest.fixture
def titulaire(session, utilisateur_dev):
    """L'utilisateur de dev est titulaire du cabinet de dev : il règle la clé."""
    return utilisateur_dev


@pytest.fixture
def simple_conseiller(session, utilisateur_dev):
    """Le rattachement de dev rétrogradé en conseiller, sans rôle groupe."""
    session.execute(
        sa.update(UtilisateurCabinet)
        .where(UtilisateurCabinet.utilisateur_id == utilisateur_dev.id)
        .values(role="conseiller")
    )
    session.flush()
    return utilisateur_dev


def _reponse_verification(monkeypatch, status_code: int) -> None:
    def faux_get(url, **kwargs):
        return httpx.Response(status_code, json={}, request=httpx.Request("GET", url))

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", faux_get)


# --- Hors admin et titulaire --------------------------------------------------


def test_conseiller_toutes_les_routes_403(client, session, simple_conseiller):
    assert simple_conseiller.role_global is None
    for methode, chemin in (
        ("get", "/api/v1/reglages/mistral"),
        ("put", "/api/v1/reglages/mistral"),
        ("delete", "/api/v1/reglages/mistral"),
        ("post", "/api/v1/reglages/mistral/test"),
        ("get", "/api/v1/reglages/mistral/valeur"),
    ):
        kwargs = {"json": {"cle_api": "abcd1234wxyz"}} if methode == "put" else {}
        reponse = getattr(client, methode)(chemin, **kwargs)
        assert reponse.status_code == 403, (methode, chemin, reponse.text)
        assert reponse.json()["erreur"]["code"] == "acces_interdit"


def test_responsable_reseau_403(client, session, simple_conseiller):
    simple_conseiller.role_global = "responsable_reseau"
    session.flush()
    reponse = client.get("/api/v1/reglages/mistral")
    assert reponse.status_code == 403
    assert reponse.json()["erreur"]["code"] == "acces_interdit"


def test_admin_groupe_regle_la_cle(client, session, simple_conseiller):
    simple_conseiller.role_global = "admin_groupe"
    session.flush()
    assert client.get("/api/v1/reglages/mistral").status_code == 200


def test_moi_dit_qui_regle_la_cle(client, session, simple_conseiller):
    assert client.get("/api/v1/moi").json()["peut_regler_ia"] is False


# --- Titulaire, sans ligne -----------------------------------------------------


def test_titulaire_sans_ligne_etat_aucune(client, titulaire):
    reponse = client.get("/api/v1/reglages/mistral")
    assert reponse.status_code == 200
    assert reponse.json() == {
        "etat": "aucune",
        "suffixe": None,
        "pose_le": None,
        "erreur_le": None,
        "repli_env": False,
    }
    assert client.get("/api/v1/moi").json()["peut_regler_ia"] is True


def test_sans_ligne_repli_env_dit(client, titulaire, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-du-fichier-env")
    corps = client.get("/api/v1/reglages/mistral").json()
    assert corps["etat"] == "aucune"
    assert corps["repli_env"] is True
    assert client.get("/api/v1/moi").json()["ia_disponible"] is True


def test_ligne_videe_coupe_le_repli_env(client, session, titulaire, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-du-fichier-env")
    session.add(ParametrePlateforme(service="mistral", valeur_chiffree=None))
    session.flush()
    assert client.get("/api/v1/reglages/mistral").json()["repli_env"] is False


# --- PUT ---------------------------------------------------------------------


def test_put_cle_acceptee_l_enregistre_chiffree(client, session, titulaire, monkeypatch):
    _reponse_verification(monkeypatch, 200)
    reponse = client.put(
        "/api/v1/reglages/mistral", json={"cle_api": "abcd1234wxyz"}
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "active"
    assert corps["suffixe"] == "wxyz"
    assert corps["pose_le"] is not None
    assert "abcd1234wxyz" not in reponse.text
    session.expire_all()
    ligne = session.get(ParametrePlateforme, "mistral")
    assert chiffrement.dechiffrer(ligne.valeur_chiffree) == "abcd1234wxyz"


def test_put_cle_refusee_422_rien_stocke(client, session, titulaire, monkeypatch):
    _reponse_verification(monkeypatch, 401)
    reponse = client.put("/api/v1/reglages/mistral", json={"cle_api": "cle-fausse"})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "cle_mistral_invalide"
    session.expire_all()
    assert session.get(ParametrePlateforme, "mistral") is None


def test_put_cle_avec_caractere_invisible_422_sans_appel_reseau(
    client, session, titulaire, monkeypatch
):
    def get_jamais_appele(url, **kwargs):
        raise AssertionError("httpx.get ne doit jamais être appelé sur une clé invalide")

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", get_jamais_appele)
    reponse = client.put(
        "/api/v1/reglages/mistral", json={"cle_api": "abcd​1234"}
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "cle_mistral_invalide"
    session.expire_all()
    assert session.get(ParametrePlateforme, "mistral") is None


def test_put_mistral_injoignable_503_rien_ecrit(client, session, titulaire, monkeypatch):
    def faux_get(url, **kwargs):
        raise httpx.ConnectError("boom")

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", faux_get)
    reponse = client.put(
        "/api/v1/reglages/mistral", json={"cle_api": "cle-quelconque"}
    )
    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "mistral_indisponible"
    session.expire_all()
    assert session.get(ParametrePlateforme, "mistral") is None


def test_put_remplace_et_efface_l_erreur(client, session, titulaire, monkeypatch):
    session.add(
        ParametrePlateforme(
            service="mistral",
            valeur_chiffree=chiffrement.chiffrer("ancienne-cle-0000"),
            erreur_le=sa.func.now(),
        )
    )
    session.flush()
    _reponse_verification(monkeypatch, 200)
    reponse = client.put(
        "/api/v1/reglages/mistral", json={"cle_api": "abcd1234wxyz"}
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["erreur_le"] is None
    assert corps["suffixe"] == "wxyz"
    session.expire_all()
    ligne = session.get(ParametrePlateforme, "mistral")
    assert ligne.erreur_le is None
    assert chiffrement.dechiffrer(ligne.valeur_chiffree) == "abcd1234wxyz"


# --- DELETE --------------------------------------------------------------


def test_delete_vide_la_ligne(client, session, titulaire, monkeypatch):
    _reponse_verification(monkeypatch, 200)
    client.put("/api/v1/reglages/mistral", json={"cle_api": "abcd1234wxyz"})
    reponse = client.delete("/api/v1/reglages/mistral")
    assert reponse.status_code == 204
    session.expire_all()
    ligne = session.get(ParametrePlateforme, "mistral")
    assert ligne is not None
    assert ligne.valeur_chiffree is None
    assert ligne.pose_le is None
    assert ligne.erreur_le is None
    etat = client.get("/api/v1/reglages/mistral")
    assert etat.json()["etat"] == "aucune"


def test_delete_sans_ligne_204_et_cree_une_ligne_videe(client, session, titulaire):
    reponse = client.delete("/api/v1/reglages/mistral")
    assert reponse.status_code == 204
    session.expire_all()
    ligne = session.get(ParametrePlateforme, "mistral")
    assert ligne is not None
    assert ligne.valeur_chiffree is None


# --- POST test -----------------------------------------------------------


def test_post_test_sans_cle_409(client, titulaire):
    reponse = client.post("/api/v1/reglages/mistral/test")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "mistral_non_configure"


def test_post_test_cle_acceptee_efface_l_erreur(client, session, titulaire, monkeypatch):
    session.add(
        ParametrePlateforme(
            service="mistral",
            valeur_chiffree=chiffrement.chiffrer("abcd1234wxyz"),
            erreur_le=sa.func.now(),
        )
    )
    session.flush()
    _reponse_verification(monkeypatch, 200)
    reponse = client.post("/api/v1/reglages/mistral/test")
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "active"
    assert corps["erreur_le"] is None


def test_post_test_cle_refusee_passe_en_erreur(client, session, titulaire, monkeypatch):
    session.add(
        ParametrePlateforme(
            service="mistral",
            valeur_chiffree=chiffrement.chiffrer("abcd1234wxyz"),
        )
    )
    session.flush()
    _reponse_verification(monkeypatch, 401)
    reponse = client.post("/api/v1/reglages/mistral/test")
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "erreur"
    assert corps["erreur_le"] is not None


def test_post_test_injoignable_503_erreur_le_inchange(
    client, session, titulaire, monkeypatch
):
    erreur_avant = datetime(2026, 9, 20, 8, 0, tzinfo=timezone.utc)
    session.add(
        ParametrePlateforme(
            service="mistral",
            valeur_chiffree=chiffrement.chiffrer("abcd1234wxyz"),
            erreur_le=erreur_avant,
        )
    )
    session.flush()

    def faux_get(url, **kwargs):
        raise httpx.ConnectError("boom")

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", faux_get)
    reponse = client.post("/api/v1/reglages/mistral/test")
    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "mistral_indisponible"
    session.expire_all()
    ligne = session.get(ParametrePlateforme, "mistral")
    assert ligne.erreur_le == erreur_avant


# --- GET valeur (révélation) -----------------------------------------------


def test_get_valeur_cle_posee(client, session, titulaire, monkeypatch, caplog):
    _reponse_verification(monkeypatch, 200)
    client.put("/api/v1/reglages/mistral", json={"cle_api": "abcd1234wxyz"})
    with caplog.at_level(logging.INFO):
        reponse = client.get("/api/v1/reglages/mistral/valeur")
    assert reponse.status_code == 200
    assert reponse.json() == {"cle_api": "abcd1234wxyz"}
    assert reponse.headers["cache-control"] == "no-store"
    assert "cle_mistral_revelee" in caplog.text
    assert titulaire.email in caplog.text


def test_get_valeur_sans_cle_409(client, titulaire):
    reponse = client.get("/api/v1/reglages/mistral/valeur")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "mistral_non_configure"


def test_get_valeur_ligne_videe_409(client, session, titulaire):
    session.add(ParametrePlateforme(service="mistral", valeur_chiffree=None))
    session.flush()
    reponse = client.get("/api/v1/reglages/mistral/valeur")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "mistral_non_configure"


# --- Aucune journalisation de la clé ----------------------------------------


def test_aucune_journalisation_de_la_cle(client, session, titulaire, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _reponse_verification(monkeypatch, 200)
    client.put("/api/v1/reglages/mistral", json={"cle_api": "abcd1234wxyz"})
    client.post("/api/v1/reglages/mistral/test")
    client.get("/api/v1/reglages/mistral/valeur")
    assert "abcd1234wxyz" not in caplog.text
