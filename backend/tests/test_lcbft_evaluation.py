"""L'évaluation LCB-FT sans écriture (écran conseiller).

Le conseiller doit lire le niveau calculé AVANT de s'engager : retenir un
niveau plus sévère suppose de connaître celui du calcul. Ce que ces tests
tiennent : le niveau et ses couperets sont servis, rien n'est écrit, et un
contrôle incomplet est refusé comme à l'enregistrement.
"""

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import QuestionnaireEnvoi
from app.services import lcbft
from tests.factories import make_personne
from tests.test_lcbft_magasin import REPONSES, _poser


def _evaluer(client: TestClient, personne_id, reponses: dict):
    return client.post(
        f"/api/v1/personnes/{personne_id}/lcbft/evaluation", json={"reponses": reponses}
    )


def _nb_lignes(session: SessionSql) -> int:
    return session.execute(sa.select(sa.func.count(QuestionnaireEnvoi.id))).scalar_one()


def test_le_niveau_se_lit_sans_rien_ecrire(session: SessionSql, client: TestClient) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    avant = _nb_lignes(session)
    reponse = _evaluer(client, personne.id, REPONSES)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["niveau"] == "normale"
    assert corps["couperets"] == []
    assert corps["visio_requise"] is False
    assert _nb_lignes(session) == avant
    # Et l'état LCB-FT ne connaît toujours aucun contrôle.
    assert client.get(f"/api/v1/personnes/{personne.id}/lcbft").json()["client"] is None


def test_un_couperet_se_lit_avec_son_libelle(session: SessionSql, client: TestClient) -> None:
    """C'est ce que l'écran montre au conseiller pour qu'il comprenne
    POURQUOI le niveau monte, avant de s'y engager."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    corps = _evaluer(client, personne.id, {**REPONSES, "ppe": "client", "ppe_fonction": "Maire d'une commune de plus de 50 000 habitants"}).json()
    assert corps["niveau"] == "renforcee"
    assert any(c["motif"] == "ppe" for c in corps["couperets"])
    assert all({"motif", "libelle", "niveau"} <= set(c) for c in corps["couperets"])


def test_un_controle_incomplet_ne_s_evalue_pas(session: SessionSql, client: TestClient) -> None:
    """Même refus qu'à l'enregistrement : évaluer un dossier à trous rendrait
    un niveau que l'enregistrement refuserait ensuite."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    incomplet = {k: v for k, v in REPONSES.items() if k != "gel_avoirs"}
    reponse = _evaluer(client, personne.id, incomplet)
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    # Les mots du formulaire, jamais la clé technique.
    details = reponse.json()["erreur"]["details"]["reponses"]
    assert "gel_avoirs" not in details
    assert "Criblage du registre national des gels" in details


# --- Les menus s'ouvrent vides ---------------
#
# L'écran ne propose plus « Choisir » : une question à laquelle le CGP n'a pas
# répondu n'est pas envoyée, ou part `null`. Le serveur doit l'accepter pour
# une facultative et continuer d'exiger toute obligatoire, au calcul comme au
# figement.


def test_chaque_obligatoire_laissee_vide_bloque_toujours_le_figement(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    obligatoires = [
        q["cle"]
        for q in lcbft.QUESTIONS
        if q["obligatoire"] and q["si"] is None and q["cle"] in REPONSES
    ]
    assert obligatoires
    for cle in obligatoires:
        for vide in (None, ""):
            reponses = {**REPONSES, cle: vide}
            assert _evaluer(client, personne.id, reponses).status_code == 422, cle
            assert _poser(client, personne.id, reponses=reponses).status_code == 422, cle
        sans = {k: v for k, v in REPONSES.items() if k != cle}
        assert _poser(client, personne.id, reponses=sans).status_code == 422, cle
