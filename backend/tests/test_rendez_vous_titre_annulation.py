"""Renommer et annuler un rendez-vous depuis la fiche.

Le PATCH ne touchait autrefois que `commentaire`. Deux gestes
manquaient : donner un nom au rendez-vous (le nom affiché venait toujours de
l'enum `type`, jamais d'une saisie), et annuler un rendez-vous hors pipe
planifié par erreur ou finalement décommandé. Annuler pose le statut
`annule` déjà existant (posé jusqu'ici uniquement par la reprise d'un
prospect en pause), aucune suppression
physique - et ce geste reste réservé aux rendez-vous hors pipe (`appel`,
`autre`) : les types d'étape restent le témoin du parcours du pipe.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from tests.factories import make_prospect_avec_opportunite
from tests.test_prospects import DEMAIN


def _rdv(session: SessionSql, type_: str, **kwargs) -> RendezVous:
    _, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type=type_,
        date_prevue=DEMAIN,
        statut=kwargs.pop("statut", "planifie"),
        **kwargs,
    )
    session.add(rdv)
    session.flush()
    return rdv


def test_donner_un_titre_a_un_rendez_vous_hors_pipe(
    session: SessionSql, client: TestClient
) -> None:
    rdv = _rdv(session, "autre")

    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"titre": "  Point téléphonique  "},
    )

    assert reponse.status_code == 200
    assert reponse.json()["titre"] == "Point téléphonique"
    session.expire_all()
    assert rdv.titre == "Point téléphonique"


def test_donner_un_titre_a_un_rendez_vous_du_pipe(
    session: SessionSql, client: TestClient
) -> None:
    """Le titre n'est pas réservé au hors pipe : un rendez-vous d'étape peut
    aussi porter un nom plus parlant que son type."""
    rdv = _rdv(session, "bilan_patrimonial", statut="honore")

    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"titre": "Bilan avec les deux conjoints"},
    )

    assert reponse.status_code == 200
    assert reponse.json()["titre"] == "Bilan avec les deux conjoints"


def test_effacer_le_titre_d_un_rendez_vous(
    session: SessionSql, client: TestClient
) -> None:
    rdv = _rdv(session, "autre", titre="À effacer")

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"titre": None})

    assert reponse.status_code == 200
    assert reponse.json()["titre"] is None
    session.expire_all()
    assert rdv.titre is None


def test_corps_vide_ne_touche_pas_au_titre(
    session: SessionSql, client: TestClient
) -> None:
    rdv = _rdv(session, "autre", titre="Intact")

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={})

    assert reponse.status_code == 200
    assert reponse.json()["titre"] == "Intact"
    session.expire_all()
    assert rdv.titre == "Intact"


def test_un_titre_trop_long_est_refuse(
    session: SessionSql, client: TestClient
) -> None:
    rdv = _rdv(session, "autre")

    assert client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"titre": "x" * 120},
    ).status_code == 200
    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}", json={"titre": "x" * 121},
    )

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_annuler_un_rendez_vous_hors_pipe(
    session: SessionSql, client: TestClient
) -> None:
    rdv = _rdv(session, "autre")

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"statut": "annule"})

    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "annule"
    session.expire_all()
    assert rdv.statut == "annule"


def test_annuler_un_rendez_vous_du_pipe_refuse(
    session: SessionSql, client: TestClient
) -> None:
    """Un rendez-vous d'étape reste le témoin du parcours du pipe : il ne
    s'annule pas à la main depuis la fiche (report/lapin/avancée s'en
    chargent)."""
    rdv = _rdv(session, "bilan_patrimonial", statut="honore")

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"statut": "annule"})

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "type_non_annulable"
    session.expire_all()
    assert rdv.statut == "honore"


def test_annuler_un_rendez_vous_deja_honore_reste_permis_hors_pipe(
    session: SessionSql, client: TestClient
) -> None:
    """Le geste est une correction manuelle, pas une machine à états stricte :
    un hors-pipe marqué honoré par erreur (date passée) reste annulable."""
    rdv = _rdv(session, "appel", statut="honore")

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"statut": "annule"})

    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "annule"


def test_un_statut_autre_qu_annule_est_refuse_par_le_schema(
    session: SessionSql, client: TestClient
) -> None:
    """Ce PATCH n'est pas la voie du cycle de vie du pipe (report, lapin,
    avancée) : seul `annule` est un statut posable à la main depuis ce
    point d'entrée, le schéma refuse le reste avant même de regarder le
    type du rendez-vous."""
    rdv = _rdv(session, "autre")

    reponse = client.patch(f"/api/v1/rendez-vous/{rdv.id}", json={"statut": "honore"})

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_titre_commentaire_et_annulation_dans_la_meme_requete(
    session: SessionSql, client: TestClient
) -> None:
    """La route accepte les trois champs combinables dans une seule
    requête : ce n'est pas trois PATCH, un seul suffit."""
    rdv = _rdv(session, "autre")

    reponse = client.patch(
        f"/api/v1/rendez-vous/{rdv.id}",
        json={
            "titre": "Rendez-vous décommandé",
            "commentaire": "Le client a annulé la veille.",
            "statut": "annule",
        },
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["titre"] == "Rendez-vous décommandé"
    assert corps["commentaire"] == "Le client a annulé la veille."
    assert corps["statut"] == "annule"
