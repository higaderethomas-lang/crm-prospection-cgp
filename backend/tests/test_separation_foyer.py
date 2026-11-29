"""Séparer le foyer rend deux bilans complets.

Chacun voit le bien commun en entier : chacun repart avec ses éléments et
les éléments communs EN ENTIER ; ceux de l'autre ne suivent pas. Le double
compte des communs dans la Base client est assumé.

Personnages du roster fictif fermé : Jules Gauthier et Martine Sauvage.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Personne
from app.services.separation_foyer import bilan_separe, conjoint_a_jour
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

JULES = uuid.UUID("00000000-0000-4000-8000-00000000a001")
MARTINE = uuid.UUID("00000000-0000-4000-8000-00000000a002")
# Jules porte le bilan : il est en tête, les positions se lisent contre lui.
PORTEUR_EN_TETE = (JULES, MARTINE)


def _membre(identifiant: uuid.UUID) -> str:
    return f"personne:{identifiant}"


# --- bilan_separe, service pur ---------------------------------------------


def test_chacun_garde_ses_biens_et_les_communs_en_entier() -> None:
    donnees = {
        "biensImmobiliers": [
            {"description": "Studio de Jules", "valeur": "150000", "attribution": _membre(JULES)},
            {"description": "Maison", "valeur": "600000", "attribution": "Commun"},
        ],
        "placementsFinanciers": [
            {"libelle": "PEA de Jules", "encours": "30000", "attribution": "personne1"},
        ],
    }

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)

    assert [b["description"] for b in pour_joel["biensImmobiliers"]] == [
        "Studio de Jules", "Maison",
    ]
    assert pour_joel["biensImmobiliers"][1]["valeur"] == "600000"
    assert pour_joel["biensImmobiliers"][1]["attribution"] == "Commun"
    assert [p["libelle"] for p in pour_joel["placementsFinanciers"]] == ["PEA de Jules"]


def test_le_bien_de_l_autre_ne_suit_pas() -> None:
    donnees = {
        "biensImmobiliers": [
            {"description": "Studio de Jules", "attribution": _membre(JULES)},
            {"description": "Atelier de Martine", "attribution": _membre(MARTINE)},
        ],
        # Position héritée : `personne2` est Martine, lue contre le porteur.
        "placementsFinanciers": [{"libelle": "Livret de Martine", "attribution": "personne2"}],
        "revenus": [
            {"id": "r1", "titulaire": "personne1", "libelle": "Salaire de Jules"},
            {"id": "r2", "titulaire": "personne2", "libelle": "Salaire de Martine"},
            {"id": "r3", "titulaire": "foyer", "libelle": "Loyers du foyer"},
        ],
    }

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)
    pour_muriel = bilan_separe(donnees, MARTINE, JULES, PORTEUR_EN_TETE)

    assert [b["description"] for b in pour_joel["biensImmobiliers"]] == ["Studio de Jules"]
    assert pour_joel["placementsFinanciers"] == []
    assert [r["id"] for r in pour_joel["revenus"]] == ["r1", "r3"]
    assert [b["description"] for b in pour_muriel["biensImmobiliers"]] == ["Atelier de Martine"]
    assert [r["id"] for r in pour_muriel["revenus"]] == ["r2", "r3"]


def test_le_bien_a_parts_reste_entier_des_deux_cotes() -> None:
    bien = {
        "description": "Immeuble",
        "valeur": "900000",
        "attribution": _membre(MARTINE),
        "detenteurs": [
            {"nom": "Jules", "part": "70", "ref": _membre(JULES)},
            {"nom": "Martine", "part": "30", "ref": _membre(MARTINE)},
        ],
    }
    donnees = {"biensImmobiliers": [bien]}

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)
    pour_muriel = bilan_separe(donnees, MARTINE, JULES, PORTEUR_EN_TETE)

    assert pour_joel["biensImmobiliers"] == [bien]
    assert pour_muriel["biensImmobiliers"] == [bien]


def test_la_case_de_l_autre_est_videe() -> None:
    donnees = {
        "liquidites": "1000",
        "liquiditesPersonne1": "2000",
        "liquiditesPersonne2": "3000",
        "taxeFonciere": "900",
        "taxeFoncierePersonne1": "400",
        "taxeFoncierePersonne2": "500",
    }

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)

    assert pour_joel["liquidites"] == "1000"
    assert pour_joel["liquiditesPersonne1"] == "2000"
    assert pour_joel["liquiditesPersonne2"] == ""
    assert pour_joel["taxeFoncierePersonne1"] == "400"
    assert pour_joel["taxeFoncierePersonne2"] == ""


def test_le_non_porteur_passe_en_personne1() -> None:
    """Seule, Martine est en tête de son propre bilan : ses cases et ses
    positions passent en 1, sinon tout ce qui lui appartient se lirait au nom
    d'un second membre qui n'existe plus."""
    donnees = {
        "liquiditesPersonne1": "2000",
        "liquiditesPersonne2": "3000",
        "chargesEmpruntAttribution": "personne2",
        "revenus": [
            {"id": "r2", "titulaire": "personne2"},
            {"id": "r3", "titulaire": "foyer"},
        ],
        "societes": [
            {"nom": "Sauvage & Co", "attribution": "Commun", "dirigeantTitulaire": "personne2"},
        ],
        "biensImmobiliers": [
            {
                "description": "Immeuble",
                "attribution": "Commun",
                "detenteurs": [
                    {"nom": "Jules", "part": "50", "ref": "personne1"},
                    {"nom": "Martine", "part": "50", "ref": "personne2"},
                ],
            },
        ],
        # L'état civil est personnel : la ligne propre de Martine la nomme
        # déjà en `personne1` (tâche 2), rien n'y bouge.
        "personne1": {"prenom": "Martine"},
    }

    pour_muriel = bilan_separe(donnees, MARTINE, JULES, PORTEUR_EN_TETE)

    assert pour_muriel["liquiditesPersonne1"] == "3000"
    assert pour_muriel["liquiditesPersonne2"] == ""
    assert pour_muriel["chargesEmpruntAttribution"] == "personne1"
    assert pour_muriel["revenus"] == [
        {"id": "r2", "titulaire": "personne1"},
        {"id": "r3", "titulaire": "foyer"},
    ]
    assert pour_muriel["societes"][0]["dirigeantTitulaire"] == "personne1"
    assert [d["ref"] for d in pour_muriel["biensImmobiliers"][0]["detenteurs"]] == [
        "personne2", "personne1",
    ]
    assert pour_muriel["personne1"] == {"prenom": "Martine"}


def test_les_cases_d_une_autre_charge_suivent_la_meme_regle() -> None:
    """Une autre charge porte ses cases par personne,
    comme un montant à trois cases : celle de l'autre se vide, la commune
    reste entière, et la position suit `garde` quand elle passe en tête."""
    donnees = {"autresChargesLignes": [
        {"id": "a", "libelle": "Garde", "montant": "300", "montantPersonne1": "1000", "montantPersonne2": "500"},
        {"id": "b", "libelle": "Ancienne", "montant": "800"},
    ]}

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)
    assert pour_joel["autresChargesLignes"] == [
        {"id": "a", "libelle": "Garde", "montant": "300", "montantPersonne1": "1000", "montantPersonne2": ""},
        {"id": "b", "libelle": "Ancienne", "montant": "800"},
    ]
    pour_muriel = bilan_separe(donnees, MARTINE, JULES, PORTEUR_EN_TETE)
    assert pour_muriel["autresChargesLignes"] == [
        {"id": "a", "libelle": "Garde", "montant": "300", "montantPersonne1": "500", "montantPersonne2": ""},
        {"id": "b", "libelle": "Ancienne", "montant": "800"},
    ]
    # L'entrée n'est pas mutée.
    assert donnees["autresChargesLignes"][0]["montantPersonne2"] == "500"


def test_la_pastille_de_l_autre_vide_le_montant() -> None:
    donnees = {
        "chargesEmprunt": "9000",
        "chargesEmpruntAttribution": _membre(MARTINE),
        "loyerCharges": "12000",
        "loyerChargesAttribution": "Commun",
    }

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)
    pour_muriel = bilan_separe(donnees, MARTINE, JULES, PORTEUR_EN_TETE)

    assert pour_joel["chargesEmprunt"] == ""
    # La pastille ne nomme plus un membre parti.
    assert pour_joel["chargesEmpruntAttribution"] == "Commun"
    assert pour_joel["loyerCharges"] == "12000"
    assert pour_muriel["chargesEmprunt"] == "9000"
    assert pour_muriel["loyerCharges"] == "12000"


def test_l_impot_du_foyer_fiscal_suit_les_deux_membres() -> None:
    """L'impôt est toujours celui du foyer
    fiscal ; une ancienne pastille qui le donnait à un membre n'est plus lue
    et ne le retire plus à l'autre. Il se recopie avec la fiscalité."""
    donnees = {"impotRevenu": "8000", "impotRevenuAttribution": _membre(MARTINE)}

    pour_joel = bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)

    assert pour_joel["impotRevenu"] == "8000"
    assert pour_joel["impotRevenuAttribution"] == "Commun"
    assert bilan_separe(donnees, MARTINE, JULES, PORTEUR_EN_TETE)["impotRevenu"] == "8000"


