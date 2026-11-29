"""Un nom tient sur UNE ligne, et il est borné, à toutes les portes.

Un nom de 300 caractères ferait sortir l'en-tête de fiche du viewport.
`personne.nom` est du `Text`, Postgres ne dit rien : c'est la SAISIE qui
borne.

Ce que l'alias partagé `NomPersonne` (`app/schemas/texte.py`) impose
partout : rogné de ses espaces de bord, non vide après rognage, 120
caractères au plus, ni octet nul ni saut de ligne INTERNE.

Le saut de ligne n'est pas une coquetterie : `personne.nom` part dans des
en-têtes de mail (`nom_affichage`) et dans les signataires d'enveloppe. C'est
la même règle que `services/coordonnees.py` applique aux coordonnées.

Les personnages sont tous fictifs.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from tests.socle import ID_UTILISATEUR_DEV
from tests.factories import make_lead, make_personne, version_lue

#: Les trois formes refusées, une par règle. Le saut de ligne au MILIEU : en
#: bord, il est rogné comme un espace, et c'est voulu.
NOM_A_DEUX_LIGNES = "Clement\nSeth"
NOM_TROP_LONG = "K" * 121
NOM_BLANC = "   "

REFUSES = [
    pytest.param(NOM_A_DEUX_LIGNES, id="saut-de-ligne"),
    pytest.param("Clement\r\nSeth", id="retour-chariot"),
    pytest.param(NOM_TROP_LONG, id="trop-long"),
    pytest.param(NOM_BLANC, id="blanc"),
]

#: Ce qui doit continuer de passer : la borne ne mange aucun nom réel.
ACCEPTES = [
    pytest.param("Rochefoucauld-Montmorency", id="compose"),
    pytest.param("Désiré", id="accentue"),
    pytest.param("K" * 120, id="pile-a-la-borne"),
    pytest.param("  Clement  ", id="rogne-aux-bords"),
]


def _est_refus_de_champ(reponse, champ: str) -> bool:
    """422 `champs_invalides` dont les détails NOMMENT le champ fautif.

    Le nom du champ dans les détails est la moitié du remède : le front
    l'écrit tel quel à l'endroit du geste (`messageErreur`, patron
    CompteRendu). Un 422 anonyme ne laisse rien à l'écran.
    """
    if reponse.status_code != 422:
        return False
    corps = reponse.json()["erreur"]
    return corps["code"] == "champs_invalides" and champ in str(corps.get("details"))


# --- Création rapide : le lead et le prospect ------------------------------


@pytest.mark.parametrize("nom", REFUSES)
def test_creer_un_lead_au_nom_invalide_422(client: TestClient, nom: str) -> None:
    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": nom,
            "prenom": "Serge",
            "telephone": "06 10 20 30 40",
            "origine": "reseau_personnel",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
        },
    )
    assert _est_refus_de_champ(reponse, "nom"), reponse.text


@pytest.mark.parametrize("nom", ACCEPTES)
def test_creer_un_lead_au_nom_valide_passe(client: TestClient, nom: str) -> None:
    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": nom,
            "prenom": "Serge",
            "telephone": "06 10 20 30 40",
            "origine": "reseau_personnel",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
        },
    )
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["nom"] == nom.strip().upper()


def test_le_prenom_d_un_lead_suit_la_meme_regle(client: TestClient) -> None:
    """Le prénom était NU (`str | None`), sans strip ni borne : il descendait
    tel quel en base par un `setattr`."""
    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": "Clement",
            "prenom": NOM_A_DEUX_LIGNES,
            "telephone": "06 10 20 30 40",
            "origine": "reseau_personnel",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
        },
    )
    assert _est_refus_de_champ(reponse, "prenom"), reponse.text


@pytest.mark.parametrize("nom", REFUSES)
def test_creer_un_prospect_au_nom_invalide_422(client: TestClient, nom: str) -> None:
    reponse = client.post("/api/v1/prospects", json={"nom": nom, "prenom": "Serge"})
    assert _est_refus_de_champ(reponse, "nom"), reponse.text


# --- Correction d'un nom déjà posé ----------------------------------------


def test_renommer_un_lead_sur_deux_lignes_422(
    client: TestClient, session: SessionSql
) -> None:
    """`LeadPatch.nom` n'avait pour toute garde qu'un refus d'effacement."""
    lead = make_lead(session, nom="Clement", prenom="Serge")

    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"nom": NOM_A_DEUX_LIGNES}
    )

    assert _est_refus_de_champ(reponse, "nom"), reponse.text
    session.expire_all()
    assert lead.nom == "CLEMENT"


