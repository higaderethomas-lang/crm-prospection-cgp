"""Modèles de mails personnalisables et signature libre.

Deux étages de résolution seulement : le modèle du CGP s'il l'a réécrit,
le texte par défaut du code sinon. Ici : la résolution, la validation des
variables, la réinitialisation, la signature, et le fait que la FILE
AUTOMATIQUE compose bien avec le modèle personnalisé.
"""

from datetime import date, timedelta

import pytest
import sqlalchemy as sa

from app.models.emails import EmailProgramme, TemplateMail
from app.services import mails_rdv, templates_mails
from tests.socle import ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_conformite_cochee,
    make_prospect_avec_opportunite,
)

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")


def _prospect_r0(session):
    """Prospect à l'étape r0, prêt à avancer vers r1 (mêmes conditions que
    `test_emails_programmes`)."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
    make_conformite_cochee(session, opportunite)
    return personne, opportunite


def _avancer(client, personne_id, date_rdv=None):
    reponse = client.patch(
        f"/api/v1/prospects/{personne_id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": (date_rdv or aujourdhui_paris() + timedelta(days=10)).isoformat(),
        },
    )
    assert reponse.status_code == 200, reponse.text


def _confirmation(session, personne_id):
    return session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.type == "confirmation_rdv",
            EmailProgramme.statut == "en_attente",
        )
    ).scalar_one()


class TestResolution:
    def test_sans_personnalisation_le_defaut_du_code_est_rendu(
        self, session, utilisateur_dev
    ):
        modele = templates_mails.resoudre(session, utilisateur_dev.id, "r0")
        assert modele.personnalise is False
        assert modele.maj_le is None
        assert modele.objet == templates_mails.DEFAUTS["r0"]["objet"]
        assert modele.corps == templates_mails.DEFAUTS["r0"]["corps"]

    def test_le_personnalise_prime_sur_le_defaut(self, session, utilisateur_dev):
        templates_mails.enregistrer(
            session, utilisateur_dev.id, "r0", "Mon objet", "{bonjour_prenom}\n\nÀ moi."
        )
        modele = templates_mails.resoudre(session, utilisateur_dev.id, "r0")
        assert modele.personnalise is True
        assert modele.objet == "Mon objet"
        assert modele.corps == "{bonjour_prenom}\n\nÀ moi."
        assert modele.maj_le is not None

    def test_le_modele_d_un_cgp_ne_deborde_pas_sur_un_autre(
        self, session, utilisateur_dev
    ):
        from tests.factories import make_utilisateur

        autre = make_utilisateur(session)
        templates_mails.enregistrer(
            session, utilisateur_dev.id, "r1", "À moi", "{bonjour_prenom}"
        )
        assert templates_mails.resoudre(session, autre.id, "r1").personnalise is False

    def test_les_six_cles_sortent_dans_l_ordre_du_pipe(
        self, session, utilisateur_dev
    ):
        modeles = templates_mails.resoudre_tous(session, utilisateur_dev.id)
        assert [m.cle for m in modeles] == [
            "r_moins_1", "r0", "r1", "r2", "r_sign", "rappel_veille",
        ]
        assert all(m.libelle for m in modeles)
        assert all(m.personnalise is False for m in modeles)

    def test_reinitialiser_efface_la_ligne_et_rend_le_defaut(
        self, session, utilisateur_dev
    ):
        templates_mails.enregistrer(
            session, utilisateur_dev.id, "r1", "Mon objet", "{bonjour_prenom}"
        )
        modele = templates_mails.reinitialiser(session, utilisateur_dev.id, "r1")
        assert modele.personnalise is False
        assert modele.objet == templates_mails.DEFAUTS["r1"]["objet"]
        assert (
            session.execute(
                sa.select(TemplateMail).where(
                    TemplateMail.utilisateur_id == utilisateur_dev.id
                )
            ).scalars().all()
            == []
        )

    def test_reinitialiser_un_modele_deja_par_defaut_ne_casse_rien(
        self, session, utilisateur_dev
    ):
        assert (
            templates_mails.reinitialiser(session, utilisateur_dev.id, "r1").objet
            == templates_mails.DEFAUTS["r1"]["objet"]
        )


class TestVariables:
    def test_une_variable_inconnue_est_refusee(self, session, utilisateur_dev):
        with pytest.raises(templates_mails.VariablesInconnues) as leve:
            templates_mails.enregistrer(
                session, utilisateur_dev.id, "r0", "Objet", "Le {dat} du RDV."
            )
        assert leve.value.inconnues == ["{dat}"]

    def test_les_quatre_variables_connues_passent(self, session, utilisateur_dev):
        corps = "{bonjour_prenom}\n{date}\n{lien_depot}\n{signature}"
        modele = templates_mails.enregistrer(
            session, utilisateur_dev.id, "r0", "Objet", corps
        )
        assert modele.corps == corps

    def test_seule_la_nouvelle_variable_du_bonjour_est_proposee(self):
        """`{salutation}` a été renommée `{bonjour_prenom}`. L'écran n'en
        propose plus qu'une : deux noms pour un même effet, le CGP se
        demanderait laquelle prendre."""
        assert "{bonjour_prenom}" in templates_mails.VARIABLES
        assert "{salutation}" not in templates_mails.VARIABLES

    def test_l_ancienne_variable_reste_acceptee_a_l_enregistrement(
        self, session, utilisateur_dev
    ):
        """Un CGP qui rouvre le modèle enregistré hier et le réenregistre
        sans y toucher ne doit pas se prendre un 422 sur un nom que nous
        avons changé sous lui."""
        modele = templates_mails.enregistrer(
            session, utilisateur_dev.id, "r0", "Objet", "{salutation}\n\nÀ moi."
        )
        assert modele.corps == "{salutation}\n\nÀ moi."

    def test_l_objet_n_accepte_aucune_variable(self, session, utilisateur_dev):
        """L'objet ne passe pas par la substitution : il est seulement
        préfixé des deux noms. Un `{date}` y partirait en clair."""
        with pytest.raises(templates_mails.VariablesInconnues) as leve:
            templates_mails.enregistrer(
                session, utilisateur_dev.id, "r0", "RDV du {date}", "{bonjour_prenom}"
            )
        assert leve.value.inconnues == ["{date}"]

    def test_rien_n_est_ecrit_quand_la_validation_refuse(
        self, session, utilisateur_dev
    ):
        with pytest.raises(templates_mails.VariablesInconnues):
            templates_mails.enregistrer(
                session, utilisateur_dev.id, "r0", "Objet", "{inconnue}"
            )
        assert templates_mails.resoudre(
            session, utilisateur_dev.id, "r0"
        ).personnalise is False

    def test_le_champ_libre_entre_crochets_n_est_pas_une_variable(
        self, session, utilisateur_dev
    ):
        """« [votre profession] » du R-1 : des crochets,
        pas des accolades, la validation ne s'en mêle pas."""
        assert templates_mails.variables_inconnues(
            "à destination de [votre profession]", templates_mails.VARIABLES
        ) == []


