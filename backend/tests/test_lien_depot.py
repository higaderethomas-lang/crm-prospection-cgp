"""Mécanique du lien de dépôt (service
app/services/lien_depot.py) : empreinte seule en base, un seul lien vivant
par personne, résolution muette sur les morts."""

import hashlib
import math
import re
import secrets
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.depot import LienDepot
from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot
from tests.factories import make_personne


def _creer(session: SessionSql, personne_id) -> tuple[LienDepot, str]:
    return lien_depot.creer_lien(session, personne_id, cree_par=ID_UTILISATEUR_DEV)


def test_le_clair_nest_jamais_persiste_nu(session: SessionSql) -> None:
    """Le clair ne vit en base que CHIFFRÉ (migration
    0045) : l'empreinte résout, le chiffré relit, aucun octet du clair
    n'apparaît tel quel."""
    personne = make_personne(session)
    lien, jeton = _creer(session, personne.id)
    assert lien.jeton_empreinte == hashlib.sha256(jeton.encode()).hexdigest()
    assert jeton not in str(
        session.execute(sa.select(LienDepot)).mappings().all()
    )
    assert lien_depot.jeton_clair(lien) == jeton


def test_jeton_clair_muet_sans_chiffre(session: SessionSql) -> None:
    """Lien d'avant la migration 0045 (ou clé absente à la création) :
    valable côté public, mais non relisible."""
    personne = make_personne(session)
    lien, jeton = _creer(session, personne.id)
    lien.jeton_chiffre = None
    assert lien_depot.jeton_clair(lien) is None
    assert lien_depot.resoudre(session, jeton) is lien


def test_obtenir_ou_creer_reutilise_le_vivant(session: SessionSql) -> None:
    """Le chemin nominal : tout le monde réutilise le lien
    vivant, un lien neuf ne naît que s'il n'y en a aucun."""
    personne = make_personne(session)
    lien, jeton, cree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    assert cree is True
    meme, meme_jeton, recree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    assert recree is False
    assert meme is lien
    assert meme_jeton == jeton


def test_obtenir_ou_creer_remplace_un_vivant_non_relisible(
    session: SessionSql,
) -> None:
    personne = make_personne(session)
    lien, jeton, _ = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    lien.jeton_chiffre = None
    nouveau, nouveau_jeton, cree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    assert cree is True
    assert nouveau is not lien
    assert lien.revoque_le is not None
    assert lien_depot.resoudre(session, jeton) is None
    assert lien_depot.resoudre(session, nouveau_jeton) is nouveau


def test_un_lien_date_d_avant_expire_toujours(session: SessionSql) -> None:
    """Les liens créés avant l'échéance glissante portent leur date : elle
    continue de les fermer, sinon la migration ressusciterait des accès
    éteints depuis des semaines."""
    personne = make_personne(session)
    lien, jeton = _creer(session, personne.id)
    lien.expire_le = datetime.now(timezone.utc) - timedelta(days=1)
    session.flush()
    assert lien_depot.resoudre(session, jeton) is None
    assert lien_depot.lien_vivant(session, personne.id) is None


def test_un_seul_lien_vivant_creer_revoque_le_precedent(
    session: SessionSql,
) -> None:
    """Sans cette règle, chaque génération laisserait derrière elle un
    accès encore valable. Le dernier lien fait foi."""
    personne = make_personne(session)
    premier, jeton_premier = _creer(session, personne.id)
    second, jeton_second = _creer(session, personne.id)
    assert premier.revoque_le is not None
    assert second.revoque_le is None
    assert lien_depot.resoudre(session, jeton_premier) is None
    assert lien_depot.resoudre(session, jeton_second) is not None


def test_resoudre_rend_le_lien_du_jeton(session: SessionSql) -> None:
    personne = make_personne(session)
    lien, jeton = _creer(session, personne.id)
    assert lien_depot.resoudre(session, jeton) is lien


