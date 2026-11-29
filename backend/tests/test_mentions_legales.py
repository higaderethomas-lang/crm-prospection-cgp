"""Mentions légales reprises du cabinet.

Les mentions légales d'une signature sont
une obligation réglementaire, identiques pour tous les conseillers d'un même
cabinet, et déjà en base. Ce qui est vérifié ici : ce qui est composé et
dans quel ordre, ce qui ne l'est pas (rien n'est inventé, aucune étiquette
orpheline), le fait que l'héritage est un DÉFAUT jamais un écrasement, et le
fait qu'il n'est JAMAIS écrit en base - il se recompose à chaque lecture,
donc il suit la fiche du cabinet.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.models.organisation import Cabinet, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV
from app.services import mentions_legales, templates_mails
from app.services.rapports import mentions
from tests.factories import make_cabinet, make_utilisateur

CHEMIN = "/api/v1/reglages/mails-rdv/signature-structuree"

# Une signature structurée SANS mentions légales : c'est l'état de tout CGP
# qui ne les a pas ressaisies, et le cas que cette fonctionnalité traite.
SANS_MENTIONS = {
    "nom": "Henri BERTIN",
    "titres": ["Associé et Co-fondateur"],
    "photo_url": "",
    "logo_url": "",
    "email": "w.bertin@exemple.com",
    "telephone": "06 12 34 56 78",
    "adresse": "",
    "site_web": "",
    "liens_sociaux": [],
    "distinction": None,
    "mentions_legales": "",
}


@pytest.fixture
def cabinet_dev_complet(session):
    """Le cabinet du CGP de test, fiche réglementaire remplie. Écriture
    annulée avec la transaction du test comme le reste."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    cabinet.forme_juridique = "SAS"
    cabinet.adresse = "12 rue de la Bourse, 75002 Paris"
    cabinet.siren = "812 345 678"
    cabinet.rcs = "RCS Paris 812 345 678"
    cabinet.code_orias = "12345678"
    cabinet.numero_cncef = "2026-000123"
    cabinet.rcp_assureur = "Assureur Exemple"
    cabinet.rcp_numero_police = "127 000 111"
    cabinet.rcp_date_expiration = date(2027, 3, 31)
    cabinet.mediateur_nom = "Médiateur de la consommation"
    cabinet.mediateur_email = "mediation@exemple.test"
    # La base locale peut porter un site : ce test lit les mentions mot à mot.
    cabinet.mediateur_site = None
    # Les quatre éléments de la ligne réglementaire que la signature de mail
    # ne portait pas : posés explicitement, le seed pouvant en porter
    # d'autres et ces tests lisant les mentions mot à mot.
    cabinet.capital_social = None
    cabinet.telephone = "01 23 45 67 89"
    cabinet.email = "contact@exemple.test"
    cabinet.site_internet = "www.exemple.test"
    cabinet.code_naf = "6622Z"
    session.flush()
    return cabinet


#: La ligne réglementaire du cabinet complet ci-dessus, mot pour mot.
LIGNE_81 = (
    "Cabinet de développement, SAS"
    " - SIREN 812 345 678, RCS Paris 812 345 678"
    " - 12 rue de la Bourse, 75002 Paris"
    " - 01 23 45 67 89 · contact@exemple.test · www.exemple.test"
    " - Code NAF 6622Z"
    " - Immatriculé à l'ORIAS sous le n° 12 345 678 (www.orias.fr)"
    " en qualité de courtier d'assurance"
)


