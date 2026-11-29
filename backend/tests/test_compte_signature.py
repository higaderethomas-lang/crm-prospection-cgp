"""Le compte Yousign du cabinet : l'onboarding autonome,
ses refus distincts, et « rien n'est stocké si un pas échoue »."""

from datetime import datetime, timezone

import httpx
import pytest
import sqlalchemy as sa

from app.erreurs import ErreurApi
from app.models.compte_signature import CompteSignature
from app.services import chiffrement, compte_signature, mentions_legales, signature_yousign
from app.services.personnes import nom_affichage_py
from app.services.yousign_session import (
    CompteSansMotDePasse,
    DoubleAuthentification,
    ErreurSignature,
    IdentifiantsRefuses,
    PrestataireInjoignable,
    SessionExpiree,
    SessionYoutrust,
    TropDeTentatives,
)
from app.models.organisation import UtilisateurCabinet
from tests.factories import make_utilisateur
from tests.faux_yousign import FauxYousign, brancher, mfa_factors, reponses_onboarding

EMAIL = "titulaire@cabinet.test"


@pytest.fixture
def titulaire(session, utilisateur_dev):
    cabinet = mentions_legales.cabinet_de(session, utilisateur_dev)
    cabinet.titulaire_id = utilisateur_dev.id
    session.flush()
    return utilisateur_dev


def _cabinet(session, utilisateur):
    return mentions_legales.cabinet_de(session, utilisateur)


def _enregistrer(session, utilisateur, **sur):
    params = {"email": EMAIL, "mot_de_passe": "secret", "workspace_id": None, "consentement": True}
    params.update(sur)
    return compte_signature.enregistrer(session, utilisateur, **params)


def _poser_compte(session, cabinet_id, webhook_id="wh_ancien", etat="connecte"):
    maintenant = datetime.now(timezone.utc)
    compte = CompteSignature(
        cabinet_id=cabinet_id,
        email_chiffre=chiffrement.chiffrer("ancien@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("ancien"),
        workspace_id="ws_1", workspace_nom="Siège",
        webhook_id=webhook_id,
        webhook_secret_chiffre=chiffrement.chiffrer("ancien-secret") if webhook_id else None,
        jeton_webhook="jeton-ancien",
        consentement_le=maintenant, etat=etat, dernier_controle_le=maintenant,
    )
    session.add(compte)
    session.flush()
    return compte


def _comptes(session, cabinet_id) -> list[CompteSignature]:
    return list(session.execute(
        sa.select(CompteSignature).where(CompteSignature.cabinet_id == cabinet_id)
    ).scalars())


# --- l'enregistrement ------------------------------------------------------


def test_l_enregistrement_complet_stocke_tout_chiffre(session, titulaire, monkeypatch):
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    etat = _enregistrer(session, titulaire)
    assert etat["configure"] is True and etat["etat"] == "connecte"
    assert etat["email_masque"] == "t***@cabinet.test"
    assert etat["espace"] == {"id": "ws_1", "nom": "Siège"}
    [compte] = _comptes(session, _cabinet(session, titulaire).id)
    assert EMAIL.encode() not in compte.email_chiffre
    assert chiffrement.dechiffrer(compte.email_chiffre) == EMAIL
    assert chiffrement.dechiffrer(compte.mot_de_passe_chiffre) == "secret"
    assert compte.webhook_id == "wh_1"
    assert chiffrement.dechiffrer(compte.webhook_secret_chiffre) == "s" * 32
    assert len(compte.jeton_webhook) >= 40
    assert compte.consentement_par == titulaire.id
    [corps] = faux.corps_de("POST", "/webhooks")
    assert corps["endpoint"].endswith(f"/api/v1/signature/webhook/{compte.jeton_webhook}")
    assert corps["workspaces"] == ["ws_1"] and corps["sandbox"] is False


def test_un_non_titulaire_est_refuse_sans_appel(session, utilisateur_dev, monkeypatch):
    def _echoue(*_a, **_k):
        raise AssertionError("ouvrir_session ne doit pas être appelé sans être titulaire.")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _echoue)
    cabinet = _cabinet(session, utilisateur_dev)
    # Le titulaire se lit sur le rattachement : le compte
    # de dev, titulaire par le seed, est rétrogradé, Bertin prend sa place.
    session.get(UtilisateurCabinet, (utilisateur_dev.id, cabinet.id)).role = "conseiller"
    cabinet.titulaire_id = make_utilisateur(
        session, cabinet=cabinet, role="titulaire", nom="Bertin", prenom="Henri"
    ).id
    session.flush()
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, utilisateur_dev)
    assert (refus.value.code, refus.value.http_status) == ("acces_interdit", 403)


