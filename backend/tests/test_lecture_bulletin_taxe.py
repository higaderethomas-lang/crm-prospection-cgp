"""Lecteurs déterministes : bulletin de salaire, taxe foncière, relevés de
placement.

Doctrine : la règle d'abord, l'API seulement si elle ne
conclut pas. Ces tests vérifient qu'elle conclut sur les mises en page
réelles, et qu'elle REFUSE de conclure sur une lecture partielle plutôt
que de proposer une moitié de document.
"""

from app.services.lecture_pieces.bulletin_salaire import lire_bulletin_salaire
from app.services.lecture_pieces.taxe_fonciere import lire_taxe_fonciere

BULLETIN = """
ACME
SIRET 552 100 554 00021

BULLETIN DE PAIE
Période : 2025-12

Nom et prenom du salarie : M. Julien MERCIER
Emploi        Qualification       Coefficient
Ingenieur     Cadre (position 2.2)  130

Libelle                          Base      Taux     Montant
Salaire de base                 4 000,00            4 000,00
Salaire brut                                        4 250,00
Net a payer apres impot                             3 120,45
Cumul net imposable (annee 2025)                   48 600,00
"""

TAXE = """
DIRECTION GENERALE DES FINANCES PUBLIQUES
TAXE FONCIERE 2025

Adresse du bien impose : 18 rue des Lilas
Commune de situation : LYON
Nature des locaux : Maison
Valeur locative cadastrale : 5 400
Montant de la taxe : 1 420,00 EUR
Date limite de paiement : 15/10/2025
"""


class TestBulletin:
    def test_la_regle_lit_un_bulletin_complet(self) -> None:
        lu = lire_bulletin_salaire(BULLETIN)

        assert lu is not None
        # Deux en-têtes qui ne s'emboîtent pas : la PREMIÈRE ligne fait
        # foi, on ne va pas deviner laquelle des deux nomme l'employeur.
        assert lu.employeur == "ACME"
        assert lu.net_imposable_cumul_annuel == "48600"
        assert lu.net_a_payer_du_mois == "3120"
        assert lu.periode == "2025-12"
        assert lu.siret_employeur == "55210055400021"

    def test_la_raison_sociale_complete_gagne_sur_la_marque(self) -> None:
        """Un en-tête porte souvent la marque puis la raison sociale
        complète : c'est la seconde qui identifie l'employeur, et que le
        bilan doit porter. La règle ne s'applique que quand la
        seconde CONTIENT la première, sinon on ne devine pas."""
        # Fixture à lui seul, et non une variante du bulletin
        # partagé : la règle porte sur l'emboîtement des deux premières
        # lignes, elle mérite un texte qui l'exerce sans dépendre d'un
        # fixture que d'autres tests font évoluer.
        lu = lire_bulletin_salaire(
            "Belvedere\n"
            "Belvedere Gestion\n"
            "BULLETIN DE PAIE\n"
            "Nom et prenom du salarie : M. Julien MERCIER\n"
            "Salaire brut 4 250,00\n"
        )

        assert lu is not None
        assert lu.employeur == "Belvedere Gestion"

    def test_le_poste_n_est_pas_le_libelle_d_a_cote(self) -> None:
        """Défaut connu : sur deux colonnes mises à plat par l'OCR, le poste
        s'appelait « Qualification », le libellé voisin."""
        lu = lire_bulletin_salaire(BULLETIN)

        assert lu is not None
        assert lu.emploi not in ("Qualification", "Coefficient")

    def test_le_cumul_ne_ramasse_pas_l_annee_entre_parentheses(self) -> None:
        """« Cumul net imposable (annee 2025) | 48 600,00 » rendait 2025."""
        lu = lire_bulletin_salaire(BULLETIN)

        assert lu is not None
        assert lu.net_imposable_cumul_annuel != "2025"

    def test_une_lecture_partielle_ne_conclut_pas(self) -> None:
        """Sans salarié nommé, la règle passe la main plutôt que de
        proposer une moitié de bulletin : l'IA fait mieux sur ce cas."""
        assert lire_bulletin_salaire("ACME\nSalaire brut 4 250,00") is None

    def test_un_texte_vide_ne_conclut_pas(self) -> None:
        assert lire_bulletin_salaire("") is None


