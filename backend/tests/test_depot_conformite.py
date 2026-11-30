"""Contrôle de conformité au dépôt public.

Ce que ces tests verrouillent :
- une pièce dont un verdict BLOQUANT est établi est REFUSÉE (422
  `piece_refusee`), et ne laisse RIEN derrière elle : ni objet Storage, ni
  ligne au dossier ;
- la DOCTRINE DE PRUDENCE : lecture impossible, analyse en erreur, verdict
  sans lecture sûre, tout cela ACCEPTE la pièce. Un client bloqué à tort
  ne peut plus rien envoyer ;
- ce que le client voit : `texte_client` seulement, jamais `texte_cgp` ;
- les gardes d'avant (quota, magic bytes) passent toujours en premier : le
  contrôle ne s'exécute même pas sur un fichier déjà refusé.

Le socle de conformité (`services/lecture_pieces` et
`services/conformite_pieces.py`) est injecté ici par monkeypatch de son
UNIQUE point d'attache, `services/controle_depot.py` : ces tests décrivent
le portail, pas la lecture des pièces. Les classes `TestChaineComplete` et
`TestFaceManquante` branchent, elles, la vraie chaîne, sans clé Mistral.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.routers import depot
from app.routers.depot import DEPOTS_MAX_PAR_FENETRE, GardeParIp
from app.services import controle_depot, lien_depot
from app.services.horloge import aujourdhui_paris
from tests.factories import make_personne
from tests.pieces_echantillons import _pdf as _pdf_texte
from tests.pieces_echantillons import _pdf_pages, mrz_td1, mrz_td3, quittance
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
PDF = PDF_UNE_PAGE
JPEG = b"\xff\xd8\xff\xe0" + b"photo"


@dataclass(frozen=True)
class VerdictDeTest:
    """Même forme que le `Verdict` du socle : code, gravité, les
    deux textes (celui du CGP, celui du client) et le champ visé."""

    code: str
    gravite: str
    texte_cgp: str | None = None
    texte_client: str | None = None
    champ: str | None = None


CNI_EXPIREE = VerdictDeTest(
    "cni_expiree",
    "bloquant",
    texte_cgp="CNI expirée le 12/03/2024.",
    texte_client="Votre pièce d'identité a expiré le 12/03/2024 : déposez "
    "une pièce en cours de validité.",
    champ="date_expiration",
)
CNI_EXPIRE_BIENTOT = VerdictDeTest(
    "cni_expire_bientot",
    "avertissement",
    texte_cgp="CNI valable moins de 3 mois.",
    texte_client="Votre pièce d'identité expire dans moins de 3 mois.",
)
PIECE_TIERS = VerdictDeTest(
    "piece_tiers",
    "bloquant",
    texte_cgp="Justificatif au nom d'un tiers.",
    texte_client="Ce justificatif n'est pas à votre nom : déposez un "
    "document à votre nom.",
)
JUSTIFICATIF_TROP_VIEUX = VerdictDeTest(
    "justificatif_trop_vieux",
    "bloquant",
    texte_cgp="Justificatif de domicile de plus de 3 mois.",
    texte_client="Ce justificatif date de plus de 3 mois : déposez un "
    "document récent.",
)
POUR_LE_CGP_SEULEMENT = VerdictDeTest(
    "identite_divergente",
    "avertissement",
    texte_cgp="Prénom lu « Julien », fiche « Anne ».",
    texte_client=None,
)

# Lecture « sûre » : le socle rend un objet, sa forme ne regarde pas le
# portail (il ne lit que le fait qu'elle ne soit pas nulle).
LECTURE_SURE = object()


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


@pytest.fixture
def socle(monkeypatch):
    """Injecte le socle de conformité au point d'attache du portail.

    `socle(lecture=..., verdicts=[...])` : ce que la lecture déterministe
    conclut, et ce que le contrôle en tire. Les appels sont comptés : les
    tests des gardes d'avant vérifient que le contrôle ne tourne PAS.
    """
    appels: dict[str, int] = {"lecture": 0, "controle": 0, "persistance": 0}

    def brancher(lecture=LECTURE_SURE, verdicts=(), erreur=None):
        def faux_lire(contenu, mime, type_piece):
            appels["lecture"] += 1
            if erreur is not None:
                raise erreur
            return lecture

        def faux_controler(piece, lu, personne, aujourdhui, faces=None):
            appels["controle"] += 1
            return list(verdicts)

        def faux_persister(session, piece, contenu):
            appels["persistance"] += 1
            return list(verdicts)

        monkeypatch.setattr(controle_depot, "_lire_piece", faux_lire)
        # Le compte des faces est du ressort du socle,
        # pas du portail : stubé à « je ne sais pas », il ne parle jamais
        # par-dessus les verdicts que le test injecte.
        monkeypatch.setattr(
            controle_depot, "_faces_identite", lambda *args, **kwargs: None
        )
        monkeypatch.setattr(controle_depot, "_controler", faux_controler)
        monkeypatch.setattr(
            controle_depot, "_analyser_et_controler", faux_persister
        )
        return appels

    return brancher


def _lien(session: SessionSql, nom: str | None = None, prenom: str = "Luc") -> tuple:
    # nom : pour la chaîne complète, la fiche doit porter le nom de la MRZ,
    # sinon `piece_tiers` refuserait avant la péremption.
    supplement = {"nom": nom} if nom else {}
    personne = make_personne(session, prenom=prenom, **supplement)
    lien, jeton = lien_depot.creer_lien(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    return personne, lien, jeton


def _deposer(client, jeton, contenu=PDF, nom="cni.pdf", type_piece=None):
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


class TestRefusAuDepot:
    def test_cni_expiree_refusee_rien_nest_stocke(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        """Un document périmé est refusé au dépôt. Le client lit le texte du
        verdict, qui dit quoi faire, et redépose."""
        personne, _, jeton = _lien(session)
        socle(verdicts=[CNI_EXPIREE])

        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")

        assert reponse.status_code == 422
        assert reponse.json() == {
            "code": "piece_refusee",
            "message": "Votre pièce d'identité a expiré le 12/03/2024 : "
            "déposez une pièce en cours de validité.",
            "verdict": "cni_expiree",
        }
        # Ni fichier, ni ligne : le dossier ne garde aucune trace.
        assert stockage == {}
        assert _pieces(session, personne.id) == []

    def test_justificatif_trop_vieux_refuse(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        personne, _, jeton = _lien(session)
        socle(verdicts=[JUSTIFICATIF_TROP_VIEUX])

        reponse = _deposer(
            client_anonyme, jeton, nom="quittance.pdf", type_piece="justificatif_domicile"
        )

        assert reponse.status_code == 422
        assert reponse.json()["verdict"] == "justificatif_trop_vieux"
        assert stockage == {}
        assert _pieces(session, personne.id) == []

    def test_le_premier_bloquant_ferme_la_porte_et_le_texte_cgp_ne_sort_pas(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        _, _, jeton = _lien(session)
        socle(verdicts=[CNI_EXPIRE_BIENTOT, PIECE_TIERS])

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 422
        corps = reponse.json()
        assert corps["verdict"] == "piece_tiers"
        assert corps["message"] == PIECE_TIERS.texte_client
        assert "tiers." not in corps["message"]
        assert PIECE_TIERS.texte_cgp not in reponse.text

    def test_un_bloquant_sans_texte_client_a_un_message_de_repli(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        """Un verdict bâclé ne renvoie jamais le client sur une page vide."""
        _, _, jeton = _lien(session)
        socle(verdicts=[VerdictDeTest("cni_expiree", "bloquant", texte_cgp="x")])

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 422
        assert reponse.json()["message"] == depot.MESSAGE_REFUS_SANS_TEXTE

    def test_le_refus_ne_consomme_pas_le_quota(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        """Le plafond de dépôts compte ce qui est ENTRÉ au dossier : un
        client qui se trompe trois fois de CNI peut encore déposer."""
        _, _, jeton = _lien(session)
        appels = socle(verdicts=[CNI_EXPIREE])
        for _essai in range(DEPOTS_MAX_PAR_FENETRE + 2):
            assert _deposer(client_anonyme, jeton).status_code == 422
        assert appels["controle"] == DEPOTS_MAX_PAR_FENETRE + 2


class TestDoctrineDePrudence:
    """On ne refuse QUE sur une lecture sûre. Un client bloqué à tort n'a
    plus aucun moyen d'envoyer quoi que ce soit : le faux négatif est
    toujours préférable au faux positif."""

    def test_lecture_impossible_la_piece_est_acceptee(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        """`lire_piece` rend None (« je ne conclus pas ») : même si le
        contrôle rendait un bloquant, il ne ferme pas la porte."""
        personne, _, jeton = _lien(session)
        socle(lecture=None, verdicts=[CNI_EXPIREE])

        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")

        assert reponse.status_code == 201
        assert reponse.json()["recu"] is True
        assert len(_pieces(session, personne.id)) == 1

    def test_analyse_en_erreur_la_piece_est_acceptee(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        """Un plantage de la lecture est un incident interne, jamais un
        refus opposé au client."""
        personne, _, jeton = _lien(session)
        socle(erreur=ValueError("PDF illisible"), verdicts=[CNI_EXPIREE])

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 201
        assert len(_pieces(session, personne.id)) == 1

    def test_verdicts_non_persistables_la_piece_reste_au_dossier(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle, monkeypatch
    ) -> None:
        """La persistance des verdicts casse (table absente, socle en
        erreur) : la pièce est déjà au dossier, elle y reste. Le point de
        sauvegarde évite que la transaction du dépôt parte avec."""
        personne, _, jeton = _lien(session)
        socle(verdicts=[CNI_EXPIRE_BIENTOT])

        def persistance_qui_casse(session_, piece, contenu):
            session_.execute(sa.text("select 1 from table_qui_nexiste_pas"))

        monkeypatch.setattr(
            controle_depot, "_analyser_et_controler", persistance_qui_casse
        )

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 201
        assert reponse.json()["verdicts"] == []
        assert len(_pieces(session, personne.id)) == 1

    def test_sans_socle_de_conformite_le_depot_marche_comme_avant(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Aucun monkeypatch : le point d'attache retombe sur « aucune
        lecture, aucun verdict », donc aucun refus."""
        personne, _, jeton = _lien(session)

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 201
        assert reponse.json() == {
            "recu": True,
            "deja_presente": False,
            "verdicts": [],
        }
        assert len(_pieces(session, personne.id)) == 1


