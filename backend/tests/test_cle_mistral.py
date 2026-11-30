"""Clé Mistral de l'installation : résolution (la base fait foi), repli sur
l'environnement sans ligne en base, signalement des refus. Aucun appel réel."""

import contextlib

import httpx
import pytest
import sqlalchemy as sa
from datetime import datetime, timezone

from app.config import reglages
from app.models.plateforme import ParametrePlateforme
from app.services import chiffrement, cle_mistral, mistral_ocr

pytestmark = pytest.mark.usefixtures("sans_cle_mistral_en_base")


@pytest.fixture
def lecture_en_base(monkeypatch, session):
    """Défait la fixture autouse du conftest : la résolution lit la ligne
    posée DANS la transaction du test."""
    monkeypatch.setattr(cle_mistral, "cle_en_base", lambda: cle_mistral._cle_en_base_dans(session))
    monkeypatch.setattr(
        cle_mistral, "signaler_cle_refusee",
        lambda cle: cle_mistral._marquer_refusee_dans(session, cle),
    )


def _poser(session, valeur: str | None, **champs):
    ligne = ParametrePlateforme(
        service="mistral",
        valeur_chiffree=chiffrement.chiffrer(valeur) if valeur is not None else None,
        **champs,
    )
    session.add(ligne)
    session.flush()
    return ligne


def test_sans_ligne_la_variable_d_environnement_sert_de_repli(lecture_en_base, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-env")
    assert cle_mistral.cle_active() == "cle-env"
    assert mistral_ocr.configure() is True


def test_une_ligne_posee_fait_foi_sur_l_environnement(lecture_en_base, session, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-env")
    _poser(session, "cle-base-1234")
    assert cle_mistral.cle_active() == "cle-base-1234"


def test_une_ligne_videe_coupe_sans_repli(lecture_en_base, session, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-env")
    _poser(session, None)
    assert cle_mistral.cle_active() is None
    assert mistral_ocr.configure() is False


def test_une_cle_illisible_coupe_et_se_dit_en_erreur(lecture_en_base, session):
    ligne = ParametrePlateforme(service="mistral", valeur_chiffree=b"illisible")
    session.add(ligne)
    session.flush()
    assert cle_mistral.cle_active() is None
    assert cle_mistral.etat_cle(session)["etat"] == "erreur"


def test_etat_aucune_active_erreur(session):
    assert cle_mistral.etat_cle(session) == {
        "etat": "aucune",
        "suffixe": None,
        "pose_le": None,
        "erreur_le": None,
    }
    pose_le = datetime.now(timezone.utc)
    ligne = _poser(session, "abcd1234wxyz", pose_le=pose_le)
    etat = cle_mistral.etat_cle(session)
    assert etat["etat"] == "active"
    assert etat["suffixe"] == "wxyz"
    assert etat["pose_le"] == pose_le
    assert etat["erreur_le"] is None
    erreur_le = datetime.now(timezone.utc)
    ligne.erreur_le = erreur_le
    session.flush()
    etat = cle_mistral.etat_cle(session)
    assert etat["etat"] == "erreur"
    assert etat["suffixe"] == "wxyz"
    assert etat["pose_le"] == pose_le
    assert etat["erreur_le"] == erreur_le


def test_un_401_en_usage_marque_la_cle_en_erreur(lecture_en_base, session, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0)
    monkeypatch.setattr(reglages, "mistral_max_tentatives", 1)
    ligne = _poser(session, "cle-base-1234")
    requetes = []

    def handler(request):
        requetes.append(request)
        return httpx.Response(401)

    client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(handler))
    with pytest.raises(mistral_ocr.ErreurMistral):
        client.ocr(b"%PDF", "application/pdf")
    session.refresh(ligne)
    assert ligne.erreur_le is not None
    assert requetes[0].headers["Authorization"] == "Bearer cle-base-1234"


def test_un_401_sur_une_cle_remplacee_entre_temps_ne_marque_pas_la_neuve(
    lecture_en_base, session, monkeypatch
):
    """La clé est lue à la construction du client, le 401 arrive plus tard.
    Si elle a été remplacée entre les deux, c'est l'ANCIENNE
    qui a été refusée : la neuve ne passe pas « en erreur »."""
    monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0)
    monkeypatch.setattr(reglages, "mistral_max_tentatives", 1)
    ligne = _poser(session, "cle-ancienne")

    def handler(request):
        ligne.valeur_chiffree = chiffrement.chiffrer("cle-neuve")
        session.flush()
        return httpx.Response(401)

    client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(handler))
    with pytest.raises(mistral_ocr.ErreurMistral):
        client.ocr(b"%PDF", "application/pdf")
    session.refresh(ligne)
    assert ligne.erreur_le is None
    assert cle_mistral.dechiffrer_cle(ligne) == "cle-neuve"


