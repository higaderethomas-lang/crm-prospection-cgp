"""Tests du logging structuré : formateur JSON, middleware, motifs 401, 500."""

import json
import logging
import re
import sys
import uuid
from logging.handlers import TimedRotatingFileHandler

import pytest
from starlette.requests import ClientDisconnect

from app.journalisation import FormateurJson, _handler_fichier
from app.main import app
from tests.conftest import signer_jeton


def _evenements(caplog, type_evenement="requete_http"):
    return [
        r.evenement
        for r in caplog.records
        if getattr(r, "evenement", {}).get("type") == type_evenement
    ]


def test_formateur_json_ligne_valide():
    record = logging.LogRecord(
        "crm", logging.INFO, __file__, 1, "essai", None, None
    )
    record.evenement = {"type": "essai", "duree_ms": 3}
    ligne = FormateurJson().format(record)
    donnees = json.loads(ligne)
    assert donnees["message"] == "essai"
    assert donnees["type"] == "essai"
    assert donnees["duree_ms"] == 3
    assert donnees["niveau"] == "INFO"


def test_formateur_json_exception_sur_une_ligne():
    try:
        raise ValueError("boum")
    except ValueError:
        record = logging.LogRecord(
            "crm", logging.ERROR, __file__, 1, "erreur", None, sys.exc_info()
        )
    ligne = FormateurJson().format(record)
    assert "\n" not in ligne
    assert "ValueError: boum" in json.loads(ligne)["exception"]


def test_handler_fichier_ecrit_du_json(tmp_path):
    handler = _handler_fichier(tmp_path)
    logger_test = logging.getLogger("crm.test-fichier")
    logger_test.addHandler(handler)
    try:
        logger_test.info("essai", extra={"evenement": {"type": "essai", "duree_ms": 3}})
    finally:
        logger_test.removeHandler(handler)
        handler.close()
    ligne = (tmp_path / "api.jsonl").read_text(encoding="utf-8").strip()
    donnees = json.loads(ligne)
    assert donnees["type"] == "essai"
    assert donnees["duree_ms"] == 3


def test_handler_fichier_tourne_par_duree_180_jours(tmp_path):
    """La rétention (6 mois) doit être portée par le gestionnaire lui-même, pas
    par une purge externe qui suppose une durée de vie des segments qu'une
    rotation par taille ne garantit pas. Un retour à `RotatingFileHandler`
    (rotation par taille) ferait échouer cette assertion de type."""
    handler = _handler_fichier(tmp_path)
    try:
        assert isinstance(handler, TimedRotatingFileHandler)
        assert handler.when == "MIDNIGHT"
        assert handler.backupCount == 180
        assert handler.utc is True
    finally:
        handler.close()


def test_handler_fichier_rotation_produit_un_segment_date_et_lisible(tmp_path):
    handler = _handler_fichier(tmp_path)
    logger_test = logging.getLogger("crm.test-fichier-rotation")
    logger_test.addHandler(handler)
    try:
        logger_test.info(
            "avant-rotation", extra={"evenement": {"type": "avant", "duree_ms": 1}}
        )
        handler.doRollover()
        logger_test.info(
            "apres-rotation", extra={"evenement": {"type": "apres", "duree_ms": 2}}
        )
    finally:
        logger_test.removeHandler(handler)
        handler.close()

    fichiers = sorted(p.name for p in tmp_path.iterdir())
    assert "api.jsonl" in fichiers
    segments_dates = [n for n in fichiers if n != "api.jsonl"]
    assert len(segments_dates) == 1
    # Nommage `api.jsonl.AAAA-MM-JJ` (suffixe par défaut de TimedRotatingFileHandler
    # en when="midnight") : une rotation par taille produirait `api.jsonl.1`, sans
    # date, ce qui ferait échouer cette assertion.
    assert re.fullmatch(r"api\.jsonl\.\d{4}-\d{2}-\d{2}", segments_dates[0])
    ligne_archivee = (tmp_path / segments_dates[0]).read_text(encoding="utf-8").strip()
    assert json.loads(ligne_archivee)["type"] == "avant"
    ligne_active = (tmp_path / "api.jsonl").read_text(encoding="utf-8").strip()
    assert json.loads(ligne_active)["type"] == "apres"


def _vieillir(chemin, jours: int) -> None:
    import os
    import time

    instant = time.time() - jours * 86400
    os.utime(chemin, (instant, instant))