def test_la_fiscalite_est_recopiee_entiere() -> None:
    donnees = {
        "tmi": "30",
        "nbParts": "2",
        "nbPartsSaisi": "2",
        "revenuImposable": "86000",
        "revenusFoyer": "95000",
        "dispositifsFiscaux": [{"dispositif": "Pinel", "montant": "6000"}],
        "plafondsRetraiteAnneesDeclarant2": [{"annee": "2025", "montant": "4000"}],
        "objectifs": [{"libelle": "Préparer sa retraite"}],
        "situationMatrimoniale": "marie",
        "adresse": "1 rue de la Paix",
    }

    for garde, autre in ((JULES, MARTINE), (MARTINE, JULES)):
        assert bilan_separe(donnees, garde, autre, PORTEUR_EN_TETE) == donnees


def test_l_entree_n_est_pas_mutee() -> None:
    donnees = {
        "biensImmobiliers": [{"description": "Atelier", "attribution": _membre(MARTINE)}],
        "liquiditesPersonne2": "3000",
    }
    copie = {"biensImmobiliers": [dict(donnees["biensImmobiliers"][0])], "liquiditesPersonne2": "3000"}

    bilan_separe(donnees, JULES, MARTINE, PORTEUR_EN_TETE)

    assert donnees == copie


