"""Images de la signature de mail.

Le dépôt est authentifié et borné (2 Mo, PNG/JPEG/GIF/WEBP par magic
bytes) ; la lecture est PUBLIQUE, parce que c'est un client mail qui charge
l'image. Ce qui est vérifié ici : les refus, l'URL rendue, et les en-têtes
de la route publique - un fichier servi inline sans `nosniff` ni type
normalisé serait une surface d'exécution.
"""

import uuid

import pytest

from app.services import stockage_signatures

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
GIF = b"GIF89a" + b"\x00" * 40
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 40

CHEMIN = "/api/v1/reglages/mails-rdv/signature/images"


@pytest.fixture
def storage(monkeypatch):
    """Storage en mémoire : les tests n'appellent jamais le stockage réel."""
    objets: dict[str, bytes] = {}

    def faux_enregistrer(image_id, contenu, mime, extension):
        objets[stockage_signatures.cle(image_id, extension)] = contenu

    def faux_lire(image_id, extension):
        return objets.get(stockage_signatures.cle(image_id, extension))

    def faux_supprimer(image_id, extension):
        objets.pop(stockage_signatures.cle(image_id, extension), None)

    monkeypatch.setattr(stockage_signatures, "enregistrer", faux_enregistrer)
    monkeypatch.setattr(stockage_signatures, "lire", faux_lire)
    monkeypatch.setattr(stockage_signatures, "supprimer", faux_supprimer)
    return objets


def _deposer(client, contenu, nom="logo.png", mime="image/png"):
    return client.post(CHEMIN, files={"fichier": (nom, contenu, mime)})


class TestDepot:
    def test_un_png_est_accepte_et_rend_son_url(self, client, storage):
        reponse = _deposer(client, PNG)
        assert reponse.status_code == 201, reponse.text
        corps = reponse.json()
        assert corps["mime"] == "image/png"
        assert corps["taille_octets"] == len(PNG)
        assert corps["url"].endswith(f"/api/v1/images-signature/{corps['id']}")

    @pytest.mark.parametrize(
        "contenu, mime",
        [(PNG, "image/png"), (JPEG, "image/jpeg"), (GIF, "image/gif"),
         (WEBP, "image/webp")],
    )
    def test_les_quatre_formats_de_l_allowlist_passent(
        self, client, storage, contenu, mime
    ):
        reponse = _deposer(client, contenu)
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["mime"] == mime

    def test_le_type_vient_des_octets_pas_du_navigateur(self, client, storage):
        """Le content-type de la part est écrit par le client : un PDF qui
        se déclare PNG doit être refusé sur ses octets."""
        reponse = _deposer(client, b"%PDF-1.7 faux logo", nom="logo.png")
        assert reponse.status_code == 415
        assert reponse.json()["erreur"]["code"] == "type_fichier_refuse"

    def test_un_svg_est_refuse(self, client, storage):
        """Un SVG est un document XML qui porte du script, et l'image est
        servie par une route PUBLIQUE : jamais dans l'allowlist."""
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        assert _deposer(client, svg, nom="logo.svg").status_code == 415

    def test_au_dela_de_2_mo_c_est_refuse(self, client, storage):
        lourd = PNG + b"\x00" * (2 * 1024 * 1024)
        reponse = _deposer(client, lourd)
        assert reponse.status_code == 413
        assert reponse.json()["erreur"]["code"] == "fichier_trop_lourd"

    def test_un_fichier_vide_est_refuse(self, client, storage):
        reponse = _deposer(client, b"")
        assert reponse.status_code == 422

    def test_rien_n_est_ecrit_quand_le_type_est_refuse(self, client, storage):
        _deposer(client, b"%PDF-1.7 faux logo")
        assert storage == {}

    def test_le_depot_exige_une_session(self, client_anonyme, storage):
        assert _deposer(client_anonyme, PNG).status_code == 401


class TestLecturePublique:
    def test_l_image_se_lit_sans_authentification(
        self, client, client_anonyme, storage
    ):
        """C'est TOUT l'objet de la route : un client mail ne s'authentifie
        pas. Sans elle, la signature afficherait une image cassée."""
        url = _deposer(client, PNG).json()["url"]
        chemin = url[url.index("/api/v1") :]
        reponse = client_anonyme.get(chemin)
        assert reponse.status_code == 200
        assert reponse.content == PNG

    def test_les_en_tetes_empechent_le_reniflage(self, client, client_anonyme, storage):
        """Servie inline (c'est un `<img>`), donc `nosniff` obligatoire : le
        navigateur s'en tient au type que NOUS avons déduit des octets."""
        image_id = _deposer(client, PNG).json()["id"]
        reponse = client_anonyme.get(f"/api/v1/images-signature/{image_id}")
        assert reponse.headers["content-type"] == "image/png"
        assert reponse.headers["x-content-type-options"] == "nosniff"
        assert reponse.headers["content-disposition"] == "inline"

    def test_un_identifiant_inconnu_rend_404(self, client_anonyme, storage):
        reponse = client_anonyme.get(f"/api/v1/images-signature/{uuid.uuid4()}")
        assert reponse.status_code == 404

    def test_une_ligne_sans_objet_rend_404_pas_500(
        self, client, client_anonyme, storage
    ):
        """Dépôt à moitié passé (Storage vidé à la main, restauration
        partielle) : l'image manque, ce n'est pas une erreur serveur."""
        image_id = _deposer(client, PNG).json()["id"]
        storage.clear()
        assert client_anonyme.get(
            f"/api/v1/images-signature/{image_id}"
        ).status_code == 404


