"""Référentiel des 29 pièces du dossier client : source
unique du portail de dépôt, de la fiche et des mails de relance.
Libellés client repris MOT POUR MOT du référentiel d'origine."""

from fastapi.testclient import TestClient

from app.services.pieces_depot import (
    PIECES,
    PIECES_PAR_ETAPE,
    PIECES_PAR_ID,
    libelle_affiche,
    pieces_jusqu_a_etape,
    pieces_requises,
)


class TestReferentiel:
    def test_vingt_neuf_pieces_aux_ids_uniques(self) -> None:
        assert len(PIECES) == 29
        assert len({p.id for p in PIECES}) == 29

    def test_les_requises(self) -> None:
        """L'identité et le domicile, ceux qu'attend le contrôle LCB-FT du
        client. RIB et relevé bancaire, pièces de souscription, ne sont pas
        requis."""
        assert [p.id for p in pieces_requises()] == [
            "piece_identite",
            "justificatif_domicile",
        ]

    def test_le_rib_reste_au_referentiel_sans_etre_requis(self) -> None:
        rib = PIECES_PAR_ID["rib"]
        assert rib.libelle == "RIB"
        assert rib.libelle_client == (
            "Le RIB du compte sur lequel seront prélevés les versements"
        )
        assert rib.requis is False

    def test_la_fiche_de_paie_de_decembre(self) -> None:
        """Le client lit « fiche de paie de
        décembre » au portail ; le libellé CGP ne bouge pas."""
        bulletin = PIECES_PAR_ID["bulletin_salaire"]
        assert bulletin.libelle == "Bulletin de salaire"
        assert bulletin.libelle_client == (
            "Votre dernière fiche de paie de décembre"
        )

    def test_la_piece_d_identite_nomme_le_passeport(self) -> None:
        """« Pièce d'identité (carte ID ou passeport) ». Le libellé CGP reste
        générique, la phrase client cite les deux titres, sinon un client à
        passeport croit devoir refaire une carte."""
        identite = PIECES_PAR_ID["piece_identite"]
        assert identite.libelle == "Pièce d'identité"
        assert identite.libelle_client == (
            "Votre pièce d'identité en cours de validité : carte d'identité "
            "(recto-verso) ou passeport"
        )

    def test_libelles_client_mot_pour_mot(self) -> None:
        """Les formulations du référentiel d'origine, jamais réécrites :
        deux textes qui disent la même chose de deux façons divergent. Seule
        `piece_identite` s'en écarte, par arbitrage explicite (ci-dessus)."""
        assert (
            PIECES_PAR_ID["justificatif_domicile"].libelle_client
            == "Un justificatif de domicile de moins de 3 mois"
        )
        assert (
            PIECES_PAR_ID["avis_imposition"].libelle_client
            == "Votre dernier avis d'imposition (et non la déclaration de revenus)"
        )
        assert (
            PIECES_PAR_ID["releve_bancaire"].libelle_client
            == "Vos relevés bancaires des trois derniers mois"
        )
        assert (
            PIECES_PAR_ID["origine_fonds"].libelle_client
            == "Un justificatif de l'origine des fonds à investir"
        )

    def test_sans_formulation_dediee_le_libelle_referentiel_sert_au_client(
        self,
    ) -> None:
        """Règle : une pièce absente de la table des demandes repart avec
        son libellé de référentiel, on n'invente pas une formulation."""
        assert (
            PIECES_PAR_ID["releve_assurance_vie"].libelle_client
            == "Relevé d'assurance-vie"
        )
        assert PIECES_PAR_ID["kbis"].libelle_client == "Extrait Kbis / RCS"


