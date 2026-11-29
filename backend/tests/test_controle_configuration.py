"""Contrôles de configuration et d'exploitation (`app/controle_configuration.py`) :
ils PARLENT sans jamais bloquer le démarrage. `sante()` ne tombe jamais avec
la base (témoin de vie)."""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import controle_configuration as cc
from app.main import app
from app.models.criblage import GelAvoirsImport
from app.models.emails import CompteGoogle, EmailProgramme
from app.services.horloge import aujourdhui_paris
from tests.factories import make_utilisateur


def test_configuration_conforme_ne_dit_rien(monkeypatch) -> None:
    monkeypatch.setattr(cc.reglages, "jwt_secret", "x" * 48)
    monkeypatch.setattr(cc.reglages, "cle_chiffrement_secrets", "cle")
    assert cc.anomalies_configuration() == []


def test_secret_court_et_cle_absente_se_disent(monkeypatch) -> None:
    monkeypatch.setattr(cc.reglages, "jwt_secret", "court")
    monkeypatch.setattr(cc.reglages, "cle_chiffrement_secrets", None)
    anomalies = cc.anomalies_configuration()
    assert len(anomalies) == 2
    assert "JWT_SECRET" in anomalies[0] and "CLE_CHIFFREMENT_SECRETS" in anomalies[1]


def _sans_exploitation(monkeypatch) -> None:
    """Neutralise la partie base : les tests de configuration ne mesurent
    qu'elle, et la base de test n'a pas de registre des gels commité."""
    monkeypatch.setattr(cc, "anomalies_exploitation", lambda session: [])
    monkeypatch.setattr(cc, "Session", _SessionFactice)


class _SessionFactice:
    """Contextmanager sans base : `sante()` sans session en ouvre une."""

    def __enter__(self) -> object:
        return object()

    def __exit__(self, *inutiles: object) -> bool:
        return False


def test_sante_reste_muette_quand_tout_va_bien(monkeypatch) -> None:
    """`/health` ne change pas d'un octet en fonctionnement normal : le smoke
    de `deploy.sh` et les clients existants lisent le même corps qu'avant."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: [])
    _sans_exploitation(monkeypatch)
    assert cc.sante() == {"statut": "ok"}


def test_sante_porte_les_anomalies_sans_tomber(monkeypatch) -> None:
    """Le témoin que le déploiement peut lire. `/health` reste 200 : faire
    tomber toute l'API pour un bucket mal nommé serait une régression de
    disponibilité, et le refus à l'écriture existe déjà ailleurs."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: ["ceci est une anomalie"])
    _sans_exploitation(monkeypatch)
    corps = cc.sante()
    assert corps["statut"] == "ok"
    assert corps["anomalies_configuration"] == ["ceci est une anomalie"]


def test_health_public_ne_dit_rien_meme_malade(client_anonyme, monkeypatch) -> None:
    """`/health` est public derrière Caddy. Il ne rend ni nom de bucket, ni
    variable, ni état d'exploitation, et ne lit pas la base : le smoke et les
    sondes ne lisent que le code."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: ["JWT_SECRET trop court"])
    monkeypatch.setattr(cc, "anomalies_exploitation", lambda session: ["registre des gels périmé"])
    reponse = client_anonyme.get("/health")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok"}


def test_le_detail_est_branche_en_boucle_locale(session, monkeypatch) -> None:
    """Le seul test qui prouve que `sante()` est bien servi : par HTTP, depuis
    127.0.0.1 (le `docker compose exec` de la box)."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: ["repli muet mesuré"])
    _sans_exploitation(monkeypatch)
    local = TestClient(app, client=("127.0.0.1", 50000))
    reponse = local.get("/health/detail")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok", "anomalies_configuration": ["repli muet mesuré"]}


