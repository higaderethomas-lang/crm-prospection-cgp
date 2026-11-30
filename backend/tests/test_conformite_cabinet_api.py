"""API de conformité du cabinet : agréments,
lecture puis validation des pièces, évaluation, droits."""

import pytest
from sqlalchemy.orm import Session as SessionSql

from app.models.conformite_cabinet import PieceCabinet
from app.models.organisation import Reseau, Utilisateur
from app.services import mistral_ocr
from app.services.conformite_cabinet.lecture import Lecture
from tests.factories import make_cabinet, make_reseau, make_utilisateur
from tests.conftest import signer_jeton

AGREMENTS_COA = {
    "agrement_coa": True,
    "agrement_carte_t": False,
    "categorie_orias_assurance": "coa",
    "association": None,
    "encaisse_des_fonds": False,
    "categorie_courtier": "b",
    "niveau_conseil": 1,
    "evaluation_periodique_souscrite": False,
    "assureurs_plus_33_pct": [],
}
PDF = {"fichier": ("rc.pdf", b"%PDF-1.7 rc", "application/pdf")}
RC_LUE = {
    "assureur": "Assureur Exemple",
    "numero_police": "P-1",
    "montant_sinistre": 1_500_000,
    "montant_annee": 2_000_000,
    "date_debut": "2026-01-01",
    "date_fin": "2099-12-31",
}


def _entetes(utilisateur: Utilisateur) -> dict[str, str]:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


@pytest.fixture
def admin(session: SessionSql, utilisateur_dev: Utilisateur) -> Utilisateur:
    utilisateur_dev.role_global = "admin_groupe"
    session.flush()
    return utilisateur_dev


@pytest.fixture
def stockage(monkeypatch) -> dict:
    """Le bucket privé en mémoire : ces tests exercent le routeur, pas Storage."""
    objets: dict[str, bytes] = {}

    def enregistrer(piece_id, contenu: bytes, mime: str) -> str:
        cle = f"pieces-cabinet/{piece_id}"
        objets[cle] = contenu
        return cle

    cible = "app.routers.conformite_cabinet.stockage_documents"
    monkeypatch.setattr(f"{cible}.enregistrer_piece_cabinet", enregistrer)
    monkeypatch.setattr(f"{cible}.lire_piece", objets.get)
    monkeypatch.setattr(f"{cible}.supprimer_piece", lambda cle: objets.pop(cle, None))
    return objets


@pytest.fixture
def faux_lire(monkeypatch):
    """`lecture.lire` bouchonné ; le test pose `faux_lire.valeurs`."""

    class Faux:
        valeurs = RC_LUE

        def __call__(self, contenu, mime, code):
            return Lecture(dict(self.valeurs), "ocr")

    faux = Faux()
    monkeypatch.setattr("app.routers.conformite_cabinet.lecture.lire", faux)
    return faux


def _declarer(client, cabinet, **sur):
    return client.put(f"/api/v1/cabinets/{cabinet.id}/agrements", json={**AGREMENTS_COA, **sur})


def _lire(client, cabinet, code="rc_pro", **data):
    return client.post(
        f"/api/v1/cabinets/{cabinet.id}/pieces/lecture", files=PDF, data={"code": code, **data}
    )


def _valider(client, cabinet, piece_id, **corps):
    return client.post(
        f"/api/v1/cabinets/{cabinet.id}/pieces/{piece_id}/validation", json=corps
    )


def _ligne(evaluation, code):
    for bloc in evaluation["blocs"]:
        for ligne in bloc["lignes"]:
            if ligne["code"] == code:
                return ligne
    return None


def test_declarer_puis_evaluer(session, client, admin):
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet)
    assert r.status_code == 200, r.text
    assert r.json()["cabinet"]["agrements_declares_le"] is not None
    corps = client.get(f"/api/v1/cabinets/{cabinet.id}/conformite").json()
    assert corps["verdict"] == "non_conforme"
    assert _ligne(corps, "rc_pro")["statut"] == "manquant"
    session.refresh(cabinet)
    assert cabinet.categorie_courtier == "b" and cabinet.niveau_conseil == 1


