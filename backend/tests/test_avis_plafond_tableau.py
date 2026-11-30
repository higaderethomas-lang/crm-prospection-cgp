"""Le plafond d'épargne retraite imprimé EN TABLEAU par la DGFiP.

Vu en production chez un cabinet,
sur l'avis d'un couple marié : la rubrique est un tableau à une colonne par
personne du foyer, coupé entre deux pages, et seule sa dernière ligne
(« Plafond pour les cotisations versées en N ... = X = Y ») est le plafond
disponible. Le modèle prenait les VERSEMENTS de l'année pour le plafond.

Chiffres inventés, personnages fictifs.
"""

from app.services.lecture_pieces.avis_imposition import (
    ChampsAvis,
    corriger_plafonds_du_modele,
    lire_avis_imposition,
    plafonds_de_la_ligne_de_resultat,
)
from app.services.lecture_pieces.communs import sans_accents

PAGE_2_COUPLE = """DIRECTION GÉNÉRALE DES FINANCES PUBLIQUES
Avis d'impôt 2024 sur les revenus de l'année 2023
Déclarant 1
DUPONT Paul
Déclarant 2
DUPONT Anne
Situation de famille
Mariés
Nombre de parts
2
Revenu fiscal de référence 98 410
Versements épargne retraite déclarant 1............... 5120 5120
Total des charges déduites 11............................. - 5120
Le plafond disponible pour la déduction des
cotisations versées en 2024, pour la
déclaration des revenus à souscrire en 2025 est de :
Déclar. 1 Déclar. 2
Plafond total de 2022............................................. 12890 6410
Cotisations prises en compte pour 2023................ 5120
Suite en page suivante >>>
"""

PAGE_3_COUPLE = """>>> Suite de votre avis
Plafond non utilisé pour les revenus de 2021........ 2150 0
Plafond non utilisé pour les revenus de 2022........ + 2310 + 6410
Plafond non utilisé pour les revenus de 2023........ + 2490 + 0
Plafond calculé sur les revenus de 2023............... + 6180 + 6040
Plafond pour les cotisations versées en 2024....... = 13130 = 12450
"""

# La couche texte non mise en page : la rubrique s'arrête sur « Suite en
# page suivante », ce qui suit est l'en-tête « Déclar. 1 » d'un autre tableau.
ASD_NON_MIS_EN_PAGE = """Avis de situation déclarative à l'impôt sur le revenu 2026
Déclarant 1
BARBIER Yves
INFORMATIONS COMPLÉMENTAIRES
Revenu fiscal de référence 25 300
Plafond épargne retraite
Le plafond disponible pour la déduction des
Suite en page suivante >>>
Déclar. 1
84210
- 8421
75789
Montant
déclaré
512
Le plafond disponible pour la déduction des cotisations versées en 2026, pour la
déclaration des revenus à souscrire en 2027 est de :
Plafond total de 2024
Plafond pour les cotisations versées en 2026
"""


def _t(texte: str) -> str:
    return sans_accents(texte)


def test_la_ligne_de_resultat_donne_les_deux_colonnes():
    assert plafonds_de_la_ligne_de_resultat(_t(PAGE_3_COUPLE)) == (13130, 12450)


def test_une_seule_colonne_donne_le_seul_declarant_1():
    ligne = "Plafond pour les cotisations versées en 2024....... = 9 870"
    assert plafonds_de_la_ligne_de_resultat(_t(ligne)) == (9870, None)


def test_espaces_de_milliers_cellules_d_ocr_et_ligne_suivante():
    assert plafonds_de_la_ligne_de_resultat(
        _t("Plafond pour les cotisations versées en 2024 .... = 13 130 = 12 450")
    ) == (13130, 12450)
    assert plafonds_de_la_ligne_de_resultat(
        _t("| Plafond pour les cotisations versées en 2024 | = 13130 | = 12450 |")
    ) == (13130, 12450)
    assert plafonds_de_la_ligne_de_resultat(
        _t("Plafond pour les cotisations versées en 2024\n= 13130 = 12450")
    ) == (13130, 12450)


