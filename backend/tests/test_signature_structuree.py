"""Signature de mail structurée.

Le CGP remplit des champs, le serveur assemble le HTML et en dérive le repli
texte. Ce qui est vérifié ici : les contraintes d'emailing (tableaux, styles
inline, largeur bornée, images avec alt), l'assemblage sans trou ni barre
orpheline, l'échappement de TOUT ce que le CGP écrit, le refus des URL
hostiles, et le fait que la signature riche arrive bien dans le mail envoyé
sans abîmer son repli texte.
"""

import pytest

from app.services import mail_html, signature_html, templates_mails

# Une signature cible complète :
# photo et logo à gauche, nom et titres au centre, trophée à droite,
# mentions légales de deux entités en dessous. Personnages du roster.
COMPLETE = {
    "nom": "Henri BERTIN",
    "titres": ["Associé et Co-fondateur", "Responsable de réseau", "Cabinet Exemple"],
    "photo_url": "https://exemple.com/api/v1/images-signature/photo",
    "logo_url": "https://exemple.com/api/v1/images-signature/logo",
    "email": "h.bertin@exemple.com",
    "telephone": "06 12 34 56 78",
    "adresse": "12 rue de la Bourse, 75002 Paris",
    "site_web": "https://exemple.com",
    "liens_sociaux": [
        {"libelle": "LinkedIn", "url": "https://linkedin.example/henri"},
        {"libelle": "Instagram", "url": "https://instagram.example/henri"},
    ],
    "distinction": {
        "surtitre": "Trophée or 2026",
        "titre": "Prix exemple du conseil patrimonial",
        "sous_titre": "Trophées exemple du patrimoine",
    },
    "mentions_legales": (
        "EXEMPLE INVESTISSEMENT SAS au capital de 100 000 euros, RCS Paris "
        "000 000 000, carte professionnelle CPI, ORIAS n° 00000000.\n\n"
        "EXEMPLE COURTAGE SAS, RCP souscrite auprès de son assureur, membre "
        "de la CNCEF."
    ),
}

MINIMALE = {"nom": "Henri BERTIN"}

CHEMIN = "/api/v1/reglages/mails-rdv/signature-structuree"


class TestContraintesEmailing:
    """Une signature qui casse dans Outlook est inutilisable : ces règles
    ne sont pas des préférences."""

    def test_la_mise_en_page_est_un_tableau_jamais_flex_ni_grid(self):
        rendu = signature_html.assembler(COMPLETE)
        assert rendu.startswith("<table")
        assert "display:flex" not in rendu
        assert "display:grid" not in rendu

    def test_aucune_balise_style_ni_aucune_classe(self):
        """Gmail supprime les `<style>` et ignore les classes : tout style
        vit inline ou ne vit pas."""
        rendu = signature_html.assembler(COMPLETE)
        assert "<style" not in rendu
        assert "class=" not in rendu

    def test_la_largeur_est_bornee_a_600px(self):
        assert "max-width:600px" in signature_html.assembler(COMPLETE)

    def test_la_police_est_web_safe_avec_repli(self):
        rendu = signature_html.assembler(COMPLETE)
        assert "font-family:Arial,Helvetica,sans-serif" in rendu

    def test_les_images_portent_alt_et_largeur(self):
        """Sans `alt`, une signature est un trou quand le client masque les
        images distantes - ce qu'ils font presque tous par défaut."""
        rendu = signature_html.assembler(COMPLETE)
        assert 'alt="Henri BERTIN"' in rendu
        assert 'alt="Logo"' in rendu
        # Une seule largeur : le logo s'aligne sur la photo, « de même
        # taille ».
        assert rendu.count('width="110"') == 2

    def test_la_photo_est_ronde_par_border_radius(self):
        """Outlook desktop l'affichera carrée : dégradation assumée, dite à
        l'écran."""
        assert "border-radius:55px" in signature_html.assembler(COMPLETE)

    def test_les_urls_des_images_sont_absolues(self):
        rendu = signature_html.assembler(COMPLETE)
        assert 'src="https://exemple.com/api/v1/images-signature/photo"' in rendu