# --- DELETE /personnes/{id}/foyer -------------------------------------------


def _couple(session: SessionSql) -> tuple[Personne, Personne]:
    """Jules porte le bilan du foyer (seul bilan rempli), Martine le rejoint."""
    jules = make_personne(session, statut="client", nom="Gauthier", prenom="Jules")
    martine = make_personne(session, statut="prospect", nom="Sauvage", prenom="Martine")
    make_foyer(session, jules, martine)
    return jules, martine


BILAN_DU_FOYER = {
    "personne1": {"prenom": "Jules"},
    "biensImmobiliers": [
        {"description": "Studio de Jules", "valeur": "150000", "attribution": "personne1"},
        {"description": "Atelier de Martine", "valeur": "200000", "attribution": "personne2"},
        {"description": "Maison", "valeur": "600000", "attribution": "Commun"},
    ],
    "adresse": "1 rue de la Paix",
    "codePostal": "75002",
    "ville": "Paris",
    "situationMatrimoniale": "marie",
    "regimeMatrimonial": "communaute",
}


def _bilan(client: TestClient, personne_id: uuid.UUID, **params: str) -> dict:
    reponse = client.get(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale", params=params
    )
    assert reponse.status_code == 200
    return reponse.json()


def _biens(donnees: dict) -> list[str]:
    return [b["description"] for b in donnees.get("biensImmobiliers") or []]