class TestTaxeFonciere:
    def test_la_regle_lit_un_avis_complet(self) -> None:
        lu = lire_taxe_fonciere(TAXE)

        assert lu is not None
        assert lu.montant_total == "1420"
        assert lu.annee == "2025"
        assert lu.commune == "LYON"
        assert lu.adresse_bien == "18 rue des Lilas"

    def test_le_montant_ne_ramasse_pas_la_date_limite(self) -> None:
        """Une date n'est pas un montant : la fenêtre qui suit l'ancre est
        purgée de ses dates avant de chercher."""
        lu = lire_taxe_fonciere(TAXE)

        assert lu is not None
        assert lu.montant_total not in ("15", "2025", "10")

    def test_sans_montant_la_regle_ne_conclut_pas(self) -> None:
        """Le montant EST la valeur qui compte pour le bilan : une lecture
        qui ne le trouve pas n'a pas lu un avis de taxe foncière."""
        assert lire_taxe_fonciere("TAXE FONCIERE 2025\nCommune : LYON") is None

    def test_la_boite_postale_du_centre_n_est_pas_le_montant(self) -> None:
        """La boîte postale « CS 40712 » du centre des impôts
        fonciers sortait comme montant, puis le code postal de sa ligne
        CEDEX ; sans ancre connue, l'avis entier partait à l'IA."""
        lu = lire_taxe_fonciere(TAXE_A_L_ECHEANCE)

        assert lu is not None
        assert lu.montant_total == "1214"

    def test_le_montant_imprime_avant_son_libelle(self) -> None:
        """« 1711,00 € Montant de vos taxes foncières » : le montant PRÉCÈDE
        son libellé. L'année lue « 1711 » en
        était la copie, elle est bornée à un millésime."""
        lu = lire_taxe_fonciere(
            "Taxes foncières\n1711,00 € Montant de vos taxes foncières\n"
        )

        assert lu is not None
        assert lu.montant_total == "1711"
        assert lu.annee != "1711"

    def test_la_ligne_de_contact_n_ancre_aucun_montant(self) -> None:
        """« Pour le montant de votre impôt : »
        suivi de « B P 30917 » donnait la boîte postale pour la taxe."""
        lu = lire_taxe_fonciere(AVIS_TF_DGFIP)

        assert lu is not None
        assert lu.montant_total == "1486"
        assert lu.annee is None

    def test_l_annee_lue_avant_le_titre(self) -> None:
        """« AVIS D'IMPÔT 2025 / TAXES FONCIÈRES » : l'année précède le titre."""
        lu = lire_taxe_fonciere(
            "AVIS D'IMPÔT 2025\nTAXES FONCIÈRES\n1 420,00 € Montant de vos taxes foncières\n"
        )

        assert lu is not None
        assert lu.montant_total == "1420"
        assert lu.annee == "2025"


# Fixtures de taxe foncière (personnes et lieux fictifs).
TAXE_A_L_ECHEANCE = """AVIS_TF_RG
CENTRE DES FINANCES PUBLIQUES
SIP VAL-FICTIF
5 RUE DES TILLEULS CS 60218
45918 VAL-FICTIF CEDEX 9
Contrat de prélèvement : P3 45 0000000 00 MOREAU PIERRE
984 CHEMIN DES CHÊNES
45760 BOURG-FICTIF
081
VILLE-FICTIVE
Somme à prélever
1 214,00 €
Date limite de paiement : 15/10/2025
Vous avez choisi le prélèvement à l'échéance.
La somme due est prélevée automatiquement,
• pour le paiement de votre impôt : vous n'avez pas à envoyer de chèque.
SIP VAL-FICTIF
5 RUE DES TILLEULS CS 60218
45918 VAL-FICTIF CEDEX 9
Tél : 01 00 00 00 01
• pour le montant de votre impôt :
CDIF SAINT-FICTIF-SUR-LOIRE
SECT FONC 1
12 AVENUE DU MARCHÉ
CS 40712
45944 SAINT-FICTIF-SUR-LOIRE CEDEX 2
Tél : 01 00 00 00 02
En tant que propriétaire, vous devez déclarer tout changement intervenu depuis votre dernière déclaration
concernant la situation d'occupation de vos locaux affectés à l'habitation.
QX7PLM PROPRIETAIRE MOREAU PIERRE
1214
INFORMATIONS SUR VOTRE TAXE FONCIÈRE
"""