class TestAssemblage:
    def test_la_signature_complete_porte_tout_ce_qui_est_rempli(self):
        rendu = signature_html.assembler(COMPLETE)
        for attendu in (
            "Henri BERTIN",
            "Associé et Co-fondateur",
            "Responsable de réseau",
            "h.bertin@exemple.com",
            "06 12 34 56 78",
            "12 rue de la Bourse, 75002 Paris",
            "LinkedIn",
            "Prix exemple du conseil patrimonial",
            "EXEMPLE COURTAGE SAS",
        ):
            assert attendu in rendu

    def test_le_nom_seul_donne_une_seule_colonne(self):
        """Un CGP qui n'a rempli que son nom : aucun logo par défaut, donc
        une seule colonne, aucune image, aucune barre et aucune cellule
        vide."""
        rendu = signature_html.assembler(MINIMALE)
        assert "Henri BERTIN" in rendu
        assert rendu.count("<img") == 0
        assert rendu.count("background-color:#D2AB74") == 0

    def test_sans_distinction_le_bloc_et_sa_barre_disparaissent(self):
        donnees = dict(COMPLETE, distinction=None)
        rendu = signature_html.assembler(donnees)
        assert "Trophée" not in rendu
        # Deux colonnes restent (gauche + centre) : une seule barre.
        assert rendu.count("background-color:#D2AB74") == 1

    def test_sans_photo_ni_logo_la_colonne_gauche_disparait(self):
        """Aucun logo par défaut : sans photo ni logo téléversé, la colonne
        gauche n'existe pas."""
        donnees = dict(COMPLETE, photo_url="", logo_url="")
        rendu = signature_html.assembler(donnees)
        assert rendu.count("<img") == 0

    def test_un_logo_televerse_tient_la_colonne_gauche(self):
        donnees = dict(COMPLETE, photo_url="", logo_url="https://x.fr/mien.png")
        rendu = signature_html.assembler(donnees)
        assert 'src="https://x.fr/mien.png"' in rendu
        assert rendu.count("<img") == 1

    def test_le_logo_a_la_meme_largeur_que_la_photo(self):
        """« De même taille » : c'est la largeur qui
        s'aligne, pas la hauteur : le mot-symbole est deux fois plus large
        que haut, lui imposer un carré l'écraserait."""
        assert signature_html.LARGEUR_LOGO == signature_html.LARGEUR_PHOTO
        rendu = signature_html.assembler(COMPLETE)
        assert rendu.count(f'width="{signature_html.LARGEUR_PHOTO}"') == 2

    def test_le_telephone_s_appelle_sans_ses_espaces(self):
        assert 'href="tel:0612345678"' in signature_html.assembler(COMPLETE)

    def test_les_mentions_legales_font_un_paragraphe_chacune(self):
        rendu = signature_html.assembler(COMPLETE)
        assert rendu.count('style="padding-top:6px;"') == 2

    def test_le_bloc_distinction_partiel_passe_quand_meme(self):
        """Tout est optionnel dans ce bloc : un CGP peut n'avoir que le
        titre."""
        donnees = dict(COMPLETE, distinction={"titre": "Meilleur cabinet"})
        rendu = signature_html.assembler(donnees)
        assert "Meilleur cabinet" in rendu


