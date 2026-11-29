"""La levée de doute d'un gel laisse une trace consultable.

Le responsable conformité lève une correspondance avec son motif ; la fenêtre
se fermait, la ligne « LCB-FT client » quittait la fiche (le contrôle n'étant
plus dû) et le journal de la personne ne portait rien. La décision - qui,
quand, pourquoi - n'était lisible que par `GET /personnes/{id}/criblage`, une
route qu'aucun écran de fiche n'appelle hors du contrôle.

Deux surfaces la portent désormais : le journal (type `criblage`) et
l'état LCB-FT de la personne (`correspondances`), qui alimente la
section LCB-FT client de la fiche.
"""

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import CriblageCorrespondance
from app.services import criblage
from app.services.horloge import aujourdhui_paris
from tests.factories import make_personne


def _armer(session: SessionSql) -> None:
    criblage.remplacer_le_registre(
        session,
        {
            "Publications": {
                "DatePublication": aujourdhui_paris().isoformat(),
                "PublicationDetail": [
                    {
                        "IdRegistre": 7311,
                        "Nature": "Personne physique",
                        "Nom": "ZELLER",
                        "RegistreDetail": [
                            {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Martin"}]},
                        ],
                    }
                ],
            }
        },
    )


def _correspondance_posee(session: SessionSql, client: TestClient):
    _armer(session)
    personne = make_personne(session, nom="Zeller", prenom="Martin")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()
    return personne, ligne


def _statuer(client: TestClient, ligne, statut: str, motif: str) -> dict:
    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": statut, "motif": motif},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_la_levee_entre_au_journal_avec_son_auteur_et_son_motif(
    session: SessionSql, client: TestClient
) -> None:
    personne, ligne = _correspondance_posee(session, client)
    statuee = _statuer(client, ligne, "levee", "Homonyme, date de naissance différente")

    journal = client.get(f"/api/v1/personnes/{personne.id}/journal").json()

    entrees = [e for e in journal["elements"] if e["type"] == "criblage"]
    assert len(entrees) == 1
    assert entrees[0]["libelle"] == (
        "Gel levé (ZELLER) : Homonyme, date de naissance différente"
    )
    assert entrees[0]["auteur"] == statuee["statue_par_nom"]
    assert entrees[0]["date"] == statuee["statue_le"]


def test_une_correspondance_retenue_se_dit_retenue(
    session: SessionSql, client: TestClient
) -> None:
    personne, ligne = _correspondance_posee(session, client)
    _statuer(client, ligne, "retenue", "Même date de naissance au registre")

    journal = client.get(f"/api/v1/personnes/{personne.id}/journal").json()

    (entree,) = [e for e in journal["elements"] if e["type"] == "criblage"]
    assert entree["libelle"] == "Gel retenu (ZELLER) : Même date de naissance au registre"


def test_une_correspondance_encore_a_lever_n_est_pas_une_decision(
    session: SessionSql, client: TestClient
) -> None:
    """Le journal raconte des gestes humains : une correspondance trouvée
    par le cron et pas encore statuée n'y entre pas."""
    personne, _ = _correspondance_posee(session, client)

    journal = client.get(f"/api/v1/personnes/{personne.id}/journal").json()

    assert [e for e in journal["elements"] if e["type"] == "criblage"] == []


def test_l_etat_lcbft_porte_la_decision_meme_quand_le_controle_n_est_plus_du(
    session: SessionSql, client: TestClient
) -> None:
    """La fiche lit l'état LCB-FT : c'est lui qui doit porter la
    décision, sans recribler la personne à chaque ouverture de fiche."""
    personne, ligne = _correspondance_posee(session, client)
    avant = client.get(f"/api/v1/personnes/{personne.id}/lcbft").json()
    assert [c["statut"] for c in avant["correspondances"]] == ["a_lever"]

    statuee = _statuer(client, ligne, "levee", "Homonyme, dates disjointes")
    apres = client.get(f"/api/v1/personnes/{personne.id}/lcbft").json()

    (lue,) = apres["correspondances"]
    assert lue["statut"] == "levee"
    assert lue["motif"] == "Homonyme, dates disjointes"
    assert lue["statue_par_nom"] == statuee["statue_par_nom"]
    assert lue["statue_le"] == statuee["statue_le"]


def test_sans_correspondance_l_etat_lcbft_n_en_porte_aucune(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Tessier", prenom="Jacques")

    corps = client.get(f"/api/v1/personnes/{personne.id}/lcbft").json()

    assert corps["correspondances"] == []