AVIS_TF_DGFIP = "AVIS_TF_RG\nLYON\n (C) : 05 23 111 222 333\n24 01 4051234 22\n" + "\n".join(
    ["Contrat de prélèvement : M3 01 0112345 48", "Référence unique de mandat :",
     "FR46ZZZ005002M301011234548", "069   L01234 J", "010", "RHONE", "069", "LYON", "221",
     "05/09/2024", "31/08/2024", "69003"]
) + """
CENTRE DES FINANCES PUBLIQUES
SIP   LYON 3
12 RUE DES CERISIERS BP60411
69421 LYON CEDEX 03
MERCIER JULIEN
RESIDENCE LES TILLEULS
4 ALL DES ACACIAS
69003 LYON
•  pour le paiement de votre impôt :
SIP   LYON 3
12 RUE DES CERISIERS BP60411
69421 LYON CEDEX 03
Tél : 04 00 00 00 00
•  pour le montant de votre impôt :
SDIF DU RHONE
CELL. FONC. DEP DU RHONE
12 RUE DES CERISIERS
B P 30917
69421 LYON
Tél : 04 00 00 00 00
Somme à prélever
         326,00 €
      1486,00 €Montant de vos taxes foncières
-         1 160,00 €Acomptes mensuels déjà versés
Cette somme sera prélevée selon cet échéancier :
"""


# ---------------------------------------------------------------------------
# Relevés de placement : ils alimentent une LIGNE du tableau
# `placementsFinanciers`, pas un champ scalaire.
# ---------------------------------------------------------------------------

RELEVE_AV = """
EXEMPLE VIE
Releve annuel de situation

Contrat Horizon - Situation au 31/12/2025
Numero de contrat : 4455667788
Souscripteur : M. Julien MERCIER
Date d'effet : 12/06/2015
Mode de gestion : gestion libre
Valeur de rachat au 31/12/2025 : 182 400,00 EUR
"""

RELEVE_SCPI = """
BELVEDERE GESTION
Releve de parts de SCPI

Nombre de parts : 120
Valeur de retrait : 96 000,00 EUR
Date de souscription : 03/09/2019
"""


class TestReleveDePlacement:
    def test_l_assurance_vie_rend_une_ligne_de_placement(self) -> None:
        from app.services.lecture_pieces.releve_placement import (
            lire_releve_placement,
        )

        ligne = lire_releve_placement(RELEVE_AV)

        assert ligne is not None
        assert ligne.type == "Assurance-vie"
        assert ligne.etablissement == "EXEMPLE VIE"
        assert ligne.encours == "182400"
        assert ligne.dateOuverture == "2015-06-12"
        # Rien sur un relevé ne dit à qui le contrat appartient dans un
        # couple : l'attribution reste au conseiller.
        assert ligne.attribution == ""

    def test_l_encours_ne_ramasse_pas_le_quantieme_de_la_date(self) -> None:
        """« Valeur de rachat au 31/12/2025 : 182 400,00 » rendait 31."""
        from app.services.lecture_pieces.releve_placement import (
            lire_releve_placement,
        )

        ligne = lire_releve_placement(RELEVE_AV)

        assert ligne is not None
        assert ligne.encours not in ("31", "12", "2025")

    def test_la_scpi_se_reconnait_et_lit_sa_valeur_de_retrait(self) -> None:
        from app.services.lecture_pieces.releve_placement import (
            lire_releve_placement,
        )

        ligne = lire_releve_placement(RELEVE_SCPI)

        assert ligne is not None
        # Le libellé suit celui du Select de la fiche : il est
        # proposé TEL QUEL au conseiller, qui l'accepte d'un clic, et un type
        # que l'écran ne connaît pas s'affiche vide.
        assert ligne.type == "Pierre-papier (SCPI, OPCI)"
        assert ligne.encours == "96000"

    def test_sans_encours_la_regle_ne_conclut_pas(self) -> None:
        """Une ligne de patrimoine sans encours n'apprend rien : on passe
        la main plutôt que de proposer une ligne vide."""
        from app.services.lecture_pieces.releve_placement import (
            lire_releve_placement,
        )

        assert lire_releve_placement("EXEMPLE VIE\nContrat Horizon") is None

    def test_le_resume_est_lisible_par_le_conseiller(self) -> None:
        """Le bandeau affiche la valeur telle quelle : pour une ligne, ce
        doit être une phrase, jamais un JSON."""
        from app.services.lecture_pieces.releve_placement import (
            lire_releve_placement,
            resume_placement,
        )

        resume = resume_placement(lire_releve_placement(RELEVE_AV))

        assert "Assurance-vie" in resume
        assert "EXEMPLE VIE" in resume
        assert "182400" in resume
        assert "{" not in resume