class TestEchappement:
    """Tout ce que le CGP écrit est du TEXTE. Il part chez de vrais
    clients : rien n'y devient du balisage."""

    @pytest.mark.parametrize(
        "charge",
        [
            "<script>alert(1)</script>",
            '"><img src=x onerror=alert(1)>',
            "<iframe src=//mechant.example></iframe>",
        ],
    )
    def test_une_charge_hostile_dans_un_champ_est_neutralisee(self, charge):
        """La charge doit ressortir en TEXTE : aucune balise ouverte par
        elle. Un `onerror=` visible dans le rendu n'est qu'une suite de
        lettres tant que son `<` est échappé - c'est le `<` qui ouvre une
        balise, et c'est lui qu'on vérifie."""
        rendu = signature_html.assembler(dict(MINIMALE, nom=charge))
        # La signature minimale ne porte aucune balise de ces deux noms :
        # une seule apparition viendrait donc de la charge.
        for balise in ("<script", "<iframe"):
            assert balise not in rendu
        # Elle ne porte AUCUNE image (pas de logo par défaut) : une image
        # serait ouverte par la charge.
        assert rendu.count("<img") == 0
        assert "&lt;" in rendu

    def test_une_charge_dans_les_mentions_legales_est_neutralisee(self):
        rendu = signature_html.assembler(
            dict(COMPLETE, mentions_legales="<script>alert(1)</script>")
        )
        assert "<script" not in rendu

    def test_un_guillemet_dans_un_champ_ne_sort_pas_de_son_attribut(self):
        rendu = signature_html.assembler(dict(MINIMALE, nom='a" onmouseover="x'))
        assert 'onmouseover="x"' not in rendu


class TestRepliTexte:
    def test_le_texte_se_derive_des_memes_champs(self):
        texte = signature_html.en_texte(COMPLETE)
        assert texte.startswith("Henri BERTIN\nAssocié et Co-fondateur")
        assert "h.bertin@exemple.com" in texte
        assert "06 12 34 56 78" in texte
        assert "EXEMPLE COURTAGE SAS" in texte
        assert "<" not in texte

    def test_le_texte_minimal_est_le_nom(self):
        assert signature_html.en_texte(MINIMALE) == "Henri BERTIN"


class TestResolution:
    """Les trois étages de la signature : structurée > libre en texte > calculée."""

    def test_la_structuree_prime_et_derive_son_texte(
        self, session, utilisateur_dev
    ):
        utilisateur_dev.signature_mail = "Un texte libre"
        utilisateur_dev.signature_structuree = COMPLETE
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert resolue.personnalisee is True
        assert resolue.html.startswith("<table")
        assert resolue.texte.startswith("Henri BERTIN")
        assert "Un texte libre" not in resolue.texte

    def test_sans_structuree_la_libre_vaut_et_son_html_est_sa_conversion(
        self, session, utilisateur_dev
    ):
        utilisateur_dev.signature_structuree = None
        utilisateur_dev.signature_mail = "Henri BERTIN\nAssocié"
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert resolue.html == "Henri BERTIN<br>Associé"
        assert resolue.structuree is None

    def test_sans_rien_la_calculee_vaut_et_a_son_html(
        self, session, utilisateur_dev
    ):
        utilisateur_dev.signature_structuree = None
        utilisateur_dev.signature_mail = None
        resolue = templates_mails.signature_resolue(session, utilisateur_dev)
        assert resolue.personnalisee is False
        assert "Conseiller en gestion de patrimoine" in resolue.html


class TestDansLeMail:
    """La signature riche doit arriver dans la partie HTML du mail SANS
    abîmer son repli texte."""

    def test_la_signature_riche_remplace_sa_version_texte_dans_le_html(self):
        signature_texte = signature_html.en_texte(COMPLETE)
        signature_riche = signature_html.assembler(COMPLETE)
        corps = f"Bonjour Luc,\n\nÀ demain.\n\n{signature_texte}"
        rendu = mail_html.corps_html(corps, signature_texte, signature_riche)
        assert "Bonjour Luc,<br><br>À demain." in rendu
        assert "<table" in rendu
        assert 'alt="Logo"' in rendu

    def test_le_corps_texte_n_est_jamais_touche(self):
        """Le corps figé reste la source : la substitution ne se fait que
        dans la représentation HTML."""
        signature_texte = signature_html.en_texte(COMPLETE)
        corps = f"Bonjour Luc,\n\n{signature_texte}"
        avant = corps
        mail_html.corps_html(corps, signature_texte, signature_html.assembler(COMPLETE))
        assert corps == avant

    def test_une_signature_changee_depuis_ne_remplace_rien(self):
        """Le corps a été figé avec l'ANCIENNE signature texte : la
        substitution n'a pas lieu, et le HTML redit exactement le texte du
        corps. Jamais un HTML qui raconte autre chose que son texte."""
        corps = "Bonjour Luc,\n\nHenri BERTIN\nAncienne signature"
        rendu = mail_html.corps_html(
            corps, signature_html.en_texte(COMPLETE), signature_html.assembler(COMPLETE)
        )
        assert "<table" not in rendu
        assert "Ancienne signature" in rendu

    def test_sans_signature_riche_le_corps_reste_converti(self):
        rendu = mail_html.corps_html("Bonjour,\n\nHenri", "Henri", "")
        assert "Bonjour,<br><br>Henri" in rendu