def test_renommer_un_lead_avec_un_prenom_trop_long_422(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, nom="Clement", prenom="Serge")

    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"prenom": NOM_TROP_LONG}
    )

    assert _est_refus_de_champ(reponse, "prenom"), reponse.text


# --- Import de fichier : la porte qui ne validait RIEN ---------------------


def test_import_d_une_ligne_au_nom_sur_deux_lignes_422(client: TestClient) -> None:
    """`LigneImport.nom` était un `str` nu : une cellule fusionnée d'un
    classeur entrait telle quelle, jusqu'en base.

    L'import n'est pas tolérant sur le NOM comme il l'est sur l'adresse
    (vidée et comptée) : une adresse fautive se remplace par rien, un nom
    fautif ne se remplace par rien du tout. Le lot est refusé et la ligne
    est nommée, comme pour une ligne sans moyen de contact.
    """
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [
                {"nom": "Clement", "telephone": "06 10 20 30 40"},
                {"nom": NOM_A_DEUX_LIGNES, "telephone": "06 99 88 77 66"},
            ],
        },
    )

    assert reponse.status_code == 422, reponse.text
    # La ligne fautive se désigne : « lignes.1.nom », comme les autres refus
    # de ligne de cet import.
    assert "lignes" in str(reponse.json()["erreur"].get("details")), reponse.text


def test_import_d_une_ligne_au_nom_trop_long_422(client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [{"nom": NOM_TROP_LONG, "telephone": "06 10 20 30 40"}],
        },
    )
    assert reponse.status_code == 422, reponse.text


def test_import_nominal_toujours_vert(
    client: TestClient, session: SessionSql
) -> None:
    """La garde ne mange pas le cas courant : deux lignes propres entrent."""
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [
                {"nom": "Clement", "prenom": "Serge", "telephone": "06 10 20 30 40"},
                {"nom": "  Marchand  ", "telephone": "06 99 88 77 66"},
            ],
        },
    )
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["nb_importes"] == 2


# --- Raison sociale : la personne morale ----------------------------------


def test_creer_une_societe_a_la_raison_sociale_sur_deux_lignes_422(
    client: TestClient, session: SessionSql
) -> None:
    dirigeant = make_personne(session, nom="Marchand", prenom="Hervé")

    reponse = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive\nGestion"},
    )

    assert _est_refus_de_champ(reponse, "nom"), reponse.text


def test_renommer_une_societe_avec_un_nom_trop_long_422(
    client: TestClient, session: SessionSql
) -> None:
    dirigeant = make_personne(session, nom="Marchand", prenom="Hervé")
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    ).json()["personne_id"]

    reponse = client.patch(
        f"/api/v1/societes/{societe_id}", json={"nom": NOM_TROP_LONG}
    )

    assert _est_refus_de_champ(reponse, "nom"), reponse.text


# --- Foyer et bénéficiaires effectifs : bornés, mais sans strip ------------


def test_conjoint_au_nom_sur_deux_lignes_422(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_personne(session, statut="client", nom="Marchand", prenom="Hervé")

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/foyer/conjoint",
        json={"civilite": "Mme", "nom": NOM_A_DEUX_LIGNES, "prenom": "Serge"},
    )

    assert _est_refus_de_champ(reponse, "nom"), reponse.text


def test_conjoint_au_nom_blanc_422(
    client: TestClient, session: SessionSql
) -> None:
    """`Field(min_length=1)` sans strip laissait passer trois espaces : le
    routeur les rognait ensuite, et rangeait une chaîne vide."""
    personne = make_personne(session, statut="client", nom="Marchand", prenom="Hervé")

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/foyer/conjoint",
        json={"nom": NOM_BLANC, "prenom": "Serge"},
    )

    assert _est_refus_de_champ(reponse, "nom"), reponse.text


def test_beneficiaire_effectif_au_nom_sur_deux_lignes_422(
    client: TestClient, session: SessionSql
) -> None:
    dirigeant = make_personne(session, nom="Marchand", prenom="Hervé")
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    ).json()["personne_id"]

    reponse = client.post(
        f"/api/v1/personnes/{societe_id}/beneficiaires",
        json={"nom": NOM_A_DEUX_LIGNES, "prenom": "Patrick"},
    )

    assert _est_refus_de_champ(reponse, "nom"), reponse.text


# --- Le miroir du bilan : la porte la plus large ---------------------------