# ---------------------------------------------------------------------------
# Tableau d'amortissement (ligne de `creditsEnCours`) et Kbis (scalaires).
# ---------------------------------------------------------------------------

PRET = """
BANQUE EXEMPLE
Tableau d'amortissement

Preteur : Banque Exemple
Numero de pret : 4471028
Pret immobilier
Capital initial emprunte : 200 000,00 EUR
Taux nominal : 1,20
Duree : 240 mois
Date de la premiere echeance : 05/01/2020
Date de la derniere echeance : 05/12/2039
Mensualite hors assurance : 938,00 EUR
"""

KBIS = """
GREFFE DU TRIBUNAL DE COMMERCE

Immatriculation au RCS, numero : 552 100 554 R.C.S. Paris
Denomination ou raison sociale : Belvedere Gestion
Forme juridique : Societe par actions simplifiee
Adresse du siege : 12 rue de la Paix, 75002 Paris
Activite principale declaree : Conseil en systemes informatiques
Capital social : 50 000,00 EUR
"""


class TestTableauAmortissement:
    def test_le_capital_restant_du_se_calcule(self) -> None:
        """Il ne se LIT pas : la dernière ligne d'un tableau vaut zéro, et
        c'est elle qu'une recherche naïve ramasse."""
        from datetime import date

        from app.services.lecture_pieces.tableau_amortissement import (
            lire_tableau_amortissement,
        )

        ligne = lire_tableau_amortissement(PRET, reference=date(2030, 1, 5))

        assert ligne is not None
        assert ligne.type == "Prêt immobilier"
        assert ligne.mensualite == "938"
        assert ligne.echeanceFin == "2039-12-05"
        # 121 echeances honorees sur 240 : il reste plus de la moitie du
        # capital (l'amortissement d'un pret est lent au debut).
        reste = int(ligne.capitalRestant)
        assert 100_000 < reste < 200_000

    def test_un_pret_non_commence_garde_tout_son_capital(self) -> None:
        from datetime import date

        from app.services.lecture_pieces.tableau_amortissement import (
            lire_tableau_amortissement,
        )

        ligne = lire_tableau_amortissement(PRET, reference=date(2019, 6, 1))

        assert ligne is not None
        assert ligne.capitalRestant == "200000"

    def test_un_pret_arrive_a_terme_ne_reste_rien(self) -> None:
        from datetime import date

        from app.services.lecture_pieces.tableau_amortissement import (
            lire_tableau_amortissement,
        )

        ligne = lire_tableau_amortissement(PRET, reference=date(2045, 1, 1))

        assert ligne is not None
        assert ligne.capitalRestant == "0"

    def test_sans_les_quatre_caracteristiques_la_regle_ne_conclut_pas(self) -> None:
        """Le calcul les exige toutes les quatre : une lecture partielle
        rendrait un capital restant faux, pire qu'absent."""
        from app.services.lecture_pieces.tableau_amortissement import (
            lire_tableau_amortissement,
        )

        assert lire_tableau_amortissement(
            "Pret immobilier\nCapital initial emprunte : 200 000,00 EUR"
        ) is None


class TestKbis:
    def test_la_regle_lit_la_societe(self) -> None:
        from app.services.lecture_pieces.kbis import lire_kbis

        lu = lire_kbis(KBIS)

        assert lu is not None
        assert lu.denomination == "Belvedere Gestion"
        assert lu.forme_juridique == "Societe par actions simplifiee"
        assert lu.siren == "552100554"

    def test_un_numero_de_neuf_chiffres_sans_cle_valide_n_est_pas_un_siren(self) -> None:
        """La clé de Luhn est ce qui évite de prendre un numéro de dossier
        pour un SIREN et de nommer une société qui n'existe pas."""
        from app.services.lecture_pieces.kbis import lire_kbis, valider_siren

        assert valider_siren("552100554") is True
        assert valider_siren("123456789") is False
        assert lire_kbis(
            "Dossier 123 456 789\nDenomination : Belvedere"
        ) is None
