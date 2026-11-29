"""Le titulaire d'un cabinet se lit sur UN seul fait : le rattachement
`role = titulaire`. `cabinet.titulaire_id` n'en est que la copie, alignée par
chaque écriture de rattachements.

Si la fiche cabinet, l'attestation RC pro, Yousign et le périmètre de
portefeuille lisaient la copie quand les réglages du cabinet lisent le
rattachement, un seed posant l'une sans l'autre rendrait un utilisateur
titulaire sur un écran et simple conseiller sur l'autre.

Chaque test pose l'état incohérent dans les deux sens : copie sans
rattachement, rattachement sans copie. Seul le rattachement doit compter.
"""

import uuid

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur, UtilisateurCabinet
from tests.socle import ID_UTILISATEUR_DEV, assurer_socle_dev
from app.services import compte_signature, mentions_legales
from app.services.personnes import conseiller_impose
from tests.conftest import signer_jeton
from tests.factories import make_cabinet, make_utilisateur


def _entetes(utilisateur: Utilisateur) -> dict[str, str]:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


def _copie_sans_rattachement(session: SessionSql) -> tuple[Cabinet, Utilisateur]:
    """L'état des seeds fautifs : désigné par la copie, rattaché conseiller."""
    cabinet = make_cabinet(session)
    faux = make_utilisateur(session, cabinet=cabinet, role="conseiller")
    cabinet.titulaire_id = faux.id
    session.flush()
    return cabinet, faux


def _rattachement_sans_copie(session: SessionSql) -> tuple[Cabinet, Utilisateur]:
    cabinet = make_cabinet(session)
    vrai = make_utilisateur(session, cabinet=cabinet, role="titulaire")
    cabinet.titulaire_id = None
    session.flush()
    return cabinet, vrai


# --- Fiche cabinet et attestation RC pro -------------------------------------


def test_la_copie_seule_n_ouvre_pas_la_fiche(
    session: SessionSql, client: TestClient
) -> None:
    cabinet, faux = _copie_sans_rattachement(session)
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{cabinet.id}",
        json={"nom_commercial": "Guillot Patrimoine"},
        headers=_entetes(faux),
    )
    assert reponse.status_code == 403, reponse.text


def test_le_rattachement_seul_ouvre_la_fiche(
    session: SessionSql, client: TestClient
) -> None:
    cabinet, vrai = _rattachement_sans_copie(session)
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{cabinet.id}",
        json={"nom_commercial": "Guillot Patrimoine"},
        headers=_entetes(vrai),
    )
    assert reponse.status_code == 200, reponse.text


# --- Ce que l'écran peut offrir : `modifiable` --------------------------------


# --- Yousign --------------------------------------------------------------------


def _pose_dev(session: SessionSql, role: str) -> Cabinet:
    """Le cabinet que `cabinet_de` désigne pour le compte de dev, avec le rôle
    de rattachement voulu, et la copie pointée sur lui."""
    dev = assurer_socle_dev(session)
    cabinet = mentions_legales.cabinet_de(session, dev)
    session.get(UtilisateurCabinet, (dev.id, cabinet.id)).role = role
    cabinet.titulaire_id = dev.id
    session.flush()
    return cabinet


def test_yousign_la_copie_seule_ne_rend_pas_modifiable(session: SessionSql) -> None:
    _pose_dev(session, "conseiller")
    dev = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    assert compte_signature.etat(session, dev)["modifiable"] is False


def test_yousign_le_rattachement_rend_modifiable(session: SessionSql) -> None:
    cabinet = _pose_dev(session, "titulaire")
    cabinet.titulaire_id = None
    session.flush()
    dev = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    assert compte_signature.etat(session, dev)["modifiable"] is True


# --- Périmètre de portefeuille ------------------------------------------------


def test_portefeuille_la_copie_seule_ne_donne_pas_le_cabinet(
    session: SessionSql,
) -> None:
    _, faux = _copie_sans_rattachement(session)
    assert conseiller_impose(session, faux) == faux.id


def test_portefeuille_le_rattachement_donne_le_cabinet(session: SessionSql) -> None:
    _, vrai = _rattachement_sans_copie(session)
    assert conseiller_impose(session, vrai) is None


# --- Les seeds posent un état que l'API accepterait ---------------------------


def _incoherences(session: SessionSql, cabinets: list[uuid.UUID]) -> list[str]:
    """Copie et rattachement doivent dire la même chose, dans les deux sens."""
    constats = []
    for cabinet_id in cabinets:
        cabinet = session.get(Cabinet, cabinet_id)
        titulaires = list(
            session.execute(
                sa.select(UtilisateurCabinet.utilisateur_id).where(
                    UtilisateurCabinet.cabinet_id == cabinet_id,
                    UtilisateurCabinet.role == "titulaire",
                )
            ).scalars()
        )
        attendu = [cabinet.titulaire_id] if cabinet.titulaire_id else []
        if titulaires != attendu:
            constats.append(f"{cabinet.nom} : copie {attendu}, rattachements {titulaires}")
        if not cabinet.agrement_coa:
            constats.append(f"{cabinet.nom} : COA décoché")
    return constats


