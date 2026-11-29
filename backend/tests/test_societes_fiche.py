"""Un lien de détention vers une société retirée ne survit pas à l'écriture
(supprimer la holding par l'API ne doit pas laisser `detenuPar` orphelin
sur les filiales)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.services.societes_fiche import epurer_lignes_vides, nettoyer_detentions
from tests.factories import make_personne


def test_le_detenteur_disparu_redevient_en_direct() -> None:
    donnees = {"societes": [
        {"id": "s1", "nom": "Bellerive Holding", "detenuPar": ""},
        {"id": "s2", "nom": "Bellerive Gestion", "detenuPar": "s1"},
        {"id": "s3", "nom": "Bellerive Conseil", "detenuPar": "fantome"},
        {"id": "s4", "nom": "Bellerive Immo", "detenuPar": "s4"},
    ]}
    nettoyer_detentions(donnees)
    assert [s["detenuPar"] for s in donnees["societes"]] == ["", "s1", "", ""]


def test_un_lien_complementaire_orphelin_redevient_en_direct_aussi() -> None:
    """Une société peut porter plusieurs liens.
    Le second suit la même règle que le premier."""
    donnees = {"societes": [
        {"id": "s1", "nom": "Bellerive Holding", "detenuPar": ""},
        {"id": "s2", "nom": "Bellecour Immobilier", "detenuPar": "s1", "parts": "95",
         "autresDetenteurs": [
             {"detenuPar": "", "parts": "5"},
             {"detenuPar": "fantome", "parts": "0"},
             {"detenuPar": "s2", "parts": "0"},
         ]},
    ]}
    nettoyer_detentions(donnees)
    sci = donnees["societes"][1]
    assert sci["detenuPar"] == "s1"
    assert [d["detenuPar"] for d in sci["autresDetenteurs"]] == ["", "", ""]


def test_un_cycle_se_rompt_sur_le_lien_qui_le_ferme() -> None:
    """L'écran refuse un cycle à la saisie ; l'API ne doit pas l'accepter tel
    quel (`[{a, detenuPar: b}, {b, detenuPar: a}]` relu à l'identique,
    schéma tronqué). Le lien qui FERME la boucle, dans
    l'ordre de la liste, redevient « en direct » ; l'autre reste."""
    donnees = {"societes": [
        {"id": "a", "nom": "Bellerive Holding", "detenuPar": "b"},
        {"id": "b", "nom": "Bellerive Gestion", "detenuPar": "a"},
    ]}
    nettoyer_detentions(donnees)
    assert [s["detenuPar"] for s in donnees["societes"]] == ["", "a"]

    # Une boucle à trois, et une boucle par un lien complémentaire.
    donnees = {"societes": [
        {"id": "a", "nom": "Bellerive Holding", "detenuPar": "c"},
        {"id": "b", "nom": "Bellerive Gestion", "detenuPar": "a"},
        {"id": "c", "nom": "Bellecour Immobilier", "detenuPar": "",
         "autresDetenteurs": [{"detenuPar": "b", "parts": "5"}]},
    ]}
    nettoyer_detentions(donnees)
    assert [s["detenuPar"] for s in donnees["societes"]] == ["", "a", ""]
    assert donnees["societes"][2]["autresDetenteurs"] == [{"detenuPar": "b", "parts": "5"}]


def test_l_api_n_ecrit_pas_un_cycle(session: SessionSql, client: TestClient) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    v = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    r = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            "donnees": {"societes": [
                {"id": "a", "nom": "Bellerive Holding", "detenuPar": "b"},
                {"id": "b", "nom": "Bellerive Gestion", "detenuPar": "a"},
            ]},
            "updated_at": v["updated_at"],
            "bilan_personne_id": v["bilan_personne_id"],
        },
    )
    assert r.status_code == 200, r.text
    relu = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()["donnees"]
    assert [s["detenuPar"] for s in relu["societes"]] == ["", "a"]


def test_les_liens_de_detention_se_lisent_le_principal_en_tete() -> None:
    from app.services.societes_fiche import detentions

    assert detentions({"detenuPar": "s1", "parts": "95",
                       "autresDetenteurs": [{"detenuPar": "", "parts": "5"}]}) == [
        {"detenuPar": "s1", "parts": "95"}, {"detenuPar": "", "parts": "5"},
    ]
    # Une fiche d'avant, sans la clé : un seul lien.
    assert detentions({"parts": "100"}) == [{"detenuPar": "", "parts": "100"}]


def test_sans_societes_rien_ne_bouge() -> None:
    assert nettoyer_detentions({"codeApe": "6420Z"}) == {"codeApe": "6420Z"}
    assert nettoyer_detentions({"societes": "n'importe quoi"}) == {"societes": "n'importe quoi"}


def test_l_api_n_ecrit_pas_le_lien_orphelin(session: SessionSql, client: TestClient) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    v = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    r = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            "donnees": {"societes": [{"id": "s2", "nom": "Bellerive Gestion", "detenuPar": "s1"}]},
            "updated_at": v["updated_at"],
            "bilan_personne_id": v["bilan_personne_id"],
        },
    )
    assert r.status_code == 200, r.text
    relu = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()["donnees"]
    assert relu["societes"][0]["detenuPar"] == ""


def test_le_bilan_d_un_TRANSCRIPT_ne_renomme_pas_la_societe(
    session: SessionSql, client: TestClient
) -> None:
    """Un PUT du bilan d'une PERSONNE sur une fiche société ne renomme pas la
    société.

    Un bilan de personne porte `personne1.nom`. Sur une morale,
    l'enregistrement automatique de la fiche société repasse par le PUT, et le
    miroir d'identité - le SEUL des six qui écrase - recopierait ce nom
    d'humain sur la RAISON SOCIALE. La société changerait de nom toute seule,
    partout où elle est listée.

    Une morale n'a ni état civil, ni foyer, ni coordonnées personnelles :
    aucun de ces miroirs ne la concerne.
    """
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    r = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    )
    assert r.status_code == 201, r.text
    societe_id = r.json()["personne_id"]

    version = client.get(f"/api/v1/personnes/{societe_id}/fiche-patrimoniale").json()
    r = client.put(
        f"/api/v1/personnes/{societe_id}/fiche-patrimoniale",
        json={
            # Ce que l'analyse d'un transcript dépose : un bilan de
            # particulier, avec l'identité de qui parlait.
            "donnees": {
                "personne1": {
                    "nom": "Clement",
                    "prenom": "Serge",
                    "email": "serge@exemple.com",
                    "telephone": "0611223344",
                },
                "adresse": "12 rue de la Paix",
                "codeApe": "6420Z",
            },
            "updated_at": version["updated_at"],
            "bilan_personne_id": version["bilan_personne_id"],
        },
    )

    assert r.status_code == 200, r.text
    # La raison sociale n'a pas bougé, ni les coordonnées de la morale.
    assert r.json()["personne"]["nom"] == "Bellerive Gestion"
    societe = session.get(Personne, uuid.UUID(societe_id))
    session.refresh(societe)
    assert societe.nom == "Bellerive Gestion"
    assert societe.prenom is None
    assert societe.email is None
    assert societe.telephone is None
    assert societe.adresse is None
    # Ce que la fiche société stocke en propre est bien enregistré : la
    # garde saute les miroirs, elle ne refuse pas l'écriture.
    assert r.json()["donnees"]["codeApe"] == "6420Z"


def test_renommer_une_societe_ecrit_AUSSI_la_ligne_d_audit(
    session: SessionSql, client: TestClient
) -> None:
    """Le nom de la société se change depuis la fiche prospect société.

    UN GESTE, DEUX ÉCRITURES. Le nom vit à deux endroits : la ligne CRM de
    la morale (entête de fiche, listes, pipe) et la ligne de l'audit du
    dirigeant dont elle est née, qui alimente sa carte Qualification.
    N'écrire que la première ferait diverger les deux au premier renommage.
    """
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    version = client.get(
        f"/api/v1/personnes/{dirigeant.id}/fiche-patrimoniale"
    ).json()
    assert client.put(
        f"/api/v1/personnes/{dirigeant.id}/fiche-patrimoniale",
        json={
            "donnees": {"societes": [
                {"id": "ligne-1", "nom": "Bellerive Gestin", "forme": "SAS"},
                {"id": "ligne-2", "nom": "Haubert AM", "forme": "SCI"},
            ]},
            "updated_at": version["updated_at"],
            "bilan_personne_id": version["bilan_personne_id"],
        },
    ).status_code == 200
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestin", "societe_origine_id": "ligne-1"},
    ).json()["personne_id"]

    r = client.patch(
        f"/api/v1/societes/{societe_id}", json={"nom": "Bellerive Gestion"}
    )

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, uuid.UUID(societe_id)).nom == "Bellerive Gestion"
    lignes = client.get(
        f"/api/v1/personnes/{dirigeant.id}/fiche-patrimoniale"
    ).json()["donnees"]["societes"]
    # La ligne d'origine suit, LA VOISINE NE BOUGE PAS : le lien est
    # l'identifiant de ligne, jamais le nom.
    assert [l["nom"] for l in lignes] == ["Bellerive Gestion", "Haubert AM"]


def test_un_nom_vide_est_refuse(session: SessionSql, client: TestClient) -> None:
    """Une société sans nom serait introuvable dans toutes les listes."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes", json={"nom": "Haubert AM"}
    ).json()["personne_id"]

    assert client.patch(
        f"/api/v1/societes/{societe_id}", json={"nom": "   "}
    ).status_code == 422