def test_coa_sans_categorie_422(session, client, admin):
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet, categorie_orias_assurance=None)
    assert r.status_code == 422 and r.json()["erreur"]["code"] == "champs_invalides"


def test_pas_d_iobsp_dans_l_api(session, client, admin):
    """Pas d'IOBSP. La déclaration porte CIF, COA et carte T ; la réponse
    ne dit rien du crédit."""
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet, agrement_carte_t=True)
    assert r.status_code == 200, r.text
    fiche = r.json()["cabinet"]
    assert fiche["agrement_coa"] is True and fiche["agrement_carte_t"] is True
    assert fiche["agrement_cif"] is False
    assert not {"agrement_iobsp", "categorie_orias_credit"} & set(fiche)
    assert [b["code"] for b in r.json()["blocs"]] == ["socle", "coa", "carte_t", "conseil"]


def test_coa_sans_categorie_courtier_ni_niveau_422(session, client, admin):
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet, categorie_courtier=None, niveau_conseil=None)
    assert r.status_code == 422
    assert set(r.json()["erreur"]["details"]) >= {"categorie_courtier", "niveau_conseil"}


def test_declarer_cadre_c_niveau_1_422(session, client, admin):
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet, categorie_courtier="c", niveau_conseil=1)
    assert r.status_code == 422 and "niveau_conseil" in r.json()["erreur"]["details"]
    r = _declarer(client, cabinet, categorie_courtier="b", niveau_conseil=3)
    assert r.status_code == 422


def test_declarer_evaluation_au_niveau_1_422(session, client, admin):
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet, evaluation_periodique_souscrite=True)
    assert r.status_code == 422
    assert "evaluation_periodique_souscrite" in r.json()["erreur"]["details"]


def test_get_porte_cadre_par_defaut_et_hors_cadre(session, client, admin):
    cabinet = make_cabinet(session)
    assert _declarer(client, cabinet, niveau_conseil=2).status_code == 200
    corps = client.get(f"/api/v1/cabinets/{cabinet.id}/conformite").json()
    assert corps["hors_cadre"]
    assert corps["cadre_par_defaut"]["niveau_conseil"] == 1
    # Aucun courtier mandant n'est connu de l'application.
    assert corps["mandant"] is None
    # Sans clé Mistral (tests), la lecture par IA se dit indisponible.
    assert corps["ia_disponible"] is False


