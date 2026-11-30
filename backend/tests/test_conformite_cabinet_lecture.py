"""Lecture OCR des pièces de conformité du cabinet : jamais de réseau."""

import pytest

from app.services.conformite_cabinet import lecture
from app.services.conformite_cabinet.mappage import PIECES


class FauxClient:
    appels: list[tuple] = []
    rendu: dict = {}
    # Le texte lu : un montant ou une date qu'il ne porte pas est retiré par
    # l'ancrage (`mistral_ocr._extraire_ancre`).
    texte: str = "texte ocr"

    def ocr(self, contenu, mime):
        FauxClient.appels.append(("ocr", mime))
        return FauxClient.texte

    def extraire(self, texte, schema):
        FauxClient.appels.append(("extraire", schema))
        return dict(FauxClient.rendu)


@pytest.fixture
def faux(monkeypatch):
    FauxClient.appels = []
    FauxClient.rendu = {}
    FauxClient.texte = "texte ocr"
    monkeypatch.setattr(lecture, "ClientMistral", FauxClient)
    monkeypatch.setattr(lecture, "configure", lambda: True)
    monkeypatch.setattr(lecture, "texte_pdf_borne", lambda contenu: "")
    return FauxClient


def test_rc_pro_lue(faux):
    faux.rendu = {"assureur": "Assureur Exemple", "montant_sinistre": 1500000}
    faux.texte = "Assureur Exemple : 1 500 000 euros par sinistre"
    res = lecture.lire(b"%PDF", "application/pdf", "rc_pro")
    assert res.mode == "ocr"
    assert res.valeurs["assureur"] == "Assureur Exemple"
    assert res.valeurs["montant_sinistre"] == 1500000
    assert ("extraire", lecture.LuRcPro) in faux.appels


def test_sans_cle_lecture_manuelle(faux, monkeypatch):
    monkeypatch.setattr(lecture, "configure", lambda: False)
    res = lecture.lire(b"%PDF", "application/pdf", "rc_pro")
    assert res == lecture.Lecture({}, "manuel")
    assert faux.appels == []


def test_formation_statuts_normalises(faux):
    """AMF est lu comme CIF ; IOBSP est lu puis ignoré."""
    faux.rendu = {"statuts_couverts": ["DDA", "AMF", "Hoguet", "IOBSP", "assurance", "xyz"]}
    res = lecture.lire(b"%PDF", "application/pdf", "formation")
    assert res.valeurs["statuts_couverts"] == ["coa", "cif", "carte_t"]


def test_credit_immobilier_n_est_pas_la_carte_t(faux):
    """« Crédit immobilier » est de l'IOBSP (ignoré), pas de la carte T,
    malgré « immobilier » ; « transaction immobilière » est la carte T."""
    faux.rendu = {"statuts_couverts": ["Crédit immobilier", "Transaction immobilière"]}
    res = lecture.lire(b"%PDF", "application/pdf", "formation")
    assert res.valeurs["statuts_couverts"] == ["carte_t"]
    faux.rendu = {"statuts_couverts": ["Crédit immobilier"]}
    res = lecture.lire(b"%PDF", "application/pdf", "formation")
    assert res.valeurs["statuts_couverts"] is None


def test_habilitation_lue(faux):
    faux.rendu = {"nom_personne": "Paul Dupont", "numero_carte": "CPI 7501 2026 000 000 001",
                  "date_fin": "2027-06-30"}
    faux.texte = "Carte CPI 7501 2026 000 000 001, valable jusqu'au 30/06/2027"
    res = lecture.lire(b"%PDF", "application/pdf", "attestation_habilitation")
    assert ("extraire", lecture.LuHabilitation) in faux.appels
    assert res.valeurs == {"nom_personne": "Paul Dupont",
                           "numero_carte": "CPI 7501 2026 000 000 001",
                           "date_fin": "2027-06-30"}


def test_code_inconnu_lu_en_document_date(faux):
    lecture.lire(b"%PDF", "application/pdf", "registre_rgpd")
    assert ("extraire", lecture.LuDocumentDate) in faux.appels


def test_couche_texte_evite_ocr(faux, monkeypatch):
    monkeypatch.setattr(lecture, "texte_pdf_borne", lambda contenu: "texte natif")
    lecture.lire(b"%PDF", "application/pdf", "kbis")
    assert not any(a[0] == "ocr" for a in faux.appels)