def test_renommer_une_PHYSIQUE_par_cette_route_est_refuse(
    session: SessionSql, client: TestClient
) -> None:
    """La route est celle des morales (`_societe_du_perimetre`) : ouvrir un
    second chemin de renommage des physiques ferait deux jeux de gardes."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    r = client.patch(f"/api/v1/societes/{personne.id}", json={"nom": "Autre"})

    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "societe_invalide"


# ── Blocs 04 et 05 par ajout unitaire ─────────────────────────────────────────


def test_les_supports_sans_rien_de_saisi_ne_s_ecrivent_pas() -> None:
    """Pas de trous, et surtout pas de lignes vides dans l'export PDF. Une
    ligne qui ne porte qu'un libellé de support n'apprend rien : elle sort à
    l'écriture."""
    donnees = {"tresorerie": [
        {"support": "Compte courant bancaire", "etablissement": "", "montant": "", "rendement": "", "echeance": ""},
        {"support": "Compte à terme / DAT", "etablissement": "Banque Exemple", "montant": "250000", "rendement": "", "echeance": ""},
        {"support": "Livret ou compte rémunéré", "etablissement": "", "montant": "  ", "rendement": "", "echeance": ""},
        # Un rendement seul suffit : c'est une information.
        {"support": "OPCVM monétaires", "etablissement": "", "montant": "", "rendement": "3 %", "echeance": ""},
        # Le support est choisi mais rien n'est saisi : pas une ligne.
        {"support": "Compte-titres"},
    ]}
    epurer_lignes_vides(donnees)
    assert [l["support"] for l in donnees["tresorerie"]] == [
        "Compte à terme / DAT", "OPCVM monétaires",
    ]