def _verifier_deux_fiches_completes(client: TestClient, jules, martine) -> None:
    lu_joel = _bilan(client, jules.id)
    lu_muriel = _bilan(client, martine.id)
    assert lu_joel["bilan_partage"] is False
    assert lu_muriel["bilan_partage"] is False
    assert _biens(lu_joel["donnees"]) == ["Studio de Jules", "Maison"]
    assert _biens(lu_muriel["donnees"]) == ["Atelier de Martine", "Maison"]
    for lu in (lu_joel["donnees"], lu_muriel["donnees"]):
        assert lu["adresse"] == "1 rue de la Paix"
        assert lu["ville"] == "Paris"
        assert lu["situationMatrimoniale"] == "marie"
        assert lu["regimeMatrimonial"] == "communaute"
    # Les clés personnelles restent celles de chacun.
    assert lu_joel["donnees"]["personne1"] == {"prenom": "Jules"}
    assert lu_muriel["donnees"]["personne1"] == {"prenom": "Martine"}
    # Seule, Martine est en tête de son bilan : son atelier se lit à son nom.
    assert lu_muriel["donnees"]["biensImmobiliers"][0]["attribution"] == "personne1"


def test_separer_rend_deux_fiches_completes(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple(session)
    make_fiche_patrimoniale(session, jules, BILAN_DU_FOYER)
    make_fiche_patrimoniale(session, martine, {"personne1": {"prenom": "Martine"}})

    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204

    _verifier_deux_fiches_completes(client, jules, martine)


def test_l_ancien_bilan_de_muriel_est_archive(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple(session)
    make_fiche_patrimoniale(session, jules, BILAN_DU_FOYER)
    ancien = {
        "personne1": {"prenom": "Martine"},
        "placementsFinanciers": [{"libelle": "Ancien livret", "encours": "5000"}],
    }
    make_fiche_patrimoniale(session, martine, ancien)
    # Deux bilans remplis : le conseiller a retenu celui de Jules.
    client.put(
        f"/api/v1/personnes/{martine.id}/foyer/bilan",
        json={"bilan_personne_id": str(jules.id)},
    )
    sans_archive = client.get(
        f"/api/v1/personnes/{martine.id}/fiche-patrimoniale?avant_foyer=true"
    )
    assert sans_archive.status_code == 404
    assert sans_archive.json()["erreur"]["code"] == "introuvable"

    assert client.delete(f"/api/v1/personnes/{martine.id}/foyer").status_code == 204

    archive = _bilan(client, martine.id, avant_foyer="true")
    assert archive["donnees"] == ancien
    assert archive["archive_le"].endswith("Z")
    # Le bilan courant est celui issu du foyer, pas l'ancien.
    assert _biens(_bilan(client, martine.id)["donnees"]) == ["Atelier de Martine", "Maison"]
    # Le porteur n'a pas d'archive : son bilan EST celui du foyer.
    reponse = client.get(f"/api/v1/personnes/{jules.id}/fiche-patrimoniale?avant_foyer=true")
    assert reponse.status_code == 404


def test_separer_depuis_l_un_ou_l_autre_donne_le_meme_resultat(
    session: SessionSql, client: TestClient
) -> None:
    for depuis_joel in (True, False):
        jules, martine = _couple(session)
        make_fiche_patrimoniale(session, jules, BILAN_DU_FOYER)
        make_fiche_patrimoniale(session, martine, {"personne1": {"prenom": "Martine"}})
        depuis = jules if depuis_joel else martine

        assert client.delete(f"/api/v1/personnes/{depuis.id}/foyer").status_code == 204

        _verifier_deux_fiches_completes(client, jules, martine)


def test_separer_un_foyer_deja_seul_reste_idempotent(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple(session)
    make_fiche_patrimoniale(session, jules, BILAN_DU_FOYER)
    make_fiche_patrimoniale(session, martine, {"personne1": {"prenom": "Martine"}})
    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204
    avant = {p.id: _bilan(client, p.id) for p in (jules, martine)}

    for personne in (jules, martine):
        assert client.delete(f"/api/v1/personnes/{personne.id}/foyer").status_code == 204

    session.expire_all()
    for personne in (jules, martine):
        apres = _bilan(client, personne.id)
        assert apres["donnees"] == avant[personne.id]["donnees"]
        assert apres["updated_at"] == avant[personne.id]["updated_at"]
        assert session.get(FichePatrimoniale, personne.id).bilan_avant_foyer is None


def _ligne(session: SessionSql, personne: Personne) -> FichePatrimoniale:
    session.expire_all()
    return session.get(FichePatrimoniale, personne.id)


def test_separer_un_foyer_en_attente_de_choix_ne_touche_a_rien(
    session: SessionSql, client: TestClient
) -> None:
    """Deux bilans remplis, aucun choix posé : le foyer n'a jamais été unifié,
    chaque ligne porte déjà le bilan propre de son membre. La séparer en
    retirerait les éléments du conjoint sans archive."""
    jules, martine = _couple(session)
    bilan_joel = {
        "personne1": {"prenom": "Jules"},
        "placementsFinanciers": [{"libelle": "PEA", "attribution": "personne1"}],
    }
    bilan_muriel = {
        "personne1": {"prenom": "Martine"},
        # Lue contre Martine, en tête de sa propre ligne : c'est Jules.
        "biensImmobiliers": [{"description": "Studio", "attribution": "personne2"}],
    }
    make_fiche_patrimoniale(session, jules, bilan_joel)
    make_fiche_patrimoniale(session, martine, bilan_muriel)
    assert _bilan(client, martine.id)["choix_bilan_requis"] is True

    assert client.delete(f"/api/v1/personnes/{martine.id}/foyer").status_code == 204

    assert _bilan(client, jules.id, propre="true")["donnees"] == bilan_joel
    assert _bilan(client, martine.id, propre="true")["donnees"] == bilan_muriel
    for personne in (jules, martine):
        reponse = client.get(
            f"/api/v1/personnes/{personne.id}/fiche-patrimoniale?avant_foyer=true"
        )
        assert reponse.status_code == 404


def test_les_notes_du_journal_du_non_porteur_sont_archivees(
    session: SessionSql, client: TestClient
) -> None:
    """Des notes du Journal ne font pas un bilan rempli, mais le remplacement
    les effacerait : elles partent à l'archive (« rien ne se perd »)."""
    jules, martine = _couple(session)
    make_fiche_patrimoniale(session, jules, BILAN_DU_FOYER)
    ancien = {"personne1": {"prenom": "Martine"}, "commentaireSynthese": "RDV du 2026-11-02"}
    make_fiche_patrimoniale(session, martine, ancien)
    assert _bilan(client, martine.id)["bilan_personne_id"] == str(jules.id)

    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204

    assert _bilan(client, martine.id, avant_foyer="true")["donnees"] == ancien
    assert _ligne(session, martine).donnees.get("commentaireSynthese") is None


def test_une_ligne_sans_volet_commun_n_est_pas_archivee(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple(session)
    make_fiche_patrimoniale(session, jules, BILAN_DU_FOYER)
    make_fiche_patrimoniale(session, martine, {"personne1": {"prenom": "Martine"}})

    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204

    assert _ligne(session, martine).bilan_avant_foyer is None


# --- le bloc conjoint à la séparation --------------------------------------


def test_conjoint_a_jour_l_autre_l_emporte_l_ancien_reste_ou_il_est_vide() -> None:
    ancien = {"prenom": "martine", "nom": "Sauvage", "profession": "Analyste"}
    autre = {"prenom": "Martine", "nom": "", "dateNaissance": "01/01/1970"}

    assert conjoint_a_jour(ancien, autre) == {
        "prenom": "Martine", "nom": "Sauvage", "profession": "Analyste",
        "dateNaissance": "01/01/1970",
    }
    assert conjoint_a_jour(None, autre) == {"prenom": "Martine", "dateNaissance": "01/01/1970"}
    assert ancien == {"prenom": "martine", "nom": "Sauvage", "profession": "Analyste"}


def test_separer_met_a_jour_le_bloc_conjoint_de_chacun(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple(session)
    make_fiche_patrimoniale(session, jules, {
        **BILAN_DU_FOYER,
        "personne1": {"prenom": "Jules", "nom": "Gauthier"},
        # Le vieux bloc conjoint saisi sur la fiche de Jules.
        "personne2": {"prenom": "martine", "profession": "Analyste"},
    })
    make_fiche_patrimoniale(session, martine, {
        "personne1": {"prenom": "Martine", "nom": "Sauvage", "profession": ""},
    })

    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204

    assert _bilan(client, jules.id)["donnees"]["personne2"] == {
        "prenom": "Martine", "nom": "Sauvage", "profession": "Analyste",
    }
    assert _bilan(client, martine.id)["donnees"]["personne2"] == {
        "prenom": "Jules", "nom": "Gauthier",
    }