class TestComposition:
    """`composer` est une fonction pure : elle met en forme ce que le
    cabinet porte, et rien d'autre."""

    def test_le_cabinet_complet_donne_ses_trois_paragraphes(
        self, cabinet_dev_complet
    ):
        """Le premier paragraphe EST la ligne réglementaire des documents
        (`rapports/mentions.ligne_reglementaire`), plus l'adhésion CNCEF
        qu'elle ne porte pas encore."""
        texte = mentions_legales.composer(cabinet_dev_complet)
        assert texte.split("\n\n") == [
            f"{LIGNE_81} - CNCEF n° 2026-000123",
            "RCP Assureur Exemple - police n° 127 000 111"
            " - valable jusqu'au 31/03/2027",
            "Médiateur : Médiateur de la consommation - mediation@exemple.test",
        ]

    def test_la_signature_porte_les_quatre_mentions_du_paragraphe_8_1(
        self, cabinet_dev_complet
    ):
        """Procédure parcours clients IAS : les mentions d'en-tête de
        courrier valent AUSSI en signature de mail, « quel que soit le
        support », dont le code NAF, les coordonnées, `www.orias.fr` et la
        catégorie d'inscription. Elles sont composées une fois, pour le pied
        des documents, et la signature les lit au même endroit."""
        texte = mentions_legales.composer(cabinet_dev_complet)
        assert "Code NAF 6622Z" in texte
        assert "01 23 45 67 89 · contact@exemple.test · www.exemple.test" in texte
        assert "www.orias.fr" in texte
        assert "en qualité de courtier d'assurance" in texte

    def test_la_ligne_est_celle_des_documents_et_non_une_copie(
        self, cabinet_dev_complet
    ):
        """Une seconde composition aurait divergé de la première au premier
        champ ajouté : le pied du DER et la signature de mail disent le même
        cabinet, ils le disent du même code."""
        attendue = mentions.ligne_reglementaire(
            mentions.depuis_cabinet(cabinet_dev_complet)
        )
        assert mentions_legales.composer(cabinet_dev_complet).startswith(attendue)
        assert attendue == LIGNE_81

    def test_un_cabinet_incomplet_ne_donne_que_ce_qu_il_porte(
        self, session, cabinet_dev_complet
    ):
        """Pas de trou, pas d'étiquette orpheline, et surtout rien
        d'inventé : c'est au cabinet de compléter sa fiche."""
        cabinet_dev_complet.numero_cncef = None
        cabinet_dev_complet.rcp_assureur = None
        cabinet_dev_complet.rcp_numero_police = None
        cabinet_dev_complet.mediateur_nom = None
        cabinet_dev_complet.mediateur_email = None
        session.flush()
        texte = mentions_legales.composer(cabinet_dev_complet)
        assert texte.split("\n\n") == [LIGNE_81]
        assert "CNCEF" not in texte
        assert "RCP" not in texte
        assert "Médiateur" not in texte

    def test_la_date_de_rcp_ne_sort_jamais_seule(self, session, cabinet_dev_complet):
        """« valable jusqu'au 31/03/2027 » sans dire de quoi ne veut rien
        dire."""
        cabinet_dev_complet.rcp_assureur = None
        cabinet_dev_complet.rcp_numero_police = None
        session.flush()
        assert "valable jusqu'au" not in mentions_legales.composer(cabinet_dev_complet)

    def test_un_cabinet_sans_mention_reglementaire_ne_donne_rien(self, session):
        """Le nom et l'adresse ne sont pas des mentions légales : un cabinet
        dont la fiche n'est pas remplie ne signe pas les mails de ses
        conseillers d'une ligne qui répète son nom."""
        cabinet = make_cabinet(session)
        cabinet.adresse = "12 rue de la Bourse, 75002 Paris"
        session.flush()
        assert mentions_legales.composer(cabinet) == ""

    def test_aucun_cabinet_ne_donne_rien(self):
        assert mentions_legales.composer(None) == ""

    def test_l_etiquette_ne_se_double_pas(self, session, cabinet_dev_complet):
        """Ces colonnes sont du texte libre recopié d'un document papier :
        la moitié des fiches portera « ORIAS n° ... », l'autre le numéro
        seul. « ORIAS n° ORIAS n° 12345678 » partirait chez de vrais
        clients."""
        cabinet_dev_complet.code_orias = "ORIAS n° 12345678"
        cabinet_dev_complet.numero_cncef = "CNCEF n° 2026-000123"
        session.flush()
        texte = mentions_legales.composer(cabinet_dev_complet)
        assert "ORIAS sous le n° 12 345 678" in texte
        assert "n° ORIAS" not in texte
        assert "CNCEF n° CNCEF" not in texte

    def test_le_nom_commercial_ne_remplace_pas_la_raison_sociale(
        self, session, cabinet_dev_complet
    ):
        """Le cabinet peut se présenter sous un nom commercial (migration
        0097) : les documents l'impriment, ces
        mentions-ci non.

        Ce bloc porte le SIREN, le RCS et l'ORIAS : il identifie la personne
        morale immatriculée, et c'est sa dénomination légale qui doit
        l'accompagner. Un nom d'usage à côté d'un numéro d'immatriculation
        désignerait une entité qu'aucun registre ne connaît. Verrou explicite
        et non un effet de bord : rien ici ne doit se mettre à suivre le nom
        d'usage sans décision.
        """
        cabinet_dev_complet.nom_commercial = "Tessier Patrimoine"
        session.flush()
        texte = mentions_legales.composer(cabinet_dev_complet)
        assert texte.startswith(cabinet_dev_complet.nom)
        assert "Tessier Patrimoine" not in texte


class TestCabinetDuConseiller:
    def test_le_rattachement_le_plus_ancien_l_emporte(self, session, utilisateur_dev):
        """Le rattachement est un N-N (assistante mutualisée), des mentions
        légales désignent une seule entité."""
        autre = make_cabinet(session)
        session.add(
            UtilisateurCabinet(
                utilisateur_id=utilisateur_dev.id,
                cabinet_id=autre.id,
                role="assistante",
                # Horodatage explicite, et non laissé au défaut serveur : dans une
                # même transaction Postgres rend le même `now()` pour tous
                # les rattachements, « le plus ancien » se jouerait alors au
                # départage par nom et le test vérifierait le tri, pas la
                # règle.
                created_at=datetime.now(timezone.utc) + timedelta(days=1),
            )
        )
        session.flush()
        assert mentions_legales.cabinet_de(session, utilisateur_dev).id == (
            ID_CABINET_DEV
        )

    def test_un_utilisateur_sans_cabinet_n_herite_de_rien(self, session):
        sans_cabinet = make_utilisateur(session, cabinet=None, role_global="admin_groupe")
        assert mentions_legales.cabinet_de(session, sans_cabinet) is None
        assert mentions_legales.pour_utilisateur(session, sans_cabinet) == ""

    def test_utilisateur_inconnu(self, session):
        assert mentions_legales.pour_utilisateur(session, None) == ""