class TestSignature:
    def test_signature_calculee_par_defaut(self, session, utilisateur_dev):
        utilisateur_dev.telephone = "06 12 34 56 78"
        utilisateur_dev.signature_mail = None
        session.flush()
        signature = templates_mails.signature_resolue(session, utilisateur_dev)
        assert signature.personnalisee is False
        assert signature.texte.endswith("Conseiller en gestion de patrimoine\n06 12 34 56 78")

    def test_signature_libre_utilisee_telle_quelle(self, session, utilisateur_dev):
        utilisateur_dev.signature_mail = "Henri\nAssocié\n06 00 00 00 00"
        session.flush()
        signature = templates_mails.signature_resolue(session, utilisateur_dev)
        assert signature.personnalisee is True
        assert signature.texte == "Henri\nAssocié\n06 00 00 00 00"

    def test_signature_blanche_retombe_sur_la_calculee(
        self, session, utilisateur_dev
    ):
        """Un textarea vidé arrive en chaîne d'espaces : c'est « pas de
        signature libre », jamais un mail signé de rien."""
        utilisateur_dev.signature_mail = "   \n  "
        session.flush()
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert resolue.personnalisee is False

    def test_cgp_inconnu_garde_la_signature_calculee(self, session):
        signature = templates_mails.signature_resolue(session, None)
        assert signature.personnalisee is False
        assert signature.texte == "Conseiller en gestion de patrimoine"


