"""`profil.objectifs` se lit AU BILAN, jamais sur `personne.objectifs`.

Défaut constaté : la colonne `personne.objectifs` n'était écrite par AUCUN écran,
seulement par les seeds. Le référentiel que le conseiller remplit vraiment est
l'onglet Objectifs du bilan (`fiche_patrimoniale.donnees.objectifs`). Un
conseiller cochait un objectif dans le bilan et la carte client continuait
d'afficher le vide, ou la valeur d'un seed.

Ce que ces tests figent : la liste servie sur les prospects, le kanban et les
clients est celle du bilan, elle MONTE quand on coche et elle DESCEND quand on
décoche, et elle vaut pour les deux membres d'un foyer (les objectifs sont une
clé commune).
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import (
    make_fiche_patrimoniale,
    make_foyer,
    make_personne,
    make_prospect_avec_opportunite,
    version_lue,
)


def _enregistrer_objectifs(
    client: TestClient, personne_id: uuid.UUID, objectifs: list[str]
) -> None:
    """L'onglet Objectifs du bilan, tel que l'écran l'enregistre : le document
    complet, avec le jeton de version du verrou optimiste."""
    reponse = client.put(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne_id),
            "donnees": {"objectifs": objectifs, "objectifsPrecisions": ""},
        },
    )
    assert reponse.status_code == 200, reponse.text


def _profil_prospect(client: TestClient, personne_id: uuid.UUID) -> dict:
    elements = client.get("/api/v1/prospects").json()["elements"]
    return next(e["profil"] for e in elements if e["id"] == str(personne_id))


def test_objectif_coche_au_bilan_se_lit_dans_le_profil(
    client: TestClient, session: SessionSql
) -> None:
    """Le geste vécu : le conseiller coche « Préparer la retraite » dans le
    bilan, le wizard doit le voir sans que personne ne ressaisisse rien."""
    personne, _ = make_prospect_avec_opportunite(session)

    _enregistrer_objectifs(client, personne.id, ["Préparer la retraite"])

    assert _profil_prospect(client, personne.id)["objectifs"] == [
        "Préparer la retraite"
    ]


def test_objectif_decoche_sort_du_profil(
    client: TestClient, session: SessionSql
) -> None:
    """Le piège d'une liste de cases à cocher : décocher doit RETIRER.

    Un miroir « qui pose sans jamais écraser » (la doctrine des
    coordonnées) ferait ici une liste qui ne fait que grandir : l'objectif abandonné
    resterait affiché sur la carte client pour toujours."""
    personne, _ = make_prospect_avec_opportunite(session)
    _enregistrer_objectifs(
        client, personne.id, ["Préparer la retraite", "Réduire la fiscalité"]
    )

    _enregistrer_objectifs(client, personne.id, ["Réduire la fiscalité"])

    assert _profil_prospect(client, personne.id)["objectifs"] == [
        "Réduire la fiscalité"
    ]


def test_bilan_vide_ne_ressuscite_pas_la_colonne(
    client: TestClient, session: SessionSql
) -> None:
    """La colonne est un VESTIGE : elle a une valeur en base sur toute personne
    posée par un seed, et elle ne doit plus rien dire. Sinon un objectif retiré
    du bilan réapparaîtrait par en dessous."""
    personne, _ = make_prospect_avec_opportunite(session)
    personne.objectifs = ["Transmettre le patrimoine"]
    session.flush()

    assert _profil_prospect(client, personne.id)["objectifs"] == []


def test_objectifs_du_foyer_se_lisent_sur_les_deux_membres(
    client: TestClient, session: SessionSql
) -> None:
    """Les objectifs sont une clé commune du foyer : le bilan rempli
    par l'un est le bilan des deux. C'est ce cas qu'aucun miroir sur une
    colonne par personne ne sait tenir, la composition d'un foyer changeant
    sans qu'aucun bilan ne soit réécrit."""
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    make_foyer(session, geraldine, pierre)
    _enregistrer_objectifs(client, geraldine.id, ["Transmettre le patrimoine"])

    profil_pierre = client.get(
        f"/api/v1/personnes/{pierre.id}/fiche-patrimoniale"
    ).json()
    assert profil_pierre["donnees"]["objectifs"] == ["Transmettre le patrimoine"]
    # Et la même liste doit ressortir du profil servi sur la LISTE, celle que
    # lit la carte client du wizard.
    elements = client.get("/api/v1/prospects").json()["elements"]
    par_id = {e["id"]: e["profil"]["objectifs"] for e in elements}
    assert par_id[str(geraldine.id)] == ["Transmettre le patrimoine"]
    assert par_id[str(pierre.id)] == ["Transmettre le patrimoine"]


def test_choix_de_bilan_en_attente_laisse_chacun_sur_le_sien(
    client: TestClient, session: SessionSql
) -> None:
    """Deux bilans remplis et aucun arbitrage rendu, chacun
    garde sa propre ligne tant que le conseiller n'a pas tranché.

    C'est le seul cas où la résolution n'est PAS symétrique, donc le seul que
    la lecture par lot (une résolution par foyer, pas par personne) pourrait
    manquer. Il vaut son test : sinon les deux membres se verraient attribuer
    les objectifs du premier, ce qui est exactement le mélange que le « choix
    requis » existe pour empêcher."""
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    make_fiche_patrimoniale(session, geraldine, {"objectifs": ["Préparer la retraite"]})
    make_fiche_patrimoniale(session, pierre, {"objectifs": ["Réduire la fiscalité"]})
    make_foyer(session, geraldine, pierre)

    elements = client.get("/api/v1/prospects").json()["elements"]
    par_id = {e["id"]: e["profil"]["objectifs"] for e in elements}
    assert par_id[str(geraldine.id)] == ["Préparer la retraite"]
    assert par_id[str(pierre.id)] == ["Réduire la fiscalité"]

