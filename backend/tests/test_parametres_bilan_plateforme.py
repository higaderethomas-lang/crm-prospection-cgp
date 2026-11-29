"""Les hypothèses de calcul se règlent UNE fois, au niveau de la plateforme,
par l'administrateur de la plateforme (le Master), et s'appliquent à tous les cabinets.
Les valeurs d'un cabinet, quand il en a posé, priment sur le réglage central."""
import pytest

from app.services import parametres_bilan


@pytest.fixture
def master(session, utilisateur_dev):
    utilisateur_dev.role_global = "admin_groupe"
    session.flush()
    return utilisateur_dev


# --- La fusion : défaut < plateforme < cabinet --------------------------------


def test_la_plateforme_ecrase_le_defaut_et_le_cabinet_la_ecrase() -> None:
    plateforme = {"revenus": {"prelevements_sociaux_pct": 19.0}, "retraite": {"rendement_annuel_pct": 4.0}}
    cabinet = {"retraite": {"rendement_annuel_pct": 5.5}}
    effectifs = parametres_bilan.fusionner(cabinet, plateforme)
    assert effectifs["revenus"]["prelevements_sociaux_pct"] == 19.0
    assert effectifs["retraite"]["rendement_annuel_pct"] == 5.5
    # Le reste vient du défaut.
    assert effectifs["revenus"]["prelevements_sociaux_derogatoires_pct"] == 17.2


def test_sans_reglage_central_rien_ne_change() -> None:
    assert parametres_bilan.fusionner({"retraite": {"rendement_annuel_pct": 5.5}}) == \
        parametres_bilan.fusionner({"retraite": {"rendement_annuel_pct": 5.5}}, None)


# --- Les routes, réservées au Master ------------------------------------------


def test_hors_master_403(client, utilisateur_dev) -> None:
    assert client.get("/api/v1/reglages/parametres-bilan-plateforme").status_code == 403
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"revenus": {"prelevements_sociaux_pct": 19}}},
    )
    assert reponse.status_code == 403
    assert reponse.json()["erreur"]["code"] == "acces_interdit"


def test_le_master_regle_et_le_reglage_vaut_pour_les_cabinets(client, master) -> None:
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"revenus": {"prelevements_sociaux_pct": 19.0}, "retraite": {"rendement_restitution_pct": 3.0}}},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["parametres"]["revenus"]["prelevements_sociaux_pct"] == 19.0
    # Le référentiel du cabinet (donc le bilan à l'écran) sert la valeur centrale.
    assert client.get("/api/v1/referentiel/bilan").json()["parametres"]["revenus"]["prelevements_sociaux_pct"] == 19.0
    assert client.get("/api/v1/reglages/parametres-bilan-plateforme").json()["parametres"]["revenus"]["prelevements_sociaux_pct"] == 19.0


def test_le_taux_20_ans_se_regle_au_central_et_atteint_le_bilan(client, master) -> None:
    """Le taux de référence 20 ans se règle sur
    l'écran Master et le référentiel du bilan (capacité d'emprunt de la fiche)
    sert la nouvelle valeur ; le rendu de la capacité est tenu côté écran
    (`bloc-credits-cartes.test.tsx`)."""
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"endettement": {"taux_reference_20_ans_pct": 3.0}}},
    )
    assert reponse.status_code == 200, reponse.text
    endettement = client.get("/api/v1/referentiel/bilan").json()["parametres"]["endettement"]
    assert endettement["taux_reference_20_ans_pct"] == 3.0
    assert endettement["taux_reference_25_ans_pct"] == 4.0


def test_toutes_les_hypotheses_de_calcul_se_reglent_a_l_ecran() -> None:
    """Les hypothèses métier qui entrent dans un calcul s'affichent sur
    l'écran de réglage (même mécanisme : `HYPOTHESES_AFFICHEES`). Les valeurs
    de loi de finances structurées (barème, abattements) restent réglées par
    millésime, au déploiement."""
    affichees = {cle for cle, _ in parametres_bilan.HYPOTHESES_AFFICHEES}
    assert {
        "precaution.seuil_excedent_pct", "retraite.age_depart_par_defaut",
        "revenus.cotisations_salariales_pct", "revenus.prelevements_pensions_pct",
    } <= affichees
    # Chaque hypothèse affichée existe dans les défauts ; les quatre neuves
    # portent les bornes attendues.
    rendu = {h["cle"]: h for h in parametres_bilan.hypotheses_de_rendu(parametres_bilan.defauts())}
    assert all(h["valeur"] is not None for h in rendu.values())
    assert (rendu["precaution.seuil_excedent_pct"]["min"], rendu["precaution.seuil_excedent_pct"]["max"]) == (0, None)
    assert (rendu["retraite.age_depart_par_defaut"]["min"], rendu["retraite.age_depart_par_defaut"]["max"]) == (0, 100)
    assert rendu["revenus.cotisations_salariales_pct"]["max"] == 100
    assert rendu["revenus.prelevements_pensions_pct"]["max"] == 100