class TestFileAutomatique:
    """Le chemin unique : la file compose avec ce que la résolution
    rend, modèle personnalisé et signature libre compris."""

    def test_la_confirmation_utilise_le_modele_personnalise(
        self, client, session, utilisateur_dev
    ):
        templates_mails.enregistrer(
            session,
            utilisateur_dev.id,
            "r1",
            "Notre rendez-vous",
            "{bonjour_prenom}\n\nRendez-vous le {date}.\n\n{signature}",
        )
        personne, _ = _prospect_r0(session)
        _avancer(client, personne.id, date_rdv=date(2027, 3, 5))
        confirmation = _confirmation(session, personne.id)
        assert confirmation.sujet.endswith(" - Notre rendez-vous")
        assert "Rendez-vous le 5 mars 2027." in confirmation.corps
        assert "Préconisation d'investissement" not in confirmation.sujet

    def test_un_modele_a_l_ancienne_variable_rend_toujours_le_bonjour(
        self, client, session, utilisateur_dev
    ):
        """LE test de non-régression du renommage : un modèle
        enregistré avant porte `{salutation}` en base. Le jour où la
        substitution cesse de la comprendre, le client reçoit
        « {salutation} » en clair, et personne ne le voit avant lui."""
        templates_mails.enregistrer(
            session,
            utilisateur_dev.id,
            "r1",
            "Notre rendez-vous",
            "{salutation}\n\nRendez-vous le {date}.\n\n{signature}",
        )
        personne, _ = _prospect_r0(session)
        _avancer(client, personne.id)
        corps = _confirmation(session, personne.id).corps
        assert "{salutation}" not in corps
        assert corps.startswith(f"Bonjour {personne.prenom},")

    def test_la_confirmation_porte_la_signature_libre(
        self, client, session, utilisateur_dev
    ):
        utilisateur_dev.signature_mail = "Henri BERTIN\nAssocié fondateur"
        session.flush()
        personne, _ = _prospect_r0(session)
        _avancer(client, personne.id)
        confirmation = _confirmation(session, personne.id)
        # La signature libre ne se fige plus dans le corps :
        # la file garde la variable, l'envoi la substitue. Ce qui est
        # vérifié ici, c'est donc que la RÉSOLUTION rend bien la sienne.
        assert confirmation.corps.endswith("{signature}")
        assert templates_mails.signature_resolue(
            session, utilisateur_dev
        ).texte == "Henri BERTIN\nAssocié fondateur"

    def test_le_lien_de_depot_ajoute_a_une_etape_qui_n_en_portait_pas(
        self, client, session, utilisateur_dev
    ):
        """Le R1 par défaut ne porte pas de lien ; un CGP qui pose l'ancre
        dans SON modèle reçoit l'URL du portail dans le mail rendu."""
        templates_mails.enregistrer(
            session,
            utilisateur_dev.id,
            "r1",
            "Objet",
            "{bonjour_prenom}\n\nÀ déposer ici -> {lien_depot}\n\n{signature}",
        )
        personne, _ = _prospect_r0(session)
        _avancer(client, personne.id)
        corps = _confirmation(session, personne.id).corps
        assert "{lien_depot}" not in corps
        assert "À déposer ici -> http" in corps

    def test_le_rappel_de_la_veille_suit_le_modele_personnalise(
        self, client, session, utilisateur_dev
    ):
        templates_mails.enregistrer(
            session,
            utilisateur_dev.id,
            "rappel_veille",
            "Petit rappel",
            "{bonjour_prenom}\n\nÀ demain, le {date}.\n\n{signature}",
        )
        personne, _ = _prospect_r0(session)
        _avancer(client, personne.id, date_rdv=aujourdhui_paris() + timedelta(days=10))
        rappel = session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "rappel_veille",
            )
        ).scalar_one()
        assert rappel.sujet.endswith(" - Petit rappel")
        assert "À demain, le " in rappel.corps


