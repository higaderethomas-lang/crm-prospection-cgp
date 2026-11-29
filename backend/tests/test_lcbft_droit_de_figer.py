"""Qui fige un contrôle LCB-FT.

Constat : `POST /personnes/{id}/lcbft` ne vérifiait que le périmètre de
LECTURE. Un utilisateur qui lit un dossier sans l'écrire (conseiller d'un
cabinet qu'il lit en entier parce qu'il est titulaire ou conformité
ailleurs) figeait un contrôle sur le dossier d'un confrère ; seul l'écran
l'en empêchait.

La règle : fige qui peut ÉCRIRE ce dossier
(`peut_ecrire`, la condition de la garde des écritures), ou qui porte la
conformité (rôle ou cumul) SUR LE CABINET DU DOSSIER : la conformité fait le
LCB-FT. Tout autre lecteur reçoit 404, comme les autres écritures, et rien
n'est figé.
"""

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import QuestionnaireEnvoi
from app.models.organisation import Cabinet, Reseau, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV
from tests.conftest import signer_jeton
from tests.factories import (
    make_cabinet,
    make_lead,
    make_reseau,
    make_utilisateur,
)

pytestmark = pytest.mark.usefixtures("registre_vierge")

REPONSES: dict = {
    "identite_verifiee": True,
    "residence_fiscale": "france",
    "pays_liste": "aucun",
    "ppe": "non",
    "situation_professionnelle": "salarie",
    "origine_fonds": "revenus_activite",
    "origine_fonds_justifiee": "oui",
    "entree_en_relation": "face_a_face",
    "coherence_patrimoine": "coherent",
    "secteur_activite_sensible": False,
    "tiers_payeur": False,
    "operation_complexe": False,
    "gel_avoirs": "aucune_correspondance",
}


@pytest.fixture
def dossier(session: SessionSql) -> dict:
    """Cabinet A (celui du dev) : Cyril PICARD, conseiller, porte Jules
    GAUTHIER. Cabinet B, d'un autre réseau. Basile AUBERT, l'utilisateur
    éprouvé, est posé par chaque test."""
    cabinet_a = session.get(Cabinet, ID_CABINET_DEV)
    if cabinet_a.reseau_id is None:
        cabinet_a.reseau_id = make_reseau(session).id
    cabinet_b = make_cabinet(session, nom="Cabinet Sorel")
    confrere = make_utilisateur(session, cabinet_a, "conseiller", nom="PICARD", prenom="Cyril")
    client = make_lead(session, cabinet_a.id, confrere.id, nom="GAUTHIER", prenom="Jules")
    session.flush()
    return {"a": cabinet_a, "b": cabinet_b, "confrere": confrere, "client": client}


def _ackman(session: SessionSql, *rattachements, role_global: str | None = None):
    aubert = make_utilisateur(session, None, role_global=role_global, nom="AUBERT", prenom="Basile")
    for cabinet, role, cumuls in rattachements:
        session.add(UtilisateurCabinet(
            utilisateur_id=aubert.id, cabinet_id=cabinet.id, role=role, **cumuls
        ))
    session.flush()
    return aubert


def _figer(client: TestClient, session: SessionSql, utilisateur, personne) -> int:
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/lcbft",
        json={"modele": "lcbft_client", "reponses": REPONSES, "engagement": True},
        headers={"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"},
    )
    return reponse.status_code


def _figes(session: SessionSql, personne) -> int:
    return session.execute(
        sa.select(sa.func.count()).select_from(QuestionnaireEnvoi).where(
            QuestionnaireEnvoi.personne_id == personne.id,
            QuestionnaireEnvoi.modele == "lcbft_client",
        )
    ).scalar_one()


@pytest.mark.parametrize(
    "role, cumuls",
    [
        ("titulaire", {}),
        ("assistante", {}),
        ("responsable_conformite", {}),
        ("conseiller", {"responsable_conformite": True}),
    ],
    ids=["titulaire", "assistante", "conformite", "conseiller_cumul_conformite"],
)
def test_le_cabinet_du_dossier_fige(
    client: TestClient, session: SessionSql, dossier: dict, role: str, cumuls: dict
) -> None:
    aubert = _ackman(session, (dossier["a"], role, cumuls))

    assert _figer(client, session, aubert, dossier["client"]) == 201
    assert _figes(session, dossier["client"]) == 1


def test_le_conseiller_du_dossier_fige(
    client: TestClient, session: SessionSql, dossier: dict
) -> None:
    assert _figer(client, session, dossier["confrere"], dossier["client"]) == 201


@pytest.mark.parametrize(
    "role_b, cumuls_b",
    [
        ("titulaire", {}),
        ("responsable_conformite", {}),
    ],
    ids=["titulaire_ailleurs", "conformite_d_un_autre_cabinet"],
)
def test_le_lecteur_qui_n_ecrit_pas_le_dossier_ne_fige_rien(
    client: TestClient, session: SessionSql, dossier: dict, role_b: str, cumuls_b: dict
) -> None:
    """Conseiller de A, et titulaire ou responsable conformité de B : il lit
    tout A (le rôle le plus large l'emporte en lecture), il n'y écrit que son
    portefeuille, et il ne porte pas la conformité de A. Le dossier de son
    confrère lui reste fermé."""
    aubert = _ackman(session, (dossier["a"], "conseiller", {}), (dossier["b"], role_b, cumuls_b))
    lecture = client.get(
        f"/api/v1/personnes/{dossier['client'].id}/lcbft",
        headers={"Authorization": f"Bearer {signer_jeton(sub=aubert.id)}"},
    )
    assert lecture.status_code == 200

    assert _figer(client, session, aubert, dossier["client"]) == 404
    assert _figes(session, dossier["client"]) == 0


