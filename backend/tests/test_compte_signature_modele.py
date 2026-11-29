"""La table du compte Yousign d'un cabinet : un par
cabinet, un jeton d'URL unique, deux états, et le compte suit son cabinet."""

from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.models.compte_signature import CompteSignature
from app.models.organisation import Cabinet
from tests.factories import make_cabinet


def _compte(cabinet_id, jeton="jeton-1", etat="connecte") -> CompteSignature:
    maintenant = datetime.now(timezone.utc)
    return CompteSignature(
        cabinet_id=cabinet_id,
        email_chiffre=b"e",
        mot_de_passe_chiffre=b"m",
        workspace_id="ws_1",
        workspace_nom="Siège",
        jeton_webhook=jeton,
        consentement_le=maintenant,
        etat=etat,
        dernier_controle_le=maintenant,
    )


def test_un_seul_compte_par_cabinet(session):
    cabinet = make_cabinet(session, nom="Cabinet Exemple")
    session.add(_compte(cabinet.id, "jeton-a"))
    session.flush()
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_compte(cabinet.id, "jeton-b"))
            session.flush()


def test_le_jeton_d_url_est_unique(session):
    premier, second = make_cabinet(session), make_cabinet(session)
    session.add(_compte(premier.id, "meme-jeton"))
    session.flush()
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_compte(second.id, "meme-jeton"))
            session.flush()


def test_un_etat_inconnu_est_refuse(session):
    cabinet = make_cabinet(session)
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_compte(cabinet.id, etat="actif"))
            session.flush()


def test_le_compte_suit_son_cabinet(session):
    cabinet = make_cabinet(session)
    session.add(_compte(cabinet.id))
    session.flush()
    session.execute(sa.delete(Cabinet).where(Cabinet.id == cabinet.id))
    session.expire_all()
    restants = session.execute(
        sa.select(sa.func.count()).select_from(CompteSignature).where(
            CompteSignature.cabinet_id == cabinet.id
        )
    ).scalar_one()
    assert restants == 0