class TestEndpoints:
    """Lire les modèles effectifs, en enregistrer un, le remettre
    par défaut, et la signature au même endroit."""

    def test_lecture_sans_personnalisation(self, client):
        reponse = client.get("/api/v1/reglages/mails-rdv")
        assert reponse.status_code == 200, reponse.text
        corps = reponse.json()
        assert [v["cle"] for v in corps["variables"]] == [
            "{bonjour_prenom}", "{date}", "{lien_depot}", "{signature}",
        ]
        assert all(v["description"] for v in corps["variables"])
        assert [m["cle"] for m in corps["modeles"]] == list(templates_mails.CLES)
        assert all(m["personnalise"] is False for m in corps["modeles"])
        assert corps["signature"]["personnalisee"] is False
        assert "Conseiller en gestion de patrimoine" in corps["signature"]["texte"]

    def test_enregistrer_un_modele_le_rend_personnalise(self, client):
        reponse = client.put(
            "/api/v1/reglages/mails-rdv/modeles/r0",
            json={"objet": "Notre bilan", "corps": "{bonjour_prenom}\n\n{signature}"},
        )
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["personnalise"] is True
        assert reponse.json()["maj_le"] is not None
        modeles = client.get("/api/v1/reglages/mails-rdv").json()["modeles"]
        r0 = next(m for m in modeles if m["cle"] == "r0")
        assert r0["objet"] == "Notre bilan"
        assert r0["personnalise"] is True
        # Les autres clés ne bougent pas.
        assert all(m["personnalise"] is False for m in modeles if m["cle"] != "r0")

    def test_reenregistrer_remplace_sans_doubler(self, client, session):
        for objet in ("Premier", "Second"):
            reponse = client.put(
                "/api/v1/reglages/mails-rdv/modeles/r0",
                json={"objet": objet, "corps": "{bonjour_prenom}"},
            )
            assert reponse.status_code == 200, reponse.text
        lignes = session.execute(
            sa.select(TemplateMail).where(
                TemplateMail.utilisateur_id == ID_UTILISATEUR_DEV,
                TemplateMail.cle == "r0",
            )
        ).scalars().all()
        assert len(lignes) == 1
        assert lignes[0].objet == "Second"

    def test_variable_inconnue_refusee_en_422(self, client):
        reponse = client.put(
            "/api/v1/reglages/mails-rdv/modeles/r0",
            json={"objet": "Objet", "corps": "Le {dat} du RDV"},
        )
        assert reponse.status_code == 422, reponse.text
        erreur = reponse.json()["erreur"]
        assert erreur["code"] == "variable_inconnue"
        assert erreur["details"]["inconnues"] == ["{dat}"]
        assert "{dat}" in erreur["message"]

    def test_reinitialiser_rend_le_defaut(self, client):
        client.put(
            "/api/v1/reglages/mails-rdv/modeles/r0",
            json={"objet": "Notre bilan", "corps": "{bonjour_prenom}"},
        )
        reponse = client.delete("/api/v1/reglages/mails-rdv/modeles/r0")
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["personnalise"] is False
        assert reponse.json()["objet"] == templates_mails.DEFAUTS["r0"]["objet"]

    def test_cle_inconnue_en_404(self, client):
        assert (
            client.put(
                "/api/v1/reglages/mails-rdv/modeles/r42",
                json={"objet": "Objet", "corps": "{bonjour_prenom}"},
            ).status_code
            == 404
        )
        assert (
            client.delete("/api/v1/reglages/mails-rdv/modeles/r42").status_code == 404
        )

    def test_relance_pieces_n_est_pas_editable(self, client):
        """Les relances composent leur corps avec la liste
        des pièces manquantes : elles ne sont pas dans les clés éditables."""
        assert (
            client.delete(
                "/api/v1/reglages/mails-rdv/modeles/relance_pieces"
            ).status_code
            == 404
        )

    def test_poser_puis_reinitialiser_la_signature(
        self, client, session, utilisateur_dev
    ):
        # La fixture `client` complète la fiche du cabinet de dev (le DER
        # l'exige). Ce test lit la signature, pas les
        # mentions : on les retire pour garder « rien à hériter ».
        from app.models.organisation import Cabinet
        from tests.socle import ID_CABINET_DEV
        from app.services.mentions_legales import CHAMPS_DECLENCHEURS

        cabinet = session.get(Cabinet, ID_CABINET_DEV)
        for champ in CHAMPS_DECLENCHEURS:
            setattr(cabinet, champ, None)
        session.flush()

        reponse = client.put(
            "/api/v1/reglages/mails-rdv/signature",
            json={"signature": "Henri BERTIN\nAssocié fondateur"},
        )
        assert reponse.status_code == 200, reponse.text
        assert reponse.json() == {
            "texte": "Henri BERTIN\nAssocié fondateur",
            "personnalisee": True,
            # La signature libre reste du TEXTE : son HTML n'en est que la
            # conversion, et elle n'a pas de champs structurés.
            "html": "Henri BERTIN<br>Associé fondateur",
            "structuree": None,
            # Le cabinet de dev ne porte aucune mention réglementaire :
            # rien à hériter. Servi quand même, l'écran s'en sert
            # pour dire ce qu'il reprendrait.
            "mentions_cabinet": "",
        }
        session.refresh(utilisateur_dev)
        assert utilisateur_dev.signature_mail == "Henri BERTIN\nAssocié fondateur"

        reponse = client.delete("/api/v1/reglages/mails-rdv/signature")
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["personnalisee"] is False
        assert "Conseiller en gestion de patrimoine" in reponse.json()["texte"]
        session.refresh(utilisateur_dev)
        assert utilisateur_dev.signature_mail is None

    def test_signature_avec_variable_refusee(self, client):
        reponse = client.put(
            "/api/v1/reglages/mails-rdv/signature",
            json={"signature": "Henri, le {date}"},
        )
        assert reponse.status_code == 422, reponse.text
        assert reponse.json()["erreur"]["code"] == "variable_inconnue"

    def test_signature_vide_refusee(self, client):
        """Vider la signature se fait par Réinitialiser, pas par un PUT
        blanc : l'écran doit dire ce qui signera les mails."""
        reponse = client.put(
            "/api/v1/reglages/mails-rdv/signature", json={"signature": "   "}
        )
        assert reponse.status_code == 422

    def test_les_reglages_sont_personnels(self, client, session, utilisateur_dev):
        """Un CGP ne lit et n'écrit que les siens : l'utilisateur du jeton
        est le seul périmètre, aucun identifiant ne circule."""
        from tests.factories import make_utilisateur

        autre = make_utilisateur(session)
        templates_mails.enregistrer(
            session, autre.id, "r0", "Chez lui", "{bonjour_prenom}"
        )
        modeles = client.get("/api/v1/reglages/mails-rdv").json()["modeles"]
        assert next(m for m in modeles if m["cle"] == "r0")["personnalise"] is False


