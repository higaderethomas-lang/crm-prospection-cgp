"""Contrôle de conformité au dépôt public.

Aucune lecture du contenu : le contrôle n'oppose AUCUN refus. Il compte les
faces d'une pièce d'identité (pages d'un PDF, une face par image, autres
pièces d'identité au dossier) et le dit au client quand il en manque une ;
sinon il écrit « contrôle sans conclusion », pour que la fiche ne lise pas
« rien à signaler ». Ce que le client voit : `texte_client` seulement,
jamais `texte_cgp`.
"""

import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.routers import depot
from app.routers.depot import GardeParIp
from app.services import controle_depot, lien_depot
from tests.factories import make_personne
from tests.socle import ID_UTILISATEUR_DEV


def _pdf(*objets: str) -> bytes:
    """PDF minimal mais structurellement VALIDE (objets numérotés, table
    xref, `/Root`) : avec la lecture bornée
    (`securite_fichiers.lecture_pdf_bornee`), un PDF sans
    trailer exploitable est jugé illisible dans la borne (comme une bombe
    non discernable), et le contrôle (mocké ici par `socle`, au point
    d'attache `controle_depot`) n'est même plus appelé. Le socle est
    entièrement stubé (`_lire_piece`, `_faces_identite`, `_controler`) :
    le contenu réel du PDF n'importe qu'à cette seule porte."""
    sortie = b"%PDF-1.4\n"
    positions = []
    for numero, objet in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n{objet}\nendobj\n".encode()
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    for position in positions:
        sortie += f"{position:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return sortie


PAGE = "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>"
PDF_UNE_PAGE = _pdf(
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    PAGE,
)
PDF_DEUX_PAGES = _pdf(
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
    PAGE,
    PAGE,
)
JPEG = b"\xff\xd8\xff\xe0" + b"photo"


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


@pytest.fixture
def stockage(monkeypatch) -> dict:
    contenus: dict[str, bytes] = {}

    def faux_enregistrer(
        piece_id: uuid.UUID, contenu: bytes, mime: str, extension: str
    ) -> None:
        contenus[f"pieces/{piece_id}{extension}"] = contenu

    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.enregistrer_piece", faux_enregistrer
    )
    return contenus


def _lien(session: SessionSql) -> tuple:
    personne = make_personne(session, prenom="Julien", nom="Mercier")
    lien, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    return personne, lien, jeton


def _deposer(client, jeton, contenu=PDF_UNE_PAGE, nom="cni.pdf", type_piece=None):
    donnees = {"type_piece": type_piece} if type_piece else {}
    return client.post(
        f"/api/v1/depot/{jeton}/pieces",
        data=donnees,
        files={"file": (nom, contenu, "application/octet-stream")},
    )


def _pieces(session: SessionSql, personne_id: uuid.UUID) -> list[PieceDossier]:
    return list(
        session.execute(
            sa.select(PieceDossier).where(PieceDossier.personne_id == personne_id)
        ).scalars()
    )


def _codes(session: SessionSql, piece_id: uuid.UUID) -> set[str]:
    return set(
        session.execute(
            sa.select(VerdictPiece.code).where(VerdictPiece.piece_id == piece_id)
        ).scalars()
    )


