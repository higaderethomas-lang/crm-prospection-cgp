"""Une valeur rendue par le modèle doit être écrite dans le texte qu'il a lu.

Deux défauts constatés : 40 000 EUR de revenus fonciers inventés sur l'avis
d'un client sans revenu foncier (`ancrer_valeurs`), et des dates absentes du
texte (`ancrer_au_texte`). Chiffres inventés, personnages fictifs.
"""

import logging

import pytest

from app.config import reglages
from app.services import mistral_ocr
from app.services.lecture_pieces.ancrage import (
    ancrer_au_texte,
    date_ecrite,
    nombres_du_texte,
)
from app.services.lecture_pieces.avis_imposition import ChampsAvis
from app.services.lecture_pieces.bulletin_salaire import ChampsBulletinSalaire
from tests.pieces_echantillons import mrz_td1

TEXTE_AVIS = """Avis d'impôt 2025 sur les revenus de l'année 2024
Salaires 52 400,00 €
Pensions déclarant 1 12 000 / déclarant 2 8 500
Nombre de parts 2,5
"""


# --- Les nombres ----------------------------------------------------------------


def test_un_montant_ecrit_dans_le_texte_reste_a_la_tolerance_de_format_pres():
    for valeur in (52400, 52400.0, "52 400,00 €", "52400", "52400.0"):
        donnees, refus = ancrer_au_texte(
            {"salaires_declarant_1": valeur}, TEXTE_AVIS, ChampsAvis
        )
        assert donnees["salaires_declarant_1"] == valeur, valeur
        assert refus == []


def test_un_montant_absent_du_texte_est_refuse():
    donnees, refus = ancrer_au_texte(
        {"revenus_fonciers_nets": 40000.0, "salaires_declarant_1": 52400.0},
        TEXTE_AVIS, ChampsAvis,
    )
    assert donnees["revenus_fonciers_nets"] is None
    assert donnees["salaires_declarant_1"] == 52400.0
    assert [(r.chemin, r.motif) for r in refus] == [("revenus_fonciers_nets", "montant_absent")]


def test_un_zero_du_modele_est_refuse():
    donnees, refus = ancrer_au_texte({"impot_net": 0.0}, TEXTE_AVIS + "Impôt 0\n", ChampsAvis)
    assert donnees["impot_net"] is None
    assert [r.motif for r in refus] == ["zero"]


def test_un_nombre_d_un_ou_deux_chiffres_n_est_pas_juge():
    donnees, refus = ancrer_au_texte(
        {"nombre_parts": 3.5, "nombre_personnes_a_charge": 4, "taux_marginal_imposition": 41},
        TEXTE_AVIS, ChampsAvis,
    )
    assert donnees == {"nombre_parts": 3.5, "nombre_personnes_a_charge": 4,
                       "taux_marginal_imposition": 41}
    assert refus == []


def test_un_agregat_demande_par_le_schema_s_eprouve_comme_une_somme():
    donnees, refus = ancrer_au_texte({"pensions_retraites": 20500.0}, TEXTE_AVIS, ChampsAvis)
    assert donnees["pensions_retraites"] == 20500.0 and refus == []
    # Pas sur un champ qui n'en demande pas.
    donnees, _ = ancrer_au_texte({"revenus_fonciers_nets": 20500.0}, TEXTE_AVIS, ChampsAvis)
    assert donnees["revenus_fonciers_nets"] is None


def test_le_numero_d_une_boite_postale_n_ancre_aucun_montant():
    assert 30413 not in nombres_du_texte("Centre des impôts B P 30413 75000 PARIS")


def test_un_montant_ecrit_en_texte_d_un_autre_schema_est_juge():
    texte = "Bulletin de paie ACME\nNet à payer 3 250,40\n"
    donnees, refus = ancrer_au_texte(
        {"employeur": "ACME", "net_a_payer_du_mois": "3 250,40 €",
         "salaire_brut_du_mois": "40 000", "siret_employeur": "12345678900011"},
        texte, ChampsBulletinSalaire,
    )
    assert donnees["net_a_payer_du_mois"] == "3 250,40 €"
    assert donnees["salaire_brut_du_mois"] is None
    # Ni un nom, ni un identifiant, ni rien qui n'est pas un montant.
    assert donnees["employeur"] == "ACME"
    assert donnees["siret_employeur"] == "12345678900011"
    assert [r.chemin for r in refus] == ["salaire_brut_du_mois"]


# --- Les dates ------------------------------------------------------------------


