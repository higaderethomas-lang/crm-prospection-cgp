"""Le seed de démonstration : idempotent, et son compte se connecte."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.crm import Opportunite, Personne
from app.seed_demo import (
    EMAIL_DEMO, ENVELOPPES, ID_CABINET, ID_UTILISATEUR, LEADS, MOT_DE_PASSE_DEMO, PROSPECTS,
    SOCIETES, _id, semer,
)


def test_seed_idempotent_et_compte_demo_connectable(
    session: SessionSql, client_anonyme: TestClient, monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(reglages, "stockage_dossier", str(tmp_path / "fichiers"))
    premier = semer(session)
    second = semer(session)
    assert premier == {
        "leads": len(LEADS), "prospects": len(PROSPECTS), "societes": len(SOCIETES),
        "pieces_cabinet": 4, "enveloppes": len(ENVELOPPES), "analyses_rdv": 1,
    }
    assert second == {
        "leads": 0, "prospects": 0, "societes": 0, "pieces_cabinet": 0, "enveloppes": 0,
        "analyses_rdv": 0,
    }
    # Chaque étape du pipe a au moins un dossier, et un dossier est signé.
    etapes = {
        (o.etape, o.statut)
        for o in session.query(Opportunite)
        .join(Personne, Personne.id == Opportunite.personne_id)
        .filter(Personne.cabinet_id == ID_CABINET)
    }
    for etape in ("r_moins_1", "r0", "r1", "r2", "r_sign"):
        assert (etape, "en_cours") in etapes
    assert ("r_sign", "signee") in etapes
    reponse = client_anonyme.post(
        "/api/v1/auth/connexion", json={"email": EMAIL_DEMO, "mot_de_passe": MOT_DE_PASSE_DEMO}
    )
    assert reponse.status_code == 200, reponse.text


def test_seed_conformite_cabinet_evaluee(session: SessionSql, monkeypatch, tmp_path) -> None:
    """Les pièces semées s'évaluent : une ligne validée, une à valider."""
    from app.models.organisation import Cabinet
    from app.services.conformite_cabinet.evaluation import evaluer
    from app.services.horloge import aujourdhui_paris

    monkeypatch.setattr(reglages, "stockage_dossier", str(tmp_path / "fichiers"))
    semer(session)
    evaluation = evaluer(session, session.get(Cabinet, ID_CABINET), aujourdhui_paris())
    assert evaluation.verdict != "a_declarer"
    statuts = {ligne.code: ligne.statut for bloc in evaluation.blocs for ligne in bloc.lignes}
    assert statuts["kbis"] == "conforme"
    assert len(list((tmp_path / "fichiers").rglob("*"))) > 0


def test_seed_suivi_des_signatures(session: SessionSql, monkeypatch, tmp_path) -> None:
    """Le Suivi des signatures du compte de démonstration n'est pas vide :
    des documents en cours, au moins un à relancer, et des signés récents."""
    from app.models.organisation import Utilisateur
    from app.routers.suivi_signatures import suivi_des_signatures

    monkeypatch.setattr(reglages, "stockage_dossier", str(tmp_path / "fichiers"))
    semer(session)
    demo = session.get(Utilisateur, ID_UTILISATEUR)
    en_cours = suivi_des_signatures(session, demo, vue="en_cours")
    assert en_cours["total"] >= 3
    assert en_cours["nb_a_relancer"] >= 1
    assert all(e["enveloppe_id"] is not None for e in en_cours["elements"])
    signees = suivi_des_signatures(session, demo, vue="signees")
    assert signees["total"] >= 1


def test_seed_analyse_rdv_en_attente(
    session: SessionSql, client_anonyme: TestClient, monkeypatch, tmp_path
) -> None:
    """L'analyse de démonstration laisse au conseiller une valeur à confirmer
    et un conflit avec le bilan, sans aucun appel à l'IA."""
    monkeypatch.setattr(reglages, "stockage_dossier", str(tmp_path / "fichiers"))
    semer(session)
    session.flush()
    from tests.conftest import signer_jeton

    reponse = client_anonyme.get(
        f"/api/v1/personnes/{_id(50)}/propositions-transcript",
        headers={"Authorization": f"Bearer {signer_jeton(ID_UTILISATEUR)}"},
    )
    assert reponse.status_code == 200, reponse.text
    statuts = sorted(e["statut"] for e in reponse.json()["elements"])
    assert statuts == ["a_confirmer", "conflit"]


def test_seed_cabinet_cif_et_coa(session: SessionSql, monkeypatch, tmp_path) -> None:
    """Le cabinet de démonstration est CIF + COA, avec une RTO à honoraires."""
    from app.models.organisation import Cabinet

    monkeypatch.setattr(reglages, "stockage_dossier", str(tmp_path / "fichiers"))
    semer(session)
    cabinet = session.get(Cabinet, ID_CABINET)
    assert cabinet.agrement_cif and cabinet.agrement_coa
    assert cabinet.association_cif == "cncef"
    assert cabinet.conseil_cif_independant is False
    assert cabinet.rto_remuneration == "honoraires"
    assert len(cabinet.rto_bareme) == 2
    assert cabinet.conditions_mission_cif["mode_remuneration"] == "honoraires"
