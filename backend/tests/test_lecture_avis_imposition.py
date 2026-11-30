"""Lecture DÉTERMINISTE d'un avis d'imposition.

Zéro réseau : regex sur la couche texte du PDF. Les avis de ces tests sont
FABRIQUÉS ici, libellés réalistes et chiffres inventés ; jamais un vrai avis,
jamais un vrai foyer (personnages fictifs).
"""

import io

import pytest

from app.services.analyse_rdv.texte_pdf import extraire_texte_pdf
from app.services.lecture_pieces.avis_imposition import (
    CIBLES_AVIS,
    ChampsAvis,
    lire_avis_imposition,
    propositions_avis,
    tmi_au_palier,
)


def _pdf_lignes(lignes: list[str]) -> bytes:
    """PDF d'une page portant une ligne de texte par entrée.

    Même motif que `_pdf_minimal` (test_analyse_rdv_endpoints), en
    multi-lignes : la lecture de rubrique travaille ligne à ligne, un avis
    aplati sur une seule ligne ne testerait rien de ce que pdfplumber rend
    d'un vrai avis. `WinAnsiEncoding` : sans elle, les accents des libellés
    ressortent faux.
    """
    contenu = "BT /F1 11 Tf 40 750 Td 14 TL\n"
    for ligne in lignes:
        echappee = ligne.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        contenu += f"({echappee}) Tj T*\n"
    contenu += "ET"
    flux = contenu.encode("cp1252")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
    ]
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for i, objet in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(f"{i} 0 obj\n".encode() + objet + b"\nendobj\n")
    xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n".encode() + b"0000000000 65535 f \n")
    for position in positions:
        sortie.write(f"{position:010d} 00000 n \n".encode())
    sortie.write(
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF".encode()
    )
    return sortie.getvalue()


def _texte(lignes: list[str]) -> str:
    """Le texte tel que le back le lira d'un PDF déposé : par pdfplumber."""
    return extraire_texte_pdf(_pdf_lignes(lignes))


# Un avis complet, à la mise en page d'une DGFiP 2025 sur les revenus 2024.
# Foyer fictif : Nathalie Roussel et Bernard Martin.
AVIS_COMPLET = [
    "DIRECTION GENERALE DES FINANCES PUBLIQUES",
    "AVIS D'IMPOT 2025 SUR LES REVENUS DE 2024",
    "Reference de l'avis : 25 04 123456789 01",
    "Date d'etablissement : 25/07/2025",
    "VOS INFORMATIONS",
    "Declarant 1 : ROUSSEL Nathalie",
    "Numero fiscal : 12 34 567 891 011",
    "Date de naissance : 14/03/1979",
    "Declarant 2 : MARTIN Bernard",
    "Numero fiscal : 21 09 876 543 210",
    "Date de naissance : 02/11/1976",
    "Adresse au 1er janvier : 18 rue des Tilleuls 74000 ANNECY",
    "Situation de famille : Marie(e)",
    "Nombre de parts : 3",
    "Nombre de personnes a charge : 2",
    "VOS REVENUS",
    "Traitements, salaires (declarant 1) 62 400",
    "Traitements, salaires (declarant 2) 41 250",
    "Pensions, retraites, rentes 0",
    "Revenus fonciers nets 8 700",
    "Revenus de capitaux mobiliers 3 150",
    "Benefices industriels et commerciaux 5 400",
    "Revenus de source etrangere 1 200",
    "Plus-values 2 800",
    "Pensions alimentaires percues 0",
    "Pensions alimentaires versees 4 800",
    "Deficit foncier 1 500",
    "Revenu brut global 118 100",
    "Revenu net imposable 113 300",
    "VOTRE IMPOT",
    "Impot sur le revenu net 17 842",
    "Prelevements sociaux 2 366",
    "Reductions et credits d'impot 1 240",
    "Taux marginal d'imposition 30 %",
    "Taux de prelevement a la source 11,4 %",
    "Impot sur la fortune immobiliere 3 900",
    "Revenu fiscal de reference 116 480",
    "PLAFOND EPARGNE RETRAITE",
    "Plafond pour les revenus 2024",
    "- declarant 1 : 6 240",
    "- declarant 2 : 4 125",
]


