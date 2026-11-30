"""Les conditions de la mission CIF d'un client : lues avec celles du cabinet
(qui pré-remplissent l'écran), écrites dans `dossier.donnees["mission_cif"]`
avant la génération de la lettre de mission. Réservées à un cabinet CIF ; un
conseil indépendant n'est rémunéré que par honoraires."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.models.reglementaire import DossierReglementaire
from tests.factories import make_personne
from tests.lisible import lisible
from tests.test_rapport_lettre_mission import _cabinet

CONDITIONS = {
    "mode_remuneration": "honoraires",
    "honoraires_montant": "900 € HT",
    "duree_mois": 12,
    "suivi_periodique": True,
}

CIF = {
    "agrement_cif": True,
    "association_cif": "cncef",
    "numero_adherent_cif": "CIF-4521",
    "conseil_cif_independant": False,
    "conditions_mission_cif": CONDITIONS,
}


def _url(personne) -> str:
    return f"/api/v1/personnes/{personne.id}/mission-cif"


def test_lecture_cabinet_cif_sans_conditions_client(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    r = client.get(_url(personne))
    assert r.status_code == 200, r.text
    assert r.json() == {
        "cabinet_cif": True,
        "conseil_cif_independant": False,
        "conditions_cabinet": CONDITIONS,
        "conditions_client": None,
    }


def test_lecture_cabinet_coa_seul(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, agrement_cif=False)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    r = client.get(_url(personne))
    assert r.status_code == 200, r.text
    assert r.json()["cabinet_cif"] is False


def test_ecriture_garde_le_reste_du_dossier_et_nourrit_la_lettre(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    session.add(DossierReglementaire(personne_id=personne.id, donnees={"autre": 1}))
    session.flush()
    corps = {**CONDITIONS, "honoraires_montant": "1 500 € HT", "duree_mois": 24}
    r = client.put(_url(personne), json=corps)
    assert r.status_code == 200, r.text
    assert r.json()["conditions_client"] == corps
    dossier = session.get(DossierReglementaire, personne.id)
    session.refresh(dossier)
    assert dossier.donnees == {"autre": 1, "mission_cif": corps}

    r = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    )
    assert r.status_code == 201, r.text
    assert "1 500 € HT" in lisible(r.json()["contenu_html"])


def test_ecriture_cree_le_dossier(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    r = client.put(_url(personne), json=CONDITIONS)
    assert r.status_code == 200, r.text
    assert session.get(DossierReglementaire, personne.id).donnees == {"mission_cif": CONDITIONS}


def test_ecriture_refusee_sans_cif(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, agrement_cif=False)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    r = client.put(_url(personne), json=CONDITIONS)
    assert r.status_code == 422, r.text
    assert r.json()["erreur"]["code"] == "statut_cif_requis"


def test_independant_honoraires_seulement(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **{**CIF, "conseil_cif_independant": True})
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    r = client.put(_url(personne), json={**CONDITIONS, "mode_remuneration": "mixte"})
    assert r.status_code == 422, r.text
    assert "mode_remuneration" in r.json()["erreur"]["details"]
    assert session.get(DossierReglementaire, personne.id) is None


def test_la_liste_des_documents_dit_si_le_cabinet_est_cif(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    cabinet = _cabinet(session, agrement_cif=False)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    url = f"/api/v1/personnes/{personne.id}/documents-reglementaires"
    assert client.get(url).json()["cabinet_cif"] is False
    cabinet.agrement_cif = True
    session.flush()
    assert client.get(url).json()["cabinet_cif"] is True


def test_montant_requis_avec_des_honoraires_et_duree_positive(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    for mode in ("honoraires", "mixte"):
        r = client.put(_url(personne), json={
            **CONDITIONS, "mode_remuneration": mode, "honoraires_montant": "  ",
        })
        assert r.status_code == 422, r.text
    r = client.put(_url(personne), json={**CONDITIONS, "duree_mois": 0})
    assert r.status_code == 422, r.text
    assert session.get(DossierReglementaire, personne.id) is None
    # Des commissions seules se passent de montant d'honoraires.
    r = client.put(_url(personne), json={
        **CONDITIONS, "mode_remuneration": "commissions", "honoraires_montant": "",
    })
    assert r.status_code == 200, r.text


INVALIDE = {"mode_remuneration": "honoraires", "honoraires_montant": "", "duree_mois": "x"}


def test_valeur_stockee_invalide_vaut_absente(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    session.add(DossierReglementaire(personne_id=personne.id, donnees={"mission_cif": INVALIDE}))
    session.flush()
    r = client.get(_url(personne))
    assert r.status_code == 200, r.text
    assert r.json()["conditions_client"] is None
    assert r.json()["conditions_cabinet"] == CONDITIONS
    # La lettre retombe sur les conditions du cabinet.
    r = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    )
    assert r.status_code == 201, r.text
    assert "900 € HT" in lisible(r.json()["contenu_html"])


def test_rien_de_valide_donne_le_422_de_la_fiche(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **{**CIF, "conditions_mission_cif": INVALIDE})
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    session.add(DossierReglementaire(personne_id=personne.id, donnees={"mission_cif": INVALIDE}))
    session.flush()
    r = client.get(_url(personne))
    assert r.status_code == 200, r.text
    assert r.json()["conditions_cabinet"] is None
    r = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    )
    assert r.status_code == 422, r.text
    assert r.json()["erreur"]["code"] == "fiche_cabinet_incomplete"
    # La fiche du cabinet se lit encore.
    assert client.get("/api/v1/administration/mes-cabinets").status_code == 200


def test_premiere_ecriture_concurrente_sans_erreur_d_integrite(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    """Deux premières écritures simultanées : la ligne du dossier est créée par
    l'autre requête entre la lecture et l'insertion. Simulé en insérant la
    ligne juste avant l'INSERT de la route, sur la même connexion : la route
    ne tombe pas en IntegrityError (500) et garde ce que l'autre a écrit."""
    import sqlalchemy as sa

    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    moteur = session.get_bind()
    deja = []

    def concurrent(conn, curseur, instruction, parametres, contexte, executemany):
        if not deja and instruction.lstrip().upper().startswith(
            "INSERT INTO DOSSIER_REGLEMENTAIRE"
        ):
            deja.append(True)
            curseur.execute(
                "INSERT INTO dossier_reglementaire (personne_id, donnees) "
                "VALUES (%s, '{\"autre\": 1}'::jsonb)",
                (personne.id,),
            )

    sa.event.listen(moteur, "before_cursor_execute", concurrent)
    try:
        r = client.put(_url(personne), json=CONDITIONS)
    finally:
        sa.event.remove(moteur, "before_cursor_execute", concurrent)
    assert deja
    assert r.status_code == 200, r.text
    dossier = session.get(DossierReglementaire, personne.id)
    session.refresh(dossier)
    assert dossier.donnees == {"autre": 1, "mission_cif": CONDITIONS}
