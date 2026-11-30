"""Lecture déterministe d'une pièce déposée : `lire_piece`, sa forme JSON et
le classement par le titre (`nature_document`).

Aucun document réel : chaque échantillon est FABRIQUÉ dans le test, MRZ
comprises, avec leurs clés de contrôle calculées. Toutes les identités, les
bailleurs, les employeurs et les établissements sont inventés.
"""

from datetime import date

from app.services.lecture_pieces import lecture_en_json, lire_piece
from tests.pieces_echantillons import (
    AUJOURDHUI,
    QUITTANCE_LOYER,
    _pdf,
    _pdf_sans_texte,
    mrz_td1,
)


class TestLirePiece:
    def test_piece_d_identite_lue_par_la_mrz(self):
        contenu = _pdf(["REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE"] + mrz_td1().split("\n"))
        lecture = lire_piece(contenu, "application/pdf", "piece_identite", AUJOURDHUI)
        assert lecture is not None
        assert lecture.source == "mrz"
        assert lecture.type_lu == "piece_identite"
        assert lecture.type_declare == "piece_identite"
        assert lecture.nom == "MERCIER"
        assert lecture.date_expiration == date(2030, 2, 14)

    def test_justificatif_lu_par_le_texte(self):
        lecture = lire_piece(
            _pdf(QUITTANCE_LOYER), "application/pdf", "justificatif_domicile", AUJOURDHUI
        )
        assert lecture is not None
        assert lecture.source == "texte"
        assert lecture.type_lu == "justificatif_domicile"
        assert lecture.certitude == "sure"
        assert lecture.ville == "LYON"
        assert lecture.date_document == date(2026, 6, 12)

    def test_le_type_declare_ne_pilote_pas_la_lecture(self):
        """Une quittance déposée en case « pièce d'identité » se lit quand
        même comme une quittance : c'est ce qui permet de voir l'erreur de
        case (`type_inattendu`) plutôt que de la recopier."""
        lecture = lire_piece(
            _pdf(QUITTANCE_LOYER), "application/pdf", "piece_identite", AUJOURDHUI
        )
        assert lecture is not None
        assert lecture.type_lu == "justificatif_domicile"
        assert lecture.type_declare == "piece_identite"

    def test_image_ne_conclut_pas(self):
        assert lire_piece(b"\x89PNG\r\n\x1a\n", "image/png", "piece_identite") is None

    def test_pdf_sans_couche_texte_ne_conclut_pas(self):
        assert (
            lire_piece(_pdf_sans_texte(), "application/pdf", "piece_identite") is None
        )

    def test_pdf_hors_sujet_ne_conclut_pas(self):
        contenu = _pdf(["Note de synthese", "Rien a voir avec une piece justificative"])
        assert lire_piece(contenu, "application/pdf", "justificatif_domicile") is None

    def test_mrz_abimee_ne_rend_AUCUNE_valeur(self):
        """Le scan a mal lu un caractère : aucune valeur ne ressort.

        Le TITRE classe quand même le document : c'est une carte d'identité,
        elle le dit en toutes lettres. Ce qui ne doit pas bouger d'un pouce,
        c'est qu'aucun CHAMP n'en sorte : une date de naissance devinée sur
        une bande abîmée serait le défaut que ce module existe pour
        empêcher."""
        lignes = mrz_td1().split("\n")
        lignes[1] = lignes[1][:6] + ("9" if lignes[1][6] != "9" else "8") + lignes[1][7:]
        contenu = _pdf(["CARTE NATIONALE D'IDENTITE"] + lignes)
        lue = lire_piece(contenu, "application/pdf", "piece_identite")
        assert lue is not None and lue.type_lu == "piece_identite"
        assert lue.source == "texte"
        assert (lue.nom, lue.prenoms, lue.date_naissance, lue.date_expiration,
                lue.numero_document) == (None, None, None, None, None)

    def test_une_bande_illisible_sans_titre_ne_conclut_toujours_pas(self):
        """Le titre est la SEULE porte de secours : sans lui, une bande
        abîmée ne classe rien."""
        lignes = mrz_td1().split("\n")
        lignes[1] = lignes[1][:6] + ("9" if lignes[1][6] != "9" else "8") + lignes[1][7:]
        contenu = _pdf(["Document scanne"] + lignes)
        assert lire_piece(contenu, "application/pdf", "piece_identite") is None


class TestLectureEnJson:
    def test_les_dates_partent_en_iso_et_les_nuls_disparaissent(self):
        lecture = lire_piece(
            _pdf(mrz_td1().split("\n")), "application/pdf", "piece_identite", AUJOURDHUI
        )
        range_json = lecture_en_json(lecture)
        assert range_json["date_expiration"] == "2030-02-14"
        assert range_json["source"] == "mrz"
        assert "titulaire" not in range_json

    def test_pas_de_lecture_pas_de_json(self):
        assert lecture_en_json(None) is None