class TestLireAvisImposition:
    def test_avis_complet(self):
        avis = lire_avis_imposition(_texte(AVIS_COMPLET))
        assert avis is not None
        assert avis.annee_revenus == 2024
        assert avis.reference_avis == "250412345678901"
        assert avis.date_etablissement == "2025-07-25"
        assert avis.situation_familiale == "marie"
        assert avis.nombre_parts == 3
        assert avis.nombre_personnes_a_charge == 2
        assert avis.adresse == "18 rue des Tilleuls 74000 ANNECY"
        assert avis.revenu_fiscal_reference == 116480
        assert avis.revenu_brut_global == 118100
        assert avis.revenu_imposable == 113300
        assert avis.impot_net == 17842
        assert avis.taux_marginal_imposition == 30
        assert avis.taux_prelevement_source == 11.4
        assert avis.salaires_declarant_1 == 62400
        assert avis.salaires_declarant_2 == 41250
        assert avis.pensions_retraites == 0
        assert avis.revenus_fonciers_nets == 8700
        assert avis.revenus_capitaux_mobiliers == 3150
        assert avis.bic_bnc_ba == 5400
        assert avis.impot_ifi == 3900
        assert avis.pensions_alimentaires_versees == 4800
        assert avis.pensions_alimentaires_percues == 0
        assert avis.deficit_foncier == 1500
        assert avis.revenus_etrangers == 1200
        assert avis.prelevements_sociaux == 2366
        assert avis.reductions_credits_impot == 1240
        assert avis.plus_values == 2800

    def test_le_plafond_per_des_deux_declarants(self):
        """Le champ le plus actionnable de l'avis : il se lit,
        et il se lit pour CHAQUE déclarant."""
        avis = lire_avis_imposition(_texte(AVIS_COMPLET))
        assert avis.plafond_epargne_retraite == 6240
        assert avis.plafond_epargne_retraite_declarant_2 == 4125

    def test_les_declarants(self):
        avis = lire_avis_imposition(_texte(AVIS_COMPLET))
        assert avis.declarant_1.nom == "ROUSSEL"
        assert avis.declarant_1.prenom == "Nathalie"
        assert avis.declarant_1.numero_fiscal == "1234567891011"
        assert avis.declarant_1.date_naissance == "1979-03-14"
        assert avis.declarant_2.nom == "MARTIN"
        assert avis.declarant_2.date_naissance == "1976-11-02"

    def test_avis_partiel_rfr_et_parts_seulement(self):
        """Un avis dont l'OCR n'a rendu que l'essentiel se lit quand même :
        ce qui manque reste vide, rien n'est deviné."""
        avis = lire_avis_imposition(
            _texte([
                "AVIS D'IMPOT 2025 SUR LES REVENUS DE 2024",
                "Revenu fiscal de reference 42 000",
                "Nombre de parts 1",
            ])
        )
        assert avis is not None
        assert avis.revenu_fiscal_reference == 42000
        assert avis.nombre_parts == 1
        assert avis.impot_net is None
        assert avis.plafond_epargne_retraite is None
        assert avis.declarant_1 is None

    def test_sans_rfr_on_ne_conclut_pas(self):
        """Le RFR est la signature de l'avis : sans lui, la pièce n'en est
        pas un (ou l'OCR a échoué). On rend None, l'IA prendra la main."""
        assert lire_avis_imposition(_texte(["Bulletin de salaire", "Net a payer 2 480"])) is None
        assert lire_avis_imposition("") is None

    def test_montants_a_espaces_insecables_et_virgule(self):
        """La couche texte d'un PDF DGFiP porte des espaces insécables
        (U+00A0, U+202F) comme séparateurs de milliers et la virgule
        décimale : « 116 480,00 » vaut 116480.0, pas 116."""
        avis = lire_avis_imposition(
            "Revenu fiscal de reference 116\u00a0480,00 EUR\n"
            "Impot sur le revenu net 17\u202f842,50 EUR\n"
            "Nombre de parts 2,5\n"
        )
        assert avis.revenu_fiscal_reference == 116480.0
        assert avis.impot_net == 17842.5
        assert avis.nombre_parts == 2.5

    def test_libelles_accentues_et_casse(self):
        """Les ancres sont insensibles à la casse et aux accents : le même
        avis se lit en majuscules non accentuées comme en minuscules."""
        avis = lire_avis_imposition(
            "REVENU FISCAL DE RÉFÉRENCE 55 000\n"
            "Impôt sur le revenu net 6 120\n"
            "Plafond épargne retraite 4 500\n"
        )
        assert avis.revenu_fiscal_reference == 55000
        assert avis.impot_net == 6120
        assert avis.plafond_epargne_retraite == 4500

    def test_lecture_en_tableau_markdown(self):
        """L'OCR Mistral rend des tableaux markdown : la lecture de
        rubrique y trouve le montant dans la cellule voisine."""
        avis = lire_avis_imposition(
            "| Rubrique | Montant |\n| --- | --- |\n"
            "| Revenu fiscal de reference | 88 000 |\n"
            "| Impot sur le revenu net | 9 400 |\n"
        )
        assert avis.revenu_fiscal_reference == 88000
        assert avis.impot_net == 9400


class TestTmiAuPalier:
    """Le Select du front n'accepte que les cinq paliers du barème : une TMI
    lue hors palier s'arrondit au plus proche, elle ne s'invente pas."""

    @pytest.mark.parametrize(
        "lu,attendu",
        [(0, "0%"), (11, "11%"), (30, "30%"), (41, "41%"), (45, "45%"),
         (5, "0%"), (14, "11%"), (30.4, "30%"), (40, "41%"), (44, "45%"),
         (60, "45%")],
    )
    def test_arrondi_au_palier(self, lu, attendu):
        assert tmi_au_palier(lu) == attendu

    def test_absente(self):
        assert tmi_au_palier(None) is None