def test_sans_consentement_rien_ne_part(session, titulaire, monkeypatch):
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire, consentement=False)
    assert (refus.value.code, refus.value.http_status) == ("consentement_requis", 422)
    assert faux.appels == []


@pytest.mark.parametrize(
    "faux_kw, code, statut",
    [
        ({"connexion_ok": False}, "identifiants_refuses", 422),
        ({"me": {"email": EMAIL, "mfaFactors": mfa_factors(actif="otp")}}, "double_authentification", 422),
    ],
)
def test_un_refus_de_connexion_ne_stocke_rien(session, titulaire, monkeypatch, faux_kw, code, statut):
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding(), **faux_kw))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == (code, statut)
    assert _comptes(session, _cabinet(session, titulaire).id) == []


def test_facteurs_mfa_tous_inactifs_l_enregistrement_est_accepte(session, titulaire, monkeypatch):
    """`GET /me` rend toujours un `mfaFactors` non vide : présent mais tous
    inactifs ne doit pas être lu comme une double authentification active."""
    faux = brancher(monkeypatch, FauxYousign(
        reponses=reponses_onboarding(),
        me={"email": EMAIL, "mfaFactors": mfa_factors()},
    ))
    etat = _enregistrer(session, titulaire)
    assert etat["configure"] is True and etat["etat"] == "connecte"
    assert faux.me["mfaFactors"]


@pytest.mark.parametrize(
    "mfa_factors_valeur, attendu",
    [
        (None, False),
        ({}, False),
        (5, False),
        (True, False),
        ("x", False),
        ([{"active": True}], False),
        ({"otp": {"active": False, "enrolled": True}}, False),
        ({"otp": {"active": True}}, True),
    ],
)
def test_mfa_active_garde_de_type_sans_lever(mfa_factors_valeur, attendu):
    assert compte_signature._mfa_active(mfa_factors_valeur) is attendu


def test_plusieurs_espaces_demandent_un_choix_avec_la_liste(session, titulaire, monkeypatch):
    faux = brancher(monkeypatch, FauxYousign(
        reponses=reponses_onboarding(espaces=(("ws_1", "Siège"), ("ws_2", "Agence")))
    ))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("espace_a_choisir", 409)
    assert refus.value.details == {"espaces": [{"id": "ws_1", "nom": "Siège"}, {"id": "ws_2", "nom": "Agence"}]}
    assert ("POST", "/webhooks") not in faux.appels


def test_l_espace_choisi_est_retenu(session, titulaire, monkeypatch):
    faux = brancher(monkeypatch, FauxYousign(
        reponses=reponses_onboarding(espaces=(("ws_1", "Siège"), ("ws_2", "Agence")))
    ))
    etat = _enregistrer(session, titulaire, workspace_id="ws_2")
    assert etat["espace"] == {"id": "ws_2", "nom": "Agence"}
    assert faux.corps_de("POST", "/webhooks")[0]["workspaces"] == ["ws_2"]


def test_un_espace_inconnu_ou_aucun_espace(session, titulaire, monkeypatch):
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire, workspace_id="ws_9")
    assert (refus.value.code, refus.value.http_status) == ("espace_inconnu", 422)
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding(espaces=())))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("aucun_espace", 422)


