"""La fiche réglementaire du cabinet : ce que le DER exige se
calcule d'une seule liste, le titulaire la remplit lui-même, et le DER est
bloqué tant qu'elle est incomplète."""


import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV
from app.services import fiche_cabinet
from tests.factories import (
    FICHE_CABINET_COMPLETE, make_cabinet, make_personne, make_utilisateur,
)
from tests.conftest import signer_jeton


def _entetes(utilisateur: Utilisateur) -> dict[str, str]:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}

COMPLET = FICHE_CABINET_COMPLETE


# La fixture partagée est au cadre par défaut (b, niveau 1) ; ces tests-ci
# visent la catégorie c, au niveau 2.
CADRE_C = {"categorie_courtier": "c", "niveau_conseil": 2}


def _completer(cabinet: Cabinet, **sur) -> Cabinet:
    for champ, valeur in {**COMPLET, **CADRE_C, **sur}.items():
        setattr(cabinet, champ, valeur)
    return cabinet


@pytest.fixture
def admin(session: SessionSql, utilisateur_dev: Utilisateur) -> Utilisateur:
    """L'utilisateur du socle promu `admin_groupe` : `client` signe déjà ses
    jetons."""
    utilisateur_dev.role_global = "admin_groupe"
    session.flush()
    return utilisateur_dev


class TestManquants:
    """`manquants` est une fonction pure, dans l'ordre du DER."""

    def test_un_cabinet_nu_manque_de_tout(self, session: SessionSql) -> None:
        cabinet = make_cabinet(session)
        champs = [m.champ for m in fiche_cabinet.manquants(cabinet)]
        assert champs == [champ for champ, _ in fiche_cabinet.EXIGES]
        assert champs[0] == "forme_juridique"
        assert champs[-1] == "rgpd_responsable"

    def test_complet_ne_manque_de_rien(self, session: SessionSql) -> None:
        cabinet = _completer(make_cabinet(session))
        assert fiche_cabinet.manquants(cabinet) == []

    def test_un_blanc_vaut_un_vide(self, session: SessionSql) -> None:
        cabinet = _completer(make_cabinet(session), code_naf="   ")
        assert [m.champ for m in fiche_cabinet.manquants(cabinet)] == ["code_naf"]

    def test_la_garantie_financiere_n_est_due_que_si_le_cabinet_encaisse(
        self, session: SessionSql
    ) -> None:
        cabinet = _completer(make_cabinet(session), encaisse_des_fonds=True)
        champs = [m.champ for m in fiche_cabinet.manquants(cabinet)]
        assert champs == ["garantie_financiere_assureur", "garantie_financiere_numero"]
        cabinet.garantie_financiere_assureur = "Garant Exemple"
        cabinet.garantie_financiere_numero = "G-1"
        assert fiche_cabinet.manquants(cabinet) == []

    def test_les_honoraires_se_precisent_la_commission_non(
        self, session: SessionSql
    ) -> None:
        cabinet = _completer(
            make_cabinet(session), modes_remuneration=["honoraires"]
        )
        assert [m.champ for m in fiche_cabinet.manquants(cabinet)] == [
            "remuneration_precision"
        ]
        cabinet.remuneration_precision = "1 % de l'encours conseillé"
        assert fiche_cabinet.manquants(cabinet) == []
        # Honoraires ET commission : la précision reste due, la commission
        # seule ne la dispense plus dès qu'un autre mode l'accompagne.
        cabinet = _completer(
            make_cabinet(session), modes_remuneration=["commission", "honoraires"]
        )
        assert [m.champ for m in fiche_cabinet.manquants(cabinet)] == [
            "remuneration_precision"
        ]


    def test_le_niveau_3_exige_la_categorie_c(
        self, session: SessionSql
    ) -> None:
        cabinet = _completer(make_cabinet(session), categorie_courtier="a")
        assert fiche_cabinet.manquants(cabinet) == []
        cabinet = _completer(make_cabinet(session), categorie_courtier="b", niveau_conseil=3)
        assert [m.champ for m in fiche_cabinet.manquants(cabinet)] == ["niveau_conseil"]
        cabinet = _completer(make_cabinet(session), categorie_courtier="c", niveau_conseil=3)
        assert fiche_cabinet.manquants(cabinet) == []

    def test_c_et_niveau_1_est_un_manque(self, session: SessionSql) -> None:
        cabinet = _completer(make_cabinet(session), categorie_courtier="c", niveau_conseil=1)
        manques = fiche_cabinet.manquants(cabinet)
        assert [(m.champ, m.libelle) for m in manques] == [
            ("niveau_conseil", fiche_cabinet.LIBELLE_NIVEAU_1_C)
        ]

    def test_la_phrase_situe_le_trou_sans_reciter_la_fiche(self) -> None:
        manques = [fiche_cabinet.Manque(f"c{i}", f"Champ {i}") for i in range(5)]
        assert fiche_cabinet.phrase(manques) == "Champ 0, Champ 1 et 3 autres"
        assert fiche_cabinet.phrase(manques[:3]) == "Champ 0, Champ 1 et 1 autre"
        assert fiche_cabinet.phrase(manques[:2]) == "Champ 0, Champ 1"