class TestAncreVisio:
    """L'ancre du lien de visioconférence.

    Elle n'est PAS une variable de modèle : la file automatique ne
    crée aucun événement, un modèle qui la porterait enverrait
    « {lien_visio} » en clair chez le client. Elle ne vit que dans le corps
    composé à la main de la modale, où l'envoi immédiat la résout
    toujours.
    """

    def test_un_modele_qui_porte_l_ancre_de_visio_est_refuse(self, client):
        reponse = client.put(
            "/api/v1/reglages/mails-rdv/modeles/r0",
            json={
                "objet": "Notre bilan",
                "corps": "{bonjour_prenom}\n\nVisio : {lien_visio}\n\n{signature}",
            },
        )
        assert reponse.status_code == 422, reponse.text
        assert reponse.json()["erreur"]["code"] == "variable_inconnue"

    def test_l_ancre_n_est_pas_proposee_a_l_ecran(self, client):
        variables = client.get("/api/v1/reglages/mails-rdv").json()["variables"]
        assert "{lien_visio}" not in [v["cle"] for v in variables]

    def test_le_lien_remplace_l_ancre(self):
        corps = mails_rdv.poser_lien_visio(
            "Bonjour,\n\nVisio : {lien_visio}\n\nÀ jeudi.",
            "https://meet.google.com/abc-defg-hij",
        )
        assert "Visio : https://meet.google.com/abc-defg-hij" in corps
        assert "{lien_visio}" not in corps

    def test_sans_lien_la_ligne_disparait_avec_sa_ligne_vide(self):
        corps = mails_rdv.poser_lien_visio(
            "Bonjour,\n\nVisio : {lien_visio}\n\nÀ jeudi.", None
        )
        assert corps == "Bonjour,\n\nÀ jeudi."

    def test_un_corps_sans_ancre_ne_bouge_pas(self):
        corps = "Bonjour,\n\nÀ jeudi."
        assert mails_rdv.poser_lien_visio(corps, "https://meet.google.com/x") == corps