def test_le_detail_est_introuvable_hors_boucle_locale(client_anonyme, monkeypatch) -> None:
    """Défense en profondeur si Caddy proxifiait un jour `/health/*` : une
    requête qui ne vient pas de la boucle locale ne voit rien."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: ["repli muet mesuré"])
    _sans_exploitation(monkeypatch)
    reponse = client_anonyme.get("/health/detail")
    assert reponse.status_code == 404
    assert "repli" not in reponse.text


# --- La sonde de base du smoke de déploiement --------------------------------
#
# `/health` ne lit pas la base, et c'est voulu (healthcheck du compose) : un
# déploiement avec une base injoignable passerait donc le smoke au vert (tout
# endpoint base en 500). `deploy.sh` sonde donc `/health/base`, en boucle locale
# comme `/health/detail`.


def test_la_sonde_de_base_repond_quand_la_base_repond() -> None:
    local = TestClient(app, client=("127.0.0.1", 50000))
    reponse = local.get("/health/base")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok"}


def test_la_sonde_de_base_echoue_quand_la_base_est_injoignable(monkeypatch) -> None:
    """Base injoignable : 503, là où `/health` rend toujours 200."""
    import app.main as principal

    injoignable = sa.create_engine(
        "postgresql+psycopg://personne:rien@127.0.0.1:1/aucune",
        connect_args={"connect_timeout": 2},
    )
    monkeypatch.setattr(principal, "moteur", injoignable)
    local = TestClient(app, client=("127.0.0.1", 50000), raise_server_exceptions=False)
    try:
        reponse = local.get("/health/base")
        assert reponse.status_code == 503
        assert reponse.json() == {"statut": "base_injoignable"}
        assert local.get("/health").status_code == 200
    finally:
        injoignable.dispose()


def test_la_sonde_de_base_est_introuvable_hors_boucle_locale(client_anonyme) -> None:
    assert client_anonyme.get("/health/base").status_code == 404


# --- Les anomalies d'exploitation ---------------------------------------------


def _registre_jamais_charge(session) -> None:
    """La base de dev partagée porte l'import frais du seed
    (`seed_demo_reglementaire.assurer_registre_gels`) : chaque test pose SON
    historique d'imports dans sa transaction, le rollback de la fixture
    efface tout."""
    session.execute(sa.delete(GelAvoirsImport))
    # Même motif pour les mails programmés : une ligne réelle en retard sur la
    # base de dev ajouterait son anomalie à celles des gels.
    session.execute(sa.delete(EmailProgramme))
    session.flush()


def _registre_charge_il_y_a(session, jours: int) -> None:
    _registre_jamais_charge(session)
    session.add(
        GelAvoirsImport(
            publication_le=aujourdhui_paris() - timedelta(days=jours),
            importe_le=aujourdhui_paris() - timedelta(days=jours),
            nb_registres=1,
        )
    )
    session.flush()


def test_registre_des_gels_jamais_charge_se_dit(session) -> None:
    """Sans ce contrôle, le rapport LCB-FT, document signable, partirait en
    « reste à vérifier » sans que personne ne l'apprenne ailleurs que dans le
    rapport lui-même."""
    _registre_jamais_charge(session)
    anomalies = cc.anomalies_exploitation(session)
    assert len(anomalies) == 1
    assert "JAMAIS" in anomalies[0]
    assert "rafraichir_gels_avoirs" in anomalies[0]


def test_registre_des_gels_frais_ne_dit_rien(session) -> None:
    """Le cas courant d'une production saine : cron de 3h45 passé cette
    semaine."""
    _registre_charge_il_y_a(session, 0)
    assert cc.anomalies_exploitation(session) == []


def test_registre_des_gels_perime_se_dit(session) -> None:
    """Au-delà du seuil de `registre_utilisable` (7 jours), le criblage rend
    « indisponible » : la même péremption doit se lire sur `/health`, pas
    seulement dans le journal du cron."""
    _registre_charge_il_y_a(session, 8)
    anomalies = cc.anomalies_exploitation(session)
    assert len(anomalies) == 1
    assert "périmé" in anomalies[0]
    assert "8 jours" in anomalies[0]


def test_registre_a_la_limite_du_seuil_ne_dit_rien(session) -> None:
    """Sept jours exactement : encore utilisable (`registre_utilisable` teste
    `<=`), donc pas d'anomalie. Le contrôle colle au criblage, il ne crie pas
    avant lui."""
    _registre_charge_il_y_a(session, 7)
    assert cc.anomalies_exploitation(session) == []


def test_sante_porte_les_anomalies_d_exploitation(monkeypatch) -> None:
    """Le champ n'apparaît que s'il y a quelque chose à dire, comme
    `anomalies_configuration`."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: [])
    monkeypatch.setattr(cc, "Session", _SessionFactice)
    monkeypatch.setattr(cc, "anomalies_exploitation", lambda session: ["le registre dort"])
    assert cc.sante() == {
        "statut": "ok",
        "anomalies_exploitation": ["le registre dort"],
    }


