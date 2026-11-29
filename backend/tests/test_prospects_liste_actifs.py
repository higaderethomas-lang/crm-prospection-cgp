"""La vue par défaut de l'onglet Prospects ne montre que ce qui est vivant.

Un prospect perdu ou en pause n'apparaît pas dans le tableau des
prospects : il n'apparaît que si l'on clique sur le filtre Perdus ou En
pause.

Le filtre est SERVEUR et non un tri à l'écran : filtrer les cinquante lignes
d'une page ferait disparaître les résultats des pages suivantes sans que rien
ne le dise, et mentirait sur le total (règle de `app/pagination.py`).

Les fiches hors pipe sont exclues d'office de la vue, comme les perdus. La
vue par défaut ne montre donc QUE ce qui est `en_cours`, et « hors pipe »
a son filtre, comme les perdus et les mis en pause. La personne sans
opportunité n'est pas sortie du pipe, mais le conseiller ne la travaille
pas non plus, et une liste qui mélange les deux ne dit plus sur quoi il
reste à travailler.

Une personne sans opportunité n'est pas pour autant une perdue. Elle a son
filtre à elle, et `perdus=true` ne la rend pas.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_personne, make_prospect_avec_opportunite
import pytest

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")


def _noms(client: TestClient, requete: str) -> set[str]:
    return {e["nom"] for e in client.get(requete).json()["elements"]}


def test_actifs_ecarte_les_perdus(session: SessionSql, client: TestClient) -> None:
    make_prospect_avec_opportunite(session, nom="Lambert")
    make_prospect_avec_opportunite(
        session, nom="Perdu", statut_opportunite="perdue"
    )

    assert _noms(client, "/api/v1/prospects?actifs=true") == {"LAMBERT"}


def test_actifs_ecarte_les_mis_en_pause(
    session: SessionSql, client: TestClient
) -> None:
    make_prospect_avec_opportunite(session, nom="Lambert")
    make_prospect_avec_opportunite(
        session, nom="Pause", statut_opportunite="en_pause"
    )

    assert _noms(client, "/api/v1/prospects?actifs=true") == {"LAMBERT"}


def test_actifs_ecarte_la_personne_hors_pipe(
    session: SessionSql, client: TestClient
) -> None:
    """Le conjoint créé depuis un foyer n'a aucune opportunité : il quitte la
    vue par défaut comme un perdu. Il se retrouve par son
    filtre, ou par une recherche sur son nom."""
    make_personne(session, nom="Conjointe", prenom="Serge", statut="prospect")
    make_prospect_avec_opportunite(session, nom="Lambert")

    assert _noms(client, "/api/v1/prospects?actifs=true") == {"LAMBERT"}


def test_hors_pipe_ne_rend_que_les_personnes_sans_opportunite(
    session: SessionSql, client: TestClient
) -> None:
    """Le filtre neuf, jumeau de `perdus` et `en_pause` : il lit la MÊME
    expression que la liste sert, il ne peut donc pas diverger d'elle."""
    make_personne(session, nom="Conjointe", prenom="Serge", statut="prospect")
    make_prospect_avec_opportunite(session, nom="Lambert")
    make_prospect_avec_opportunite(
        session, nom="Perdu", statut_opportunite="perdue"
    )
    make_prospect_avec_opportunite(
        session, nom="Pause", statut_opportunite="en_pause"
    )

    assert _noms(client, "/api/v1/prospects?hors_pipe=true") == {"CONJOINTE"}


def test_une_personne_hors_pipe_n_est_pas_une_perdue(
    session: SessionSql, client: TestClient
) -> None:
    """Les deux populations sont disjointes.
    Le filtre des perdus ne rend pas celui qui n'est jamais entré."""
    make_personne(session, nom="Conjointe", prenom="Serge", statut="prospect")

    assert _noms(client, "/api/v1/prospects?perdus=true") == set()


def test_hors_pipe_et_actifs_ensemble_ne_rendent_rien(
    session: SessionSql, client: TestClient
) -> None:
    """Deux filtres qui se contredisent ne se départagent pas en silence,
    même règle que `actifs` et `perdus`."""
    make_personne(session, nom="Conjointe", prenom="Serge", statut="prospect")

    assert _noms(client, "/api/v1/prospects?actifs=true&hors_pipe=true") == set()


def test_le_total_suit_le_filtre_hors_pipe(
    session: SessionSql, client: TestClient
) -> None:
    make_personne(session, nom="Conjointe", prenom="Serge", statut="prospect")
    make_prospect_avec_opportunite(session, nom="Lambert")

    assert client.get("/api/v1/prospects?hors_pipe=true").json()["total"] == 1


def test_le_total_suit_le_filtre(session: SessionSql, client: TestClient) -> None:
    """Le compteur de la pagination décrit ce que le filtre sert, sinon la
    page 2 promise n'existe pas."""
    make_prospect_avec_opportunite(session, nom="Lambert")
    make_prospect_avec_opportunite(
        session, nom="Perdu", statut_opportunite="perdue"
    )

    assert client.get("/api/v1/prospects?actifs=true").json()["total"] == 1


def test_sans_le_parametre_la_liste_ne_change_pas(
    session: SessionSql, client: TestClient
) -> None:
    """La liste sert toujours TOUTE la population par défaut : le filtre est une
    vue de l'écran Prospects, pas une nouvelle règle de l'API. Les autres
    lecteurs (badge, exports, tests existants) ne bougent pas."""
    make_prospect_avec_opportunite(session, nom="Lambert")
    make_prospect_avec_opportunite(
        session, nom="Perdu", statut_opportunite="perdue"
    )
    make_prospect_avec_opportunite(
        session, nom="Pause", statut_opportunite="en_pause"
    )
    make_personne(session, nom="Conjointe", prenom="Serge", statut="prospect")

    assert _noms(client, "/api/v1/prospects") == {
        "LAMBERT", "PERDU", "PAUSE", "CONJOINTE",
    }


def test_actifs_et_perdus_ensemble_ne_rendent_rien(
    session: SessionSql, client: TestClient
) -> None:
    """Les deux filtres se contredisent ; la liste ne doit pas en choisir un
    en silence. Le front n'envoie jamais les deux, mais l'API ne peut pas le
    supposer."""
    make_prospect_avec_opportunite(
        session, nom="Perdu", statut_opportunite="perdue"
    )

    assert _noms(client, "/api/v1/prospects?actifs=true&perdus=true") == set()