def test_quota_atteint_rien_n_est_touche(session, titulaire, monkeypatch):
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding(restants=0)))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("quota_webhooks_atteint", 409)
    assert not [a for a in faux.appels if a[1].startswith("/webhooks")]


def test_le_reenregistrement_remplace_notre_webhook(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    _poser_compte(session, cabinet.id)
    reponses = reponses_onboarding(restants=0)
    # Notre ancien webhook doit être confirmé chez Yousign pour être compté
    # « récupérable » : sans ça, la quota (0 restant) refuserait.
    reponses["GET /webhooks"] = lambda _r: httpx.Response(200, json={"data": [{"id": "wh_ancien"}]})
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses))
    _enregistrer(session, titulaire)
    assert faux.appels.index(("DELETE", "/webhooks/wh_ancien")) < faux.appels.index(("POST", "/webhooks"))
    [compte] = _comptes(session, cabinet.id)
    assert compte.webhook_id == "wh_1" and compte.jeton_webhook != "jeton-ancien"
    assert chiffrement.dechiffrer(compte.email_chiffre) == EMAIL


def test_un_echec_apres_suppression_de_l_ancien_webhook_le_dit(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    _poser_compte(session, cabinet.id)
    reponses = reponses_onboarding()
    reponses["POST /webhooks"] = lambda _r: httpx.Response(403, json={"message": "Forbidden"})
    # Notre ancien webhook doit être confirmé chez Yousign pour être retiré :
    # sans ça, ce test ne passerait plus par le retrait.
    reponses["GET /webhooks"] = lambda _r: httpx.Response(200, json={"data": [{"id": "wh_ancien"}]})
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("droits_insuffisants", 422)
    [compte] = _comptes(session, cabinet.id)
    assert chiffrement.dechiffrer(compte.email_chiffre) == "ancien@cabinet.test"
    assert compte.webhook_id is None and compte.etat == "a_reconnecter"
    assert compte.message == compte_signature.MESSAGE_WEBHOOK_PERDU


def test_un_corps_de_creation_de_webhook_illisible_dit_yousign_refus(session, titulaire, monkeypatch):
    reponses = reponses_onboarding()
    reponses["POST /webhooks"] = lambda _r: httpx.Response(201, json={"id": "wh_1"})  # sans secretKey
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("yousign_refus", 502)
    assert _comptes(session, _cabinet(session, titulaire).id) == []


def test_un_corps_de_creation_illisible_apres_retrait_de_l_ancien_le_dit(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    _poser_compte(session, cabinet.id, webhook_id="wh_ancien")
    reponses = reponses_onboarding()
    reponses["GET /webhooks"] = lambda _r: httpx.Response(200, json={"data": [{"id": "wh_ancien"}]})
    reponses["POST /webhooks"] = lambda _r: httpx.Response(201, json={"id": "wh_1"})  # sans secretKey
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("yousign_refus", 502)
    [compte] = _comptes(session, cabinet.id)
    assert compte.webhook_id is None and compte.etat == "a_reconnecter"
    assert compte.message == compte_signature.MESSAGE_WEBHOOK_PERDU


def test_le_retrait_de_l_ancien_webhook_echoue_rien_n_est_perdu(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    compte = _poser_compte(session, cabinet.id, webhook_id="wh_ancien")
    reponses = reponses_onboarding()
    reponses["GET /webhooks"] = lambda _r: httpx.Response(200, json={"data": [{"id": "wh_ancien"}]})
    reponses["DELETE /webhooks/wh_ancien"] = lambda _r: httpx.Response(503, json={})
    reponses["POST /webhooks"] = lambda _r: httpx.Response(503, json={})
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert refus.value.code == "yousign_injoignable"
    assert compte.webhook_id == "wh_ancien" and compte.etat == "connecte"


def test_quota_sans_webhook_recuperable_ignore_l_ancien(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    compte = _poser_compte(session, cabinet.id, webhook_id="wh_ancien")
    # GET /webhooks par défaut (reponses_onboarding) ne liste que "wh_1" :
    # le compte Yousign courant n'a pas notre ancien webhook (le titulaire a
    # changé de compte). +1 récupérable ne doit donc pas s'appliquer.
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding(restants=0)))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("quota_webhooks_atteint", 409)
    assert ("DELETE", "/webhooks/wh_ancien") not in faux.appels
    assert compte.webhook_id == "wh_ancien"


def test_sans_cle_de_chiffrement_rien_n_est_tente(session, titulaire, monkeypatch):
    def _echoue(*_a, **_k):
        raise AssertionError("ouvrir_session ne doit pas être appelé sans clé de chiffrement.")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _echoue)
    monkeypatch.setattr(chiffrement.reglages, "cle_chiffrement_secrets", None)
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("chiffrement_non_configure", 503)


def test_quota_illisible_n_empeche_pas_l_enregistrement(session, titulaire, monkeypatch):
    reponses = reponses_onboarding()
    reponses["GET /subscription"] = lambda _r: httpx.Response(200, json={"usage": {}, "current": {"type": "plus"}})
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    etat = _enregistrer(session, titulaire)
    assert etat["configure"] is True and etat["etat"] == "connecte"


def test_yousign_injoignable_et_trop_de_tentatives(session, titulaire, monkeypatch):
    def coupure(requete):
        raise httpx.ConnectError("coupure", request=requete)

    reponses = reponses_onboarding()
    reponses["GET /workspaces"] = coupure
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("yousign_injoignable", 503)
    reponses["GET /workspaces"] = lambda _r: httpx.Response(429, json={})
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    with pytest.raises(ErreurApi) as refus:
        _enregistrer(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("trop_de_tentatives", 429)


@pytest.mark.parametrize(
    "erreur, code, statut",
    [
        (IdentifiantsRefuses("x"), "identifiants_refuses", 422),
        (SessionExpiree("x"), "identifiants_refuses", 422),
        (CompteSansMotDePasse("x"), "compte_google", 422),
        (DoubleAuthentification("x"), "double_authentification", 422),
        (TropDeTentatives("x", statut=429), "trop_de_tentatives", 429),
        (PrestataireInjoignable("x"), "yousign_injoignable", 503),
        (ErreurSignature("x", statut=502), "yousign_injoignable", 503),
        (ErreurSignature("x", statut=403), "droits_insuffisants", 422),
        (ErreurSignature("x", statut=400), "yousign_refus", 502),
    ],
)
def test_chaque_refus_a_son_code(erreur, code, statut):
    traduite = compte_signature._traduire(erreur)
    assert (traduite.code, traduite.http_status) == (code, statut)
    assert traduite.message == compte_signature.MESSAGES[code][1]


@pytest.mark.parametrize(
    "corps, motif",
    [
        (
            '{"violations": [{"propertyPath": "name", "message": "This value is too long."}]}',
            "This value is too long.",
        ),
        ('{"detail": "Workspace not found"}', "Workspace not found"),
    ],
)
def test_un_refus_non_nomme_dit_son_motif(corps, motif):
    """Un refus non nommé ne rend pas une phrase fixe : le motif que
    Yousign donne (`violations[].message`, `detail`) ne se perd pas au journal."""
    erreur = ErreurSignature("x", detail=f"POST /webhooks -> 400 {corps}", statut=400)
    traduite = compte_signature._traduire(erreur)
    assert traduite.code == "yousign_refus"
    assert traduite.message.startswith(compte_signature.MESSAGES["yousign_refus"][1])
    assert motif in traduite.message


def test_le_motif_ne_reprend_ni_un_secret_ni_un_roman():
    erreur = ErreurSignature(
        "x",
        detail='POST /x -> 400 {"detail": "password=hunter2 ' + "y" * 500 + '"}',
        statut=400,
    )
    message = compte_signature._traduire(erreur).message
    assert "hunter2" not in message
    assert len(message) < 400


# --- l'état --------------------------------------------------------------


def test_l_etat_sans_compte(session, titulaire):
    etat = compte_signature.etat(session, titulaire)
    assert etat == {
        "configure": False, "modifiable": True, "email_masque": None, "espace": None,
        "etat": None, "message": None, "dernier_controle_le": None,
        "consentement_le": None, "consentement_par": None,
        "cabinet_nom": _cabinet(session, titulaire).nom,
    }


def test_l_etat_ne_montre_aucun_secret(session, titulaire, monkeypatch):
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    _enregistrer(session, titulaire)
    [compte] = _comptes(session, _cabinet(session, titulaire).id)
    texte = repr(compte_signature.etat(session, titulaire))
    for secret in (EMAIL, "secret'", "s" * 32, compte.jeton_webhook):
        assert secret not in texte
    assert compte_signature.etat(session, titulaire)["consentement_par"] == (
        nom_affichage_py(titulaire.prenom, titulaire.nom)
    )


def test_l_etat_avec_cle_tournee_ne_leve_pas(session, titulaire, monkeypatch):
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    _enregistrer(session, titulaire)
    [compte] = _comptes(session, _cabinet(session, titulaire).id)
    compte.email_chiffre = b"pas-du-fernet"
    session.flush()
    etat = compte_signature.etat(session, titulaire)
    assert etat["configure"] is True and etat["email_masque"] is None


# --- le test ---------------------------------------------------------------


def test_tester_sans_compte(session, titulaire):
    with pytest.raises(ErreurApi) as refus:
        compte_signature.tester(session, titulaire)
    assert (refus.value.code, refus.value.http_status) == ("compte_signature_absent", 409)


def test_tester_un_compte_sain(session, titulaire, monkeypatch):
    _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_1", etat="a_reconnecter")
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    assert compte_signature.tester(session, titulaire)["etat"] == "connecte"


def test_tester_un_webhook_disparu(session, titulaire, monkeypatch):
    _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_disparu")
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    etat = compte_signature.tester(session, titulaire)
    assert etat["etat"] == "a_reconnecter" and etat["message"] == compte_signature.MESSAGE_WEBHOOK_PERDU


def test_tester_des_identifiants_refuses(session, titulaire, monkeypatch):
    _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_1")
    brancher(monkeypatch, FauxYousign(connexion_ok=False))
    etat = compte_signature.tester(session, titulaire)
    assert etat["etat"] == "a_reconnecter"
    assert etat["message"] == compte_signature.MESSAGES["identifiants_refuses"][1]


def test_tester_quand_yousign_ne_repond_pas_ne_change_rien(session, titulaire, monkeypatch):
    compte = _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_1")

    def coupure(requete):
        raise httpx.ConnectError("coupure", request=requete)

    brancher(monkeypatch, FauxYousign(reponses={"GET /workspaces": coupure}))
    with pytest.raises(ErreurApi) as refus:
        compte_signature.tester(session, titulaire)
    assert refus.value.code == "yousign_injoignable"
    assert compte.etat == "connecte"


def test_tester_quand_me_rend_429_puis_une_maintenance_503_ne_rouvre_rien(session, titulaire, monkeypatch):
    """La page de maintenance en 503 porte un lien de déconnexion. Elle n'est pas une
    session perdue : aucune nouvelle connexion, le compte reste connecté."""
    compte = _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_1")
    suite = iter([
        httpx.Response(200, json={"email": EMAIL, "mfaFactors": mfa_factors()}),
        httpx.Response(429, json={"message": "Too Many Requests"}),
        httpx.Response(503, headers={"content-type": "text/html"},
                       text="<html>Maintenance <a href='/authentication/logout'>x</a></html>"),
    ])
    faux = brancher(monkeypatch, FauxYousign(reponses={"GET /me": lambda _r: next(suite)}))
    with pytest.raises(ErreurApi) as refus:
        compte_signature.tester(session, titulaire)
    assert refus.value.code == "yousign_injoignable"
    assert faux.connexions == 1
    assert compte.etat == "connecte"


def test_tester_des_acces_illisibles_dit_le_message_illisible(session, titulaire):
    compte = _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_1")
    compte.email_chiffre = b"pas-du-fernet"
    session.flush()
    etat = compte_signature.tester(session, titulaire)
    assert etat["etat"] == "a_reconnecter" and etat["message"] == compte_signature.MESSAGE_ILLISIBLE


# --- la suppression ------------------------------------------------------


def test_supprimer_retire_notre_webhook_puis_efface(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    _poser_compte(session, cabinet.id, webhook_id="wh_1")
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    compte_signature.supprimer(session, titulaire)
    assert ("DELETE", "/webhooks/wh_1") in faux.appels
    assert _comptes(session, cabinet.id) == []


def test_supprimer_efface_meme_si_yousign_refuse(session, titulaire, monkeypatch):
    cabinet = _cabinet(session, titulaire)
    _poser_compte(session, cabinet.id, webhook_id="wh_1")
    brancher(monkeypatch, FauxYousign(connexion_ok=False))
    compte_signature.supprimer(session, titulaire)
    assert _comptes(session, cabinet.id) == []


def test_supprimer_sans_webhook_ne_construit_aucun_service(session, titulaire, monkeypatch):
    """Sans `webhook_id`, rien à retirer chez Yousign : pas de service à
    construire, donc pas de session à ouvrir ni à fermer."""
    cabinet = _cabinet(session, titulaire)
    _poser_compte(session, cabinet.id, webhook_id=None)

    def _interdit(*_a, **_kw):
        raise AssertionError("aucune connexion Yousign attendue sans webhook")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _interdit)
    compte_signature.supprimer(session, titulaire)
    assert _comptes(session, cabinet.id) == []


# --- la résolution -------------------------------------------------------


def test_une_session_refusee_a_l_usage_passe_le_compte_a_reconnecter(session, titulaire, monkeypatch):
    """Après un 401 Yousign pendant une opération (ici l'annulation, même
    chemin que l'envoi via `service_du_compte`), le message stocké est
    actionnable : il pointe vers Réglages, jamais `str(erreur)` brut."""
    compte = _poser_compte(session, _cabinet(session, titulaire).id, webhook_id="wh_1")
    brancher(monkeypatch, FauxYousign(connexion_ok=False))
    compte_signature.service_du_compte(session, compte).annuler("sr_1")
    assert compte.etat == "a_reconnecter" and compte.message
    assert "Réglages" in compte.message


def test_des_acces_illisibles_ne_font_pas_de_service(session, titulaire):
    compte = _poser_compte(session, _cabinet(session, titulaire).id)
    compte.email_chiffre = b"pas-du-fernet"
    assert compte_signature.service_du_compte(session, compte) is None


def test_le_jeton_designe_le_compte(session, titulaire):
    compte = _poser_compte(session, _cabinet(session, titulaire).id)
    assert compte_signature.compte_par_jeton(session, "jeton-ancien") is compte
    assert compte_signature.compte_par_jeton(session, "inconnu") is None
    assert compte_signature.secret_du_webhook(compte) == "ancien-secret"


# --- la fermeture de session -----------------------------------------------


def test_la_session_est_fermee_apres_chaque_operation(session, titulaire, monkeypatch):
    fermetures = []
    fermer_original = SessionYoutrust.fermer

    def fermer_compte(soi):
        fermetures.append(1)
        fermer_original(soi)

    monkeypatch.setattr(SessionYoutrust, "fermer", fermer_compte)
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))

    _enregistrer(session, titulaire)
    assert len(fermetures) == 1

    with pytest.raises(ErreurApi):
        _enregistrer(session, titulaire, workspace_id="ws_9")
    assert len(fermetures) == 2

    compte_signature.tester(session, titulaire)
    assert len(fermetures) == 3