def test_sante_reste_un_temoin_de_vie_quand_la_base_est_morte(monkeypatch) -> None:
    """`/health` ne touchait pas la base avant ce contrôle et le smoke de
    `deploy.sh` lit son 200 pour conclure : une base injoignable rend le corps
    d'avant, elle ne fait pas mentir le témoin de vie (elle se voit déjà sur
    tous les autres endpoints)."""
    monkeypatch.setattr(cc, "anomalies_configuration", lambda: [])

    def _tombe() -> object:
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(cc, "Session", _tombe)
    assert cc.sante() == {"statut": "ok"}


# --- Les mails programmés en retard -------------------------------------------

# Mercredi 2026-11-04 à 15h à Paris (hiver, UTC+1) : fenêtre d'envoi ouverte.
APRES_MIDI = datetime(2026, 11, 4, 14, 0, tzinfo=timezone.utc)


def _ligne_envoyable(
    session, type_: str, envoyer_le: datetime, destinataires: int = 2
) -> None:
    """Une ligne en attente par destinataire (deux par défaut : un seul ne
    lève pas l'anomalie), d'un expéditeur aux envois actifs : le cron les
    aurait envoyées s'il tournait. La table est vidée dans la transaction du
    test, le registre des gels rendu frais."""
    _registre_charge_il_y_a(session, 0)
    expediteur = make_utilisateur(session)
    session.add(
        CompteGoogle(
            utilisateur_id=expediteur.id,
            refresh_token=b"jeton-chiffre-factice",
            envois_actifs_depuis=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
    )
    for rang in range(destinataires):
        session.add(
            EmailProgramme(
                type=type_,
                destinataire=f"client{rang}@exemple.fr",
                sujet="Sujet",
                corps="Corps",
                envoyer_le=envoyer_le,
                expediteur_id=expediteur.id,
            )
        )
    session.flush()


def _anomalies_mails(session, maintenant: datetime) -> list[str]:
    return cc.anomalies_exploitation(session, maintenant)


def test_un_mail_envoyable_en_retard_de_trois_heures_se_dit(session) -> None:
    """Cron d'envoi mort ou Gmail en panne générale : deux destinataires en
    retard de trois heures, aucun envoi pendant ce temps. Rien d'autre ne le
    dit."""
    _ligne_envoyable(session, "confirmation_rdv", APRES_MIDI - timedelta(hours=3))
    anomalies = _anomalies_mails(session, APRES_MIDI)
    assert len(anomalies) == 1
    assert "app.envoyer_emails" in anomalies[0]


def test_une_ligne_refusee_bloquee_seule_ne_dit_rien(session) -> None:
    """Un `confirmation_rdv` refusé pour de bon (400) reste en attente, retenté
    à chaque passe ; la nuit ou le week-end rien d'autre ne part. Seul, il ne
    tient pas le heartbeat en échec à chaque creux."""
    _ligne_envoyable(
        session, "confirmation_rdv", APRES_MIDI - timedelta(hours=3), destinataires=1
    )
    assert _anomalies_mails(session, APRES_MIDI) == []


def test_un_refus_isole_ne_dit_rien_quand_d_autres_mails_partent(session) -> None:
    """Un message refusé pour de bon reste en attente, retenté à chaque passe ;
    tant que d'autres partent, le cron tourne et Gmail répond : pas d'anomalie
    (sinon le heartbeat resterait en échec indéfiniment)."""
    _ligne_envoyable(session, "confirmation_rdv", APRES_MIDI - timedelta(hours=3))
    session.add(
        EmailProgramme(
            type="confirmation_rdv",
            destinataire="autre@exemple.fr",
            sujet="Sujet",
            corps="Corps",
            envoyer_le=APRES_MIDI - timedelta(minutes=20),
            statut="envoye",
            envoye_le=APRES_MIDI - timedelta(minutes=15),
        )
    )
    session.flush()
    assert _anomalies_mails(session, APRES_MIDI) == []


def test_un_mail_en_retard_de_trente_minutes_ne_dit_rien(session) -> None:
    _ligne_envoyable(session, "confirmation_rdv", APRES_MIDI - timedelta(minutes=30))
    assert _anomalies_mails(session, APRES_MIDI) == []