class TestAncreAdresse:
    """L'ancre de l'adresse du rendez-vous.

    Le modèle peut porter le lien de visio ou l'adresse, quand le rendez-vous
    se tient au domicile de la personne. Présentiel OU visio, jamais les
    deux : le corps porte l'une ou l'autre ancre.

    Même statut que `{lien_visio}` : pas une variable de modèle. La file
    automatique ne sait pas où se tient le rendez-vous, un modèle qui
    la porterait enverrait « {adresse} » en clair chez le client.
    """

    def test_un_modele_qui_porte_l_ancre_d_adresse_est_refuse(self, client):
        reponse = client.put(
            "/api/v1/reglages/mails-rdv/modeles/r0",
            json={
                "objet": "Notre bilan",
                "corps": "{bonjour_prenom}\n\nAdresse : {adresse}\n\n{signature}",
            },
        )
        assert reponse.status_code == 422, reponse.text
        assert reponse.json()["erreur"]["code"] == "variable_inconnue"

    def test_l_adresse_remplace_l_ancre(self):
        corps = mails_rdv.poser_adresse(
            "Bonjour,\n\nAdresse : {adresse}\n\nÀ jeudi.",
            "12 rue de la Paix, 75002 Paris",
        )
        assert "Adresse : 12 rue de la Paix, 75002 Paris" in corps
        assert "{adresse}" not in corps

    def test_sans_adresse_la_ligne_disparait_avec_sa_ligne_vide(self):
        """Le conseiller a basculé en visio après avoir posé l'ancre : elle
        ne part jamais en clair chez le client."""
        corps = mails_rdv.poser_adresse(
            "Bonjour,\n\nAdresse : {adresse}\n\nÀ jeudi.", None
        )
        assert corps == "Bonjour,\n\nÀ jeudi."

    def test_un_corps_sans_ancre_ne_bouge_pas(self):
        corps = "Bonjour,\n\nÀ jeudi."
        assert mails_rdv.poser_adresse(corps, "12 rue de la Paix") == corps