class TestPiecesParEtape:
    """R0 apporte l'avis d'imposition, la fiche de paie de décembre et la
    pièce d'identité ; R1 le justificatif de domicile ; Rsign les pièces de
    souscription (RIB, relevé bancaire) ; R-1 et R2 rien."""

    def test_le_mapping_par_etape(self) -> None:
        assert PIECES_PAR_ETAPE == {
            "r0": ("avis_imposition", "bulletin_salaire", "piece_identite"),
            "r1": ("justificatif_domicile",),
            "r_sign": ("piece_identite", "justificatif_domicile", "rib", "releve_bancaire"),
        }

    def test_toute_piece_requise_est_demandee_par_une_etape(self) -> None:
        """La garde de l'incohérence : une pièce
        `requis` qu'aucune étape n'apporte ne se demande à personne dans le
        pipe, et le dossier ne peut plus être complet (relances éternelles).
        Cette assertion casse le jour où on en réintroduit une."""
        demandees = {
            piece_id for ids in PIECES_PAR_ETAPE.values() for piece_id in ids
        }
        assert {p.id for p in pieces_requises()} <= demandees

    def test_union_cumulative_dans_l_ordre_du_referentiel(self) -> None:
        assert pieces_jusqu_a_etape("r_moins_1") == []
        assert [p.id for p in pieces_jusqu_a_etape("r0")] == [
            "piece_identite",
            "avis_imposition",
            "bulletin_salaire",
        ]
        assert [p.id for p in pieces_jusqu_a_etape("r1")] == [
            "piece_identite",
            "justificatif_domicile",
            "avis_imposition",
            "bulletin_salaire",
        ]


class TestLibelleAffiche:
    """Le nom métier d'une pièce à l'écran.

    « attestation de domicileEDF.pdf » se lit
    « Justificatif de domicile ». Le fichier n'est jamais renommé, c'est
    l'affichage qui porte le mot du référentiel.
    """

    def test_type_connu_le_mot_du_referentiel(self) -> None:
        assert (
            libelle_affiche("justificatif_domicile", "autre", "attestation EDF.pdf")
            == "Justificatif de domicile"
        )
        assert (
            libelle_affiche("piece_identite", "autre", "scan.pdf")
            == "Pièce d'identité"
        )
        assert (
            libelle_affiche("avis_imposition", "autre", "impots.pdf")
            == "Avis d'imposition"
        )

    def test_type_nul_le_nom_du_fichier(self) -> None:
        """Rien de connu : le nom du fichier est la seule chose vraie
        qu'on puisse écrire. Jamais « Autre », qui n'apprend rien."""
        assert libelle_affiche(None, "autre", "carte ID.pdf") == "carte ID.pdf"

    def test_type_hors_referentiel_le_nom_du_fichier(self) -> None:
        """Donnée ancienne ou id inventé : jamais un id technique à
        l'écran."""
        assert libelle_affiche("piece_exotique", "autre", "truc.pdf") == "truc.pdf"

    def test_l_enum_cgp_sert_de_repli(self) -> None:
        """Une pièce déposée par le CGP n'a pas de type fin (le formulaire
        ne pose que l'enum) : ses quatre valeurs typantes sont des
        ids du référentiel, elles gardent leur nom métier."""
        assert libelle_affiche(None, "piece_identite", "cni.pdf") == "Pièce d'identité"
        assert libelle_affiche(None, "rib", "rib.pdf") == "RIB"

    def test_le_type_fin_prime_sur_l_enum(self) -> None:
        assert (
            libelle_affiche("avis_imposition", "autre", "x.pdf") == "Avis d'imposition"
        )

    def test_jamais_vide(self) -> None:
        """Un titre vide laisserait une ligne muette dans la liste."""
        assert libelle_affiche(None, "autre", "") == "Pièce"


class TestEndpoint:
    def test_liste_les_29_pieces(self, client: TestClient) -> None:
        reponse = client.get("/api/v1/referentiel/pieces-depot")
        assert reponse.status_code == 200
        elements = reponse.json()["elements"]
        assert len(elements) == 29
        premier = elements[0]
        assert premier == {
            "id": "piece_identite",
            "libelle": "Pièce d'identité",
            "libelle_client": (
                "Votre pièce d'identité en cours de validité : carte "
                "d'identité (recto-verso) ou passeport"
            ),
            "requis": True,
        }

    def test_exige_une_session(self, client_anonyme: TestClient) -> None:
        assert (
            client_anonyme.get("/api/v1/referentiel/pieces-depot").status_code == 401
        )
