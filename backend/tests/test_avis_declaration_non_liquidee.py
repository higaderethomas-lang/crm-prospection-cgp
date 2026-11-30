"""Une déclaration 2042 non liquidée n'est pas un avis d'imposition.

La 2042 imprime la ligne du revenu fiscal de référence
« non calculé » et se dit elle-même « ne vaut pas avis d'impôt » : la règle
y lisait le « 1 » de « 1AJ » ou un millésime comme revenu fiscal de
référence, et la pièce sortait en avis. Textes fabriqués, chiffres inventés.
"""

import pytest

from app.services.lecture_pieces.avis_imposition import lire_avis_imposition
from tests.test_lecture_avis_imposition import _pdf_lignes

DECLARATION_2042 = """Declaration des revenus 2025
Formulaire 2042
Revenu fiscal de reference non calcule
1AJ Salaires 42 000
Ce document ne vaut pas avis d'impot"""


@pytest.mark.parametrize(
    "texte",
    [
        DECLARATION_2042,
        "Revenu fiscal de référence : pas encore calculé\nMontant 2025",
        "Déclaration des revenus\nRevenu fiscal de référence : pas encore calculé en 2025",
        "Revenu fiscal de référence 38 000\nCe document ne constitue pas un avis d'imposition",
        "Revenu fiscal de référence 38 000\nImpôt sur le revenu : non calculé",
    ],
)
def test_une_declaration_qui_se_dit_non_liquidee_n_est_pas_un_avis(texte):
    assert lire_avis_imposition(texte) is None


def test_le_repli_ne_prend_ni_un_millesime_ni_un_rang_de_case():
    # Le libellé sans montant, suivi d'un millésime puis d'une case.
    assert lire_avis_imposition("Votre revenu fiscal de reference en 2025 1AJ") is None


def test_le_repli_lit_un_montant_credible_derriere_un_millesime():
    avis = lire_avis_imposition("Votre revenu fiscal de reference 2024 : 45 230 EUR")
    assert avis is not None
    assert avis.revenu_fiscal_reference == 45230


def test_le_repli_admet_un_zero_explicite():
    avis = lire_avis_imposition("Votre revenu fiscal de reference : 0 EUR")
    assert avis is not None
    assert avis.revenu_fiscal_reference == 0


def test_un_vrai_avis_reste_un_avis():
    avis = lire_avis_imposition(
        "Avis d'impôt 2025 sur les revenus de l'année 2024\n"
        "Revenu fiscal de référence 62 400\n"
    )
    assert avis is not None and avis.revenu_fiscal_reference == 62400


@pytest.mark.parametrize(
    "texte",
    [
        # Une réduction ou un crédit d'impôt non calculé n'est pas la déclaration.
        "Revenu fiscal de référence 38 000\nRéduction d'impôt non calculée",
        "Revenu fiscal de référence 38 000\nCrédit d'impôt non calculé",
        # L'avis de situation déclarative porte un revenu fiscal calculé.
        "Avis de situation déclarative\nRevenu fiscal de référence 38 000\n"
        "Ce document ne vaut pas avis d'impôt",
    ],
)
def test_ce_qui_n_est_pas_une_declaration_non_liquidee_reste_lu(texte):
    avis = lire_avis_imposition(texte)
    assert avis is not None and avis.revenu_fiscal_reference == 38000


def test_la_cascade_n_envoie_pas_une_declaration_au_modele(monkeypatch):
    from app.config import reglages
    from app.services import mistral_ocr

    appels = []

    class ClientFactice:
        def __init__(self, *args, **kwargs):
            pass

        def ocr(self, contenu, mime):
            appels.append("ocr")
            return DECLARATION_2042

        def extraire(self, texte, schema):
            appels.append("extraire")
            return {"salaires_declarant_1": 42000}

    monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientFactice)
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")
    # Couche texte native : rien ne part à l'OCR.
    pdf = _pdf_lignes(DECLARATION_2042.splitlines())
    assert mistral_ocr.analyser_piece(pdf, "application/pdf", "avis_imposition") == {}
    assert appels == []
    # Scan : l'OCR la dit déclaration, le modèle n'est pas appelé.
    assert mistral_ocr.analyser_piece(b"scan", "image/jpeg", "avis_imposition") == {}
    assert appels == ["ocr"]