class TestGardesInchangees:
    """Le contrôle arrive APRÈS les gardes existantes : il ne tourne jamais
    sur un fichier que le portail refuse déjà."""

    def test_magic_bytes_dabord_le_controle_ne_tourne_pas(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        _, _, jeton = _lien(session)
        appels = socle(verdicts=[CNI_EXPIREE])

        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/pieces",
            files={"file": ("cv.docx", b"PK\x03\x04 fichier office", "application/pdf")},
        )

        assert reponse.status_code == 415
        assert reponse.json()["code"] == "type_fichier_refuse"
        assert appels["lecture"] == 0

    def test_quota_dabord_le_controle_ne_tourne_pas(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        personne, lien, jeton = _lien(session)
        for i in range(DEPOTS_MAX_PAR_FENETRE):
            session.add(
                PieceDossier(
                    personne_id=personne.id,
                    type="autre",
                    nom_fichier=f"p{i}.pdf",
                    chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
                    taille_octets=1,
                    mime="application/pdf",
                    sha256=f"empreinte-{i}",
                    deposee_par_client=True,
                    # Après le `cree_le` du lien : le défaut serveur vaudrait
                    # transaction_timestamp(), antérieur à lui dans la
                    # transaction du test, et le quota ne les compterait pas.
                    televerse_le=lien.cree_le + timedelta(seconds=1),
                )
            )
        session.flush()
        appels = socle(verdicts=[CNI_EXPIREE])

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 429
        assert reponse.json()["code"] == "trop_de_pieces"
        assert appels["lecture"] == 0


class TestVerdictsRendusAuClient:
    def test_avertissement_la_piece_entre_et_le_client_le_lit(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        personne, _, jeton = _lien(session)
        appels = socle(verdicts=[CNI_EXPIRE_BIENTOT])

        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")

        assert reponse.status_code == 201
        assert reponse.json() == {
            "recu": True,
            "deja_presente": False,
            "verdicts": [
                {
                    "code": "cni_expire_bientot",
                    "gravite": "avertissement",
                    "texte": "Votre pièce d'identité expire dans moins de 3 mois.",
                }
            ],
        }
        assert len(_pieces(session, personne.id)) == 1
        # Les verdicts de la pièce acceptée sont persistés (le CGP les lira).
        assert appels["persistance"] == 1

    def test_un_verdict_sans_texte_client_ne_sort_pas(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        """Il ne regarde que le CGP : le client ne voit ni le texte, ni le
        code, ni le fait qu'un contrôle ait trouvé quelque chose."""
        _, _, jeton = _lien(session)
        socle(verdicts=[POUR_LE_CGP_SEULEMENT])

        reponse = _deposer(client_anonyme, jeton)

        assert reponse.status_code == 201
        assert reponse.json()["verdicts"] == []
        assert POUR_LE_CGP_SEULEMENT.texte_cgp not in reponse.text

    def test_le_plus_grave_dabord(
        self, client_anonyme: TestClient, session: SessionSql, stockage, socle
    ) -> None:
        _, _, jeton = _lien(session)
        socle(
            verdicts=[
                VerdictDeTest("date_illisible", "information", texte_client="Date."),
                CNI_EXPIRE_BIENTOT,
            ]
        )

        reponse = _deposer(client_anonyme, jeton)

        assert [v["code"] for v in reponse.json()["verdicts"]] == [
            "cni_expire_bientot",
            "date_illisible",
        ]


# ---------------------------------------------------------------------------
# La page publique relit les verdicts PERSISTÉS.
#
# `VerdictPieceAbsent` prouve que la page se rend quand même si la table
# n'a pas encore été migrée sur l'environnement.
# ---------------------------------------------------------------------------


class _BaseDeTest(DeclarativeBase):
    pass


class VerdictPieceAbsent(_BaseDeTest):
    """Modèle dont la table n'existe pas : la migration du socle n'est pas
    encore passée."""

    __tablename__ = "verdict_piece_inexistante"

    id: Mapped[int] = mapped_column(sa.Integer, primary_key=True)
    piece_id: Mapped[uuid.UUID] = mapped_column(postgresql.UUID(as_uuid=True))
    code: Mapped[str] = mapped_column(sa.Text)
    gravite: Mapped[str] = mapped_column(sa.Text)
    texte_cgp: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    texte_client: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    champ: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


@pytest.fixture
def verdicts_persistes(session: SessionSql, monkeypatch):
    """Table de verdicts créée DANS la transaction du test (annulée avec
    elle) et branchée au point d'attache."""
    # Le vrai modèle du socle : la page publique relit ce que le socle a
    # réellement posé.
    def poser(piece_id: uuid.UUID, *verdicts: VerdictDeTest) -> None:
        piece = session.get(PieceDossier, piece_id)
        for verdict in verdicts:
            session.add(
                VerdictPiece(
                    piece_id=piece_id,
                    personne_id=piece.personne_id,
                    code=verdict.code,
                    gravite=verdict.gravite,
                    texte_cgp=verdict.texte_cgp or "",
                    texte_client=verdict.texte_client,
                    champ=verdict.champ,
                )
            )
        session.flush()

    return poser


class TestPagePublique:
    def test_les_pieces_deja_deposees_portent_leurs_verdicts(
        self,
        client_anonyme: TestClient,
        session: SessionSql,
        stockage,
        socle,
        verdicts_persistes,
    ) -> None:
        """Le client revient sur son lien : il voit l'état de ce qu'il a
        envoyé, sans redéposer pour le savoir."""
        personne, _, jeton = _lien(session)
        socle(verdicts=[])
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece = _pieces(session, personne.id)[0]
        verdicts_persistes(piece.id, CNI_EXPIRE_BIENTOT, POUR_LE_CGP_SEULEMENT)

        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()

        assert page["pieces_recues"] == [
            {
                # Ce que vise le retrait par le client.
                "id": str(piece.id),
                "nom_fichier": "cni.pdf",
                # Pièce non typée (le socle est stubé ici, rien ne la
                # classe) : le nom du fichier fait le titre.
                "libelle_affiche": "cni.pdf",
                "type_piece": None,
                "deposee_le": page["pieces_recues"][0]["deposee_le"],
                "verdicts": [
                    {
                        "code": "cni_expire_bientot",
                        "gravite": "avertissement",
                        "texte": "Votre pièce d'identité expire dans moins de 3 mois.",
                    }
                ],
                # Rien de reconnu (socle stubé) : aucune question.
                "hors_demande": None,
            }
        ]
        # Le verdict réservé au CGP n'a laissé aucune trace côté public.
        assert POUR_LE_CGP_SEULEMENT.texte_cgp not in str(page)

    def test_sans_verdict_la_liste_reste_vide(
        self,
        client_anonyme: TestClient,
        session: SessionSql,
        stockage,
        socle,
        verdicts_persistes,
    ) -> None:
        _, _, jeton = _lien(session)
        socle(verdicts=[])
        assert _deposer(client_anonyme, jeton).status_code == 201

        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()

        assert page["pieces_recues"][0]["verdicts"] == []

    def test_verdicts_illisibles_la_page_sort_quand_meme(
        self,
        client_anonyme: TestClient,
        session: SessionSql,
        stockage,
        socle,
        monkeypatch,
    ) -> None:
        """Table pas encore migrée : la page publique ne doit pas répondre
        « lien mort » pour une raison qui n'a rien à voir."""
        _, _, jeton = _lien(session)
        socle(verdicts=[])
        assert _deposer(client_anonyme, jeton).status_code == 201
        monkeypatch.setattr(
            controle_depot, "_modele_verdict", lambda: VerdictPieceAbsent
        )

        reponse = client_anonyme.get(f"/api/v1/depot/{jeton}")

        assert reponse.status_code == 200
        assert reponse.json()["pieces_recues"][0]["verdicts"] == []

    def test_le_redepot_du_meme_fichier_redit_ses_verdicts(
        self,
        client_anonyme: TestClient,
        session: SessionSql,
        stockage,
        socle,
        verdicts_persistes,
    ) -> None:
        """Dédup : rien n'est réécrit, mais le client qui renvoie la
        même pièce revoit l'avertissement au lieu d'un accusé muet."""
        personne, _, jeton = _lien(session)
        socle(verdicts=[])
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece = _pieces(session, personne.id)[0]
        verdicts_persistes(piece.id, CNI_EXPIRE_BIENTOT)

        reponse = _deposer(client_anonyme, jeton, nom="cni-bis.pdf")

        assert reponse.status_code == 201
        assert reponse.json() == {
            "recu": True,
            "deja_presente": True,
            "verdicts": [
                {
                    "code": "cni_expire_bientot",
                    "gravite": "avertissement",
                    "texte": "Votre pièce d'identité expire dans moins de 3 mois.",
                }
            ],
        }


class TestChaineComplete:
    """Preuve de bout en bout, SANS aucun stub : une vraie MRZ de CNI
    périmée traverse la lecture déterministe, le contrôle et le portail.

    Le cas à ne plus laisser passer : une carte d'identité périmée déposée
    sans que rien ne soit détecté. Les autres tests de ce fichier injectent
    le socle pour éprouver le portail ; celui-ci branche la vraie chaîne
    pour prouver qu'elle refuse, sans clé Mistral."""

    def _pdf_mrz(self, mrz: str) -> bytes:
        return _pdf_texte(mrz.split("\n"))

    def test_cni_perimee_refusee_au_depot(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        perimee = self._pdf_mrz(mrz_td1(expiration="200101"))  # 1er janvier 2020

        reponse = _deposer(
            client_anonyme, jeton, contenu=perimee, type_piece="piece_identite"
        )

        assert reponse.status_code == 422, reponse.text
        # Le portail public répond à plat, pas dans l'enveloppe
        # `erreur` du CRM : le client final n'a que faire de nos conventions.
        corps = reponse.json()
        assert corps["code"] == "piece_refusee"
        assert corps["verdict"] == "cni_expiree"
        # Le client lit pourquoi ET quoi faire.
        assert "expir" in corps["message"].lower()
        assert "en cours de validité" in corps["message"]
        # Rien n'est resté derrière : le client redépose sur une page propre.
        assert _pieces(session, personne.id) == []

    def test_cni_valide_acceptee(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        valide = self._pdf_mrz(mrz_td1(expiration="350214"))

        reponse = _deposer(
            client_anonyme, jeton, contenu=valide, type_piece="piece_identite"
        )

        assert reponse.status_code == 201, reponse.text
        assert len(_pieces(session, personne.id)) == 1

    def test_une_piece_deposee_sans_type_se_classe_a_la_lecture(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Le client dépose sans rien préciser (le cas courant),
        la lecture conclut, la pièce se range toute seule."""
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        valide = self._pdf_mrz(mrz_td1(expiration="350214"))

        reponse = _deposer(client_anonyme, jeton, contenu=valide, type_piece=None)

        assert reponse.status_code == 201, reponse.text
        (piece,) = _pieces(session, personne.id)
        assert piece.type_piece == "piece_identite"

    def test_lecture_impossible_acceptee(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Doctrine de prudence : on ne refuse QUE sur une lecture sûre.
        Un client bloqué à tort ne peut plus rien envoyer."""
        personne, _, jeton = _lien(session)

        reponse = _deposer(
            client_anonyme, jeton, contenu=PDF, type_piece="piece_identite"
        )

        assert reponse.status_code == 201, reponse.text
        assert len(_pieces(session, personne.id)) == 1

    def test_une_abstention_s_ecrit_et_ne_se_lit_pas_rien_a_signaler(
        self, client_anonyme: TestClient, session: SessionSql, stockage, monkeypatch
    ) -> None:
        """La pièce illisible est acceptée SANS être déclarée conforme.

        L'acceptation est correcte (le doute profite au client), le SILENCE
        ne l'est pas : sans verdict, l'écran ne pourrait pas distinguer une
        abstention d'un quitus. Le fichier qui ne s'ouvre pas du tout est
        refusé au dépôt : l'abstention se mesure sur un PDF valide que la
        lecture bornée n'a pas lu (`lecture_pdf_bornee` faux, le cas d'une
        lecture trop lourde)."""
        monkeypatch.setattr(depot, "lecture_pdf_bornee", lambda contenu: False)
        personne, _, jeton = _lien(session)

        reponse = _deposer(
            client_anonyme,
            jeton,
            contenu=_pdf(
                "<< /Type /Catalog /Pages 2 0 R >>",
                "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
            ),
            nom="scan.pdf",
            type_piece="piece_identite",
        )

        assert reponse.status_code == 201, reponse.text
        (piece,) = _pieces(session, personne.id)
        verdicts = session.execute(
            sa.select(VerdictPiece).where(VerdictPiece.piece_id == piece.id)
        ).scalars().all()
        assert [v.code for v in verdicts] == [controle_depot.CODE_SANS_CONCLUSION]
        assert verdicts[0].gravite == "information"
        assert "sans conclusion" in verdicts[0].texte_cgp
        # Rien n'est dit au CLIENT : sa pièce est bien arrivée, et cette
        # phrase ne s'adresse qu'au conseiller.
        assert verdicts[0].texte_client is None
        assert reponse.json()["verdicts"] == []

    def test_une_piece_lue_ne_porte_pas_l_abstention(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Le contre-exemple : une carte valide se lit, le contrôle conclut,
        et « rien à signaler » redevient vrai - aucune ligne d'abstention ne
        vient encombrer la fiche."""
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        valide = self._pdf_mrz(mrz_td1(expiration="350214"))

        _deposer(client_anonyme, jeton, contenu=valide, type_piece="piece_identite")

        (piece,) = _pieces(session, personne.id)
        codes = session.execute(
            sa.select(VerdictPiece.code).where(VerdictPiece.piece_id == piece.id)
        ).scalars().all()
        assert controle_depot.CODE_SANS_CONCLUSION not in codes


def test_piece_auto_classee_eteint_la_campagne_de_relances(
    client_anonyme: TestClient, session: SessionSql, stockage
) -> None:
    """L'analyse CLASSE une pièce déposée sans type choisi, et c'est ce
    classement qui la rend « requise ».
    Calculées avant lui, les relances jugeaient le dossier sur une pièce
    encore « autre » : la dernière pièce attendue pouvait arriver sans que
    la campagne s'éteigne. L'ordre est désormais : verdicts (donc
    classement), puis annulation."""
    personne, lien, jeton = _lien(session, nom="MERCIER", prenom="Julien")
    session.flush()
    cni = _pdf_texte(mrz_td1(expiration="350214").split("\n"))

    # Déposée SANS type déclaré : c'est la lecture qui doit la classer.
    reponse = client_anonyme.post(
        f"/api/v1/depot/{jeton}/pieces",
        files={"file": ("scan.pdf", cni, "application/octet-stream")},
    )

    assert reponse.status_code == 201, reponse.text
    piece = _pieces(session, personne.id)[0]
    assert piece.type_piece == "piece_identite"


class TestFaceManquante:
    """Un recto envoyé sans le verso doit donner un message au client.

    Le libellé client réclame « carte d'identité (recto-verso) ou
    passeport » ; sans compte des faces, un recto seul
    passait pour un dossier complet et le conseiller le découvrait au
    moment de souscrire.

    Chaîne complète, sans stub : c'est le COMPTE DES FACES (pages d'un PDF,
    fichiers déposés) qui décide, pas une lecture du contenu, et c'est
    justement ce qui permet de le dire sur une photo qu'on ne sait pas
    lire.
    """

    def _recto(self) -> bytes:
        """Le recto d'une carte : une page, aucune MRZ (elle est au verso)."""
        return _pdf_texte(["REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE"])

    def test_recto_seul_le_client_lit_quil_manque_une_face(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")

        reponse = _deposer(
            client_anonyme, jeton, contenu=self._recto(), type_piece="piece_identite"
        )

        assert reponse.status_code == 201, reponse.text
        corps = reponse.json()
        assert [v["code"] for v in corps["verdicts"]] == ["cni_face_manquante"]
        (verdict,) = corps["verdicts"]
        assert verdict["gravite"] == "avertissement"
        assert "face" in verdict["texte"]
        # La pièce ENTRE au dossier : un recto seul n'est pas une pièce
        # fausse, c'est une pièce incomplète. La refuser ferait tout
        # recommencer au client alors que sa première face est bonne.
        assert len(_pieces(session, personne.id)) == 1

    def test_une_photo_de_recto_compte_pour_une_face(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Le cas réel : une photo prise au téléphone. Aucun OCR local ne
        l'ouvre, donc aucun verdict de contenu ne sort ; le compte des
        faces, lui, se rend sans rien lire."""
        _, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")

        reponse = _deposer(
            client_anonyme, jeton, contenu=JPEG, nom="recto.jpg",
            type_piece="piece_identite",
        )

        assert reponse.status_code == 201, reponse.text
        assert [v["code"] for v in reponse.json()["verdicts"]] == [
            "cni_face_manquante"
        ]

    def test_deux_photos_illisibles_ne_deviennent_pas_conformes(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Un permis photographié déposé en pièce d'identité, puis une
        seconde photo : le verdict de face manquante tombe de la première,
        qui ne doit pas rester analysée sans verdict (« aucune anomalie
        détectée »). Une pièce jamais lue garde son abstention."""
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        # Deux fichiers distincts : le compte des faces écarte un doublon.
        for nom, contenu in (("permis.jpg", JPEG), ("verso.jpg", JPEG + b"verso")):
            reponse = _deposer(
                client_anonyme, jeton, contenu=contenu, nom=nom,
                type_piece="piece_identite",
            )
            assert reponse.status_code == 201, reponse.text
        session.expire_all()
        for piece in _pieces(session, personne.id):
            codes = set(
                session.execute(
                    sa.select(VerdictPiece.code).where(
                        VerdictPiece.piece_id == piece.id
                    )
                ).scalars()
            )
            assert codes == {"controle_sans_conclusion"}, piece.nom_fichier

    def test_une_carte_scannee_recto_verso_passe_sans_un_mot(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Les deux faces dans un seul PDF : rien à réclamer."""
        _, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        carte = _pdf_pages(
            [
                ["REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE"],
                mrz_td1(expiration="350214").split("\n"),
            ]
        )

        reponse = _deposer(
            client_anonyme, jeton, contenu=carte, type_piece="piece_identite"
        )

        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["verdicts"] == []

    def test_un_passeport_en_une_page_passe_sans_un_mot(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Sa page photo porte tout, la MRZ TD3 le prouve (clés vérifiées).
        Le seul cas où l'on SAIT qu'une face suffit."""
        _, _, jeton = _lien(session, nom="ROUX", prenom="Camille")

        reponse = _deposer(
            client_anonyme,
            jeton,
            contenu=_pdf_texte(mrz_td3(expiration="350903").split("\n")),
            nom="passeport.pdf",
            type_piece="piece_identite",
        )

        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["verdicts"] == []

    def test_un_justificatif_ne_se_voit_jamais_reclamer_de_verso(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        # **La quittance se date du jour du test** : par l'API, le dépôt lit
        # l'horloge réelle, et une date figée finirait par dépasser trois
        # mois (refus pour ancienneté). Le test mesure la face manquante
        # d'une CNI, pas la fraîcheur d'un justificatif : il ne doit pas
        # dépendre du calendrier.
        recente = aujourdhui_paris() - timedelta(days=20)
        facture = quittance(recente.strftime("%d/%m/%Y"))

        _, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")

        reponse = _deposer(
            client_anonyme,
            jeton,
            contenu=_pdf_texte(facture),
            nom="quittance.pdf",
            type_piece="justificatif_domicile",
        )

        assert reponse.status_code == 201, reponse.text
        assert "cni_face_manquante" not in [
            v["code"] for v in reponse.json()["verdicts"]
        ]

    def test_le_verso_depose_ensuite_entre_et_eteint_l_avertissement(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """LE piège à ne pas laisser : le second envoi ne doit être ni pris
        pour un doublon (la dédup porte sur le CONTENU, pas sur le
        type), ni impossible à déclarer, ni sans effet sur l'avertissement
        déjà posé. Sinon le défaut serait signalé et incorrigible."""
        personne, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        assert (
            _deposer(
                client_anonyme, jeton, contenu=self._recto(), nom="recto.pdf",
                type_piece="piece_identite",
            ).status_code
            == 201
        )

        # La case « pièce d'identité » est rouverte : sans elle, le
        # sélecteur du portail (qui n'offre que les attendues) ne la
        # propose plus et le verso ne peut plus se déclarer.
        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        attendues = {p["type"]: p["libelle_client"] for p in page["pieces_attendues"]}
        assert "recto ou que le verso" in attendues["piece_identite"]

        reponse = _deposer(
            client_anonyme,
            jeton,
            contenu=_pdf_texte(mrz_td1(expiration="350214").split("\n")),
            nom="verso.pdf",
            type_piece="piece_identite",
        )

        assert reponse.status_code == 201, reponse.text
        assert reponse.json()["deja_presente"] is False
        assert reponse.json()["verdicts"] == []
        assert len(_pieces(session, personne.id)) == 2

        # La page ne réclame plus rien sur l'identité, et l'avertissement
        # posé sur le recto a disparu : il parlait du dossier, pas du
        # fichier.
        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert "piece_identite" not in [p["type"] for p in page["pieces_attendues"]]
        assert all(piece["verdicts"] == [] for piece in page["pieces_recues"])

    def test_la_page_repropose_la_piece_une_seule_fois(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Une pièce d'identité déjà attendue (dossier vierge) ne se
        dédouble pas quand une face manque par ailleurs."""
        _, _, jeton = _lien(session, nom="MERCIER", prenom="Julien")
        assert (
            _deposer(
                client_anonyme, jeton, contenu=JPEG, nom="recto.jpg",
                type_piece="piece_identite",
            ).status_code
            == 201
        )

        page = client_anonyme.get(f"/api/v1/depot/{jeton}").json()

        types = [p["type"] for p in page["pieces_attendues"]]
        assert types.count("piece_identite") == 1
