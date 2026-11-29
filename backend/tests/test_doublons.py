"""Doublons de personnes à l'import et à la saisie.

Noms hors des seeds (FAVRE, TELLIER, LEBON recréé dans un cabinet de test) : un
homonyme semé serait signalé, et le test échouerait pour la mauvaise raison.
"""

import uuid
from datetime import date

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Cabinet
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services.doublons import (
    Candidat,
    cle_nom,
    cle_telephone,
    meme_personne_par_le_nom,
)
from tests.conftest import signer_jeton
from tests.factories import make_cabinet, make_lead, make_utilisateur


def _importer(client: TestClient, lignes: list[dict], **kwargs) -> dict:
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(kwargs.pop("conseiller_id", ID_UTILISATEUR_DEV)),
            "lignes": lignes,
        },
        **kwargs,
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def _personnes_du_lot(session: SessionSql, lot_id: str) -> list[Personne]:
    return list(
        session.execute(
            sa.select(Personne).where(Personne.import_lot_id == uuid.UUID(lot_id))
        ).scalars()
    )


def test_cles_normalisees() -> None:
    assert cle_telephone("06 12 34 56 78") == cle_telephone("+33 6 12 34 56 78")
    assert cle_telephone("06.12.34.56.78") == "612345678"
    # Trop court pour identifier qui que ce soit.
    assert cle_telephone("12") is None
    assert cle_nom("Jean-Pierre") == cle_nom("JEAN PIERRE") == "jeanpierre"
    assert cle_nom("Éric") == cle_nom("eric")


def test_import_ecarte_les_doublons_internes_au_fichier(
    client: TestClient, session: SessionSql
) -> None:
    corps = _importer(
        client,
        [
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 59"},
            # La même ligne, recopiée.
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 59"},
            {"nom": "Tellier", "prenom": "Richard", "email": "r.tellier@exemple.fr"},
            # Même téléphone, autre écriture ; même email, autre casse.
            {"nom": "TELLIER", "prenom": "richard", "telephone": "+33 6 77 77 77 71"},
            {"nom": "Tellier R.", "email": "R.Tellier@Exemple.fr"},
            {"nom": "Inconnu", "telephone": "0677777771"},
        ],
    )
    assert corps["nb_importes"] == 2
    assert [d["rang"] for d in corps["doublons"]] == [1, 3, 4, 5]
    assert corps["doublons"][0]["doublon_de_rang"] == 0
    assert corps["doublons"][0]["criteres_internes"] == ["telephone", "nom"]
    # Rangs (base 0) : le 3 répète le 2 par le nom, le 4 répète son email,
    # le 5 répète le téléphone du 3.
    assert corps["doublons"][1]["doublon_de_rang"] == 2
    assert corps["doublons"][2] | {"correspondances": []} == {
        "rang": 4, "doublon_de_rang": 2, "criteres_internes": ["email"],
        "correspondances": [],
    }
    assert corps["doublons"][3]["doublon_de_rang"] == 3
    personnes = _personnes_du_lot(session, corps["import_lot_id"])
    assert sorted(p.nom for p in personnes) == ["FAVRE", "TELLIER"]
    # Les ids créés, dans l'ordre des lignes CRÉÉES.
    ids = {p.nom: str(p.id) for p in personnes}
    assert corps["lead_ids"] == [ids["FAVRE"], ids["TELLIER"]]


def test_import_ecarte_la_fiche_d_un_confrere_du_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    """Le cas type : le titulaire réimporte le lead d'une
    conseillère du cabinet (même téléphone, même email). Sans la garde, deux
    conseillers appelleraient la même personne."""
    claire = make_utilisateur(
        session, cabinet=session.get(Cabinet, ID_CABINET_DEV), nom="Morel", prenom="Claire"
    )
    existant = make_lead(
        session,
        conseiller_id=claire.id,
        nom="Favre",
        prenom="Emile",
        statut_lead="a_rappeler",
        telephone="06 55 55 55 59",
    )
    corps = _importer(
        client,
        [{"nom": "Favre", "prenom": "Emile", "telephone": "0655555559",
          "email": existant.email.upper()}],
    )
    assert corps["nb_importes"] == 0
    assert corps["lead_ids"] == []
    (doublon,) = corps["doublons"]
    assert doublon["doublon_de_rang"] is None
    assert doublon["correspondances"] == [
        {
            "personne_id": str(existant.id),
            "nom": "FAVRE",
            "prenom": "Emile",
            "statut": "lead",
            "archive": False,
            "conseiller_nom": "Claire MOREL",
            "criteres": ["email", "telephone", "nom"],
        }
    ]


