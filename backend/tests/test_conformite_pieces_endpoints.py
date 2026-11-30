"""Persistance et exposition des verdicts de conformité.

Le pendant « avec Postgres » de `test_conformite_pieces.py`, qui teste les
règles hors base. Ici : ce que `analyser_et_controler` écrit, ce que
l'endpoint d'analyse déclenche, et ce que la fiche rend au CGP.
"""

import uuid
from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.services import conformite_pieces, controle_depot
from app.services.conformite_pieces import (
    CODE_SANS_CONCLUSION,
    TEXTE_SANS_CONCLUSION,
)
from app.services.lecture_pieces import justificatif
from tests.factories import make_personne
from tests.pieces_echantillons import (
    QUITTANCE_LOYER,
    _pdf,
    _pdf_pages,
    _pdf_sans_texte,
    mrz_td1,
    mrz_td3,
    quittance,
)


def _piece(
    session: SessionSql,
    personne_id: uuid.UUID,
    type_piece: str = "piece_identite",
    nom_fichier: str = "cni.pdf",
    mime: str = "application/pdf",
) -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne_id,
        type="autre",
        type_piece=type_piece,
        nom_fichier=nom_fichier,
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10,
        mime=mime,
    )
    session.add(piece)
    session.flush()
    return piece


def _pdf_cni(expiration: str = "300214") -> bytes:
    """Une carte d'identité scannée : DEUX pages, recto puis verso.

    Le nombre de pages compte : une carte se dépose recto-verso, et un scan d'une seule page vaut au dossier un
    avertissement `cni_face_manquante`. La MRZ est en seconde page, comme
    sur une vraie carte au format 2021 : c'est le verso qui la porte.
    """
    return _pdf_pages(
        [
            ["REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE"],
            mrz_td1(expiration=expiration).split("\n"),
        ]
    )


def _codes(session: SessionSql, piece_id: uuid.UUID) -> list[str]:
    return sorted(
        session.execute(
            sa.select(VerdictPiece.code).where(VerdictPiece.piece_id == piece_id)
        ).scalars()
    )