def test_seules_les_valeurs_reglees_sont_stockees(client, master, session) -> None:
    client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"revenus": {"prelevements_sociaux_pct": 19.0}}},
    )
    from app.services import parametres_plateforme

    session.expire_all()
    assert parametres_plateforme.lire_surcharges(session) == {"revenus": {"prelevements_sociaux_pct": 19.0}}


def test_une_valeur_effacee_revient_au_defaut(client, master, session) -> None:
    client.put("/api/v1/reglages/parametres-bilan-plateforme", json={"parametres": {"revenus": {"prelevements_sociaux_pct": 19.0}}})
    client.put("/api/v1/reglages/parametres-bilan-plateforme", json={"parametres": {"revenus": {"prelevements_sociaux_pct": None}}})
    assert client.get("/api/v1/reglages/parametres-bilan-plateforme").json()["parametres"]["revenus"]["prelevements_sociaux_pct"] == 18.6


def test_une_valeur_invalide_est_refusee(client, master) -> None:
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"revenus": {"prelevements_sociaux_pct": "beaucoup"}}},
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


#: Les paramètres que rien ne lisait, retirés.
RETIRES_H4 = {
    "revenus": ("pfu_pct", "pfu_rachat_assurance_vie_pct", "plafonnement_quotient_familial_demi_part_euros"),
    "retraite": ("inflation_annuelle_pct",),
}


def test_les_parametres_que_rien_ne_lit_ont_quitte_defauts_ecran_et_bornes() -> None:
    """Ni défaut, ni ligne à l'écran (donc ni pied de page imprimé), ni borne.
    `precaution.mois_de_charges` (filtre SQL du portefeuille) et
    `endettement.ecart_crd_alerte_pct` (alerte de capital restant dû, serveur et
    écran) sont lus : ils restent."""
    defauts = parametres_bilan.defauts()
    affichees = {cle for cle, _ in parametres_bilan.HYPOTHESES_AFFICHEES}
    for chapitre, cles in RETIRES_H4.items():
        for cle in cles:
            assert cle not in defauts[chapitre], cle
            assert f"{chapitre}.{cle}" not in affichees, cle
            assert f"{chapitre}.{cle}" not in parametres_bilan.BORNES, cle
    assert defauts["precaution"]["mois_de_charges"] == 3
    assert defauts["endettement"]["ecart_crd_alerte_pct"] == 5


def test_une_valeur_deja_stockee_pour_un_parametre_retire_est_ignoree(client, master, session) -> None:
    """Le réglage central et un cabinet ont pu en enregistrer : la fusion les
    ignore sans échouer, et le PUT qui en porte encore ne lève pas (422), il
    les écarte."""
    stockees = {chapitre: {cle: 1.0 for cle in cles} for chapitre, cles in RETIRES_H4.items()}
    effectifs = parametres_bilan.fusionner(stockees, stockees)
    assert all(cle not in effectifs[ch] for ch, cles in RETIRES_H4.items() for cle in cles)
    assert parametres_bilan.valider_surcharges(stockees) == {"revenus": {}, "retraite": {}}

    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from app.services import parametres_plateforme

    # Écrites telles quelles, comme avant leur retrait : au central et au cabinet.
    parametres_plateforme.ecrire_surcharges(session, stockees)
    session.get(Cabinet, ID_CABINET_DEV).parametres_bilan = stockees
    session.commit()
    lu = client.get("/api/v1/referentiel/bilan")
    assert lu.status_code == 200, lu.text
    assert "pfu_pct" not in lu.json()["parametres"]["revenus"]
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"revenus": {"pfu_pct": 33.0, "prelevements_sociaux_pct": 19.0}}},
    )
    assert reponse.status_code == 200, reponse.text
    assert "pfu_pct" not in reponse.json()["parametres"]["revenus"]


def test_un_corps_sans_parametres_est_refuse(client, master) -> None:
    reponse = client.put("/api/v1/reglages/parametres-bilan-plateforme", json={"pfu": 33})
    assert reponse.status_code == 422
