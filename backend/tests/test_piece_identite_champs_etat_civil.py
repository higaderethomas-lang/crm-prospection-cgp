"""Une pièce d'identité remplit aussi le TYPE, le NUMÉRO, la NATIONALITÉ
et le LIEU DE NAISSANCE de l'état civil.

Le défaut : l'IA détectait la carte d'identité, mais ne remplissait ni le
type de pièce, ni le numéro de la CNI, ni le lieu de naissance, pourtant
écrits sur les documents.

Ce n'était pas une panne mais un périmètre : le schéma d'extraction d'une
pièce ne demandait que quatre champs (nom, prénom, naissance, expiration).
Le numéro, le type et la nationalité étaient pourtant DÉJÀ lus par la bande
de lecture automatique, avec leurs clés de contrôle, puis jetés : ils ne
servaient qu'aux vérifications du dépôt.

Le partage des rôles, et c'est là tout le sujet :

- la MRZ apporte ce qu'elle SEULE vérifie et que l'IA recopie mal, un
  numéro alphanumérique (O contre 0, I contre 1) ;
- elle ne touche NI aux noms NI aux dates : la zone imprimée porte les
  accents que la bande translittère, et les écraser referait un défaut déjà
  corrigé (noms sans accents) ;
- le lieu de naissance n'existe pas dans la MRZ (la norme ne le porte pas).
  Lui ne peut venir que de la lecture de la zone imprimée.
"""

import pytest

from app.config import reglages
from app.services import mistral_ocr
from tests.pieces_echantillons import mrz_td1, mrz_td3

NOM = "LEFEVRE"
PRENOMS = "BERNARD"
NUMERO = "D4A2B7C91"


class ClientFactice:
    """Le fournisseur : `ocr` rend le texte de la pièce (bande comprise, un
    OCR la recopie), `extraire` ce que le modèle a compris de la zone
    imprimée."""

    texte = mrz_td1(nom=NOM, prenoms=PRENOMS, numero=NUMERO)
    champs: dict[str, str | None] = {}

    def __init__(self, *args, **kwargs):
        pass

    def ocr(self, contenu, mime):
        return type(self).texte

    def extraire(self, texte, schema):
        return dict(type(self).champs)


@pytest.fixture
def ocr_de_carte(monkeypatch):
    monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientFactice)
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")
    ClientFactice.texte = mrz_td1(nom=NOM, prenoms=PRENOMS, numero=NUMERO)
    ClientFactice.champs = {
        "nom": "Lefèvre",
        "prenom": PRENOMS,
        "lieu_naissance": "Lyon 3e",
    }


def _analyser() -> dict[str, str]:
    return mistral_ocr.analyser_piece(
        b"image-de-carte", "image/jpeg", "piece_identite"
    )


class TestCeQueLaPieceProposeMaintenant:
    def test_le_numero_de_la_piece(self, ocr_de_carte) -> None:
        assert _analyser()[mistral_ocr.CHAMP_NUM_PIECE] == NUMERO

    def test_le_type_de_la_piece(self, ocr_de_carte) -> None:
        assert _analyser()[mistral_ocr.CHAMP_TYPE_PIECE] == "CNI"

    def test_un_passeport_se_nomme_passeport(self, ocr_de_carte) -> None:
        ClientFactice.texte = mrz_td3(nom=NOM, prenoms=PRENOMS)
        assert _analyser()[mistral_ocr.CHAMP_TYPE_PIECE] == "Passeport"

    def test_la_nationalite_en_adjectif(self, ocr_de_carte) -> None:
        """La fiche écrit « Française », pas « FRA » : proposer le code
        ferait recopier le code."""
        assert _analyser()[mistral_ocr.CHAMP_NATIONALITE] == "Française"

    def test_le_lieu_de_naissance_vient_de_la_zone_imprimee(
        self, ocr_de_carte
    ) -> None:
        """Il n'est PAS dans la bande : la norme ne le porte pas. Seule la
        lecture de la zone imprimée peut le rendre."""
        assert _analyser()[mistral_ocr.CHAMP_LIEU_NAISSANCE] == "Lyon 3e"


class TestCeQueLaMrzNeDoitPasEcraser:
    def test_le_nom_garde_ses_accents(self, ocr_de_carte) -> None:
        """La bande translittère : « LEFEVRE » n'y dira jamais « Lefèvre ».
        Laisser la MRZ gagner sur le nom referait ce défaut."""
        assert _analyser()["nom"] == "Lefèvre"

    def test_le_numero_de_la_mrz_bat_celui_du_modele(
        self, ocr_de_carte
    ) -> None:
        """Là, c'est l'inverse : un numéro alphanumérique se recopie mal (O
        contre 0), et la bande porte une clé de contrôle qui le valide."""
        ClientFactice.champs = {**ClientFactice.champs, "numero_document": "D4A2B7C9I"}
        assert _analyser()[mistral_ocr.CHAMP_NUM_PIECE] == NUMERO


class TestLibelles:
    def test_un_pays_non_liste_ne_se_propose_pas(self) -> None:
        """Doctrine du module : None veut dire « je ne conclus pas ».
        Deviner l'adjectif d'un pays absent de la liste serait une
        invention, et « FRA » recopié dans la fiche serait un déchet."""
        assert mistral_ocr.libelle_nationalite("XXX") is None
        assert mistral_ocr.libelle_nationalite(None) is None

    def test_un_type_inconnu_ne_se_propose_pas(self) -> None:
        assert mistral_ocr.libelle_type_piece("autre") is None
        assert mistral_ocr.libelle_type_piece(None) is None


class TestOuCesChampsEcrivent:
    def test_les_quatre_sont_des_cibles_d_ecriture(self) -> None:
        """Sans cette liste, la valeur s'afficherait au conseiller et son
        clic n'écrirait rien."""
        cibles = mistral_ocr.CIBLES_PAR_TYPE["piece_identite"]
        for champ in (
            mistral_ocr.CHAMP_NUM_PIECE,
            mistral_ocr.CHAMP_TYPE_PIECE,
            mistral_ocr.CHAMP_NATIONALITE,
            mistral_ocr.CHAMP_LIEU_NAISSANCE,
        ):
            assert champ in cibles, champ

    def test_elles_visent_le_bilan_et_non_les_colonnes(self) -> None:
        """L'état civil détaillé vit dans `FicheData`, pas sur `personne` :
        le dot-path le dit, il n'y a rien à deviner."""
        for champ in (
            mistral_ocr.CHAMP_NUM_PIECE,
            mistral_ocr.CHAMP_TYPE_PIECE,
            mistral_ocr.CHAMP_NATIONALITE,
            mistral_ocr.CHAMP_LIEU_NAISSANCE,
        ):
            assert mistral_ocr.vise_le_bilan("piece_identite", champ), champ