def test_les_dettes_sans_rien_de_saisi_ne_s_ecrivent_pas_non_plus() -> None:
    """Les dettes s'ajoutent une par une, comme
    la trésorerie. Même règle d'écriture, et donc même reprise de la grille
    des neuf concours des fiches d'avant. Une mensualité seule suffit à faire
    une ligne : c'est une information."""
    donnees = {"dettes": [
        {"concours": "Emprunt bancaire 1", "etablissement": "", "crd": "", "taux": "", "echeance": "", "mensualite": ""},
        {"concours": "Emprunt bancaire 2", "etablissement": "Banque Exemple", "crd": "180000", "taux": "3,1 %", "echeance": "2031-06", "mensualite": "2500"},
        {"concours": "Crédit-bail mobilier", "etablissement": "  ", "crd": "", "taux": "", "echeance": "", "mensualite": "900"},
        # Le concours est choisi mais rien n'est saisi : pas une ligne.
        {"concours": "Découvert autorisé"},
    ]}
    epurer_lignes_vides(donnees)
    assert [l["concours"] for l in donnees["dettes"]] == [
        "Emprunt bancaire 2", "Crédit-bail mobilier",
    ]


def test_epurer_ne_touche_a_rien_d_autre() -> None:
    assert epurer_lignes_vides({"codeApe": "6420Z"}) == {"codeApe": "6420Z"}
    assert epurer_lignes_vides({"tresorerie": "n'importe quoi"}) == {"tresorerie": "n'importe quoi"}
    assert epurer_lignes_vides({"dettes": "n'importe quoi"}) == {"dettes": "n'importe quoi"}