def test_resoudre_muet_sur_inconnu_revoque_expire(session: SessionSql) -> None:
    """Un seul motif de refus (None) : le porteur du lien ne doit pas
    apprendre si son lien a expiré ou n'a jamais existé."""
    personne = make_personne(session)
    assert lien_depot.resoudre(session, "jeton-inconnu") is None
    assert lien_depot.resoudre(session, "") is None

    lien, jeton = _creer(session, personne.id)
    lien.revoque_le = datetime.now(timezone.utc)
    assert lien_depot.resoudre(session, jeton) is None

    lien2, jeton2 = _creer(session, personne.id)
    lien2.expire_le = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert lien_depot.resoudre(session, jeton2) is None


def test_revoquer_ferme_les_vivants_et_rend_le_compte(
    session: SessionSql,
) -> None:
    personne = make_personne(session)
    autre = make_personne(session, nom="Durand")
    _, jeton = _creer(session, personne.id)
    _, jeton_autre = _creer(session, autre.id)
    assert lien_depot.revoquer_liens(session, personne.id) == 1
    assert lien_depot.resoudre(session, jeton) is None
    # Le lien d'une autre personne ne bouge pas.
    assert lien_depot.resoudre(session, jeton_autre) is not None
    # Rien à révoquer : compte nul, sans erreur.
    assert lien_depot.revoquer_liens(session, personne.id) == 0


def test_marquer_ouvert_ne_redate_pas(session: SessionSql) -> None:
    personne = make_personne(session)
    lien, _ = _creer(session, personne.id)
    assert lien.ouvert_le is None
    lien_depot.marquer_ouvert(lien)
    premiere_ouverture = lien.ouvert_le
    assert premiere_ouverture is not None
    lien_depot.marquer_ouvert(lien)
    assert lien.ouvert_le == premiere_ouverture


def test_dernier_lien_ignore_les_remplaces(session: SessionSql) -> None:
    """Le GET d'état de la fiche décrit le dernier lien non révoqué : un
    lien révoqué (ou remplacé) sans successeur vaut « aucun »."""
    personne = make_personne(session)
    assert lien_depot.dernier_lien(session, personne.id) is None
    _creer(session, personne.id)
    dernier, _ = _creer(session, personne.id)
    assert lien_depot.dernier_lien(session, personne.id) is dernier
    lien_depot.revoquer_liens(session, personne.id)
    assert lien_depot.dernier_lien(session, personne.id) is None


# --- Format court et lisible du jeton ---------
#
# Le jeton reste la SEULE serrure du portail : ces tests gardent à la fois sa
# lisibilité et son entropie (un `/depot/prenom-nom` serait devinable).


def test_le_jeton_neuf_suit_le_format_court_groupe(session: SessionSql) -> None:
    """Quatre groupes de quatre caractères, séparés par des tirets :
    `k7m2-p9x4-t3rb-w6dq`. 19 caractères contre 43 avant."""
    personne = make_personne(session)
    _, jeton = _creer(session, personne.id)
    assert re.fullmatch(r"[a-z0-9]{4}(?:-[a-z0-9]{4}){3}", jeton), jeton
    assert len(jeton) == 19


def test_alphabet_sans_caractere_ambigu() -> None:
    """Ni à l'oeil ni à la dictée : `0`/`o`, `1`/`l`/`i`, `5`/`s`, `8`/`b`
    ne peuvent pas sortir du tirage, dans aucune casse."""
    for interdit in "0158OoIiLlSsBb":
        assert interdit not in lien_depot.ALPHABET_JETON
    assert lien_depot.ALPHABET_JETON == "".join(sorted(set(lien_depot.ALPHABET_JETON)))
    # Le tirage n'utilise QUE cet alphabet, sur un échantillon large.
    tires = {c for _ in range(400) for c in lien_depot.tirer_jeton().replace("-", "")}
    assert tires <= set(lien_depot.ALPHABET_JETON)


def test_entropie_au_dela_de_soixante_bits() -> None:
    """Le seuil retenu : au moins 60 bits. L'alphabet de
    27 caractères sur 16 tirages en donne 76."""
    utiles = lien_depot.GROUPES_JETON * lien_depot.CARACTERES_PAR_GROUPE
    bits = utiles * math.log2(len(lien_depot.ALPHABET_JETON))
    assert len(lien_depot.ALPHABET_JETON) == 27
    assert utiles == 16
    assert bits > 76