class TestModesDeRemuneration:
    """La liste des modes (migration 0146) : ordre fixe, repli sur la
    colonne scalaire tant qu'un cabinet ne l'a pas rouverte."""

    def test_l_ordre_est_celui_du_der_pas_celui_de_la_saisie(
        self, session: SessionSql
    ) -> None:
        cabinet = make_cabinet(session)
        cabinet.modes_remuneration = ["autre", "commission", "honoraires"]
        assert fiche_cabinet.modes_remuneration(cabinet) == (
            "honoraires", "commission", "autre",
        )

    def test_la_colonne_scalaire_sert_de_repli(self, session: SessionSql) -> None:
        cabinet = make_cabinet(session)
        cabinet.modes_remuneration = None
        cabinet.mode_remuneration = "combinaison"
        assert fiche_cabinet.modes_remuneration(cabinet) == ("honoraires", "commission")
        cabinet.mode_remuneration = "autre"
        assert fiche_cabinet.modes_remuneration(cabinet) == ("autre",)

    def test_sans_cabinet_la_commission(self) -> None:
        assert fiche_cabinet.modes_remuneration(None) == ("commission",)

class TestApi:
    """La fiche se lit avec ses manques, s'écrit par le
    titulaire, et les deux champs à défaut ne s'effacent pas."""

    def test_le_titulaire_complete_sa_fiche_et_le_detail_le_dit(
        self, session: SessionSql, client: TestClient
    ) -> None:
        cabinet = make_cabinet(session)
        titulaire = make_utilisateur(session, cabinet=cabinet, role="titulaire")
        cabinet.titulaire_id = titulaire.id
        session.flush()
        url = f"/api/v1/administration/cabinets/{cabinet.id}"
        corps_patch = {
            **{k: v for k, v in COMPLET.items() if k != "capital_social"},
            **CADRE_C,
            "capital_social": 10000,
            "site_internet": "https://exemple.test",
            "liens_financiers": "",
        }
        reponse = client.patch(url, json=corps_patch, headers=_entetes(titulaire))
        assert reponse.status_code == 200, reponse.text
        corps = reponse.json()
        assert corps["fiche_der"] == {"complete": True, "manquants": []}
        assert corps["capital_social"] == 10000.0
        assert corps["niveau_conseil"] == 2
        assert corps["categorie_courtier"] == "c"
        assert corps["liens_financiers"] is None
        assert corps["rcs"] == "Paris"

    def test_patch_c_et_niveau_1_refuse_mais_autre_champ_passe(
        self, session: SessionSql, client: TestClient, admin: Utilisateur
    ) -> None:
        cabinet = make_cabinet(session)
        url = f"/api/v1/administration/cabinets/{cabinet.id}"
        reponse = client.patch(url, json={"categorie_courtier": "c", "niveau_conseil": 1})
        assert reponse.status_code == 422
        assert reponse.json()["erreur"]["code"] == "champs_invalides"
        cabinet.categorie_courtier = "c"
        cabinet.niveau_conseil = 1
        session.flush()
        assert client.patch(url, json={"rcs": "Lyon"}).status_code == 200

    def test_une_seule_moitie_recue_declenche_le_controle_c_et_1(
        self, session: SessionSql, client: TestClient, admin: Utilisateur
    ) -> None:
        cabinet = make_cabinet(session)
        cabinet.categorie_courtier = "c"
        cabinet.niveau_conseil = 2
        session.flush()
        url = f"/api/v1/administration/cabinets/{cabinet.id}"
        reponse = client.patch(url, json={"niveau_conseil": 1})
        assert reponse.status_code == 422
        assert list(reponse.json()["erreur"]["details"]) == ["niveau_conseil"]
        cabinet.categorie_courtier = "b"
        cabinet.niveau_conseil = 1
        session.flush()
        reponse = client.patch(url, json={"categorie_courtier": "c"})
        assert reponse.status_code == 422
        assert list(reponse.json()["erreur"]["details"]) == ["categorie_courtier"]

    def test_les_champs_a_defaut_ne_s_effacent_pas(
        self, session: SessionSql, client: TestClient, admin: Utilisateur
    ) -> None:
        cabinet = make_cabinet(session)
        url = f"/api/v1/administration/cabinets/{cabinet.id}"
        assert client.patch(url, json={"modes_remuneration": None}).status_code == 422
        assert client.patch(url, json={"encaisse_des_fonds": None}).status_code == 422
        assert client.patch(url, json={"niveau_conseil": 4}).status_code == 422
        # Une liste vide n'est pas un mode de rémunération, « combinaison »
        # n'en est plus un (migration 0146).
        assert client.patch(url, json={"modes_remuneration": []}).status_code == 422
        assert (
            client.patch(url, json={"modes_remuneration": ["combinaison"]}).status_code
            == 422
        )
        corps = client.patch(
            url,
            json={
                "modes_remuneration": ["honoraires", "commission"],
                "encaisse_des_fonds": True,
            },
        ).json()
        assert corps["modes_remuneration"] == ["honoraires", "commission"]
        assert corps["encaisse_des_fonds"] is True
        assert [m["champ"] for m in corps["fiche_der"]["manquants"]][-3:] == [
            "garantie_financiere_assureur",
            "garantie_financiere_numero",
            "remuneration_precision",
        ]