class TestChaineComplete:
    """De la signature enregistrée au message RFC 822 réellement posté à
    Gmail. Le test qui dit que la fonction MARCHE : tout le reste vérifie
    des morceaux."""

    def test_le_mail_envoye_porte_la_signature_riche_et_son_repli_texte(
        self, session, utilisateur_dev, monkeypatch
    ):
        import base64
        from datetime import datetime, timezone
        from email import message_from_bytes, policy

        from cryptography.fernet import Fernet

        from app.config import reglages as config
        from app.models.emails import CompteGoogle
        from app.services import emails as service_emails
        from app.services import gmail_auth
        from app.services.chiffrement import chiffrer

        cle = Fernet.generate_key().decode()
        monkeypatch.setattr(config, "google_client_id", "id-client")
        monkeypatch.setattr(config, "google_client_secret", "secret-client")
        monkeypatch.setattr(config, "cle_chiffrement_secrets", cle)
        utilisateur_dev.signature_structuree = COMPLETE
        session.add(
            CompteGoogle(
                utilisateur_id=utilisateur_dev.id,
                refresh_token=chiffrer("rt"),
                adresse="cgp@exemple.com",
                # La garde d'envoi refuse une boîte connectée mais
                # non activée : ce test prouve la chaîne qui envoie.
                envois_actifs_depuis=datetime.now(timezone.utc),
            )
        )
        session.flush()

        capture: dict = {}
        monkeypatch.setattr(
            service_emails.gmail_auth,
            "rafraichir_jeton",
            lambda *a: {"access_token": "at-frais"},
        )
        class _ReponseGoogle:
            status_code = 200

        def faux_post(url, **kwargs):
            capture["json"] = kwargs.get("json")
            return _ReponseGoogle()

        monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)

        corps = (
            "Bonjour Luc,\n\nÀ demain.\n\n" + signature_html.en_texte(COMPLETE)
        )
        parti = service_emails.envoyeur_configure(session).envoyer(
            utilisateur_dev.id, "client@exemple.fr", "Objet", corps
        )
        assert parti is True

        message = message_from_bytes(
            base64.urlsafe_b64decode(capture["json"]["raw"]), policy=policy.default
        )
        assert message.get_content_type() == "multipart/alternative"
        # Le repli texte est le corps figé, mot pour mot.
        assert message.get_body(("plain",)).get_content().rstrip("\n") == corps
        # La partie HTML porte la signature assemblée, images comprises.
        html = message.get_body(("html",)).get_content()
        assert "<table" in html
        assert 'alt="Logo"' in html
        assert "Prix exemple du conseil patrimonial" in html
        assert "Bonjour Luc,<br><br>À demain." in html


