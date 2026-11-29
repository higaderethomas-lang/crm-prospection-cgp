"""Liens de dépôt : échéance glissante de 30 jours. Un lien transféré ou retrouvé dans une
boîte mail n'ouvre plus le portail sans limite : chaque usage (ouverture du
portail, mail qui réutilise le lien) le prolonge de 30 jours, et 30 jours
sans usage le ferment."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session as SessionSql

from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot
from tests.factories import make_personne

TRENTE_JOURS = timedelta(days=30)


def _creer(session: SessionSql):
    personne = make_personne(session)
    lien, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    return personne, lien, jeton


def _presque_echu(session: SessionSql, lien) -> None:
    lien.expire_le = datetime.now(timezone.utc) + timedelta(days=2)
    session.flush()


def _prolonge(lien) -> bool:
    return lien.expire_le >= datetime.now(timezone.utc) + timedelta(days=29)


def test_le_lien_nait_avec_trente_jours(session: SessionSql) -> None:
    avant = datetime.now(timezone.utc)
    personne, lien, jeton = _creer(session)
    assert avant + TRENTE_JOURS <= lien.expire_le <= datetime.now(timezone.utc) + TRENTE_JOURS
    assert lien_depot.lien_vivant(session, personne.id) is lien
    assert lien_depot.resoudre(session, jeton) is lien


def test_trente_jours_sans_usage_ferment_le_lien(session: SessionSql) -> None:
    personne, lien, jeton = _creer(session)
    lien.expire_le = datetime.now(timezone.utc) - timedelta(seconds=1)
    session.flush()
    assert lien_depot.resoudre(session, jeton) is None
    assert lien_depot.lien_vivant(session, personne.id) is None


def test_chaque_ouverture_du_portail_prolonge(session: SessionSql) -> None:
    _, lien, _ = _creer(session)
    _presque_echu(session, lien)
    lien_depot.marquer_ouvert(lien)
    assert _prolonge(lien)
    premiere = lien.ouvert_le
    _presque_echu(session, lien)
    lien_depot.marquer_ouvert(lien)
    assert _prolonge(lien)
    assert lien.ouvert_le == premiere, "seule la première ouverture est datée"


def test_le_portail_prolonge_par_http(client_anonyme, session: SessionSql) -> None:
    _, lien, jeton = _creer(session)
    _presque_echu(session, lien)
    assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
    assert _prolonge(lien)


def test_un_mail_qui_reutilise_le_lien_le_prolonge(session: SessionSql) -> None:
    personne, lien, _ = _creer(session)
    _presque_echu(session, lien)
    reutilise, _, cree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    assert reutilise is lien and cree is False
    assert _prolonge(lien)
    _presque_echu(session, lien)
    assert lien_depot.url_lien_vivant(session, personne.id) is not None
    assert _prolonge(lien)


def test_lire_l_etat_ne_prolonge_pas(session: SessionSql) -> None:
    personne, lien, _ = _creer(session)
    _presque_echu(session, lien)
    lien_depot.lien_vivant(session, personne.id)
    assert not _prolonge(lien)


def test_un_mail_programme_loin_devant_ne_trouve_pas_le_lien_mort(
    session: SessionSql,
) -> None:
    """Un rappel de veille peut partir jusqu'à six
    semaines après sa composition (`emails_programmes.moment_du_rappel`).
    Sans `jusqu_a`, `prolonger` ne donnerait que 30 jours depuis la
    composition, et le lien serait mort avant l'envoi."""
    personne, lien, _ = _creer(session)
    _presque_echu(session, lien)
    envoyer_le = datetime.now(timezone.utc) + timedelta(days=45)
    reutilise, _, cree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV, jusqu_a=envoyer_le
    )
    assert reutilise is lien and cree is False
    assert lien.expire_le >= envoyer_le + timedelta(days=1)


def test_un_mail_programme_loin_devant_pour_un_lien_neuf_ne_le_tue_pas_avant(
    session: SessionSql,
) -> None:
    """`obtenir_ou_creer` sans lien
    vivant préexistant crée un lien neuf via `creer_lien`, qui ignore
    `jusqu_a` (toujours 30 jours depuis maintenant). Un client sans lien
    dont le premier mail programmé part à J+45 recevait donc un lien mort
    avant l'envoi."""
    personne = make_personne(session)
    envoyer_le = datetime.now(timezone.utc) + timedelta(days=45)
    lien, _, cree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV, jusqu_a=envoyer_le
    )
    assert cree is True
    assert lien.expire_le >= envoyer_le + timedelta(days=1)