@pytest.fixture
def mistral_configure(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")


class TestAnalyserEtControler:
    def test_une_cni_perimee_ecrit_son_verdict_et_sa_lecture(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        verdicts = conformite_pieces.analyser_et_controler(
            session, piece, _pdf_cni(expiration="200214")
        )

        assert [v.code for v in verdicts] == ["cni_expiree"]
        assert _codes(session, piece.id) == ["cni_expiree"]
        ligne = session.execute(
            sa.select(VerdictPiece).where(VerdictPiece.piece_id == piece.id)
        ).scalar_one()
        assert ligne.personne_id == personne.id
        assert ligne.gravite == "bloquant"
        assert ligne.texte_client and "14/02/2020" in ligne.texte_client
        # L'audit : sur quoi ce verdict bloquant s'appuie-t-il ?
        assert piece.lecture_json["source"] == "mrz"
        assert piece.lecture_json["date_expiration"] == "2020-02-14"
        assert piece.analyse_le is not None

    def test_le_recalcul_remplace_les_verdicts_au_lieu_de_les_empiler(self, session):
        """Table d'ÉTAT, pas journal : c'est ce qui autorise le portail à
        rappeler la fonction à chaque dépôt sans empiler de doublons."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        contenu = _pdf_cni(expiration="200214")

        for _ in range(3):
            conformite_pieces.analyser_et_controler(session, piece, contenu)

        assert _codes(session, piece.id) == ["cni_expiree"]

    def test_un_verdict_qui_ne_s_applique_plus_disparait(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
        assert _codes(session, piece.id) == ["cni_expiree"]

        # La bonne pièce est redéposée au même emplacement : le verdict tombe.
        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("350214"))
        assert _codes(session, piece.id) == []
        assert piece.analyse_le is not None

    def test_pdf_sans_couche_texte_aucune_lecture_aucun_verdict(self, session):
        """Le cas le plus courant en vrai : une photo ou un scan. On ne
        conclut pas, et surtout on ne dit pas « conforme ».

        Scan de DEUX pages (recto-verso) : le compte des faces, lui, est un
        fait et non une lecture, il parlerait sur un scan d'une seule page
        (`TestFaceManquante`). Ce test-ci ne parle que de lecture."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        verdicts = conformite_pieces.analyser_et_controler(
            session, piece, _pdf_pages([[], []])
        )

        # « Je ne conclus pas » S'ÉCRIT, et se persiste : sans lui, la fiche du conseiller rendait « rien à signaler ».
        assert [v.code for v in verdicts] == [CODE_SANS_CONCLUSION]
        assert _codes(session, piece.id) == [CODE_SANS_CONCLUSION]
        assert piece.lecture_json is None
        # `analyse_le` est posée quand même : la pièce A été contrôlée, elle
        # n'a rien donné. C'est distinct de « jamais contrôlée ».
        assert piece.analyse_le is not None

    def test_une_lecture_qui_echoue_efface_les_verdicts_precedents(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
        assert _codes(session, piece.id) == ["cni_expiree"]

        # Deux pages : le scan reste complet, seule la lecture disparaît.
        conformite_pieces.analyser_et_controler(session, piece, _pdf_pages([[], []]))
        assert _codes(session, piece.id) == [CODE_SANS_CONCLUSION]
        assert piece.lecture_json is None

    def test_justificatif_au_nom_d_un_tiers_et_trop_vieux(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece="justificatif_domicile")
        facture = quittance(
            "12/01/2020", "Monsieur Bernard LEFEVRE", "3 rue des Lilas", "75011 PARIS"
        )

        conformite_pieces.analyser_et_controler(session, piece, _pdf(facture))

        assert _codes(session, piece.id) == ["justificatif_trop_vieux", "piece_tiers"]

    def test_supprimer_la_piece_emporte_ses_verdicts(self, session):
        """CASCADE : un verdict sans pièce ne se vérifie plus."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
        piece_id = piece.id

        session.execute(sa.delete(PieceDossier).where(PieceDossier.id == piece_id))
        session.flush()

        assert _codes(session, piece_id) == []


class TestClassementParLaLecture:
    """Le type LU classe une pièce que personne n'a typée.

    Une « attestation de domicile.pdf » arrive au portail sans que le
    client précise quoi que ce soit. La lecture conclut, la
    pièce se range, la fiche l'affiche sous son nom métier.
    """

    def test_une_piece_non_typee_prend_le_type_lu(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        # `type` vaut « autre » (défaut de `_piece`) : rien n'a été
        # déclaré, ni le type fin ni l'enum des types.
        piece = _piece(session, personne.id, type_piece=None)

        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni())

        assert piece.type_piece == "piece_identite"

    def test_un_justificatif_non_type_se_range_aussi(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(
            session, personne.id, type_piece=None, nom_fichier="attestation domicile.pdf"
        )

        conformite_pieces.analyser_et_controler(session, piece, _pdf(QUITTANCE_LOYER))

        assert piece.type_piece == "justificatif_domicile"

    def test_un_emetteur_seul_ne_classe_pas(self, session, monkeypatch):
        """Un nom d'émetteur et un bloc d'adresse, sans intitulé, font une
        lecture PROBABLE. Elle ne range pas la pièce et ne contredit pas un
        type déclaré : le CGP la nomme. L'émetteur est inventé, inscrit le
        temps du test dans la liste des émetteurs connus."""
        monkeypatch.setattr(
            justificatif, "_EMETTEURS", (("Energie Exemple", ("energie exemple",)),)
        )
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece=None, nom_fichier="facture.pdf")
        sans_intitule = [
            "Energie Exemple", "Monsieur Julien MERCIER", "42 rue de la Republique",
            "69002 LYON",
        ]
        conformite_pieces.analyser_et_controler(session, piece, _pdf(sans_intitule))
        assert piece.type_piece is None

        declaree = _piece(session, personne.id, type_piece="rib")
        conformite_pieces.analyser_et_controler(session, declaree, _pdf(sans_intitule))
        assert "type_inattendu" not in _codes(session, declaree.id)
        # Ni justificatif périmé, ni pièce d'un tiers, ni adresse divergente :
        # une lecture probable ne juge pas la pièce.
        assert set(_codes(session, declaree.id)) <= {"controle_sans_conclusion"}

    def test_un_type_declare_qui_diverge_n_est_jamais_ecrase(self, session):
        """Le verdict `type_inattendu` existe pour ça : le CGP tranche.
        Reclasser en silence effacerait l'écart au lieu de le montrer."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece="justificatif_domicile")

        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni())

        assert piece.type_piece == "justificatif_domicile"
        assert "type_inattendu" in _codes(session, piece.id)

    def test_un_type_cgp_de_l_enum_vaut_declaration(self, session):
        """`type_piece` nul ne veut pas dire « rien n'a été déclaré » : le
        CGP a pu choisir son type dans l'enum des types. On ne le contredit
        pas plus qu'un type fin."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece=None)
        piece.type = "justificatif_domicile"
        session.flush()

        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni())

        assert piece.type_piece is None
        assert "type_inattendu" in _codes(session, piece.id)

    def test_sans_lecture_rien_n_est_classe(self, session):
        """« Je ne conclus pas » ne range pas une pièce au hasard."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece=None)

        conformite_pieces.analyser_et_controler(session, piece, _pdf_sans_texte())

        assert piece.type_piece is None


class TestEndpointAnalyser:
    def test_l_analyse_cgp_persiste_les_verdicts_sans_casser_les_propositions(
        self, client, session, monkeypatch, mistral_configure
    ):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_cni(expiration="200214"),
        )
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: {"nom": "Mercier", "prenom": "Julien"},
        )

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 200, reponse.text
        # Les propositions d'extraction ne bougent pas : l'IA propose des champs,
        # elle ne conclut pas sur la conformité.
        assert reponse.json()["elements"] == [] or all(
            element["champ"] in ("nom", "prenom")
            for element in reponse.json()["elements"]
        )
        assert _codes(session, piece.id) == ["cni_expiree"]

    def test_le_recalcul_ne_perd_pas_l_abstention(
        self, client, session, monkeypatch, mistral_configure
    ):
        """Le clic « Analyser » REMPLACE les verdicts de la pièce : sans
        rappel, il effacerait l'abstention posée au dépôt et la fiche se remettait à dire « rien à signaler » sur un document
        que personne n'a jamais su lire."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            # PDF structurellement VALIDE (`lecture_pdf_bornee` l'exige), DEUX pages sans texte : une seule aurait
            # rendu un `cni_face_manquante` réel (page compte
            # structurellement, `_piece` par défaut est une pièce
            # d'identité), ce que ce test ne veut pas exercer - il veut
            # une lecture qui ne conclut RIEN, l'abstention pure.
            lambda chemin: _pdf_pages([[], []]),
        )
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: {},
        )

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 200, reponse.text
        assert _codes(session, piece.id) == [controle_depot.CODE_SANS_CONCLUSION]


    def test_une_panne_d_ocr_ne_perd_pas_les_verdicts_deja_calcules(
        self, client, session, monkeypatch, mistral_configure
    ):
        """La lecture déterministe est locale et juste : une panne du
        fournisseur d'IA n'a aucune raison de l'emporter."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_cni(expiration="200214"),
        )

        def tomber(*_args, **_kwargs):
            raise conformite_pieces_erreur_mistral()

        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece", tomber
        )

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 503
        assert reponse.json()["erreur"]["code"] == "ocr_indisponible"
        assert _codes(session, piece.id) == ["cni_expiree"]