def test_l_api_reprend_les_grilles_anciennes_sans_perdre_une_ligne(
    session: SessionSql, client: TestClient
) -> None:
    """Une fiche enregistrée d'avant porte les grilles du PDF -
    sept supports, neuf concours -, presque toutes vides. À la première
    écriture, seules les lignes renseignées restent, et rien de saisi ne se
    perd."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    r = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    )
    assert r.status_code == 201, r.text
    societe_id = r.json()["personne_id"]
    version = client.get(f"/api/v1/personnes/{societe_id}/fiche-patrimoniale").json()
    grille = [
        {"support": s, "etablissement": "", "montant": "", "rendement": "", "echeance": ""}
        for s in (
            "Compte courant bancaire", "Compte à terme / DAT",
            "Livret ou compte rémunéré", "OPCVM monétaires", "Compte-titres",
            "Contrat de capitalisation existant", "Autre",
        )
    ]
    grille[0]["etablissement"], grille[0]["montant"] = "Banque Exemple", "120000"
    grille[1]["montant"], grille[1]["echeance"] = "250000", "2027-03"
    grille[4]["etablissement"] = "Courtier Exemple"
    dettes = [
        {"concours": c, "etablissement": "", "crd": "", "taux": "", "echeance": "", "mensualite": ""}
        for c in (
            "Emprunt bancaire 1", "Emprunt bancaire 2", "Crédit-bail mobilier",
            "Crédit-bail immobilier", "Découvert autorisé", "Affacturage / Dailly",
            "Prêt garanti par l'État", "Dette d'acquisition (LBO)", "Autre",
        )
    ]
    dettes[0]["etablissement"], dettes[0]["crd"] = "Banque Exemple", "180000"
    dettes[3]["mensualite"] = "1 900"
    r = client.put(
        f"/api/v1/personnes/{societe_id}/fiche-patrimoniale",
        json={
            "donnees": {
                "tresorerie": grille, "tresorerieTotale": "370000",
                "dettes": dettes, "totalDettes": "180000",
            },
            "updated_at": version["updated_at"],
            "bilan_personne_id": version["bilan_personne_id"],
        },
    )
    assert r.status_code == 200, r.text
    relu = client.get(f"/api/v1/personnes/{societe_id}/fiche-patrimoniale").json()["donnees"]
    assert [l["support"] for l in relu["tresorerie"]] == [
        "Compte courant bancaire", "Compte à terme / DAT", "Compte-titres",
    ]
    # Ce qui était saisi est intact.
    assert relu["tresorerie"][0]["montant"] == "120000"
    assert relu["tresorerie"][1]["echeance"] == "2027-03"
    assert relu["tresorerieTotale"] == "370000"
    # Les neuf concours suivent la même règle : deux renseignés, deux relus.
    assert [l["concours"] for l in relu["dettes"]] == [
        "Emprunt bancaire 1", "Crédit-bail immobilier",
    ]
    assert relu["dettes"][0]["crd"] == "180000"
    assert relu["dettes"][1]["mensualite"] == "1 900"
    assert relu["totalDettes"] == "180000"


def test_l_objectif_libre_se_persiste(session: SessionSql, client: TestClient) -> None:
    """En plus des cases à cocher, un objectif en texte libre (par exemple
    « diversifier dans l'immobilier »). Clé `objectifAutre` du
    JSONB, relue telle quelle."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    ).json()["personne_id"]
    version = client.get(f"/api/v1/personnes/{societe_id}/fiche-patrimoniale").json()
    r = client.put(
        f"/api/v1/personnes/{societe_id}/fiche-patrimoniale",
        json={
            "donnees": {
                "objectifsContrat": ["Améliorer le résultat de l'entreprise"],
                "objectifAutre": "diversifier dans l'immobilier",
            },
            "updated_at": version["updated_at"],
            "bilan_personne_id": version["bilan_personne_id"],
        },
    )
    assert r.status_code == 200, r.text
    relu = client.get(f"/api/v1/personnes/{societe_id}/fiche-patrimoniale").json()["donnees"]
    assert relu["objectifAutre"] == "diversifier dans l'immobilier"
    assert relu["objectifsContrat"] == ["Améliorer le résultat de l'entreprise"]
