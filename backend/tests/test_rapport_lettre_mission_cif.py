"""La lettre de mission multistatuts : un cabinet CIF (seul ou avec l'agrément
COA) voit la nature de son conseil, ses conditions de mission et le médiateur
de l'AMF ; un cabinet COA seul garde une lettre identique, au caractère près,
à l'instantané pris avant le statut CIF."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.models.reglementaire import DossierReglementaire
from app.services.rapports import donnees_lettre_mission, lettre_mission
from tests.factories import make_personne
from tests.lisible import lisible
from tests.test_rapport_lettre_mission import AU, _cabinet, _rendre

REFERENCE = Path(__file__).parent / "fixtures" / "lm_coa_reference.html"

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


def test_lm_coa_seul_inchangee(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    html = _rendre(session, utilisateur_dev, agrement_cif=False)
    assert html == REFERENCE.read_text(encoding="utf-8")


def test_lm_cif_seul_sans_code_des_assurances(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=False, **CIF))
    assert "Code des assurances" not in texte
    assert "courtier d'assurance" not in texte
    assert "souscripteur" not in texte
    assert "deux mois" not in texte
    assert "L. 541-1 du Code monétaire et financier" in texte
    assert "Règlement général de l'AMF" in texte
    assert "Médiateur de l'AMF" in texte
    assert "CIF-4521" in texte
    assert "conseiller en investissements financiers" in texte


def test_lm_cif_coa_cite_les_deux(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=True, **CIF))
    assert "L. 541-1 du Code monétaire et financier" in texte
    assert "Règlement général de l'AMF" in texte
    assert "Code des assurances" in texte
    assert "L. 521-4" in texte
    assert "Médiateur de l'AMF" in texte
    assert "Médiateur de la consommation" in texte


def test_lm_conditions_du_client_priment(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **CIF)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    session.add(DossierReglementaire(
        personne_id=personne.id,
        donnees={"mission_cif": {**CONDITIONS, "honoraires_montant": "1 500 € HT"}},
    ))
    session.flush()
    html = lettre_mission.construire_html(
        donnees_lettre_mission.rassembler(session, utilisateur_dev, personne, au=AU)
    )
    texte = lisible(html)
    assert "1 500 € HT" in texte
    assert "900 € HT" not in texte


def test_lm_conditions_du_cabinet_par_defaut(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, **CIF))
    assert "900 € HT" in texte
    assert "12 mois" in texte


def test_lm_cif_sans_conditions_refusee(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    _cabinet(session, **{**CIF, "conditions_mission_cif": None})
    personne = make_personne(session)
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    )
    assert reponse.status_code == 422, reponse.text
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "fiche_cabinet_incomplete"
    assert erreur["details"] == {"conditions_mission_cif": "requises pour un cabinet CIF"}


def test_lm_suivi_periodique(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    avec = lisible(_rendre(session, utilisateur_dev, **CIF))
    assert "Aucun suivi périodique n'est prévu" not in avec
    assert "suivi périodique" in avec
    sans = lisible(_rendre(
        session, utilisateur_dev,
        **{**CIF, "conditions_mission_cif": {**CONDITIONS, "suivi_periodique": False}},
    ))
    assert "Aucun suivi périodique n'est prévu" in sans


def test_lm_cif_independant_et_non_independant(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    non = lisible(_rendre(session, utilisateur_dev, **CIF))
    assert "conseil non indépendant" in non
    assert "rétrocessions" in non
    independant = lisible(_rendre(
        session, utilisateur_dev, **{**CIF, "conseil_cif_independant": True}
    ))
    assert "conseil indépendant" in independant
    assert "conseil non indépendant" not in independant
    assert "ne conserve aucune rémunération de tiers" in independant
    assert "reversées intégralement au client" in independant


def test_lm_cif_ne_recoit_pas_de_fonds(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    for coa in (True, False):
        texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=coa, **CIF))
        assert "ne reçoit aucun fonds" in texte
        assert "autre que sa rémunération" in texte


def test_la_charte_vaut_pour_les_lm_cif(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    from app.services.navigateur import page_imprimee
    from tests.test_rapport_bilan_kyc import _debordements
    from tests.test_charte_documents import _PONCTUATION_DETACHEE, TIRETS_INTERDITS

    for coa, independant in ((True, False), (False, True), (False, False)):
        html = _rendre(
            session, utilisateur_dev,
            **{**CIF, "agrement_coa": coa, "conseil_cif_independant": independant},
        )
        assert not any(tiret in html for tiret in TIRETS_INTERDITS)
        assert _debordements(html) == []
        with page_imprimee(html) as page:
            assert not page.evaluate(_PONCTUATION_DETACHEE)


def test_lm_independant_refuse_commissions_et_mixte(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    for mode in ("commissions", "mixte"):
        _cabinet(session, **{
            **CIF, "conseil_cif_independant": True,
            "conditions_mission_cif": {**CONDITIONS, "mode_remuneration": mode},
        })
        personne = make_personne(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "lettre_mission"},
        )
        assert reponse.status_code == 422, reponse.text
        erreur = reponse.json()["erreur"]
        assert erreur["code"] == "fiche_cabinet_incomplete"
        assert erreur["details"] == {
            "conditions_mission_cif": "un conseil indépendant n'est rémunéré que par honoraires"
        }


def test_lm_cif_coa_qui_encaisse_ne_se_contredit_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le PATCH du cabinet laisse poser `encaisse_des_fonds` avec le statut
    CIF : la clause CIF est bornée à l'activité de conseil."""
    texte = lisible(_rendre(
        session, utilisateur_dev, agrement_coa=True, encaisse_des_fonds=True, **CIF
    ))
    assert "est habilité à encaisser des fonds" in texte
    assert "au titre de cette activité, le cabinet ne détient" in texte
    assert "et le cabinet ne détient" not in texte


def test_lm_cif_coa_qui_encaisse_borne_les_fonds_au_conseil(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """CIF et COA qui encaisse : l'encaissement (assurance) et l'absence de
    fonds (conseil en investissements financiers) se lisent sans se
    contredire."""
    texte = lisible(_rendre(
        session, utilisateur_dev, agrement_coa=True, encaisse_des_fonds=True,
        garantie_financiere_assureur="Garanties Mutuelles",
        garantie_financiere_numero="GF-12", **CIF,
    ))
    assert "est habilité à encaisser des fonds" in texte
    assert "Garanties Mutuelles" in texte
    assert "Pour son activité de conseil en investissements financiers" in texte
    assert "au titre de cette activité, le cabinet ne détient" in texte