def test_un_handler_rotatif_ouvert_par_un_cron_tournerait_a_sa_place(tmp_path):
    """Pourquoi les crons n'ont PAS le handler de l'API.
    `TimedRotatingFileHandler` arme sa première rotation sur la
    date de modification du fichier : un cron lancé après minuit sur un
    api.jsonl écrit la veille tourne le fichier dès sa première ligne. L'API
    tente ensuite la même rotation, trouve la cible déjà là, rend la main
    sans réarmer (CPython 3.12) et écrit pour toujours dans l'archive : la
    rétention meurt en silence (docstring de `_handler_fichier`)."""
    (tmp_path / "api.jsonl").write_text("{}\n", encoding="utf-8")
    _vieillir(tmp_path / "api.jsonl", 2)
    handler = _handler_fichier(tmp_path)
    try:
        assert handler.shouldRollover(logging.makeLogRecord({"msg": "x"}))
    finally:
        handler.close()


def test_le_handler_des_crons_ne_tourne_jamais_le_fichier(tmp_path):
    """Même situation, handler des crons : il ajoute au fichier courant sans
    jamais le tourner, et suit la rotation faite par l'API (réouverture)."""
    from app.journalisation import _handler_fichier_cron

    (tmp_path / "api.jsonl").write_text("{}\n", encoding="utf-8")
    _vieillir(tmp_path / "api.jsonl", 2)
    handler = _handler_fichier_cron(tmp_path)
    logger_test = logging.getLogger("crm.test-fichier-cron")
    logger_test.addHandler(handler)
    try:
        logger_test.info("avant", extra={"evenement": {"type": "avant"}})
        # L'API tourne le fichier pendant que le cron tourne.
        (tmp_path / "api.jsonl").rename(tmp_path / "api.jsonl.2026-10-18")
        logger_test.info("apres", extra={"evenement": {"type": "apres"}})
    finally:
        logger_test.removeHandler(handler)
        handler.close()

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "api.jsonl",
        "api.jsonl.2026-10-18",
    ]
    archive = (tmp_path / "api.jsonl.2026-10-18").read_text(encoding="utf-8")
    assert json.loads(archive.splitlines()[-1])["type"] == "avant"
    courant = (tmp_path / "api.jsonl").read_text(encoding="utf-8").strip()
    assert json.loads(courant)["type"] == "apres"


def test_configurer_journalisation_cron_garde_les_evenements_info(
    tmp_path, monkeypatch
):
    """Sans configuration, `python -m app.<cron>` laisse le root logger à
    WARNING sans handler : les événements INFO (`cotation_non_servie`,
    `serie_non_servie`...) étaient jetés. Le cron pose stdout JSON et le
    handler sans rotation sur api.jsonl."""
    from logging.handlers import WatchedFileHandler

    from app import journalisation

    racine = logging.getLogger()
    handlers_avant, niveau_avant = list(racine.handlers), racine.level
    httpx_avant = logging.getLogger("httpx").level
    for handler in handlers_avant:
        racine.removeHandler(handler)
    monkeypatch.setattr(journalisation.reglages, "logs_dir", str(tmp_path))
    try:
        journalisation.configurer_journalisation_cron()
        journalisation.configurer_journalisation_cron()
        ajoutes = list(racine.handlers)
        journalisation.journaliser_evenement("essai_cron", valeur=1)
        # Une ligne par requête HTTP de la collecte noierait le fichier.
        assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    finally:
        logging.getLogger("httpx").setLevel(httpx_avant)
        for handler in list(racine.handlers):
            racine.removeHandler(handler)
            if handler not in handlers_avant:
                handler.close()
        for handler in handlers_avant:
            racine.addHandler(handler)
        racine.setLevel(niveau_avant)

    # Idempotente : deux appels, deux handlers (stdout, fichier), pas quatre.
    assert len(ajoutes) == 2
    assert not any(isinstance(h, TimedRotatingFileHandler) for h in ajoutes)
    assert any(isinstance(h, WatchedFileHandler) for h in ajoutes)
    ligne = (tmp_path / "api.jsonl").read_text(encoding="utf-8").strip()
    assert json.loads(ligne)["type"] == "essai_cron"


def test_requete_authentifiee_journalisee(client, utilisateur_dev, caplog):
    caplog.set_level(logging.INFO, logger="crm")
    reponse = client.get("/api/v1/leads")
    assert reponse.status_code == 200
    (evenement,) = _evenements(caplog)
    assert evenement["methode"] == "GET"
    assert evenement["chemin"] == "/api/v1/leads"
    assert evenement["statut"] == 200
    assert evenement["utilisateur"] == utilisateur_dev.email
    assert isinstance(evenement["duree_ms"], int)
    assert len(evenement["request_id"]) == 12


def test_401_sans_jeton_trace_le_motif(client_anonyme, caplog):
    caplog.set_level(logging.INFO, logger="crm")
    assert client_anonyme.get("/api/v1/leads").status_code == 401
    (evenement,) = _evenements(caplog)
    assert evenement["statut"] == 401
    assert evenement["motif_auth"] == "non_authentifie"
    assert evenement["detail_auth"] == "Header Authorization absent."
    assert "utilisateur" not in evenement