class TestNatureDocumentParLeTitre:
    """Un document dit ce qu'il est, en haut, en toutes lettres.

    Le RIB et le relevé de titres portent un nom et une adresse : sans le
    titre, ils se liraient comme des justificatifs de domicile, et un
    justificatif de domicile qui n'en est pas éteint la relance du client
    sur une pièce qu'il n'a jamais envoyée.
    """

    def _lire(self, lignes: list[str]) -> str | None:
        lue = lire_piece(_pdf(lignes), "application/pdf", "autre")
        return None if lue is None else lue.type_lu

    def test_la_carte_se_reconnait_a_son_titre_sans_bande(self):
        assert self._lire([
            "REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE",
            "NOM", "MERCIER",
        ]) == "piece_identite"

    def test_le_bulletin_de_paie_aussi(self):
        assert self._lire([
            "Societe Exemple Conseil", "M. Julien MERCIER",
            "Bulletin de paie - Periode du 01/06/2025 au 30/06/2025",
        ]) == "bulletin_salaire"

    def test_la_quittance_de_loyer_est_un_justificatif(self):
        """Son bloc d'adresse ne se lit pas (bailleur et locataire sur la
        même ligne), son titre suffit."""
        assert self._lire([
            "QUITTANCE DE LOYER",
            "Mois de juillet 2026",
            "BAILLEUR LOCATAIRE", "SCI Les Tilleuls Monsieur Julien Mercier",
        ]) == "justificatif_domicile"

    def test_le_RIB_n_est_PAS_un_justificatif_de_domicile(self):
        assert self._lire([
            "Banque Exemple", "Releve d'Identite Bancaire (RIB)",
            "Titulaire du compte : M. Julien MERCIER",
            "42 rue de la Republique, 69002 Lyon",
            "IBAN FR76 0000 0000 0000 0000 0000 000",
        ]) == "rib"

    def test_un_releve_de_titres_a_sa_case(self):
        """Sa case existe, et son bloc d'adresse n'en fait plus un
        justificatif de domicile."""
        assert self._lire([
            "Courtier Exemple", "Releve de portefeuille titres",
            "Plan d'Epargne en Actions (PEA)",
            "Titulaire : M. Julien MERCIER - 42 rue de la Republique, 69002 Lyon",
        ]) == "releve_compte_titres"

    def test_un_releve_de_compte_titres_passe_devant_le_releve_bancaire(self):
        """« releve de compte-titres » contient « releve de compte » : le
        plus spécifique gagne."""
        assert self._lire([
            "Banque Exemple", "Releve de compte-titres au 30/06/2026",
            "Titulaire : M. Julien MERCIER",
        ]) == "releve_compte_titres"

    def test_une_declaration_de_revenus_ne_se_classe_PAS_en_avis(self):
        """« Cette declaration ne vaut pas avis d'imposition », dit le
        formulaire lui-même. La ranger en avis ferait entrer des montants
        déclarés là où le bilan attend des montants établis : elle a sa
        case à elle."""
        assert self._lire([
            "DIRECTION GENERALE DES FINANCES PUBLIQUES",
            "Declaration des revenus 2023",
            "Formulaire n. 2042 - Declaration pre-remplie a verifier et signer",
            "Adresse au 1er janvier 2024 42 rue de la Republique, 69002 Lyon",
        ]) == "declaration_revenus"

    def test_le_titre_se_cherche_EN_TETE(self):
        """« Carte d'identité » figure dans la liste des pièces à fournir de
        beaucoup de courriers : chercher dans tout le document ferait d'une
        lettre de banque une pièce d'identité."""
        assert self._lire(
            ["Lettre d'information", "Madame, Monsieur,"]
            + [f"paragraphe {rang}" for rang in range(30)]
            + ["Merci de joindre une carte d'identite en cours de validite."]
        ) is None

    def test_un_dic_ne_se_range_nulle_part(self):
        """Le document d'informations clés d'une SCPI parle de SCPI : sans
        sa garde, il se rangerait en relevé de parts. Le référentiel n'a pas
        de case pour lui : reconnu, il ne se range pas, et son adresse ne
        fait pas de lui un justificatif."""
        assert self._lire([
            "Document d'informations cles",
            "SCPI Exemple Rendement",
            "Societe civile de placement immobilier",
            "Societe de gestion Exemple, 12 avenue des Fleurs, 75008 PARIS",
        ]) is None