def test_la_conformite_d_un_autre_cabinet_ne_voit_pas_le_dossier(
    client: TestClient, session: SessionSql, dossier: dict
) -> None:
    aubert = _ackman(session, (dossier["b"], "responsable_conformite", {}))

    assert _figer(client, session, aubert, dossier["client"]) == 404
    assert _figes(session, dossier["client"]) == 0


def test_le_conseiller_simple_ne_fige_pas_le_dossier_d_un_confrere(
    client: TestClient, session: SessionSql, dossier: dict
) -> None:
    aubert = _ackman(session, (dossier["a"], "conseiller", {}))

    assert _figer(client, session, aubert, dossier["client"]) == 404
    assert _figes(session, dossier["client"]) == 0


def test_le_responsable_de_reseau_fige_sur_un_cabinet_de_son_reseau(
    client: TestClient, session: SessionSql, dossier: dict
) -> None:
    """Un rôle groupe écrit ce qu'il voit : sur un
    cabinet de son réseau, il écrit le dossier, donc il fige."""
    aubert = _ackman(session, role_global="responsable_reseau")
    session.get(Reseau, dossier["a"].reseau_id).responsable_id = aubert.id
    session.flush()

    assert _figer(client, session, aubert, dossier["client"]) == 201


def test_le_responsable_d_un_autre_reseau_ne_voit_pas_le_dossier(
    client: TestClient, session: SessionSql, dossier: dict
) -> None:
    aubert = _ackman(session, role_global="responsable_reseau")
    session.get(Reseau, dossier["b"].reseau_id).responsable_id = aubert.id
    session.flush()

    assert _figer(client, session, aubert, dossier["client"]) == 404
    assert _figes(session, dossier["client"]) == 0


# --- Le drapeau servi, et la décision sur une correspondance de gel ---------
#
# L'écran décidait d'offrir
# « Contrôler » par le droit d'écrire général (le responsable conformité pur
# ne le voyait pas, alors que le serveur l'accepte), et
# `POST /criblage/correspondances/{id}/statut` ne vérifiait que la lecture.
# Une seule règle, `exiger_le_droit_de_figer_lcbft`, servie en
# `peut_controler_lcbft` sur l'état LCB-FT de la fiche.

CAS_DU_DRAPEAU = [
    ("conformite", [("a", "responsable_conformite", {})], True),
    ("titulaire_ailleurs", [("a", "conseiller", {}), ("b", "titulaire", {})], False),
    ("conformite_d_un_autre_cabinet",
     [("a", "conseiller", {}), ("b", "responsable_conformite", {})], False),
]


def _poser(session, dossier, rattachements):
    return _ackman(session, *[(dossier[c], role, cumuls) for c, role, cumuls in rattachements])


def _entetes(utilisateur) -> dict:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


@pytest.mark.parametrize(
    "rattachements, attendu", [(r, a) for _, r, a in CAS_DU_DRAPEAU],
    ids=[i for i, _, _ in CAS_DU_DRAPEAU],
)
def test_l_etat_lcbft_sert_le_droit_de_controler(
    client: TestClient, session: SessionSql, dossier: dict, rattachements, attendu: bool
) -> None:
    aubert = _poser(session, dossier, rattachements)

    etat = client.get(
        f"/api/v1/personnes/{dossier['client'].id}/lcbft", headers=_entetes(aubert)
    )

    assert etat.status_code == 200, etat.text
    assert etat.json()["peut_controler_lcbft"] is attendu


def _correspondance(client: TestClient, session: SessionSql, dossier: dict):
    from app.models.criblage import CriblageCorrespondance
    from app.services import criblage
    from app.services.horloge import aujourdhui_paris

    criblage.remplacer_le_registre(session, {"Publications": {
        "DatePublication": aujourdhui_paris().isoformat(),
        "PublicationDetail": [{
            "IdRegistre": 4240, "Nature": "Personne physique", "Nom": "GAUTHIER",
            "RegistreDetail": [
                {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Jules"}]},
                {"TypeChamp": "MOTIFS", "Valeur": [{"Motifs": "Gel européen."}]},
            ],
        }],
    }})
    client.get(
        f"/api/v1/personnes/{dossier['client'].id}/criblage",
        headers=_entetes(dossier["confrere"]),
    )
    return session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == dossier["client"].id
        )
    ).scalars().one()


@pytest.mark.parametrize(
    "rattachements, attendu", [(r, a) for _, r, a in CAS_DU_DRAPEAU],
    ids=[i for i, _, _ in CAS_DU_DRAPEAU],
)
def test_statuer_un_gel_suit_la_meme_regle(
    client: TestClient, session: SessionSql, dossier: dict, rattachements, attendu: bool
) -> None:
    ligne = _correspondance(client, session, dossier)
    aubert = _poser(session, dossier, rattachements)

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "levee", "motif": "Homonyme, pièce d'identité au dossier"},
        headers=_entetes(aubert),
    )

    assert reponse.status_code == (200 if attendu else 404), reponse.text
    session.refresh(ligne)
    assert ligne.statut == ("levee" if attendu else "a_lever")


def test_le_conseiller_du_dossier_statue_un_gel(
    client: TestClient, session: SessionSql, dossier: dict
) -> None:
    ligne = _correspondance(client, session, dossier)

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "retenue", "motif": "Identité confirmée par la pièce"},
        headers=_entetes(dossier["confrere"]),
    )

    assert reponse.status_code == 200, reponse.text