@pytest.fixture
def cabinet_dev(session: SessionSql, client: TestClient) -> Cabinet:
    """Le cabinet du CGP de test, fiche VIDÉE : la fixture `client` la
    complète pour toute la suite (un DER se crée partout ailleurs), ces
    tests-ci vérifient justement ce qui se passe sans elle."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    for champ, _ in fiche_cabinet.EXIGES:
        setattr(cabinet, champ, None)
    session.flush()
    return cabinet


class TestDerBloque:
    """Le DER ne se crée pas sur une fiche incomplète : 409
    `cabinet_incomplet` avec la liste, et le wizard le dit avant."""

    def test_le_der_refuse_avec_la_liste(
        self, session: SessionSql, client: TestClient, cabinet_dev: Cabinet
    ) -> None:
        personne = make_personne(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "der"},
        )
        assert reponse.status_code == 409, reponse.text
        erreur = reponse.json()["erreur"]
        assert erreur["code"] == "cabinet_incomplet"
        assert "Mon cabinet" in erreur["message"]
        assert erreur["details"]["manquants"][0]["champ"] == "forme_juridique"

    def test_le_der_passe_sur_une_fiche_complete(
        self, session: SessionSql, client: TestClient, cabinet_dev: Cabinet
    ) -> None:
        _completer(cabinet_dev)
        session.flush()
        personne = make_personne(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "der"},
        )
        assert reponse.status_code == 201, reponse.text

    def test_le_bilan_n_est_pas_bloque(
        self, session: SessionSql, client: TestClient, cabinet_dev: Cabinet, monkeypatch
    ) -> None:
        """Seul le DER dépend de la fiche cabinet : le bilan patrimonial se
        génère sur une fiche vide."""
        monkeypatch.setattr(
            "app.routers.reglementaire._bilan_compose",
            lambda session, utilisateur, personne_id: "<p>bilan</p>",
        )
        personne = make_personne(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "bilan_patrimonial"},
        )
        assert reponse.status_code == 201, reponse.text

    def test_les_candidats_le_disent_avant_le_gabarit(
        self, session: SessionSql, client: TestClient, cabinet_dev: Cabinet
    ) -> None:
        personne = make_personne(session)
        corps = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
            params={"famille": "client"},
        ).json()
        der = next(c for c in corps["attendus"] if c["type"] == "der")
        assert der["etat"] == "a_faire"
        assert der["motif"].startswith("Fiche cabinet incomplète : Forme juridique, Capital social et ")
        assert der["motif"].endswith("(Mon cabinet).")

        # Un brouillon de DER existe déjà (né vide, avant le composeur) : la
        # ligne reste « à finaliser » mais dit ce qui retient vraiment.
        from app.models.reglementaire import DocumentGenere

        brouillon = DocumentGenere(
            personne_id=personne.id, type="der", contenu_html="", statut="brouillon",
        )
        session.add(brouillon)
        session.flush()
        corps = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
            params={"famille": "client"},
        ).json()
        der = next(c for c in corps["attendus"] if c["type"] == "der")
        assert der["etat"] == "a_finaliser"
        assert der["motif"].startswith("Fiche cabinet incomplète")
        session.delete(brouillon)
        session.flush()

        _completer(cabinet_dev)
        session.flush()
        corps = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
            params={"famille": "client"},
        ).json()
        der = next(c for c in corps["attendus"] if c["type"] == "der")
        # La fiche est complète : le DER est composé, aucun
        # gabarit à attendre, « Générer » suffit.
        assert der["etat"] == "a_generer"
        assert der["motif"] is None


class TestMentionsDuPied:
    """Une pièce qui partirait sans une
    mention de son pied le dit en une ligne, sans rien bloquer."""

    def test_la_liste_par_document(self) -> None:
        cabinet = Cabinet(nom="Cabinet", forme_juridique="SAS", siren="123456789")
        manques = fiche_cabinet.mentions_manquantes(cabinet, "bilan_patrimonial")
        assert [m.champ for m in manques] == ["capital_social", "rcs", "adresse", "code_orias"]
        # Le DER et la lettre de mission gardent leur refus (409).
        assert fiche_cabinet.mentions_manquantes(cabinet, "der") == []
        assert fiche_cabinet.mentions_manquantes(cabinet, "lettre_mission") == []

    def test_la_ligne_d_envoi_le_dit_sans_bloquer(self) -> None:
        from app.models.reglementaire import DocumentGenere
        from app.services.enveloppe_signature import _dire_les_mentions

        cabinet = Cabinet(nom="Cabinet")
        ligne = {"etat": "a_generer", "motif": None}
        _dire_les_mentions(cabinet, "bilan_patrimonial", None, ligne)
        assert ligne["etat"] == "a_generer"
        assert ligne["motif"].startswith("Pied sans forme juridique, capital social et ")
        assert ligne["motif"].endswith("(Mon cabinet).")

        # Un motif plus urgent reste ; un document parti en signature est figé.
        urgent = {"etat": "a_faire", "motif": "Bilan patrimonial vide."}
        _dire_les_mentions(cabinet, "bilan_patrimonial", None, urgent)
        assert urgent["motif"] == "Bilan patrimonial vide."
        parti = {"etat": "envoye", "motif": None}
        _dire_les_mentions(
            cabinet, "bilan_patrimonial", DocumentGenere(statut="envoye_signature"), parti
        )
        assert parti["motif"] is None

        sigles = {"etat": "a_generer", "motif": None}
        _dire_les_mentions(
            _completer(Cabinet(nom="Cabinet"), siren=None, code_orias=None),
            "bilan_patrimonial", None, sigles,
        )
        assert sigles["motif"] == "Pied sans SIREN, code ORIAS (Mon cabinet)."
        a_faire = {"etat": "a_faire", "motif": None}
        _dire_les_mentions(cabinet, "rapport_adequation", None, a_faire)
        assert a_faire["motif"] is None

        complet = _completer(Cabinet(nom="Cabinet"))
        ligne = {"etat": "a_generer", "motif": None}
        _dire_les_mentions(complet, "bilan_patrimonial", None, ligne)
        assert ligne["motif"] is None


class TestVariablesDeRendu:
    def test_le_gabarit_voit_la_fiche_der(
        self, session: SessionSql, client: TestClient, cabinet_dev: Cabinet
    ) -> None:
        from app.services.reglementaire import variables_de_rendu

        _completer(cabinet_dev, mediateur_site="https://mediateur.test")
        session.flush()
        personne = make_personne(session)
        utilisateur = session.get(Utilisateur, personne.conseiller_id)
        variables = variables_de_rendu(session, utilisateur, personne.id, personne)
        cabinet = variables["cabinet"]
        assert cabinet["capital_social"] == "10\u202f000,00\u00a0€"
        assert cabinet["niveau_conseil"] == "2"
        assert cabinet["categorie_courtier"] == "c"
        assert cabinet["mediateur_email"] == "mediation@exemple.test"
        assert cabinet["mediateur_site"] == "https://mediateur.test"
        assert cabinet["encaisse_des_fonds"] is False
        assert "mediateur_contact" not in cabinet