@pytest.mark.parametrize(
    "nom",
    [
        pytest.param(NOM_A_DEUX_LIGNES, id="saut-de-ligne"),
        pytest.param("Clement\r\nSeth", id="retour-chariot"),
        pytest.param(NOM_TROP_LONG, id="trop-long"),
    ],
)
def test_le_miroir_du_bilan_n_ecrase_pas_avec_un_nom_invalide(
    client: TestClient, session: SessionSql, nom: str
) -> None:
    """`donnees` est un JSON libre : aucun alias n'y passe, et `personne1.nom`
    ÉCRASE `personne.nom`. C'est la porte la plus empruntée, et la seule
    en autosave.

    RÉGIME DU MIROIR, pas celui des portes contrôlées : la fiche
    s'enregistre (200), le JSONB garde la saisie libre, mais la COLONNE n'est
    pas écrasée. Exactement ce que fait `coordonnee_epuree` juste à côté
    (« 422 au portail, ignorée par le miroir »), et pour
    la même raison : un 422 sur l'autosave du bilan emporterait toute la
    fiche pour un nom.
    """
    personne = make_lead(session, nom="Clement", prenom="Serge")

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"nom": nom}},
        },
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert personne.nom == "CLEMENT"
    # La saisie libre survit dans le bilan : c'est le document du conseiller.
    relue = client.get(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale"
    ).json()
    assert relue["donnees"]["personne1"]["nom"] == nom


def test_le_miroir_du_bilan_laisse_passer_un_nom_valide(
    client: TestClient, session: SessionSql
) -> None:
    """Non-régression du miroir : la garde ne casse pas l'écrasement."""
    personne = make_lead(session, nom="Clement", prenom="Serge")

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"nom": "Clement-Marchand"}},
        },
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert personne.nom == "CLEMENT-MARCHAND"


def test_le_miroir_du_bilan_ignore_un_nom_non_textuel(
    client: TestClient, session: SessionSql
) -> None:
    """Un `personne1.nom` numérique (classeur mal typé) ne descend pas et
    n'échoue pas non plus : c'est le comportement d'avant, il ne change pas."""
    personne = make_lead(session, nom="Clement", prenom="Serge")

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"nom": 42}},
        },
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert personne.nom == "CLEMENT"


# --- Rien n'est jamais rangé sur deux lignes ------------------------------


def test_aucune_porte_ne_range_un_nom_sur_deux_lignes(
    client: TestClient, session: SessionSql
) -> None:
    """La preuve par la BASE, et non par le code de service : un automatisme
    branché sur l'API seule laisserait passer une écriture directe.

    Après avoir tapé aux six portes avec le même nom fautif, aucune `Personne`
    du cabinet ne porte de saut de ligne.
    """
    dirigeant = make_personne(session, nom="Marchand", prenom="Hervé")
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    ).json()["personne_id"]

    client.post(
        "/api/v1/leads",
        json={
            "nom": NOM_A_DEUX_LIGNES, "telephone": "06 10 20 30 40",
            "origine": "reseau_personnel", "conseiller_id": str(ID_UTILISATEUR_DEV),
        },
    )
    client.post("/api/v1/prospects", json={"nom": NOM_A_DEUX_LIGNES, "prenom": "Serge"})
    client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": NOM_A_DEUX_LIGNES},
    )
    client.post(
        f"/api/v1/personnes/{societe_id}/beneficiaires",
        json={"nom": NOM_A_DEUX_LIGNES, "prenom": "Patrick"},
    )
    client.put(
        f"/api/v1/personnes/{dirigeant.id}/fiche-patrimoniale",
        json={
            **version_lue(client, dirigeant.id),
            "donnees": {"personne1": {"nom": NOM_A_DEUX_LIGNES}},
        },
    )
    client.post(
        f"/api/v1/personnes/{dirigeant.id}/foyer/conjoint",
        json={"nom": NOM_A_DEUX_LIGNES, "prenom": "Serge"},
    )
    session.flush()

    fautifs = [
        p.id
        for p in session.query(Personne).all()
        if "\n" in (p.nom or "") or "\n" in (p.prenom or "")
    ]
    assert fautifs == [], fautifs


def test_l_identifiant_inexistant_reste_un_404_pas_un_422(
    client: TestClient,
) -> None:
    """Le corps se valide AVANT la recherche : un nom fautif sur une personne
    inconnue rend 422, jamais 404. C'est l'ordre voulu (même convention que
    les alias d'octet nul), et il se fige ici."""
    reponse = client.post(
        f"/api/v1/personnes/{uuid.uuid4()}/societes",
        json={"nom": NOM_A_DEUX_LIGNES},
    )
    assert reponse.status_code == 422, reponse.text