def conformite_pieces_erreur_mistral():
    from app.services.mistral_ocr import ErreurMistral

    return ErreurMistral("panne simulee", 500)


class TestExpositionAuCgp:
    def test_la_fiche_rend_les_verdicts_de_chaque_piece(self, client, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
        session.flush()

        reponse = client.get(f"/api/v1/personnes/{personne.id}/pieces")

        assert reponse.status_code == 200, reponse.text
        element = reponse.json()["elements"][0]
        assert element["analyse_le"] is not None
        assert len(element["verdicts"]) == 1
        verdict = element["verdicts"][0]
        assert verdict["code"] == "cni_expiree"
        assert verdict["gravite"] == "bloquant"
        assert verdict["champ"] == "date_expiration"
        assert "14/02/2020" in verdict["texte_cgp"]
        assert verdict["texte_client"]

    def test_une_piece_jamais_controlee_se_distingue_d_une_piece_sans_verdict(
        self, client, session
    ):
        """Deux états à ne pas confondre : afficher « conforme » sur une
        pièce jamais lue serait exactement le défaut qu'on corrige."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        _jamais = _piece(session, personne.id, nom_fichier="jamais.pdf")
        controlee = _piece(session, personne.id, nom_fichier="controlee.pdf")
        conformite_pieces.analyser_et_controler(session, controlee, _pdf_cni("350214"))
        session.flush()

        elements = {
            element["nom_fichier"]: element
            for element in client.get(
                f"/api/v1/personnes/{personne.id}/pieces"
            ).json()["elements"]
        }

        assert elements["jamais.pdf"]["analyse_le"] is None
        assert elements["jamais.pdf"]["verdicts"] == []
        assert elements["controlee.pdf"]["analyse_le"] is not None
        assert elements["controlee.pdf"]["verdicts"] == []

    def test_les_bloquants_sortent_en_tete_de_la_liste(self, client, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        personne.code_postal = "69002"
        piece = _piece(session, personne.id, type_piece="justificatif_domicile")
        facture = quittance(
            "12/01/2020", "Monsieur Julien MERCIER", "3 rue des Lilas", "75011 PARIS"
        )
        conformite_pieces.analyser_et_controler(session, piece, _pdf(facture))
        session.flush()

        verdicts = client.get(f"/api/v1/personnes/{personne.id}/pieces").json()[
            "elements"
        ][0]["verdicts"]

        assert [v["code"] for v in verdicts] == [
            "justificatif_trop_vieux",
            "adresse_divergente",
        ]

    def test_une_piece_televersee_par_le_cgp_part_DEJA_lue(
        self, client, session, monkeypatch
    ):
        """Le dépôt du conseiller contrôle, comme celui du client.

        Sans lecture au dépôt, le conseiller devrait cliquer « Analyser »
        pièce par pièce, et une quittance déposée en case « Pièce
        d'identité » repartirait sans un mot. Elle repart avec sa date de
        lecture et son écart de type, sans jamais être refusée : le refus
        est réservé au portail du client.
        """
        # Même patron que `_mock_stockage_pieces` (test_pieces_dossier) : ce
        # test exerce le routeur, pas Supabase Storage.
        monkeypatch.setattr(
            "app.routers.fiche_personne.stockage_documents.enregistrer_piece",
            lambda piece_id, contenu, mime, extension: None,
        )
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/pieces",
            data={"type": "piece_identite"},
            files={"fichier": ("cni.pdf", _pdf(QUITTANCE_LOYER), "application/pdf")},
        )
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["analyse_le"] is not None
        assert "type_inattendu" in {
            v["code"] for v in reponse.json()["verdicts"]
        }

    def test_une_piece_illisible_deposee_par_le_conseiller_dit_son_abstention(
        self, client, session, monkeypatch
    ):
        """Les trois états restent trois : « lue, rien à signaler » ne se
        confond ni avec « jamais lue » ni avec « conforme ».

        **CE DÉPÔT-CI EST CELUI DU CONSEILLER** (`routers/fiche_personne`).
        Sans verdict d'abstention, la fiche afficherait « Contrôlée le ... :
        rien à signaler. » sur un document que rien n'a su ouvrir. Le
        verdict vient de `controler` lui-même, la fonction qui SAIT qu'elle
        s'abstient, donc des deux côtés."""
        monkeypatch.setattr(
            "app.routers.fiche_personne.stockage_documents.enregistrer_piece",
            lambda piece_id, contenu, mime, extension: None,
        )
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/pieces",
            # Rien de déclaré : sans type annoncé et sans lecture, il n'y a
            # ni écart de type à signaler ni face à compter.
            data={"type": "autre"},
            files={"fichier": ("scan.pdf", _pdf_sans_texte(), "application/pdf")},
        )
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["analyse_le"] is not None
        (verdict,) = reponse.json()["verdicts"]
        assert verdict["code"] == CODE_SANS_CONCLUSION
        assert verdict["texte_cgp"] == TEXTE_SANS_CONCLUSION
        # Rien n'est demandé au conseiller : c'est un constat, pas une tâche.
        assert verdict["gravite"] == "information"

    def test_les_verdicts_sont_lus_en_une_requete_pour_toute_la_fiche(
        self, client, session
    ):
        """Pas une requête par pièce : la fiche en liste une quinzaine."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        for numero in range(4):
            piece = _piece(session, personne.id, nom_fichier=f"cni{numero}.pdf")
            conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
        session.flush()

        requetes: list[str] = []

        def noter(conn, curseur, requete, *_args):
            requetes.append(requete)

        sa.event.listen(session.bind, "before_cursor_execute", noter)
        try:
            elements = client.get(f"/api/v1/personnes/{personne.id}/pieces").json()[
                "elements"
            ]
        finally:
            sa.event.remove(session.bind, "before_cursor_execute", noter)

        assert len(elements) == 4
        assert all(len(element["verdicts"]) == 1 for element in elements)
        assert sum(1 for r in requetes if "verdict_piece" in r) == 1


class TestPortailPublic:
    def test_le_portail_ne_rend_jamais_le_texte_du_conseiller(
        self, session, client_anonyme
    ):
        """Le texte destiné au CONSEILLER ne fuit jamais vers le client : la
        page publique ne rend que les verdicts qui ont un texte client."""
        from app.services import lien_depot
        from tests.socle import ID_UTILISATEUR_DEV

        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)
        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
        _, jeton = lien_depot.creer_lien(session, personne.id, ID_UTILISATEUR_DEV)
        session.flush()

        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()

        texte_cgp = session.execute(
            sa.select(VerdictPiece.texte_cgp).where(VerdictPiece.piece_id == piece.id)
        ).scalar_one()
        assert "texte_cgp" not in str(corps)
        assert texte_cgp not in str(corps)


def test_la_date_du_jour_du_controle_vient_de_l_horloge_paris(session, monkeypatch):
    """`controler` prend `aujourdhui` en paramètre, mais l'application ne
    doit pas le tirer de `date.today()` : le repo a une horloge."""
    personne = make_personne(session, nom="Mercier", prenom="Julien")
    piece = _piece(session, personne.id)
    appels: list[str] = []
    vrai = conformite_pieces.aujourdhui_paris

    def espion():
        appels.append("paris")
        return vrai()

    monkeypatch.setattr(conformite_pieces, "aujourdhui_paris", espion)
    conformite_pieces.analyser_et_controler(session, piece, _pdf_cni("200214"))
    assert appels == ["paris"]
    assert isinstance(vrai(), date)


class TestFacesAuDossier:
    """Le compte des faces de pièce d'identité.

    Il se fait EN BASE parce qu'une carte recto-verso arrive de deux
    façons : un PDF de deux pages, ou deux fichiers déposés l'un après
    l'autre. Compter les seules pages du fichier qu'on tient raterait la
    moitié des dossiers.
    """

    def _faces(self, session, piece, contenu):
        lecture = conformite_pieces.lire_piece(
            contenu, piece.mime, piece.type_piece or piece.type
        )
        return conformite_pieces.faces_identite_au_dossier(
            session, piece, lecture, contenu
        )

    def test_un_scan_recto_verso_porte_ses_deux_faces(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        assert self._faces(session, piece, _pdf_cni()) == 2

    def test_un_recto_seul_n_en_porte_qu_une(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        assert self._faces(session, piece, _pdf(["CARTE NATIONALE D'IDENTITE"])) == 1

    def test_une_seconde_piece_d_identite_au_dossier_compte_pour_une_face(
        self, session
    ):
        """Le client photographie chaque côté : deux fichiers, deux faces.
        Les autres pièces comptent pour une face chacune (minorant assumé :
        leur contenu n'est pas retéléchargé)."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        _piece(session, personne.id, nom_fichier="recto.jpg", mime="image/jpeg")
        verso = _piece(session, personne.id, nom_fichier="verso.jpg", mime="image/jpeg")

        assert self._faces(session, verso, b"\xff\xd8\xff\xe0 photo") == 2

    def test_une_piece_supprimee_ne_compte_plus(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        recto = _piece(session, personne.id, nom_fichier="recto.jpg", mime="image/jpeg")
        recto.supprime_le = datetime.now(timezone.utc)
        verso = _piece(session, personne.id, nom_fichier="verso.jpg", mime="image/jpeg")

        assert self._faces(session, verso, b"\xff\xd8\xff\xe0 photo") == 1

    def test_un_justificatif_ne_se_compte_pas_en_faces(self, session):
        """La question ne se pose que pour une pièce d'identité : ailleurs,
        None (« je ne conclus pas »), jamais 1."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece="justificatif_domicile")

        assert self._faces(session, piece, _pdf(QUITTANCE_LOYER)) is None

    def test_un_fichier_illisible_ne_se_compte_pas(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        assert self._faces(session, piece, b"%PDF-1.4 tronque") is None


class TestFaceManquante:
    """Ce que le dossier garde quand il manque une face, et ce qu'il oublie
    quand elle arrive."""

    def _recto(self) -> bytes:
        return _pdf(["REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE"])

    def test_un_recto_seul_ecrit_son_avertissement(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        conformite_pieces.analyser_et_controler(session, piece, self._recto())

        assert _codes(session, piece.id) == ["cni_face_manquante"]

    def test_un_scan_sans_couche_texte_d_une_seule_page_le_dit_aussi(self, session):
        """L'EXCEPTION à « pas de lecture, pas de verdict » : la photo d'un
        recto ne se lit pas, mais elle se compte.
        Le verdict ne dit rien du contenu, seulement du nombre de faces."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id)

        conformite_pieces.analyser_et_controler(session, piece, _pdf_sans_texte())

        assert _codes(session, piece.id) == ["cni_face_manquante"]
        assert piece.lecture_json is None

    def test_un_passeport_en_une_page_ne_dit_rien(self, session):
        personne = make_personne(session, nom="Roux", prenom="Camille")
        piece = _piece(session, personne.id)

        conformite_pieces.analyser_et_controler(
            session, piece, _pdf(mrz_td3().split("\n"))
        )

        assert _codes(session, piece.id) == []

    def test_la_seconde_face_efface_l_avertissement_de_la_premiere(self, session):
        """La moitié la plus importante : le verdict porte sur le DOSSIER,
        pas sur le fichier. Sans cet effacement, le client corrige et
        continue de lire qu'il lui manque une face - le défaut deviendrait
        impossible à corriger."""
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        recto = _piece(session, personne.id, nom_fichier="recto.pdf")
        conformite_pieces.analyser_et_controler(session, recto, self._recto())
        assert _codes(session, recto.id) == ["cni_face_manquante"]

        verso = _piece(session, personne.id, nom_fichier="verso.pdf")
        conformite_pieces.analyser_et_controler(
            session, verso, _pdf(mrz_td1().split("\n"))
        )

        assert _codes(session, verso.id) == []
        assert _codes(session, recto.id) == []

    def test_le_dossier_d_une_autre_personne_n_est_pas_touche(self, session):
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        autre = make_personne(session, nom="Roux", prenom="Camille")
        recto_autre = _piece(session, autre.id, nom_fichier="recto.pdf")
        conformite_pieces.analyser_et_controler(session, recto_autre, self._recto())

        piece = _piece(session, personne.id)
        conformite_pieces.analyser_et_controler(session, piece, _pdf_cni())

        assert _codes(session, recto_autre.id) == ["cni_face_manquante"]