def test_le_tirage_ne_se_repete_pas() -> None:
    """Garde bête contre un tirage figé (constante oubliée, `random` semé) :
    200 jetons, 200 valeurs distinctes."""
    assert len({lien_depot.tirer_jeton() for _ in range(200)}) == 200


def test_creation_reessaie_sur_collision_de_jeton(
    session: SessionSql, monkeypatch
) -> None:
    """Un jeton court PEUT collisionner. L'index unique de l'empreinte
    tranche, la création retire un autre jeton : jamais un lien qui écrase
    celui d'un autre client."""
    premier = make_personne(session)
    _, jeton_pris = _creer(session, premier.id)

    second = make_personne(session, nom="Durand")
    tirages = iter([jeton_pris, "aaaa-aaaa-aaaa-aaaa"])
    monkeypatch.setattr(lien_depot, "tirer_jeton", lambda: next(tirages))
    lien, jeton = _creer(session, second.id)

    assert jeton == "aaaa-aaaa-aaaa-aaaa"
    assert lien_depot.resoudre(session, jeton) is lien
    # Le lien du premier client n'a pas bougé.
    assert lien_depot.resoudre(session, jeton_pris) is not None
    assert lien_depot.resoudre(session, jeton_pris).personne_id == premier.id


def test_creation_abandonne_apres_les_tentatives_bornees(
    session: SessionSql, monkeypatch
) -> None:
    """Boucle bornée : un tirage qui collisionne indéfiniment lève au lieu de
    boucler. 500 clair côté API, aucun lien posé."""
    premier = make_personne(session)
    _, jeton_pris = _creer(session, premier.id)

    second = make_personne(session, nom="Durand")
    monkeypatch.setattr(lien_depot, "tirer_jeton", lambda: jeton_pris)
    with pytest.raises(lien_depot.JetonIndisponible):
        _creer(session, second.id)

    assert lien_depot.lien_vivant(session, second.id) is None


def test_un_jeton_long_historique_reste_ouvrable(session: SessionSql) -> None:
    """COMPATIBILITÉ ASCENDANTE : des liens `secrets.token_urlsafe(32)` sont
    chez des clients depuis la production. Ils s'ouvrent jusqu'à leur
    expiration : la résolution passe par l'empreinte, aucune longueur ni
    aucun format n'est exigé."""
    personne = make_personne(session)
    lien, _ = _creer(session, personne.id)
    jeton_long = secrets.token_urlsafe(32)
    lien.jeton_empreinte = hashlib.sha256(jeton_long.encode()).hexdigest()
    session.flush()
    assert len(jeton_long) == 43
    assert lien_depot.resoudre(session, jeton_long) is lien


def test_resolution_indifferente_a_la_casse(session: SessionSql) -> None:
    """Le client qui retape son lien ne se soucie pas de la casse (et le
    clavier d'un téléphone capitalise tout seul). Le jeton est TIRÉ en
    minuscules, la résolution normalise ce qu'on lui donne."""
    personne = make_personne(session)
    lien, jeton = _creer(session, personne.id)
    assert jeton == jeton.lower()
    assert lien_depot.resoudre(session, jeton.upper()) is lien
    assert lien_depot.resoudre(session, jeton.capitalize()) is lien


def test_la_casse_d_un_jeton_long_historique_reste_significative(
    session: SessionSql,
) -> None:
    """La normalisation ne casse pas les anciens : un jeton base64url est
    sensible à la casse, l'essai EXACT passe d'abord et le repli en
    minuscules ne peut qu'ajouter des ouvertures, jamais en retirer."""
    personne = make_personne(session)
    lien, _ = _creer(session, personne.id)
    jeton_long = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abc"
    lien.jeton_empreinte = hashlib.sha256(jeton_long.encode()).hexdigest()
    session.flush()
    assert lien_depot.resoudre(session, jeton_long) is lien
    assert lien_depot.resoudre(session, jeton_long.lower()) is None