def test_import_compte_les_emails_vides_sur_les_seules_lignes_creees(
    client: TestClient,
) -> None:
    corps = _importer(
        client,
        [
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 59",
             "email": "pas-un-mail"},
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 59",
             "email": "mauvais@"},
        ],
    )
    assert corps["nb_importes"] == 1
    assert corps["nb_emails_ignores"] == 1


def test_verifier_doublons_n_ecrit_rien_et_ignore_les_cles_faibles(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, nom="Favre", prenom="Émîle", telephone="06 55 55 55 59")
    avant = session.execute(sa.select(sa.func.count()).select_from(Personne)).scalar_one()
    reponse = client.post(
        "/api/v1/crm/doublons",
        json={
            "lignes": [
                # Nom et prénom, sans casse ni accents : signalé.
                {"nom": "FAVRE", "prenom": "emile"},
                # Le nom seul ne fait jamais clé (deux MARTIN ne sont pas une
                # personne), ni un numéro trop court.
                {"nom": "Favre", "telephone": "12"},
            ]
        },
    )
    assert reponse.status_code == 200
    (doublon,) = reponse.json()["doublons"]
    assert doublon["rang"] == 0
    assert doublon["correspondances"][0]["criteres"] == ["nom"]
    apres = session.execute(sa.select(sa.func.count()).select_from(Personne)).scalar_one()
    assert apres == avant


def test_doublons_bornes_au_cabinet_vise(
    client: TestClient, session: SessionSql
) -> None:
    """Chez un cabinet voisin, la même personne est une autre relation
    client : la vérification et l'import se bornent au cabinet visé."""
    voisin = make_cabinet(session)
    make_lead(session, nom="Favre", prenom="Emile", telephone="06 55 55 55 59")
    ligne = {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 59"}
    assert len(client.post("/api/v1/crm/doublons", json={"lignes": [ligne]}).json()["doublons"]) == 1
    assert client.post(
        "/api/v1/crm/doublons",
        json={"lignes": [ligne], "cabinet_id": str(voisin.id)},
    ).json()["doublons"] == []


def test_verifier_doublons_refuse_l_octet_nul(client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/crm/doublons", json={"lignes": [{"email": "a\u0000@b.fr"}]}
    )
    assert reponse.status_code == 422


def test_verifier_doublons_borne_au_perimetre(
    client: TestClient, session: SessionSql
) -> None:
    """Un conseiller borné à son portefeuille ne voit pas la fiche de son
    confrère : elle ne se révèle pas non plus comme doublon."""
    cabinet = make_cabinet(session)
    daniel = make_utilisateur(session, cabinet=cabinet, nom="Lebon", prenom="Daniel")
    confrere = make_utilisateur(session, cabinet=cabinet)
    make_lead(
        session,
        cabinet_id=cabinet.id,
        conseiller_id=confrere.id,
        nom="Favre",
        prenom="Emile",
        telephone="06 55 55 55 59",
    )
    entetes = {"Authorization": f"Bearer {signer_jeton(sub=daniel.id)}"}
    reponse = client.post(
        "/api/v1/crm/doublons",
        json={"lignes": [{"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 59"}]},
        headers=entetes,
    )
    assert reponse.status_code == 200
    assert reponse.json()["doublons"] == []


# --- Le nom comparé par la règle du socle ----------------------------------


@pytest.mark.parametrize(
    ("a", "b", "attendu"),
    [
        # Un prénom composé et sa tête (règle du socle).
        (Candidat("Vasseur", "Marie"), Candidat("VASSEUR", "Marie-Charlotte"), True),
        (Candidat("Vasseur", "Charlotte"), Candidat("Vasseur", "Marie-Charlotte"), False),
        # Le nom écrit avec sa mention marital reste le nom d'usage.
        (Candidat("Doucet", "Denis"), Candidat("Guillot epse Doucet", "Denis"), True),
        # La particule fait partie du nom.
        (Candidat("Gabelli", "Mario"), Candidat("De Gabelli", "Mario"), False),
        # Deux homonymes nés à des dates différentes : deux personnes.
        (
            Candidat("Favre", "Emile", date_naissance=date(1939, 2, 14)),
            Candidat("Favre", "Emile", date_naissance=date(1950, 1, 1)),
            False,
        ),
        (
            Candidat("Favre", "Emile", date_naissance=date(1939, 2, 14)),
            Candidat("Favre", "Emile"),
            True,
        ),
        (
            Candidat("Favre", "Emile", email="e.favre@exemple.fr"),
            Candidat("Favre", "Emile", email="autre@exemple.fr"),
            False,
        ),
        # Le nom seul ne fait jamais clé.
        (Candidat("Favre"), Candidat("Favre"), False),
    ],
)
def test_meme_personne_par_le_nom(a: Candidat, b: Candidat, attendu: bool) -> None:
    assert meme_personne_par_le_nom(a, b) is attendu


def test_deux_homonymes_nes_a_des_dates_differentes_entrent_tous_deux(
    client: TestClient,
) -> None:
    """Le défaut gardé : le second serait déclaré doublon du premier et
    retiré de l'import sans que personne ne le voie."""
    corps = _importer(
        client,
        [
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 51",
             "date_naissance": "1939-02-14"},
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 52",
             "date_naissance": "1950-01-01"},
            {"nom": "Favre", "prenom": "Emile", "telephone": "06 55 55 55 53",
             "date_naissance": "1939-02-14"},
        ],
    )

    assert corps["nb_importes"] == 2
    assert [(d["rang"], d["doublon_de_rang"]) for d in corps["doublons"]] == [(2, 0)]