SIGNATURE = "/api/v1/reglages/mails-rdv/signature-structuree"


class TestImageQuiSortDeLaSignature:
    """Une image qui sort de la
    signature enregistrée est supprimée, ligne ET objet. Seule l'image
    actuelle doit fonctionner ; une image cassée dans un mail déjà reçu est
    acceptée."""

    def _poser(self, client, **images):
        reponse = client.put(SIGNATURE, json={"nom": "Henri BERTIN", **images})
        assert reponse.status_code == 200, reponse.text

    def _ligne(self, session, image_id):
        from app.models.emails import ImageSignature

        session.expire_all()
        return session.get(ImageSignature, uuid.UUID(image_id))

    def test_une_photo_remplacee_est_supprimee(self, client, session, storage):
        ancienne = _deposer(client, PNG).json()
        neuve = _deposer(client, JPEG, nom="photo.jpg", mime="image/jpeg").json()
        self._poser(client, photo_url=ancienne["url"])
        self._poser(client, photo_url=neuve["url"])
        assert self._ligne(session, ancienne["id"]) is None
        assert stockage_signatures.cle(uuid.UUID(ancienne["id"]), ".png") not in storage
        assert self._ligne(session, neuve["id"]) is not None
        assert stockage_signatures.cle(uuid.UUID(neuve["id"]), ".jpg") in storage

    def test_un_logo_retire_est_supprime_la_photo_gardee_reste(
        self, client, session, storage
    ):
        photo = _deposer(client, PNG).json()
        logo = _deposer(client, PNG).json()
        self._poser(client, photo_url=photo["url"], logo_url=logo["url"])
        self._poser(client, photo_url=photo["url"])
        assert self._ligne(session, logo["id"]) is None
        assert self._ligne(session, photo["id"]) is not None

    def test_supprimer_la_signature_supprime_ses_images(self, client, session, storage):
        photo = _deposer(client, PNG).json()
        self._poser(client, photo_url=photo["url"])
        assert client.delete(SIGNATURE).status_code == 200
        assert self._ligne(session, photo["id"]) is None
        assert storage == {}

    def test_l_image_d_un_autre_n_est_jamais_supprimee(
        self, client, session, storage, utilisateur_dev
    ):
        """L'URL est publique : un CGP peut la recopier dans sa signature.
        La retirer ne doit pas effacer l'image de son confrère."""
        from app.models.emails import ImageSignature
        from tests.factories import make_utilisateur

        autre = make_utilisateur(session)
        image = _deposer(client, PNG).json()
        session.get(ImageSignature, uuid.UUID(image["id"])).utilisateur_id = autre.id
        session.flush()
        self._poser(client, photo_url=image["url"])
        self._poser(client)
        assert self._ligne(session, image["id"]) is not None

    def test_une_panne_storage_au_nettoyage_ne_fait_pas_echouer_l_enregistrement(
        self, client, session, storage, monkeypatch
    ):
        """La signature est enregistrée et la ligne partie : un objet resté
        dans Storage n'est qu'un déchet, pas un refus fait au CGP."""
        from app.erreurs import ErreurApi

        photo = _deposer(client, PNG).json()
        self._poser(client, photo_url=photo["url"])

        def panne(*_a):
            raise ErreurApi("stockage_indisponible", "panne", 503)

        monkeypatch.setattr(stockage_signatures, "supprimer", panne)
        self._poser(client)
        assert self._ligne(session, photo["id"]) is None


class TestAllowlistsSeparees:
    """Les deux allowlists de `securite_fichiers` gardent deux surfaces
    différentes et ne doivent jamais fusionner : élargir celle des images
    élargirait ce que le portail public de dépôt accepte d'un client non
    authentifié."""

    def test_le_portail_n_a_pas_gagne_le_gif_ni_le_webp(self):
        from app.services import securite_fichiers

        assert securite_fichiers.detecter_type(GIF) is None
        assert securite_fichiers.detecter_type(WEBP) is None

    def test_la_signature_n_accepte_pas_le_pdf(self):
        """Un PDF n'est pas une image : il n'a rien à faire dans un `<img>`,
        et la route publique le servirait inline."""
        from app.services import securite_fichiers

        assert securite_fichiers.detecter_type_image_signature(b"%PDF-1.7") is None

    def test_un_riff_qui_n_est_pas_du_webp_est_refuse(self):
        """« RIFF » porte aussi du WAV et de l'AVI : le préfixe seul ne
        suffit pas, le marqueur WEBP est vérifié."""
        from app.services import securite_fichiers

        wav = b"RIFF" + b"\x00\x00\x00\x00" + b"WAVE" + b"\x00" * 8
        assert securite_fichiers.detecter_type_image_signature(wav) is None


class TestUrlPublique:
    def test_l_url_se_compose_de_l_adresse_publique_de_l_app(self, monkeypatch):
        """Elle doit s'ouvrir depuis N'IMPORTE QUELLE boîte mail, donc
        jamais depuis l'origine du front : `APP_URL_PUBLIQUE`, comme les
        liens de dépôt."""
        from app.config import reglages

        monkeypatch.setattr(reglages, "app_url_publique", "https://exemple.com/")
        image_id = uuid.UUID("11111111-2222-3333-4444-555555555555")
        assert stockage_signatures.url_publique(image_id) == (
            f"https://exemple.com/api/v1/images-signature/{image_id}"
        )