def test_sans_separateur_deux_montants_ne_se_devinent_pas():
    texte = "Plafond pour les cotisations versées en 2024 13 130 12 450"
    assert plafonds_de_la_ligne_de_resultat(_t(texte)) is None


def test_une_colonne_1_vide_garde_sa_place():
    ligne = "| Plafond pour les cotisations versées en 2024 | | 12450 |"
    assert plafonds_de_la_ligne_de_resultat(_t(ligne)) == (None, 12450)


def test_jamais_un_montant_egal_a_l_annee_du_libelle():
    ligne = "Plafond pour les cotisations versées en 2024 = 2024 = 12450"
    assert plafonds_de_la_ligne_de_resultat(_t(ligne)) is None


def test_l_avis_de_couple_entier_lit_les_deux_plafonds():
    avis = lire_avis_imposition(PAGE_2_COUPLE + "\n" + PAGE_3_COUPLE)
    assert avis is not None
    assert avis.plafond_epargne_retraite == 13130
    assert avis.plafond_epargne_retraite_declarant_2 == 12450


def test_sans_ligne_de_resultat_aucune_autre_ligne_n_est_le_plafond():
    avis = lire_avis_imposition(PAGE_2_COUPLE)
    assert avis is not None
    assert avis.plafond_epargne_retraite is None
    assert avis.plafond_epargne_retraite_declarant_2 is None


def test_la_rubrique_s_arrete_au_renvoi_de_page():
    avis = lire_avis_imposition(ASD_NON_MIS_EN_PAGE)
    assert avis is not None
    assert avis.plafond_epargne_retraite is None
    assert avis.plafond_epargne_retraite_declarant_2 is None


# --- Ce que le modèle a lu, confronté au texte ---------------------------------


def test_le_modele_qui_prend_les_versements_pour_le_plafond_est_corrige():
    avis = ChampsAvis(plafond_epargne_retraite=5120)
    assert corriger_plafonds_du_modele(avis, PAGE_2_COUPLE) == ["plafond_epargne_retraite"]
    assert avis.plafond_epargne_retraite is None


def test_le_plafond_total_n_est_pas_le_plafond_disponible():
    avis = ChampsAvis(plafond_epargne_retraite=12890, plafond_epargne_retraite_declarant_2=6410)
    corriger_plafonds_du_modele(avis, PAGE_2_COUPLE)
    assert avis.plafond_epargne_retraite is None
    assert avis.plafond_epargne_retraite_declarant_2 is None


def test_la_ligne_de_resultat_fait_foi_sur_le_modele():
    avis = ChampsAvis(plafond_epargne_retraite=12450)
    corriges = corriger_plafonds_du_modele(avis, PAGE_3_COUPLE)
    assert set(corriges) == {"plafond_epargne_retraite", "plafond_epargne_retraite_declarant_2"}
    assert (avis.plafond_epargne_retraite, avis.plafond_epargne_retraite_declarant_2) == (
        13130, 12450,
    )


def test_un_plafond_que_le_texte_ne_porte_pas_reste_tel_quel():
    avis = ChampsAvis(plafond_epargne_retraite=7777)
    assert corriger_plafonds_du_modele(avis, PAGE_2_COUPLE) == []
    assert avis.plafond_epargne_retraite == 7777
    assert corriger_plafonds_du_modele(avis, None) == []


def test_un_plafond_porte_aussi_par_une_ligne_neutre_reste():
    texte = PAGE_2_COUPLE + "\nPlafond épargne retraite\nDéclarant 1 : 5 120 EUR\n"
    avis = ChampsAvis(plafond_epargne_retraite=5120)
    assert corriger_plafonds_du_modele(avis, texte) == []
    assert avis.plafond_epargne_retraite == 5120
