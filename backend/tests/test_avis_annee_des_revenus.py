"""L'année d'un avis d'imposition est celle de ses revenus.

Un avis établi en 2023 sur les revenus de 2022 sortait « revenus 2023 »
(`annee_des_revenus_de_l_avis`). La ligne du plafond d'épargne retraite (« plafond
pour les revenus de 2025 ») n'est pas l'année des revenus. Pur, sans base.
"""

from __future__ import annotations

from app.services.lecture_pieces.avis_imposition import (
    ChampsAvis,
    annee_des_revenus_de_l_avis,
    lire_avis_imposition,
)
from app.services.lecture_pieces.relecture_avis import ecarter_les_rubriques_confondues

# Foyer fictif : Yves Barbier. La ligne du plafond vient AVANT le titre,
# comme sur une couche texte qui commence par le cadre d'épargne retraite.
AVIS_PLAFOND_EN_TETE = "\n".join([
    "Plafond epargne retraite pour les revenus de 2025 : 4 399",
    "AVIS D'IMPOT 2023 SUR LES REVENUS DE 2022",
    "Declarant 1 : BARBIER Yves",
    "Nombre de parts : 1",
    "Revenu fiscal de reference 25 300",
])


def test_la_ligne_du_plafond_avant_le_titre_ne_donne_pas_l_annee():
    assert annee_des_revenus_de_l_avis(AVIS_PLAFOND_EN_TETE) == 2022
    avis = lire_avis_imposition(AVIS_PLAFOND_EN_TETE)
    assert avis is not None and avis.annee_revenus == 2022


def test_deux_annees_differentes_ne_concluent_pas():
    texte = "Impot sur les revenus de 2022\nSolde d'impot sur les revenus 2023"
    assert annee_des_revenus_de_l_avis(texte) is None


def test_la_meme_annee_imprimee_deux_fois():
    texte = "AVIS D'IMPOT 2025 SUR LES REVENUS DE 2024\nImpôt et prélèvements sociaux sur les revenus de 2024"
    assert annee_des_revenus_de_l_avis(texte) == 2024


def test_sans_titre_aucune_annee():
    assert annee_des_revenus_de_l_avis("Plafond pour les revenus de 2025") is None
    assert annee_des_revenus_de_l_avis(None) is None


def test_la_relecture_corrige_l_annee_du_modele():
    """Le modèle a lu 2023 (l'année de l'avis) : l'année imprimée des revenus
    la remplace, et le champ se dit relu."""
    avis = ChampsAvis(annee_revenus=2023, revenu_fiscal_reference=25300)
    corriges = ecarter_les_rubriques_confondues(avis, AVIS_PLAFOND_EN_TETE)
    assert avis.annee_revenus == 2022
    assert "annee_revenus" in corriges


def test_la_relecture_garde_l_annee_quand_le_texte_se_tait():
    avis = ChampsAvis(annee_revenus=2023, revenu_fiscal_reference=25300)
    corriges = ecarter_les_rubriques_confondues(avis, "Revenu fiscal de reference 25 300")
    assert avis.annee_revenus == 2023
    assert "annee_revenus" not in corriges