def test_code_hors_pieces_refuse(faux):
    with pytest.raises(ValueError):
        lecture.lire(b"x", "application/pdf", "nimporte_quoi")


def test_tous_les_codes_de_pieces_acceptes(faux):
    for p in PIECES:
        lecture.lire(b"x", "application/pdf", p.code)


def test_statuts_mots_entiers(faux):
    # « spécifique » ne se lit pas « cif », « Elias » pas « ias ».
    faux.rendu = {"statuts_couverts": ["Formation spécifique DDA"]}
    res = lecture.lire(b"%PDF", "application/pdf", "formation")
    assert res.valeurs["statuts_couverts"] == ["coa"]


def test_statuts_non_reconnus_rendent_none(faux):
    faux.rendu = {"statuts_couverts": ["Elias"]}
    res = lecture.lire(b"%PDF", "application/pdf", "formation")
    assert res.valeurs["statuts_couverts"] is None


def test_lire_depuis_texte_sans_ocr(faux):
    """Dépôt groupé : le texte obtenu pour classer sert à l'extraction, le
    PDF n'est pas relu par OCR."""
    faux.rendu = {"siren": "901234567"}
    res = lecture.lire_depuis_texte("Extrait Kbis", "kbis")
    assert res.mode == "ocr" and res.valeurs["siren"] == "901234567"
    assert faux.appels == [("extraire", lecture.LuKbis)]


def test_lire_depuis_texte_normalise_les_statuts(faux):
    faux.rendu = {"statuts_couverts": ["DDA"]}
    assert lecture.lire_depuis_texte("Formation", "formation").valeurs["statuts_couverts"] == ["coa"]


def test_lire_depuis_texte_vide_ou_sans_cle_manuel(faux, monkeypatch):
    assert lecture.lire_depuis_texte("  ", "kbis") == lecture.Lecture({}, "manuel")
    monkeypatch.setattr(lecture, "configure", lambda: False)
    assert lecture.lire_depuis_texte("Extrait Kbis", "kbis") == lecture.Lecture({}, "manuel")
    assert faux.appels == []
    with pytest.raises(ValueError):
        lecture.lire_depuis_texte("x", "nimporte_quoi")


def test_statuts_absents_deduits_de_l_intitule(faux):
    """Mistral rend statuts_couverts null sur les deux
    attestations du dossier test ; l'intitulé suffit à les déduire."""
    faux.rendu = {"intitule": "Formation continue IAS : assurance vie", "statuts_couverts": None}
    assert lecture.lire_depuis_texte("Formation", "formation").valeurs["statuts_couverts"] == ["coa"]
    faux.rendu = {"intitule": "Transaction immobilière : déontologie", "statuts_couverts": None}
    assert lecture.lire_depuis_texte("Formation", "formation").valeurs["statuts_couverts"] == ["carte_t"]
    faux.rendu = {"intitule": "Gestion du temps", "statuts_couverts": None}
    assert lecture.lire_depuis_texte("Formation", "formation").valeurs["statuts_couverts"] is None


def test_document_date_consigne_la_date_de_fin():
    """La date de revue n'est pas une date de fin : la consigne part dans le
    schéma envoyé au modèle."""
    proprietes = lecture.LuDocumentDate.model_json_schema()["properties"]
    assert "revue" in proprietes["date_document"]["description"]
    assert "explicitement" in proprietes["date_fin"]["description"]


def test_date_de_fin_absente_du_texte_retiree(faux):
    """Une date de fin que la pièce ne porte pas (RC pro, ORIAS) nourrirait le
    calendrier des échéances : l'extraction passe par l'ancrage au texte lu
    (`mistral_ocr._extraire_ancre`), comme toutes les autres lectures."""
    faux.rendu = {"assureur": "Assureur Exemple", "date_debut": "2026-01-01", "date_fin": "2027-12-31"}
    res = lecture.lire_depuis_texte("Attestation RC pro Assureur Exemple, du 01/01/2026.", "rc_pro")
    assert res.valeurs["date_fin"] is None
    assert res.valeurs["date_debut"] == "2026-01-01"
    assert res.valeurs["assureur"] == "Assureur Exemple"
    faux.rendu = {"numero_orias": "12345678", "date_fin": "2027-02-28"}
    lu = lecture.lire_depuis_texte("Inscription ORIAS 12345678", "attestation_orias")
    assert lu.valeurs["date_fin"] is None
    assert lu.valeurs["numero_orias"] == "12345678"