class TestFaceManquante:
    """Un recto envoyé sans le verso doit donner un message au client."""

    def test_recto_seul_le_client_lit_quil_manque_une_face(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session)

        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")

        assert reponse.status_code == 201, reponse.text
        (verdict,) = reponse.json()["verdicts"]
        assert verdict["code"] == "cni_face_manquante"
        assert verdict["gravite"] == "avertissement"
        assert "face" in verdict["texte"]
        # Ce que le client lit est son texte, jamais celui du conseiller.
        assert set(verdict) == {"code", "gravite", "texte"}
        # La pièce ENTRE au dossier : incomplète n'est pas fausse.
        assert len(_pieces(session, personne.id)) == 1

    def test_une_photo_compte_pour_une_face(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = _deposer(
            client_anonyme, jeton, contenu=JPEG, nom="recto.jpg", type_piece="piece_identite"
        )
        assert reponse.status_code == 201, reponse.text
        assert [v["code"] for v in reponse.json()["verdicts"]] == ["cni_face_manquante"]

    def test_une_carte_scannee_recto_verso_passe_sans_un_mot(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Les deux faces dans un seul PDF : rien à réclamer au client, et
        l'abstention s'écrit pour le conseiller."""
        personne, _, jeton = _lien(session)
        reponse = _deposer(
            client_anonyme, jeton, contenu=PDF_DEUX_PAGES, type_piece="piece_identite"
        )
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["verdicts"] == []
        (piece,) = _pieces(session, personne.id)
        assert _codes(session, piece.id) == {"controle_sans_conclusion"}

    def test_un_justificatif_ne_se_voit_jamais_reclamer_de_verso(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session)
        reponse = _deposer(
            client_anonyme, jeton, nom="edf.pdf", type_piece="justificatif_domicile"
        )
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["verdicts"] == []
        (piece,) = _pieces(session, personne.id)
        assert _codes(session, piece.id) == {"controle_sans_conclusion"}

    def test_le_verso_depose_ensuite_eteint_l_avertissement(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Le second envoi n'est pas un doublon (la dédup porte sur le
        CONTENU), se déclare (la case est rouverte) et éteint
        l'avertissement posé sur le premier : il parlait du dossier."""
        personne, _, jeton = _lien(session)
        assert _deposer(
            client_anonyme, jeton, contenu=JPEG, nom="recto.jpg", type_piece="piece_identite"
        ).status_code == 201

        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        attendues = {p["type"]: p["libelle_client"] for p in page["pieces_attendues"]}
        assert "recto ou que le verso" in attendues["piece_identite"]

        reponse = _deposer(
            client_anonyme, jeton, contenu=JPEG + b"verso", nom="verso.jpg",
            type_piece="piece_identite",
        )
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["deja_presente"] is False
        assert reponse.json()["verdicts"] == []

        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert "piece_identite" not in [p["type"] for p in page["pieces_attendues"]]
        assert all(piece["verdicts"] == [] for piece in page["pieces_recues"])
        # Les deux pièces gardent l'abstention : rien n'y a été vérifié.
        session.expire_all()
        for piece in _pieces(session, personne.id):
            assert _codes(session, piece.id) == {"controle_sans_conclusion"}

    def test_la_page_repropose_la_piece_une_seule_fois(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        assert _deposer(
            client_anonyme, jeton, contenu=JPEG, nom="recto.jpg", type_piece="piece_identite"
        ).status_code == 201
        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        types = [p["type"] for p in page["pieces_attendues"]]
        assert types.count("piece_identite") == 1


class TestPagePublique:
    def test_les_pieces_deja_deposees_portent_leurs_verdicts(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        _deposer(client_anonyme, jeton, type_piece="piece_identite")
        (recue,) = client_anonyme.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"]
        assert [v["code"] for v in recue["verdicts"]] == ["cni_face_manquante"]

    def test_le_redepot_du_meme_fichier_redit_ses_verdicts(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        _deposer(client_anonyme, jeton, type_piece="piece_identite")
        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")
        assert reponse.status_code == 201
        assert reponse.json()["deja_presente"] is True
        assert [v["code"] for v in reponse.json()["verdicts"]] == ["cni_face_manquante"]


class TestPrudence:
    def test_verdicts_non_persistables_la_piece_reste_au_dossier(
        self, client_anonyme: TestClient, session: SessionSql, stockage, monkeypatch
    ) -> None:
        """Une erreur à l'écriture des verdicts ne remet jamais le dépôt en
        cause : la pièce est au dossier, le savepoint protège la transaction."""
        personne, _, jeton = _lien(session)

        def casse(*_args, **_kwargs):
            raise RuntimeError("panne du contrôle")

        monkeypatch.setattr(controle_depot, "analyser_et_controler", casse)
        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")
        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["verdicts"] == []
        assert len(_pieces(session, personne.id)) == 1