def test_401_jeton_expire_trace_la_cause(client_anonyme, caplog):
    caplog.set_level(logging.INFO, logger="crm")
    jeton = signer_jeton(expire_dans=-60)
    reponse = client_anonyme.get(
        "/api/v1/leads", headers={"Authorization": f"Bearer {jeton}"}
    )
    assert reponse.status_code == 401
    (evenement,) = _evenements(caplog)
    assert evenement["motif_auth"] == "non_authentifie"
    assert "expired" in evenement["cause_auth"].lower()


def test_401_compte_non_provisionne_trace_le_motif(client_anonyme, caplog):
    caplog.set_level(logging.INFO, logger="crm")
    sub = uuid.uuid4()
    jeton = signer_jeton(sub=sub)
    reponse = client_anonyme.get(
        "/api/v1/leads", headers={"Authorization": f"Bearer {jeton}"}
    )
    assert reponse.status_code == 401
    (evenement,) = _evenements(caplog)
    assert evenement["motif_auth"] == "compte_non_provisionne"
    assert evenement["cause_auth"] == f"sub={sub}"


def test_500_journalise_stack_et_request_id(client, caplog):
    caplog.set_level(logging.INFO)

    def _boom():
        raise RuntimeError("boum")

    app.router.add_api_route("/api/v1/journalisation-boom", _boom, methods=["GET"])
    try:
        reponse = client.get("/api/v1/journalisation-boom")
    finally:
        del app.router.routes[-1]
    assert reponse.status_code == 500
    (evenement,) = _evenements(caplog)
    assert evenement["statut"] == 500
    erreur = next(r for r in caplog.records if r.levelno == logging.ERROR)
    assert erreur.exc_info is not None and erreur.exc_info[0] is RuntimeError
    assert evenement["request_id"] in erreur.getMessage()
    assert erreur.evenement["request_id"] == evenement["request_id"]
    assert (
        reponse.json()["erreur"]["details"]["request_id"] == evenement["request_id"]
    )


def test_health_hors_journal(client, caplog):
    caplog.set_level(logging.INFO, logger="crm")
    assert client.get("/health").status_code == 200
    assert _evenements(caplog) == []


def test_client_disconnect_journalise_en_499(client, caplog):
    caplog.set_level(logging.INFO)

    def _deconnexion():
        raise ClientDisconnect()

    app.router.add_api_route(
        "/api/v1/journalisation-deconnexion", _deconnexion, methods=["GET"]
    )
    try:
        with pytest.raises(ClientDisconnect):
            client.get("/api/v1/journalisation-deconnexion")
    finally:
        del app.router.routes[-1]
    (evenement,) = _evenements(caplog)
    assert evenement["statut"] == 499
    assert not [r for r in caplog.records if r.levelno == logging.ERROR]


def test_le_jeton_du_portail_est_masque_dans_le_journal(
    client_anonyme, caplog, monkeypatch
):
    """Le chemin des routes publiques du portail porte le jeton CLAIR :
    journalisé tel quel, api.jsonl deviendrait un stock de liens ouvrables.
    Le segment jeton est masqué, la forme de la route reste lisible."""
    from app.journalisation import chemin_journalisable
    from app.routers import depot
    from app.routers.depot import GardeParIp

    monkeypatch.setattr(depot, "garde_ip", GardeParIp())
    caplog.set_level(logging.INFO, logger="crm")
    reponse = client_anonyme.get("/api/v1/depot/jeton-secret-clair")
    assert reponse.status_code == 404
    (evenement,) = _evenements(caplog)
    assert evenement["chemin"] == "/api/v1/depot/[jeton]"
    assert "jeton-secret-clair" not in json.dumps(evenement)
    # Le suffixe de route survit au masquage, le jeton seul disparaît.
    assert (
        chemin_journalisable("/api/v1/depot/abc123/pieces")
        == "/api/v1/depot/[jeton]/pieces"
    )
    # Les autres chemins ne bougent pas.
    assert chemin_journalisable("/api/v1/leads") == "/api/v1/leads"


def test_le_jeton_du_webhook_de_signature_est_masque_dans_le_journal(
    client_anonyme, caplog
):
    """Le webhook Yousign par compte porte lui
    aussi un jeton clair dans son chemin : même masquage que le portail de
    dépôt."""
    from app.journalisation import chemin_journalisable

    caplog.set_level(logging.INFO, logger="crm")
    reponse = client_anonyme.post(
        "/api/v1/signature/webhook/jeton-secret-clair", json={}
    )
    assert reponse.status_code == 404
    (evenement,) = _evenements(caplog)
    assert evenement["chemin"] == "/api/v1/signature/webhook/[jeton]"
    assert "jeton-secret-clair" not in json.dumps(evenement)
    assert (
        chemin_journalisable("/api/v1/signature/webhook/abc123")
        == "/api/v1/signature/webhook/[jeton]"
    )