@pytest.mark.parametrize("texte", [
    "Né le 14/03/1979 à Lyon",
    "né le 14.03.1979",
    "le 14 mars 1979",
    "le quatorze mars mil neuf cent soixante-dix-neuf",
    "IDFRALEFEVRE<<<<\n7903149M3001011FRA",
])
def test_une_date_ecrite_sous_une_de_ses_formes_reste(texte):
    assert date_ecrite("1979-03-14", texte)


def test_une_date_absente_du_texte_est_retiree_et_le_reste_ne_bouge_pas():
    donnees, refus = ancrer_au_texte(
        {"declarant_1": {"nom": "BARBIER", "prenom": "Yves", "date_naissance": "1961-04-15"},
         "adresse": "12 rue de la Paix 75002 Paris", "date_etablissement": "2025-07-25"},
        "Déclarant 1 BARBIER Yves né le 15/04/1961\nAdresse 12 rue de la Paix 75002 Paris",
        ChampsAvis,
    )
    assert donnees["declarant_1"] == {"nom": "BARBIER", "prenom": "Yves",
                                      "date_naissance": "1961-04-15"}
    assert donnees["adresse"] == "12 rue de la Paix 75002 Paris"
    assert donnees["date_etablissement"] is None
    assert [(r.chemin, r.motif) for r in refus] == [("date_etablissement", "date_absente")]


# --- Dans la cascade : tous les types passés par le modèle -----------------------


class ClientFactice:
    texte = ""
    champs: dict = {}

    def __init__(self, *args, **kwargs):
        pass

    def ocr(self, contenu, mime):
        return type(self).texte

    def extraire(self, texte, schema):
        return dict(type(self).champs)


@pytest.fixture
def modele(monkeypatch):
    monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientFactice)
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")
    return ClientFactice


def test_l_avis_ne_propose_pas_un_revenu_foncier_invente(modele, caplog):
    modele.texte = "Document scanné\n| Salaires | 52 400 |\n"
    modele.champs = {"revenus_fonciers_nets": 40000, "salaires_declarant_1": 52400}
    with caplog.at_level(logging.INFO, logger="crm"):
        champs = mistral_ocr.analyser_piece(b"scan", "image/jpeg", "avis_imposition")
    assert "revenus_fonciers_nets" not in champs
    assert champs["personne1.revenuAnnuel"] == "52400"
    evenements = [r.evenement for r in caplog.records if getattr(r, "evenement", None)]
    refus = [e for e in evenements if e["type"] == "lecture_valeur_refusee"]
    assert refus == [{"type": "lecture_valeur_refusee", "schema": "ChampsAvis",
                      "champ": "revenus_fonciers_nets", "motif": "montant_absent"}]
    # Aucune valeur personnelle au journal.
    assert "40000" not in caplog.text


def test_le_bulletin_ne_propose_pas_un_montant_invente(modele):
    modele.texte = "Document scanné sans rubrique\nEmployeur ACME\nMontant 3 250,40\n"
    modele.champs = {"employeur": "ACME", "net_a_payer_du_mois": "3 250,40",
                     "salaire_brut_du_mois": "40 000"}
    champs = mistral_ocr.analyser_piece(b"scan", "image/jpeg", "bulletin_salaire")
    assert champs["personne1.employeur"] == "ACME"
    assert champs["net_a_payer_du_mois"] == "3 250,40"
    assert "salaire_brut_du_mois" not in champs


def test_la_piece_d_identite_garde_la_primaute_de_sa_bande(modele):
    modele.texte = mrz_td1(nom="LEFEVRE", prenoms="BERNARD", numero="D4A2B7C91")
    modele.champs = {"nom": "Lefèvre", "lieu_naissance": "Lyon 3e",
                     "date_expiration": "2041-01-01"}
    champs = mistral_ocr.analyser_piece(b"photo", "image/jpeg", "piece_identite")
    # Le nom et le lieu (texte) ne sont pas jugés.
    assert champs["nom"] == "Lefèvre"
    assert champs[mistral_ocr.CHAMP_LIEU_NAISSANCE] == "Lyon 3e"
    # La bande, clés justes, prime toujours le modèle.
    assert str(champs["date_expiration"]) == "2030-02-14"


def test_une_date_de_piece_absente_du_texte_tombe(modele):
    modele.texte = "CARTE NATIONALE D'IDENTITE\nNom : LEFEVRE\nNé(e) le : 14.02.1987\n"
    modele.champs = {"nom": "Lefèvre", "date_naissance": "1987-02-14",
                     "date_expiration": "2041-01-01"}
    champs = mistral_ocr.analyser_piece(b"photo", "image/jpeg", "piece_identite")
    assert champs["date_naissance"] == "1987-02-14"
    assert "date_expiration" not in champs