class TestHeritageDansLaSignature:
    """Le calculé est un DÉFAUT, jamais un écrasement (même doctrine que le
    logo de la signature)."""

    def test_un_champ_vide_herite_des_mentions_du_cabinet(
        self, session, utilisateur_dev, cabinet_dev_complet
    ):
        utilisateur_dev.signature_structuree = SANS_MENTIONS
        session.flush()
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert "ORIAS sous le n° 12 345 678" in resolue.html
        assert "ORIAS sous le n° 12 345 678" in resolue.texte
        assert resolue.mentions_cabinet.startswith("Cabinet de développement")

    def test_des_mentions_saisies_ne_sont_jamais_ecrasees(
        self, session, utilisateur_dev, cabinet_dev_complet
    ):
        utilisateur_dev.signature_structuree = dict(
            SANS_MENTIONS, mentions_legales="Les miennes, et elles suffisent."
        )
        session.flush()
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert "Les miennes, et elles suffisent." in resolue.texte
        assert "ORIAS" not in resolue.texte
        # Servies quand même : l'écran doit pouvoir proposer d'y revenir.
        assert "ORIAS sous le n° 12 345 678" in resolue.mentions_cabinet

    def test_l_heritage_ne_s_ecrit_jamais_dans_les_champs_enregistres(
        self, session, utilisateur_dev, cabinet_dev_complet
    ):
        """Sinon la première sauvegarde du CGP figerait les mentions du
        cabinet dans sa colonne, et le renouvellement de la RCP ne les
        atteindrait plus."""
        utilisateur_dev.signature_structuree = SANS_MENTIONS
        session.flush()
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert resolue.structuree["mentions_legales"] == ""
        assert utilisateur_dev.signature_structuree["mentions_legales"] == ""

    def test_la_correction_du_cabinet_part_sans_toucher_au_conseiller(
        self, session, utilisateur_dev, cabinet_dev_complet
    ):
        """La doctrine du recalcul, mesurée : un ORIAS corrigé dans la fiche
        du cabinet est dans la signature suivante, sans qu'aucun conseiller
        n'ouvre ses réglages."""
        utilisateur_dev.signature_structuree = SANS_MENTIONS
        session.flush()
        avant = templates_mails.signature_resolue(session, utilisateur_dev).texte
        cabinet_dev_complet.code_orias = "87654321"
        session.flush()
        apres = templates_mails.signature_resolue(session, utilisateur_dev).texte
        assert "ORIAS sous le n° 12 345 678" in avant
        assert "ORIAS sous le n° 87 654 321" in apres

    def test_sans_signature_structuree_rien_n_est_ajoute(
        self, session, utilisateur_dev, cabinet_dev_complet
    ):
        """Les mentions sont un CHAMP de la signature structurée : les
        coller à une signature libre écrite par le CGP ou à la signature
        calculée changerait un texte dont il est l'auteur."""
        utilisateur_dev.signature_structuree = None
        utilisateur_dev.signature_mail = "Henri BERTIN\nAssocié"
        session.flush()
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert resolue.texte == "Henri BERTIN\nAssocié"
        assert "ORIAS sous le n° 12 345 678" in resolue.mentions_cabinet


class TestEndpoint:
    def test_l_ecran_recoit_les_mentions_du_cabinet(
        self, client, session, utilisateur_dev, cabinet_dev_complet
    ):
        reponse = client.get("/api/v1/reglages/mails-rdv")
        assert reponse.status_code == 200, reponse.text
        assert "ORIAS sous le n° 12 345 678" in reponse.json()["signature"]["mentions_cabinet"]

    def test_enregistrer_sans_mentions_ne_les_fige_pas(
        self, client, session, utilisateur_dev, cabinet_dev_complet
    ):
        reponse = client.put(CHEMIN, json=SANS_MENTIONS)
        assert reponse.status_code == 200, reponse.text
        corps = reponse.json()
        # Ce qui PART les porte...
        assert "ORIAS sous le n° 12 345 678" in corps["html"]
        # ...ce qui est ENREGISTRÉ ne les porte pas.
        assert corps["structuree"]["mentions_legales"] == ""
        session.refresh(utilisateur_dev)
        assert utilisateur_dev.signature_structuree["mentions_legales"] == ""
