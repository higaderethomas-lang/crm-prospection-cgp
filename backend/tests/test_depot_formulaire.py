"""Formulaire public du portail : les COORDONNÉES confirmées par le client,
et la vue CGP de la soumission.

LE FORMULAIRE EST PRÉ-REMPLI. Ce que ces tests tiennent : le GET sert les
cinq coordonnées de LA personne du lien, et
rien d'autre - ni le profil, ni le score, ni les notes, ni l'état civil,
ni quoi que ce soit du conjoint.

Le questionnaire investisseur n'est pas dans ce formulaire : il se remplit
en rendez-vous, sur la fiche. Ce
qui reste testé ici, c'est qu'il ne revienne pas par la fenêtre - un
`questionnaire` envoyé par un front en cache est IGNORÉ, jamais refusé
(refuser ferait perdre au client des coordonnées justes)."""

from datetime import date

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.depot import SoumissionDepot
from app.routers import depot
from app.routers.depot import GardeParIp
from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot
from tests.factories import make_foyer, make_personne

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")


OFFENSIF = {
    "q5_reaction": "renforce",
    "q7_attitude_risque": "part_importante",
    "q8_placement": "C",
    "q9_loterie_tiers": "accepte",
    "q10_loterie_moitie": "accepte",
    "q19_pertes_acceptables": "jusqu_au_montant_investi",
    "q22_profil_risque_declare": "eleve",
}


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