class TestEndpoints:
    def test_poser_la_signature_structuree_rend_son_html_et_son_texte(self, client):
        reponse = client.put(CHEMIN, json=COMPLETE)
        assert reponse.status_code == 200, reponse.text
        corps = reponse.json()
        assert corps["personnalisee"] is True
        assert corps["html"].startswith("<table")
        assert corps["texte"].startswith("Henri BERTIN")
        assert corps["structuree"]["nom"] == "Henri BERTIN"

    def test_elle_ressort_par_la_lecture_des_reglages(self, client):
        client.put(CHEMIN, json=COMPLETE)
        corps = client.get("/api/v1/reglages/mails-rdv").json()
        assert corps["signature"]["structuree"]["titres"] == COMPLETE["titres"]
        assert "<table" in corps["signature"]["html"]

    def test_le_nom_est_le_seul_champ_obligatoire(self, client):
        assert client.put(CHEMIN, json=MINIMALE).status_code == 200
        assert client.put(CHEMIN, json={"nom": "  "}).status_code == 422
        assert client.put(CHEMIN, json={}).status_code == 422

    @pytest.mark.parametrize(
        "url",
        ["javascript:alert(1)", "data:text/html,<script>alert(1)</script>", "vbscript:x"],
    )
    def test_une_url_hostile_est_refusee_en_422(self, client, url):
        """Un `javascript:` dans « site web » partirait cliquable chez de
        vrais clients : refusé à l'écriture, jamais assaini en silence sur
        un champ dont le CGP attend qu'il marche."""
        reponse = client.put(CHEMIN, json=dict(MINIMALE, site_web=url))
        assert reponse.status_code == 422, reponse.text

    @pytest.mark.parametrize(
        "champ, valeur",
        [("email", "pasunemail"), ("email", "h.bertin@"), ("telephone", "abc"),
         ("telephone", "06 12")],
    )
    def test_un_email_ou_un_telephone_mal_formes_sont_refuses(
        self, client, champ, valeur
    ):
        """« pasunemail » et « abc » ne s'enregistrent pas : ils partiraient en
        pied de chaque mail du CGP."""
        reponse = client.put(CHEMIN, json=dict(MINIMALE, **{champ: valeur}))
        assert reponse.status_code == 422, reponse.text
        assert champ in reponse.json()["erreur"]["details"]

    def test_un_email_et_un_telephone_bien_formes_passent(self, client):
        reponse = client.put(
            CHEMIN,
            json=dict(MINIMALE, email=" h.bertin@exemple.com ", telephone="+33 (0)6 12 34 56 78"),
        )
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["structuree"]["email"] == "h.bertin@exemple.com"

    def test_une_valeur_deja_en_base_mal_formee_se_relit(
        self, client, session, utilisateur_dev
    ):
        """Le contrôle porte sur ce qui ENTRE : une signature enregistrée
        avant lui s'affiche telle quelle, et se corrige à l'écran."""
        utilisateur_dev.signature_structuree = dict(
            MINIMALE, email="pasunemail", telephone="abc"
        )
        session.flush()
        reponse = client.get("/api/v1/reglages/mails-rdv")
        assert reponse.status_code == 200, reponse.text
        structuree = reponse.json()["signature"]["structuree"]
        assert (structuree["email"], structuree["telephone"]) == ("pasunemail", "abc")

    def test_une_url_hostile_en_photo_est_refusee(self, client):
        reponse = client.put(
            CHEMIN, json=dict(MINIMALE, photo_url="javascript:alert(1)")
        )
        assert reponse.status_code == 422

    def test_supprimer_la_signature_structuree_rend_l_etage_du_dessous(
        self, client, session, utilisateur_dev
    ):
        client.put(CHEMIN, json=COMPLETE)
        utilisateur_dev.signature_mail = "Henri BERTIN\nAssocié"
        session.flush()
        reponse = client.delete(CHEMIN)
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["texte"] == "Henri BERTIN\nAssocié"
        assert reponse.json()["structuree"] is None

    def test_supprimer_est_idempotent(self, client):
        assert client.delete(CHEMIN).status_code == 200
        assert client.delete(CHEMIN).status_code == 200

    def test_la_signature_structuree_est_personnelle(
        self, client, session, utilisateur_dev
    ):
        from tests.factories import make_utilisateur

        autre = make_utilisateur(session)
        client.put(CHEMIN, json=COMPLETE)
        session.refresh(autre)
        assert autre.signature_structuree is None
