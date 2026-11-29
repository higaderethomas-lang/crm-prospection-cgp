"""Les noms joints servis par l'API suivent le formateur du front.

Le front affiche « Prénom NOM » (`frontend/src/lib/noms.ts`) : chaque partie
du prénom séparée par une espace, un tiret ou une apostrophe prend sa
majuscule initiale, le reste en minuscules. Mais il reçoit déjà joints
`conseiller_nom`, `auteur_nom` et les mails automatiques, sans pouvoir y
retrouver la frontière prénom/nom : « MARIE DUPONT » resterait dans la
colonne Conseiller. Le back compose donc la même forme, SQL et Python. Le
stockage des utilisateurs reste verbatim (celui des personnes physiques est
formé, `test_format_noms.py`).

Les personnages sont tous fictifs.
"""


import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services.mails_rdv import bonjour_prenom, nom_complet
from app.services.noms import prenom_affiche
from app.services.personnes import nom_affichage, nom_affichage_py
from tests.factories import make_lead, make_utilisateur

#: Mêmes cas que `frontend/src/test/noms.test.ts` (prénom saisi, attendu).
CAS = [
    pytest.param("ROGER", "Roger", id="tout-en-capitales"),
    pytest.param("roger", "Roger", id="tout-en-minuscules"),
    pytest.param("jean-pierre", "Jean-Pierre", id="tiret"),
    pytest.param("MARIE CLAIRE", "Marie Claire", id="espace"),
    pytest.param("d'arc", "D'Arc", id="apostrophe-separateur-tr37"),
    pytest.param("d’arc", "D’Arc", id="apostrophe-typographique-tr37"),
    pytest.param("  marie    claire ", "Marie Claire", id="espaces-multiples-tr37"),
    pytest.param("élodie", "Élodie", id="accent-initial"),
    pytest.param("  serge  ", "Serge", id="rogne"),
    pytest.param("\troger\n", "Roger", id="rogne-tout-blanc"),
    pytest.param("", "", id="vide"),
]


@pytest.mark.parametrize(("saisi", "attendu"), CAS)
def test_prenom_affiche_python(saisi: str, attendu: str) -> None:
    assert prenom_affiche(saisi) == attendu


@pytest.mark.parametrize(("saisi", "attendu"), CAS)
def test_prenom_affiche_sql_egal_au_python(
    session: SessionSql, saisi: str, attendu: str
) -> None:
    """La forme SQL (colonnes jointes, tri compris) rend exactement la forme
    Python : deux écritures d'une même règle ne doivent pas diverger."""
    rendu = session.scalar(
        sa.select(nom_affichage(sa.literal(saisi, sa.Text), sa.literal("dumas", sa.Text)))
    )
    assert rendu == f"{attendu} DUMAS"


def test_nom_affichage_sql_prenom_nul_reste_nul(session: SessionSql) -> None:
    """Comportement inchangé sur le nul : la chaîne jointe vaut NULL, et le
    front rend son repli habituel."""
    rendu = session.scalar(
        sa.select(nom_affichage(sa.null().cast(sa.Text), sa.literal("dumas", sa.Text)))
    )
    assert rendu is None


def test_nom_affichage_py() -> None:
    assert nom_affichage_py("ROGER", "dumas") == "Roger DUMAS"
    assert nom_affichage_py(None, "dumas") == "DUMAS"
    assert nom_affichage_py("serge", None) == "Serge"


def test_conseiller_nom_de_la_liste_des_leads(
    session: SessionSql, client: TestClient
) -> None:
    """Le défaut constaté : un prénom saisi en capitales ressortait tel quel
    dans la colonne Conseiller."""
    conseiller = make_utilisateur(session, prenom="ROGER", nom="dumas")
    lead = make_lead(session, conseiller_id=conseiller.id, nom="Clement", prenom="Serge")

    reponse = client.get("/api/v1/leads", params={"par_page": 200})
    assert reponse.status_code == 200, reponse.text
    element = next(e for e in reponse.json()["elements"] if e["id"] == str(lead.id))
    assert element["conseiller_nom"] == "Roger DUMAS"
    # Le stockage d'un utilisateur reste verbatim.
    session.refresh(conseiller)
    assert conseiller.prenom == "ROGER"


def test_salutations_et_noms_des_mails() -> None:
    """Les mails automatiques partent chez le client : « Bonjour JACQUES, »
    était la forme la plus visible du défaut."""
    assert bonjour_prenom("SERGE") == "Bonjour Serge,"
    assert bonjour_prenom(None) == "Bonjour,"
    assert nom_complet("roger", "dumas") == "Roger DUMAS"