def test_l_apercu_separe_deux_homonymes_nes_a_des_dates_differentes(
    client: TestClient, session: SessionSql
) -> None:
    """L'aperçu reçoit la date comme l'import : sinon il signalerait le
    second homonyme, et l'écran le retirerait d'un lot que l'import aurait
    pourtant accepté."""
    fiche = make_lead(session, nom="Favre", prenom="Emile", telephone="06 55 55 55 41")
    fiche.date_naissance = date(1939, 2, 14)
    session.flush()

    reponse = client.post(
        "/api/v1/crm/doublons",
        json={
            "lignes": [
                {"nom": "Favre", "prenom": "Emile", "date_naissance": "1950-01-01"},
                {"nom": "Favre", "prenom": "Emile", "date_naissance": "1961-06-30"},
            ]
        },
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["doublons"] == []

    reponse = client.post(
        "/api/v1/crm/doublons",
        json={
            "lignes": [
                {"nom": "Favre", "prenom": "Emile", "date_naissance": "1939-02-14"},
                {"nom": "Favre", "prenom": "Emile", "date_naissance": "1939-02-14"},
            ]
        },
    )
    doublons = reponse.json()["doublons"]
    assert [d["rang"] for d in doublons] == [0, 1]
    assert [c["personne_id"] for c in doublons[0]["correspondances"]] == [str(fiche.id)]
    assert doublons[1]["doublon_de_rang"] == 0


def test_la_fiche_au_nom_marital_et_au_prenom_compose_est_trouvee(
    client: TestClient, session: SessionSql
) -> None:
    """La présélection SQL ne s'arrête plus à l'égalité du nom plié :
    « Doucet » doit trouver « Guillot epse Doucet », et « Marie » la fiche
    « Marie-Charlotte »."""
    existante = make_lead(session, nom="Guillot epse Doucet", prenom="Marie-Charlotte")
    make_lead(session, nom="De Doucet", prenom="Marie", telephone="06 10 20 30 49")

    reponse = client.post(
        "/api/v1/crm/doublons", json={"lignes": [{"nom": "DOUCET", "prenom": "marie"}]}
    )

    (doublon,) = reponse.json()["doublons"]
    assert [c["personne_id"] for c in doublon["correspondances"]] == [str(existante.id)]
    assert doublon["correspondances"][0]["criteres"] == ["nom"]


def test_saint_abrege_trouve_saint_en_toutes_lettres(
    client: TestClient, session: SessionSql
) -> None:
    """« St » se soude en « stweiss », que le nom plié « saintweiss » ne
    contient pas : la présélection cherche aussi les mots bruts."""
    existante = make_lead(session, nom="saint-vasseur", prenom="Pierre")

    reponse = client.post(
        "/api/v1/crm/doublons", json={"lignes": [{"nom": "st vasseur", "prenom": "Pierre"}]}
    )

    (doublon,) = reponse.json()["doublons"]
    assert [c["personne_id"] for c in doublon["correspondances"]] == [str(existante.id)]
