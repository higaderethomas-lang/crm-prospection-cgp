"""La partie HTML des mails (`app/services/mail_html.py`).

Le texte reste la source et ne bouge pas ; le HTML en est la seconde
représentation, dérivée à l'envoi. Ce qui est vérifié ici : rien du texte
ne devient du balisage, les sauts de ligne survivent, les URL deviennent
cliquables, et le message posté à Gmail est un vrai multipart/alternative
dont les deux parties se relisent, accents compris.
"""

import base64
from email import message_from_bytes, policy

import pytest

from app.services import gmail_auth, mail_html


class TestTexteVersHtml:
    def test_les_sauts_de_ligne_deviennent_des_br(self):
        assert mail_html.texte_vers_html("Bonjour,\n\nÀ demain.") == (
            "Bonjour,<br><br>À demain."
        )

    def test_le_texte_est_echappe_jamais_interprete(self):
        """Un corps est du TEXTE : le CGP y écrit ce qu'il veut, et rien de
        ce qu'il écrit ne doit devenir du balisage dans le mail du client."""
        rendu = mail_html.texte_vers_html("<script>alert(1)</script> a & b")
        assert "<script>" not in rendu
        assert "&lt;script&gt;" in rendu
        assert "a &amp; b" in rendu

    def test_les_accents_restent_des_accents(self):
        assert "À bientôt, chère Amélie" in mail_html.texte_vers_html(
            "À bientôt, chère Amélie"
        )

    def test_une_url_devient_cliquable(self):
        """Gmail autolie les URL d'une partie texte, jamais celles d'une
        partie HTML : sans ça, le lien du portail serait mort."""
        rendu = mail_html.texte_vers_html("Déposez ici : https://exemple.fr/depot/abc")
        assert '<a href="https://exemple.fr/depot/abc"' in rendu
        assert ">https://exemple.fr/depot/abc</a>" in rendu

    def test_le_point_final_de_la_phrase_reste_hors_du_lien(self):
        rendu = mail_html.texte_vers_html("Voir https://exemple.fr/depot/abc.")
        assert '<a href="https://exemple.fr/depot/abc"' in rendu
        assert rendu.endswith("</a>.")

    def test_une_url_hostile_ne_sort_pas_de_son_attribut(self):
        """L'URL vient d'un corps écrit à la main : elle est échappée dans
        le `href` comme dans le texte visible."""
        rendu = mail_html.texte_vers_html('https://exemple.fr/a"onmouseover=x')
        assert 'onmouseover=x"' not in rendu
        assert "&quot;onmouseover=x" in rendu

    def test_le_document_porte_une_police_web_safe_en_style_inline(self):
        """Gmail supprime les balises `<style>` : tout style vit inline, et
        aucune police téléchargée ne serait chargée par un client mail."""
        rendu = mail_html.corps_html("Bonjour,")
        assert "<style" not in rendu
        assert "font-family:Arial,Helvetica,sans-serif" in rendu
        assert rendu.startswith("<!DOCTYPE html>")


class TestMessageMultipart:
    """Le message RFC 822 réellement posté à Gmail."""

    @pytest.fixture
    def poster(self, monkeypatch):
        capture: dict = {}

        def faux_post(url, **kwargs):
            capture["json"] = kwargs.get("json")

            class _Reponse:
                status_code = 200

            return _Reponse()

        monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)
        return capture

    def _message(self, capture):
        # `policy.default` : sans elle, `message_from_bytes` rend un
        # `Message` hérité, sans `get_body`, et le test ne lirait pas les
        # parties comme un client mail les lit.
        return message_from_bytes(
            base64.urlsafe_b64decode(capture["json"]["raw"]), policy=policy.default
        )

    def test_avec_html_le_message_est_multipart_alternative(self, poster):
        gmail_auth.envoyer_message(
            "at",
            "client@exemple.fr",
            "Objet",
            "Bonjour,\nÀ demain.",
            mail_html.corps_html("Bonjour,\nÀ demain."),
        )
        message = self._message(poster)
        assert message.get_content_type() == "multipart/alternative"
        parties = [p.get_content_type() for p in message.walk() if not p.is_multipart()]
        # L'ordre RFC 2046 : la représentation préférée vient EN DERNIER.
        assert parties == ["text/plain", "text/html"]

    def test_les_deux_parties_se_relisent_avec_leurs_accents(self, poster):
        gmail_auth.envoyer_message(
            "at",
            "client@exemple.fr",
            "Rendez-vous à 14h30",
            "Bonjour Amélie,\n\nÀ très bientôt.",
            mail_html.corps_html("Bonjour Amélie,\n\nÀ très bientôt."),
        )
        message = self._message(poster)
        texte = message.get_body(("plain",)).get_content()
        html = message.get_body(("html",)).get_content()
        assert "Bonjour Amélie,\n\nÀ très bientôt." in texte
        assert "Bonjour Amélie,<br><br>À très bientôt." in html
        # Le sujet accentué voyage en encoded-word RFC 2047 sur le fil
        # (jamais un accent nu dans un en-tête) et se relit à l'arrivée.
        brut = base64.urlsafe_b64decode(poster["json"]["raw"])
        assert b"=?utf-8?" in brut
        assert b"Rendez-vous \xc3\xa0 14h30" not in brut
        assert message["Subject"] == "Rendez-vous à 14h30"

    def test_le_repli_texte_est_intact_mot_pour_mot(self, poster):
        """Le repli texte est ce que lisent les clients en texte seul et ce
        que le `mailto:` du front recopie : il ne doit RIEN gagner du
        passage au HTML."""
        corps = "Bonjour,\n\nVoir https://exemple.fr/depot/abc\n\nHenri BERTIN"
        gmail_auth.envoyer_message(
            "at", "client@exemple.fr", "Objet", corps, mail_html.corps_html(corps)
        )
        message = self._message(poster)
        assert message.get_body(("plain",)).get_content().rstrip("\n") == corps

    def test_sans_html_le_message_reste_text_plain(self, poster):
        """Le chemin d'hier ne bouge pas : `corps_html` absent, message
        simple. Aucun appelant n'a à passer au multipart pour continuer à
        marcher."""
        gmail_auth.envoyer_message("at", "client@exemple.fr", "Objet", "Corps")
        message = self._message(poster)
        assert message.get_content_type() == "text/plain"
        assert not message.is_multipart()