def test_un_401_sur_la_cle_d_environnement_ne_touche_rien(lecture_en_base, session, monkeypatch):
    monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0)
    monkeypatch.setattr(reglages, "mistral_max_tentatives", 1)
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-env")
    requetes = []

    def handler(request):
        requetes.append(request)
        return httpx.Response(401)

    client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(handler))
    with pytest.raises(mistral_ocr.ErreurMistral):
        client.ocr(b"%PDF", "application/pdf")
    assert requetes[0].headers["Authorization"] == "Bearer cle-env"
    assert cle_mistral.cle_en_base() == (False, None)


def test_verifier_cle(monkeypatch):
    appels = []
    statut = {"code": 200}

    def faux_get(url, **kwargs):
        appels.append((url, kwargs))
        return httpx.Response(statut["code"], request=httpx.Request("GET", url))

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", faux_get)

    statut["code"] = 200
    assert cle_mistral.verifier_cle("cle-a-tester") is True

    statut["code"] = 401
    assert cle_mistral.verifier_cle("cle-a-tester") is False

    statut["code"] = 403
    assert cle_mistral.verifier_cle("cle-a-tester") is False

    statut["code"] = 500
    with pytest.raises(cle_mistral.MistralIndisponible):
        cle_mistral.verifier_cle("cle-a-tester")

    def get_injoignable(url, **kwargs):
        raise httpx.ConnectError("injoignable")

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", get_injoignable)
    with pytest.raises(cle_mistral.MistralIndisponible):
        cle_mistral.verifier_cle("cle-a-tester")

    url, kwargs = appels[0]
    assert url == "https://api.eu.mistral.ai/v1/models"
    assert kwargs["headers"]["Authorization"] == "Bearer cle-a-tester"


def test_verifier_cle_refuse_un_espace_ou_un_caractere_invisible_sans_appel_reseau(monkeypatch):
    def get_jamais_appele(url, **kwargs):
        raise AssertionError("httpx.get ne doit jamais être appelé sur une clé invalide")

    monkeypatch.setattr("app.services.cle_mistral.httpx.get", get_jamais_appele)

    assert cle_mistral.verifier_cle("ab cd") is False
    assert cle_mistral.verifier_cle("abcd​") is False


def test_un_echec_de_signalement_ne_masque_pas_le_401(monkeypatch):
    """`signaler_cle_refusee` ouvre sa propre session (base injoignable
    possible) : son échec ne doit jamais avaler le 401 réel de Mistral."""
    monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0)
    monkeypatch.setattr(reglages, "mistral_max_tentatives", 1)

    def leve(*_a, **_k):
        raise sa.exc.SQLAlchemyError("base injoignable")

    monkeypatch.setattr(cle_mistral, "signaler_cle_refusee", leve)
    client = mistral_ocr.ClientMistral(
        transport=httpx.MockTransport(lambda request: httpx.Response(401))
    )
    with pytest.raises(mistral_ocr.ErreurMistral) as exc_info:
        client.ocr(b"%PDF", "application/pdf")
    assert exc_info.value.statut == 401


def test_la_fixture_du_conftest_isole_la_base_de_dev(session, monkeypatch):
    _poser(session, "cle-reelle")
    # Sans ce monkeypatch, la fixture autouse remplace déjà `cle_en_base` par
    # une constante et l'assertion serait vraie même si la garde n'existait
    # pas : `Session` patché fait que la vraie fonction (si elle tournait)
    # lirait CETTE session, donc CETTE ligne - le test devient capable
    # d'échouer si l'autouse est retiré (vérifié manuellement une fois).
    monkeypatch.setattr(cle_mistral, "Session", lambda: contextlib.nullcontext(session))
    assert cle_mistral.cle_en_base() == (False, None)