def _lien(session: SessionSql) -> tuple:
    personne = make_personne(session, prenom="Luc")
    lien, jeton = lien_depot.creer_lien(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    return personne, lien, jeton


class TestOuvrir:
    def test_le_get_sert_les_coordonnees_courantes(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le formulaire s'ouvre pré-rempli de
        ce que le CRM sait, le client relit et valide : la double saisie
        ferait retaper à quelqu'un des coordonnées que son conseiller
        venait d'écrire, et un formulaire vide se remplit mal ou pas du
        tout. Ce que ça coûte, dit et accepté : un lien volé rend
        désormais ces cinq champs en clair."""
        personne, _, jeton = _lien(session)
        personne.email = "geraldine@exemple.com"
        personne.telephone = "0600000000"
        personne.adresse = "12 rue de la Bourse"
        personne.ville = "Lyon"
        personne.code_postal = "69002"
        session.flush()
        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert corps["formulaire"]["coordonnees"] == {
            "email": "geraldine@exemple.com",
            "telephone": "0600000000",
            "adresse": "12 rue de la Bourse",
            "ville": "Lyon",
            "code_postal": "69002",
        }

    def test_les_cinq_champs_et_pas_un_de_plus(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le pré-remplissage porte la LISTE BLANCHE d'écriture, pas la
        ligne CRM. Le profil de risque, le score, les notes et l'état civil
        (nom, prénom hors accueil, date de naissance) restent chez le
        conseiller : ce sont des données de conseil, pas des coordonnées à
        faire relire."""
        personne, _, jeton = _lien(session)
        personne.notes_objectifs = "Grosse capacité d'épargne, à travailler"
        personne.date_naissance = date(1980, 3, 14)
        personne.profession = "Gérante de fonds"
        session.flush()
        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert set(corps["formulaire"]["coordonnees"]) == {
            "email", "telephone", "adresse", "ville", "code_postal",
        }
        texte = str(corps)
        for secret in (
            "Grosse capacité", "1980-03-14", "Gérante de fonds", personne.nom,
        ):
            assert secret not in texte
        assert "profil" not in texte and "sri" not in texte.lower()

    def test_rien_de_l_autre_personne_du_foyer(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """UN LIEN PORTE SUR UNE PERSONNE, et le pré-remplissage n'y change
        rien. Le bilan est commun au foyer mais les coordonnées
        sont personnelles : le conjoint a son propre lien, ou il n'en a
        pas."""
        geraldine = make_personne(session, nom="VASSEUR", prenom="Géraldine")
        pierre = make_personne(session, nom="VASSEUR", prenom="Pierre")
        make_foyer(session, geraldine, pierre)
        geraldine.telephone = "0600000000"
        pierre.email = "pierre@exemple.com"
        pierre.telephone = "0611111111"
        pierre.adresse = "8 avenue du Conjoint"
        session.flush()
        _, jeton = lien_depot.creer_lien(
            session, geraldine.id, cree_par=ID_UTILISATEUR_DEV
        )
        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert corps["formulaire"]["coordonnees"]["telephone"] == "0600000000"
        texte = str(corps)
        for secret in ("pierre@exemple.com", "0611111111", "8 avenue du Conjoint"):
            assert secret not in texte

    def test_un_lien_revoque_ne_sert_aucune_coordonnee(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le pré-remplissage augmente ce qu'un jeton VALIDE donne ; il
        n'élargit pas qui obtient un jeton valide. Lien mort : le corps
        unique du lien mort, rien d'autre."""
        personne, lien, jeton = _lien(session)
        personne.telephone = "0600000000"
        lien_depot.revoquer_liens(session, personne.id)
        session.flush()
        reponse = client_anonyme.get(f"/api/v1/depot/{jeton}")
        assert reponse.status_code == 404
        assert "0600000000" not in reponse.text

    def test_une_personne_sans_coordonnees_ouvre_un_formulaire_vide(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """La clé est TOUJOURS servie, les valeurs sont nulles : un front
        qui teste la présence de la clé ne doit pas confondre « champ
        inconnu du serveur » et « champ que le conseiller n'a pas rempli »."""
        personne, _, jeton = _lien(session)
        personne.email = None
        session.flush()
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").json()["formulaire"][
            "coordonnees"
        ] == {
            "email": None, "telephone": None, "adresse": None,
            "ville": None, "code_postal": None,
        }

    def test_aucun_questionnaire_ne_sort_par_le_portail(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Les questionnaires ne font pas partie de ce CRM : la page publique
        n'en porte aucun."""
        _, _, jeton = _lien(session)
        assert "questionnaires" not in client_anonyme.get(f"/api/v1/depot/{jeton}").json()


class TestSoumettre:
    def test_les_coordonnees_ecrivent_la_personne(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le client fait foi (régime MBK n°1) : valeur non vide écrite,
        valeur absente ou vide sans effet, champ hors liste ignoré."""
        personne, _, jeton = _lien(session)
        personne.ville = "Lyon"
        session.flush()
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={
                "coordonnees": {
                    "telephone": " 0611223344 ",
                    "ville": "",
                    "nom": "Pirate",
                }
            },
        )
        assert reponse.status_code == 201, reponse.text
        session.expire_all()
        assert personne.telephone == "0611223344"
        assert personne.ville == "Lyon"
        assert personne.nom != "Pirate"

    def test_un_champ_vide_par_le_client_ne_supprime_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """LE SENS D'UN CHAMP VIDÉ, avec le pré-remplissage : vider n'efface
        pas, corriger corrige.

        Un formulaire pré-rempli rend un champ effacé ambigu : « je n'ai pas
        d'adresse » ou un doigt qui a glissé. On garde. Le portail est la
        seule surface sans compte du produit : elle peut CORRIGER une
        donnée, pas la détruire. Un pouce sur le mauvais champ effacerait
        l'email par lequel on lui renvoie un lien, sans annulation
        possible, sans que le conseiller en soit averti. Le client qui n'a
        vraiment plus d'adresse le dit à son conseiller."""
        personne, _, jeton = _lien(session)
        personne.email = "geraldine@exemple.com"
        personne.telephone = "0600000000"
        session.flush()
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"coordonnees": {"email": "", "telephone": "0611223344"}},
        )
        assert reponse.status_code == 201, reponse.text
        session.expire_all()
        assert personne.email == "geraldine@exemple.com"
        assert personne.telephone == "0611223344"

    def test_le_questionnaire_envoye_par_un_front_en_cache_est_IGNORE(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Ignoré, jamais refusé. Des mails déjà partis
        pointent vers cette page et un front resté en cache enverra encore
        ses réponses : les refuser en 422 ferait perdre au client des
        coordonnées justes à cause d'un champ dont nous ne voulons plus."""
        personne, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"coordonnees": {"ville": "Lyon"}, "questionnaire": OFFENSIF},
        )
        assert reponse.status_code == 201, reponse.text
        session.expire_all()
        assert personne.ville == "Lyon"
        soumission = session.execute(
            sa.select(SoumissionDepot).where(
                SoumissionDepot.personne_id == personne.id
            )
        ).scalar_one()
        assert soumission.coordonnees == {"ville": "Lyon"}

    def test_l_accuse_ne_liste_plus_de_questions_restantes(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"coordonnees": {"ville": "Lyon"}},
        )
        assert reponse.json() == {"recu": True, "champs_manquants": []}

    def test_retour_chariot_et_saut_de_ligne_refuses(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Une valeur multi-ligne n'a rien à faire dans une coordonnée :
        écrite sur la personne, elle ressortirait un jour dans un en-tête
        de mail (injection SMTP différée)."""
        _, _, jeton = _lien(session)
        for hostile in (
            "0600000000\r\nBcc: pirate@mal.test",
            "Paris\ninjection",
            "a@b.fr\r",
        ):
            reponse = client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                json={"coordonnees": {"telephone": hostile}},
            )
            assert reponse.status_code == 422, hostile
            assert reponse.json()["code"] == "champs_invalides"

    def test_email_sans_arobase_refuse(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"coordonnees": {"email": "pas-un-mail"}},
        )
        assert reponse.status_code == 422

    def test_les_formes_que_l_api_du_cgp_refuse_sont_refusees(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le portail ne pose pas ce que l'API du conseiller refuse :
        `jean@` et `ivan caron@mail` en e-mail, `abc` en
        téléphone, `ABCDE` en code postal, du balisage et un emoji en ville,
        ne se rangent pas sur la personne sous « C'est enregistré, merci. ». Cet
        e-mail reçoit tous les mails automatiques."""
        personne, _, jeton = _lien(session)
        for champ, valeur in (
            ("email", "jean@"),
            ("email", "ivan caron@mail"),
            ("telephone", "abc"),
            ("telephone", "12"),
            ("code_postal", "ABCDE"),
            ("ville", "<b>Lyon</b> 🏙️"),
        ):
            reponse = client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                json={"coordonnees": {champ: valeur}},
            )
            assert reponse.status_code == 422, (champ, valeur)
            assert reponse.json()["code"] == "champs_invalides"
        session.expire_all()
        assert personne.email != "jean@"

    def test_les_coordonnees_invraisemblables_sont_refusees(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Six chiffres ne font pas un téléphone, un chiffre répété non plus,
        et un code postal d'aucun département ne passe pas."""
        personne, _, jeton = _lien(session)
        for champ, valeur in (
            ("telephone", "0612345"),
            ("telephone", "0000000000"),
            ("telephone", "00 00 00 00 00"),
            ("telephone", "+33 1"),
            ("code_postal", "96000"),
            ("code_postal", "00000"),
            ("code_postal", "97000"),
            ("code_postal", "98300"),
        ):
            reponse = client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                json={"coordonnees": {champ: valeur}},
            )
            assert reponse.status_code == 422, (champ, valeur)
            assert reponse.json()["code"] == "champs_invalides"
        session.expire_all()
        assert personne.code_postal != "96000"
        for champ, valeur in (
            ("telephone", "0033 6 11 22 33 44"),
            ("code_postal", "97100"),
            ("code_postal", "98000"),
            ("code_postal", "20000"),
        ):
            reponse = client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                json={"coordonnees": {champ: valeur}},
            )
            assert reponse.status_code == 201, (champ, valeur, reponse.text)

    def test_les_formes_ordinaires_passent(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """L'envers de la garde : les écritures réelles d'un client français
        ou frontalier ne doivent pas tomber."""
        personne, _, jeton = _lien(session)
        for champ, valeur in (
            ("email", "jean.dupont+banque@exemple.fr"),
            ("telephone", "+33 6 11 22 33 44"),
            ("telephone", "06.11.22.33.44"),
            ("telephone", "(0)6-11-22-33-44"),
            ("code_postal", "75015"),
            ("code_postal", "L-1150"),
            ("ville", "L'Haÿ-les-Roses"),
            ("ville", "Paris 15e"),
            ("ville", "Saint-Étienne"),
        ):
            reponse = client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                json={"coordonnees": {champ: valeur}},
            )
            assert reponse.status_code == 201, (champ, valeur, reponse.text)
        session.expire_all()
        assert personne.ville == "Saint-Étienne"

    def test_le_refus_nomme_le_champ_dans_les_mots_du_client(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le message d'un refus de coordonnée est LU PAR LE CLIENT FINAL.

        Il rendait « Demande mal formée. », affiché tel quel sous le
        formulaire : du jargon, qui ne nomme aucun des cinq champs partis
        ensemble. Le commentaire du code posait que ce 422 était
        inatteignable (« seul un corps forgé arrive ici ») ; c'est faux, un
        `type="email"` ne bloque pas la soumission. Une phrase par champ,
        qui dit lequel et ce qu'il faut corriger."""
        _, _, jeton = _lien(session)
        attendus = {
            "email": "Cette adresse e-mail ne semble pas valide.",
            "telephone": "Ce numéro de téléphone ne semble pas valide.",
            "ville": "Ce nom de ville ne semble pas valide.",
        }
        for champ, message in attendus.items():
            reponse = client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                # Multi-ligne : inexploitable pour les cinq champs, y compris
                # ceux qui n'ont pas de forme propre à vérifier.
                json={"coordonnees": {champ: "Lyon\ninjection"}},
            )
            assert reponse.status_code == 422, champ
            assert reponse.json()["message"] == message, champ
            assert "mal formée" not in reponse.json()["message"]

    def test_lien_mort_rend_le_corps_unique(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        reponse = client_anonyme.post(
            "/api/v1/depot/jeton-inconnu/formulaire", json={}
        )
        assert reponse.status_code == 404
        assert reponse.json()["code"] == "lien_invalide"

    def test_la_soumission_ne_consomme_pas_le_lien(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Écart MBK assumé : le lien sert aussi au dépôt de pièces."""
        _, _, jeton = _lien(session)
        assert (
            client_anonyme.post(
                f"/api/v1/depot/{jeton}/formulaire",
                json={"questionnaire": OFFENSIF},
            ).status_code
            == 201
        )
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200


class TestCorpsForges:
    """La seule surface non authentifiée ne sort JAMAIS en
    500 sur un corps forgé, et ne stocke jamais un JSONB gonflé."""

    @pytest.mark.parametrize(
        "questionnaire",
        [
            {"q8_placement": ["A"]},
            {"q1_produits_detenus": [["livrets"]]},
            {"q4_operations_12_mois": {"actions": ["1_a_5"]}},
            {"q4_operations_12_mois": {42: "aucune"}},
            {"q5_deja_en_perte": "oui"},
            {"q1_produits_detenus": ["livrets"] * 500},
        ],
    )
    def test_un_questionnaire_forge_est_ignore_sans_500(
        self, client_anonyme: TestClient, session: SessionSql, questionnaire
    ) -> None:
        """Le champ n'est plus lu : un corps forgé ne
        peut donc plus ni faire tomber le serveur ni gonfler le JSONB, il
        est simplement jeté. C'est une surface d'attaque en moins, pas un
        contrôle en moins."""
        personne, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"questionnaire": questionnaire},
        )
        assert reponse.status_code == 201, reponse.text
        soumission = session.execute(
            sa.select(SoumissionDepot).where(SoumissionDepot.personne_id == personne.id)
        ).scalars().one()
        assert soumission.coordonnees == {}

    @pytest.mark.parametrize(
        "coordonnees",
        [
            {"email": ["a@b.fr"]},
            {"telephone": {"num": "06"}},
            {"ville": 42},
        ],
    )
    def test_des_coordonnees_de_type_faux_ne_font_pas_tomber(
        self, client_anonyme: TestClient, session: SessionSql, coordonnees
    ) -> None:
        """Les coordonnées, elles, sont toujours lues : c'est là que le
        contrôle doit tenir."""
        _, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"coordonnees": coordonnees},
        )
        assert reponse.status_code in (201, 422), reponse.text
        assert reponse.status_code != 500


def test_l_adresse_ecrit_la_personne(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    """La ligne de voie est dans la liste blanche : la ville et le code
    postal sans la rue ne suffisent pas, un dossier d'entrée en relation
    sans adresse n'en est pas un.
    Le client fait foi, comme pour les autres coordonnées."""
    personne, _, jeton = _lien(session)
    personne.adresse = "8 avenue Ancienne"
    session.flush()
    reponse = client_anonyme.post(
        f"/api/v1/depot/{jeton}/formulaire",
        json={"coordonnees": {"adresse": "  12 rue de la Bourse  "}},
    )
    assert reponse.status_code == 201, reponse.text
    session.expire_all()
    # Le client fait foi : le portail ÉCRASE, contrairement au miroir de la
    # fiche qui ne fait que poser.
    assert personne.adresse == "12 rue de la Bourse"


def test_une_adresse_multiligne_est_refusee(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    """Même garde que les autres coordonnées : ces valeurs ressortiront un
    jour dans des en-têtes de mail, une injection se coupe à l'entrée."""
    _, _, jeton = _lien(session)
    assert (
        client_anonyme.post(
            f"/api/v1/depot/{jeton}/formulaire",
            json={"coordonnees": {"adresse": "12 rue\nBcc: pirate@exemple.com"}},
        ).status_code
        == 422
    )