class TestPropositionsAvis:
    def _propositions(self) -> dict[str, str]:
        return propositions_avis(lire_avis_imposition(_texte(AVIS_COMPLET)))

    def test_les_cibles_du_bilan(self):
        """Les clés visées sont celles de FicheData, en dot-path : rien de
        nouveau n'est inventé dans le type du front."""
        propositions = self._propositions()
        assert propositions["personne1.revenuAnnuel"] == "62400"
        assert propositions["personne2.revenuAnnuel"] == "41250"
        assert propositions["impotRevenu"] == "17842"
        assert propositions["pensionsAlimentaires"] == "4800"
        assert propositions["tmi"] == "30%"
        assert propositions["revenuFiscalReference"] == "116480"
        # Les parts de l'avis confirment ou corrigent
        # celles de l'état civil, dans leur propre clé (`nbParts` est la
        # valeur retenue que l'écran écrit à chaque enregistrement).
        assert propositions["nbPartsSaisi"] == "3"
        assert "nbParts" not in propositions
        # Le revenu imposable de l'avis, base de l'escalier.
        assert propositions["revenuImposable"] == "113300"
        assert "revenu_imposable" not in propositions
        assert propositions["ifi"] == "true"
        assert propositions["ifiMontant"] == "3900"
        assert propositions["personnesACharge"] == "2"
        # Le bilan saisit ses dates en JJ/MM/AAAA (placeholder du front),
        # le schéma les range en AAAA-MM-JJ : la proposition prend la forme
        # du champ qu'elle vise.
        assert propositions["personne1.dateNaissance"] == "14/03/1979"
        assert propositions["personne2.dateNaissance"] == "02/11/1976"

    def test_sans_tmi_imprimee_aucune_tmi_n_est_deduite(self):
        """L'avis porte le revenu imposable et les parts,
        de quoi déduire la tranche (30 % ici) ; elle ne se propose pas pour
        autant, ce serait une valeur calculée présentée comme lue."""
        sans_tmi = [l for l in AVIS_COMPLET if "taux marginal" not in l.lower()]
        assert len(sans_tmi) == len(AVIS_COMPLET) - 1
        propositions = propositions_avis(lire_avis_imposition(_texte(sans_tmi)))
        assert "tmi" not in propositions
        assert propositions["revenuImposable"] == "113300"
        assert propositions["nbPartsSaisi"] == "3"

    def test_l_adresse_se_scinde_en_trois_champs(self):
        propositions = self._propositions()
        assert propositions["adresse"] == "18 rue des Tilleuls"
        assert propositions["codePostal"] == "74000"
        assert propositions["ville"] == "ANNECY"

    def test_un_avis_complet_renseigne_toutes_les_cibles(self):
        propositions = self._propositions()
        assert set(propositions) & CIBLES_AVIS == CIBLES_AVIS

    def test_aucune_cible_n_invente_de_champ_dans_fichedata(self):
        """LA garde de l'avis : chaque cible de l'avis existe déjà au registre
        des champs du bilan (celui de l'analyse des RDV). Une clé hors
        registre écrirait dans le JSONB un champ que le front n'affiche
        nulle part - exactement la dette qu'on ne veut pas reproduire."""
        from app.services.analyse_rdv.vocabulaires import CHAMPS_SCALAIRES

        assert CIBLES_AVIS <= set(CHAMPS_SCALAIRES)

    def test_le_reste_est_de_l_information(self):
        """Ce que le bilan ne porte pas ne crée pas de champ dans FicheData :
        il se propose en information (le CGP le voit, rien ne s'écrit)."""
        propositions = self._propositions()
        assert propositions["plafond_epargne_retraite"] == "6240"
        assert propositions["plafond_epargne_retraite_declarant_2"] == "4125"
        assert propositions["revenus_fonciers_nets"] == "8700"
        assert propositions["revenus_capitaux_mobiliers"] == "3150"
        assert propositions["bic_bnc_ba"] == "5400"
        assert propositions["annee_revenus"] == "2024"
        assert propositions["date_etablissement"] == "2025-07-25"
        assert propositions["situation_familiale"] == "marie"
        assert propositions["declarant_1_nom"] == "ROUSSEL"
        assert propositions["declarant_1_numero_fiscal"] == "1234567891011"
        for champ in ("plafond_epargne_retraite", "revenus_fonciers_nets",
                      "annee_revenus", "declarant_1_nom"):
            assert champ not in CIBLES_AVIS

    def test_un_champ_absent_ne_se_propose_pas(self):
        """Rien de vide, rien de deviné : un avis partiel ne propose que ce
        qu'il porte."""
        propositions = propositions_avis(
            ChampsAvis(revenu_fiscal_reference=42000, nombre_parts=1)
        )
        assert propositions == {"revenuFiscalReference": "42000", "nbPartsSaisi": "1"}

    def test_pas_d_ifi_pas_de_case_cochee(self):
        """L'IFI absent de l'avis ne propose PAS `ifi` à faux : le foyer
        pourrait le devoir sans que cet avis-là le dise."""
        assert "ifi" not in propositions_avis(ChampsAvis(revenu_fiscal_reference=1))