def test_lecture_puis_validation_ecrit_la_fiche(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    _declarer(client, cabinet)
    r = _lire(client, cabinet)
    assert r.status_code == 200, r.text
    lu = r.json()
    assert lu["mode"] == "ocr" and lu["controles"] == []
    assert list(stockage) == [f"pieces-cabinet/{lu['piece_id']}"]
    piece = session.get(PieceCabinet, lu["piece_id"])
    assert piece.etat == "lue" and piece.depose_par == admin.id
    # Rien n'est écrit sur la fiche avant validation.
    session.refresh(cabinet)
    assert cabinet.rcp_montant_sinistre is None

    r = _valider(client, cabinet, lu["piece_id"], valeurs=lu["valeurs_lues"],
                 date_expiration="2099-12-31")
    assert r.status_code == 200, r.text
    assert _ligne(r.json(), "rc_pro")["statut"] == "conforme"
    session.refresh(cabinet)
    assert float(cabinet.rcp_montant_sinistre) == 1_500_000
    assert cabinet.rcp_assureur == "Assureur Exemple"
    assert cabinet.rcp_date_expiration.isoformat() == "2099-12-31"


def test_lecture_signale_un_controle_legal(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    _declarer(client, cabinet)
    faux_lire.valeurs = {**RC_LUE, "montant_sinistre": 100_000}
    assert _lire(client, cabinet).json()["controles"]


def test_validation_sans_expiration_ni_date_422(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    kbis = _lire(client, cabinet, code="kbis").json()["piece_id"]
    r = _valider(client, cabinet, kbis, valeurs={})
    assert r.status_code == 422 and r.json()["erreur"]["code"] == "champs_invalides"
    assert session.get(PieceCabinet, kbis).etat == "lue"


def test_expiration_deduite_de_la_date_du_document(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    kbis = _lire(client, cabinet, code="kbis").json()["piece_id"]
    assert _valider(client, cabinet, kbis, valeurs={}, date_document="2026-10-01").status_code == 200
    # Un an à compter du document (rafraîchissement annuel).
    assert str(session.get(PieceCabinet, kbis).date_expiration) == "2027-10-01"
    # Jour clampé en fin de mois : 29 février + 12 mois = 28 février.
    k2 = _lire(client, cabinet, code="kbis").json()["piece_id"]
    _valider(client, cabinet, k2, valeurs={}, date_document="2028-02-29")
    assert str(session.get(PieceCabinet, k2).date_expiration) == "2029-02-28"
    # Une date d'expiration saisie prime.
    k3 = _lire(client, cabinet, code="kbis").json()["piece_id"]
    _valider(client, cabinet, k3, valeurs={}, date_document="2026-10-01", date_expiration="2026-12-15")
    assert str(session.get(PieceCabinet, k3).date_expiration) == "2026-12-15"


def test_rc_pro_ecrase_les_six_champs_rcp(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    cabinet.rcp_assureur = "Ancien"
    cabinet.rcp_numero_police = "ANC-1"
    session.flush()
    faux_lire.valeurs = {**RC_LUE, "assureur": None, "numero_police": None}
    pid = _lire(client, cabinet).json()["piece_id"]
    _valider(client, cabinet, pid, valeurs=faux_lire.valeurs, date_expiration="2099-12-31")
    session.refresh(cabinet)
    assert cabinet.rcp_assureur is None and cabinet.rcp_numero_police is None
    assert float(cabinet.rcp_montant_annee) == 2_000_000


def test_casier_fichier_restreint(session, client, stockage, faux_lire):
    cabinet = make_cabinet(session)
    titulaire = make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="Titu")
    moi = make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="Moi")
    autre = make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="Autre")
    chef = make_utilisateur(session, cabinet=None, role_global="responsable_reseau")
    session.get(Reseau, cabinet.reseau_id).responsable_id = chef.id
    session.flush()
    pid = client.post(
        f"/api/v1/cabinets/{cabinet.id}/pieces/lecture", files=PDF, headers=_entetes(titulaire),
        data={"code": "casier_judiciaire", "utilisateur_id": str(moi.id)},
    ).json()["piece_id"]
    url = f"/api/v1/cabinets/{cabinet.id}/pieces/{pid}/fichier"
    assert client.get(url, headers=_entetes(titulaire)).status_code == 200
    assert client.get(url, headers=_entetes(moi)).status_code == 200
    assert client.get(url, headers=_entetes(autre)).status_code == 403
    assert client.get(url, headers=_entetes(chef)).status_code == 403


def test_piece_d_un_autre_cabinet_404(session, client, admin, stockage, faux_lire):
    a, b = make_cabinet(session), make_cabinet(session)
    pid = _lire(client, a).json()["piece_id"]
    base = f"/api/v1/cabinets/{b.id}/pieces/{pid}"
    assert client.get(f"{base}/fichier").status_code == 404
    assert client.post(f"{base}/validation", json={"valeurs": {}}).status_code == 404
    assert client.delete(base).status_code == 404
    assert session.get(PieceCabinet, pid).etat == "lue"


def test_valeur_numerique_non_numerique_422(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    _declarer(client, cabinet)
    pid = _lire(client, cabinet).json()["piece_id"]
    r = _valider(client, cabinet, pid, valeurs={"montant_sinistre": "beaucoup"},
                 date_expiration="2099-12-31")
    assert r.status_code == 422 and r.json()["erreur"]["code"] == "champs_invalides"
    # Une chaîne numérique est coercée : l'évaluation ne reçoit jamais de texte.
    r = _valider(client, cabinet, pid, valeurs={"montant_sinistre": "1 500 000",
                 "montant_annee": "2000000,0"}, date_expiration="2099-12-31")
    assert r.status_code == 200, r.text
    assert _ligne(r.json(), "rc_pro")["statut"] == "conforme"
    assert session.get(PieceCabinet, pid).valeurs["montant_sinistre"] == 1_500_000


def test_deux_brouillons_seul_le_valide_compte(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    _declarer(client, cabinet)
    p1 = _lire(client, cabinet).json()["piece_id"]
    p2 = _lire(client, cabinet).json()["piece_id"]
    assert _valider(client, cabinet, p1, valeurs=RC_LUE, date_expiration="2099-12-31").status_code == 200
    # Le brouillon p2 ne compte pas : la validée p1 reste la pièce en vigueur.
    assert session.get(PieceCabinet, p2).etat == "lue"
    r = _valider(client, cabinet, p2, valeurs=RC_LUE, date_expiration="2099-12-31")
    assert r.status_code == 200
    session.expire_all()
    assert session.get(PieceCabinet, p1).etat == "archivee"
    assert session.get(PieceCabinet, p1).archivee_le is not None
    assert session.get(PieceCabinet, p2).etat == "validee"
    archivees = client.get(f"/api/v1/cabinets/{cabinet.id}/pieces?etat=archivee").json()["elements"]
    assert [e["piece_id"] for e in archivees] == [p1]
    assert archivees[0]["libelle"] and archivees[0]["code"] == "rc_pro"
    # Valider deux fois la même pièce : 409.
    assert _valider(client, cabinet, p2, valeurs=RC_LUE, date_expiration="2099-12-31").status_code == 409


def test_brouillon_se_retire_pas_une_validee(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    p1 = _lire(client, cabinet).json()["piece_id"]
    p2 = _lire(client, cabinet).json()["piece_id"]
    _valider(client, cabinet, p2, valeurs=RC_LUE, date_expiration="2099-12-31")
    url = f"/api/v1/cabinets/{cabinet.id}/pieces"
    assert client.delete(f"{url}/{p2}").status_code == 409
    assert client.delete(f"{url}/{p1}").status_code == 204
    assert f"pieces-cabinet/{p1}" not in stockage and f"pieces-cabinet/{p2}" in stockage
    assert session.get(PieceCabinet, p1) is None
    fichier = client.get(f"{url}/{p2}/fichier")
    assert fichier.status_code == 200 and fichier.content == b"%PDF-1.7 rc"
    assert "rc.pdf" in fichier.headers["content-disposition"]


def test_conseiller_depose_sa_formation_pas_la_rc_pro(session, client, stockage, faux_lire):
    cabinet = make_cabinet(session)
    moi = make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="Moi")
    autre = make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="Autre")
    h = _entetes(moi)
    url = f"/api/v1/cabinets/{cabinet.id}/pieces/lecture"
    r = client.post(url, files=PDF, data={"code": "formation", "utilisateur_id": str(moi.id)}, headers=h)
    assert r.status_code == 200, r.text
    assert client.post(url, files=PDF, data={"code": "rc_pro"}, headers=h).status_code == 403
    r = client.post(url, files=PDF, data={"code": "formation", "utilisateur_id": str(autre.id)}, headers=h)
    assert r.status_code == 403
    # Il valide sa propre formation, pas celle d'un autre.
    pid = client.post(url, files=PDF, data={"code": "formation", "utilisateur_id": str(moi.id)},
                      headers=h).json()["piece_id"]
    v = client.post(f"/api/v1/cabinets/{cabinet.id}/pieces/{pid}/validation", headers=h,
                    json={"valeurs": {}, "heures": 7, "statuts_couverts": ["iobsp"],
                          "date_document": "2026-05-01"})
    # Pas de statut IOBSP : refusé.
    assert v.status_code == 422, v.text
    v = client.post(f"/api/v1/cabinets/{cabinet.id}/pieces/{pid}/validation", headers=h,
                    json={"valeurs": {}, "heures": 7, "statuts_couverts": ["coa"],
                          "date_document": "2026-05-01"})
    assert v.status_code == 200, v.text
    # Le brouillon d'une autre personne : ni validation ni retrait.
    admin_h = _entetes(autre)
    cible = client.post(url, files=PDF, data={"code": "formation", "utilisateur_id": str(autre.id)},
                        headers=admin_h).json()["piece_id"]
    base = f"/api/v1/cabinets/{cabinet.id}/pieces/{cible}"
    assert client.post(f"{base}/validation", json={"valeurs": {}}, headers=h).status_code == 403
    assert client.delete(base, headers=h).status_code == 403
    assert session.get(PieceCabinet, cible).etat == "lue"


def test_responsable_reseau_lit_n_ecrit_pas(session, client, stockage, faux_lire):
    chef = make_utilisateur(session, cabinet=None, role_global="responsable_reseau")
    reseau = make_reseau(session, responsable_id=chef.id)
    cabinet = make_cabinet(session, reseau=reseau)
    h = _entetes(chef)
    assert client.get(f"/api/v1/cabinets/{cabinet.id}/conformite", headers=h).status_code == 200
    assert client.put(f"/api/v1/cabinets/{cabinet.id}/agrements", json=AGREMENTS_COA,
                      headers=h).status_code == 403
    assert client.post(f"/api/v1/cabinets/{cabinet.id}/pieces/lecture", files=PDF,
                       data={"code": "formation"}, headers=h).status_code == 403
    # Hors périmètre : 404.
    autre = make_cabinet(session)
    assert client.get(f"/api/v1/cabinets/{autre.id}/conformite", headers=h).status_code == 404


def test_code_inconnu_422(session, client, admin, stockage, faux_lire):
    cabinet = make_cabinet(session)
    assert _lire(client, cabinet, code="inconnue").status_code == 422


def test_panne_ocr_503(session, client, admin, stockage, monkeypatch):
    def en_panne(contenu, mime, code):
        raise mistral_ocr.ErreurMistral("panne")

    monkeypatch.setattr("app.routers.conformite_cabinet.lecture.lire", en_panne)
    cabinet = make_cabinet(session)
    r = _lire(client, cabinet)
    assert r.status_code == 503 and r.json()["erreur"]["code"] == "ocr_indisponible"
    assert session.query(PieceCabinet).filter_by(cabinet_id=cabinet.id).count() == 0
    assert stockage == {}


def test_rc_pro_nouvelle_police_archive_la_precedente(session, client, admin, stockage, faux_lire):
    """Sans CIF, plus de police par statut : la nouvelle police
    validée archive la précédente, quels que soient ses statuts couverts. La
    fiche suit la dernière validée."""
    cabinet = make_cabinet(session)
    _declarer(client, cabinet)
    premiere = _lire(client, cabinet).json()["piece_id"]
    _valider(client, cabinet, premiere, valeurs=RC_LUE, statuts_couverts=["coa"], date_expiration="2099-06-01")
    seconde = _lire(client, cabinet).json()["piece_id"]
    corps = {**RC_LUE, "montant_annee": 2_500_000}
    r = _valider(client, cabinet, seconde, valeurs=corps, statuts_couverts=["carte_t"], date_expiration="2099-03-01")
    assert r.status_code == 200, r.text
    session.expire_all()
    assert session.get(PieceCabinet, premiere).etat == "archivee"
    assert session.get(PieceCabinet, seconde).etat == "validee"
    ligne = _ligne(r.json(), "rc_pro")
    assert (ligne["statut"], ligne["piece_id"]) == ("conforme", seconde)
    session.refresh(cabinet)
    assert float(cabinet.rcp_montant_annee) == 2_500_000


def test_habilitation_carte_t_par_personne(session, client, admin, stockage, faux_lire):
    """Carte T portée par la structure qui habilite : l'attestation d'habilitation se dépose
    pour une personne rattachée et se valide avec sa date de fin."""
    cabinet = make_cabinet(session)
    titulaire = make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN")
    _declarer(client, cabinet, agrement_carte_t=True)
    assert _lire(client, cabinet, code="attestation_habilitation").status_code == 422
    faux_lire.valeurs = {"nom_personne": "Julien MARTIN", "numero_carte": "CPI-1",
                         "date_fin": "2099-06-30"}
    lu = _lire(client, cabinet, code="attestation_habilitation", utilisateur_id=str(titulaire.id))
    assert lu.status_code == 200, lu.text
    r = _valider(client, cabinet, lu.json()["piece_id"], valeurs=lu.json()["valeurs_lues"],
                 date_expiration="2099-06-30")
    assert r.status_code == 200, r.text
    ligne = _ligne(r.json(), "attestation_habilitation")
    detail = {d["utilisateur_id"]: d for d in ligne["detail"]}
    assert detail[str(titulaire.id)]["statut"] == "conforme"


def test_formation_sans_statut_couvert_422(session, client, admin, stockage, faux_lire):
    """Une attestation de formation qui ne couvre aucun
    statut ne compterait nulle part ; elle est refusée."""
    cabinet = make_cabinet(session)
    titulaire = make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN")
    faux_lire.valeurs = {"heures": 7, "statuts_couverts": None}
    pid = _lire(client, cabinet, code="formation", utilisateur_id=str(titulaire.id)).json()["piece_id"]
    r = _valider(client, cabinet, pid, valeurs={"heures": 7}, date_document="2026-05-01", statuts_couverts=[])
    assert r.status_code == 422
    erreur = r.json()["erreur"]
    assert erreur["code"] == "champs_invalides"
    assert erreur["details"]["statuts_couverts"] == "Cochez au moins un statut couvert"
    assert session.get(PieceCabinet, pid).etat == "lue"


def test_casier_jamais_lu_par_l_ia(session, client, admin, stockage, monkeypatch):
    """RGPD art. 10 : le casier judiciaire ne part jamais à
    l'OCR ni à Mistral ; mode « manuel », aucun plafond IA compté."""
    appels: list = []
    monkeypatch.setattr(
        "app.routers.conformite_cabinet.lecture.lire", lambda *a: appels.append(("lire", a))
    )
    monkeypatch.setattr(
        "app.routers.conformite_cabinet.plafond.noter_cabinet", lambda c: appels.append(("plafond", c))
    )
    cabinet = make_cabinet(session)
    titulaire = make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN")
    r = _lire(client, cabinet, code="casier_judiciaire", utilisateur_id=str(titulaire.id))
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "manuel"
    assert r.json()["valeurs_lues"] == {}
    assert appels == []
    assert session.get(PieceCabinet, r.json()["piece_id"]).etat == "lue"


def test_cadre_controle_seulement_avec_coa(session, client, admin):
    """Un cabinet sans COA aux valeurs de cadre périmées
    (c au niveau 1) enregistre ses agréments ; avec COA, 422."""
    cabinet = make_cabinet(session)
    r = _declarer(client, cabinet, agrement_coa=False, agrement_carte_t=True,
                  agrement_cif=True, association_cif="cncef", conseil_cif_independant=False,
                  categorie_courtier="c", niveau_conseil=1)
    assert r.status_code == 200, r.text
    r = _declarer(client, cabinet, categorie_courtier="c", niveau_conseil=1)
    assert r.status_code == 422
