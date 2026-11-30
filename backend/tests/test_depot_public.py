"""Routes publiques du portail de dépôt :
ouverture par jeton, dépôt de pièces, refus muets, rate limiting. Formes de
réponse VERROUILLÉES avec la page publique."""

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from app.routers import depot
from app.routers.depot import (
    DEPOTS_MAX_PAR_FENETRE,
    TAILLE_MAX_OCTETS,
    GardeParIp,
)
from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot
from app.services.horloge import date_paris
from tests.factories import make_personne, make_prospect_avec_opportunite


def _pdf(*objets: str) -> bytes:
    """PDF minimal mais structurellement VALIDE (objets numérotés, table
    xref, `/Root`) : depuis la lecture bornée
    (`securite_fichiers.lecture_pdf_bornee`), un PDF sans
    trailer exploitable est jugé illisible dans la borne (comme une bombe
    non discernable) et n'entre plus dans aucune lecture en process -
    ce que cette suite ne veut pas tester ici."""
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


# DEUX pages (et non une) : `type_piece="piece_identite"` compte les faces
# structurellement (`conformite_pieces.faces_identite_au_dossier`), et un
# PDF d'une seule page y déclencherait un avertissement réel
# `cni_face_manquante` que cette suite ne teste pas ici (`FACES_CARTE_
# IDENTITE = 2`).
PDF = _pdf(
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
)
JPEG = b"\xff\xd8\xff\xe0" + b"photo"
PNG = b"\x89PNG\r\n\x1a\n" + b"image"

CORPS_LIEN_MORT = {
    "code": "lien_invalide",
    "message": "Ce lien n'est plus valable. Contactez votre conseiller, "
    "il vous en enverra un nouveau.",
}


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    """Chaque test repart avec une garde IP neuve : la suite entière partage
    sinon la même adresse (testclient) et finit par déclencher le 429."""
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


@pytest.fixture
def stockage(monkeypatch) -> dict:
    """Stockage Storage en mémoire, même patron que test_pieces_dossier."""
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
    personne = make_personne(session, prenom="Luc")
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


class TestOuvrir:
    def test_sans_session_le_prenom_et_les_requises(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Personne SANS pipe en cours (lead) : la liste complète des
        requises, comme avant le process de vente."""
        _, _, jeton = _lien(session)
        reponse = client_anonyme.get(f"/api/v1/depot/{jeton}")
        assert reponse.status_code == 200
        corps = reponse.json()
        assert corps["prenom"] == "Luc"
        assert corps["pieces_recues"] == []
        assert corps["pieces_attendues"] == [
            {
                "type": "piece_identite",
                "libelle_client": (
                    "Votre pièce d'identité en cours de validité : carte "
                    "d'identité (recto-verso) ou passeport"
                ),
            },
            {
                "type": "justificatif_domicile",
                "libelle_client": "Un justificatif de domicile de moins de 3 mois",
            },
        ]

    def test_le_portail_s_ouvre_avec_le_jeton_court(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """La route publique ne contraint ni la
        longueur ni la forme du segment, le jeton groupé par tirets passe."""
        _, _, jeton = _lien(session)
        assert re.fullmatch(r"[a-z0-9]{4}(?:-[a-z0-9]{4}){3}", jeton), jeton
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        # Et sa casse est indifférente (client qui retape depuis un mobile).
        assert client_anonyme.get(f"/api/v1/depot/{jeton.upper()}").status_code == 200

    def test_le_portail_s_ouvre_encore_avec_un_jeton_long_historique(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """COMPATIBILITÉ : des liens `token_urlsafe(32)` de 43 caractères
        sont chez de vrais clients depuis la production. Ils s'ouvrent
        jusqu'à leur expiration."""
        _, lien, _ = _lien(session)
        jeton_long = secrets.token_urlsafe(32)
        lien.jeton_empreinte = hashlib.sha256(jeton_long.encode()).hexdigest()
        session.flush()
        assert len(jeton_long) == 43
        reponse = client_anonyme.get(f"/api/v1/depot/{jeton_long}")
        assert reponse.status_code == 200
        assert reponse.json()["prenom"] == "Luc"

    def test_marque_ouvert_une_seule_fois(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        _, lien, jeton = _lien(session)
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        session.expire_all()
        premiere = lien.ouvert_le
        assert premiere is not None
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        session.expire_all()
        assert lien.ouvert_le == premiere

    def test_une_requise_deposee_sort_des_attendues(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Une CNI au dossier, quelle que soit son origine, n'est pas
        redemandée au client."""
        _, _, jeton = _lien(session)
        assert _deposer(
            client_anonyme, jeton, type_piece="piece_identite"
        ).status_code == 201
        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert [p["type"] for p in corps["pieces_attendues"]] == [
            "justificatif_domicile",
        ]

    def test_les_recues_ne_montrent_que_ce_lien(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Nom et date, jamais le contenu ; et jamais les dépôts d'un lien
        précédent ni ceux du CGP."""
        personne, _, ancien_jeton = _lien(session)
        assert _deposer(client_anonyme, ancien_jeton).status_code == 201
        lien, jeton = lien_depot.creer_lien(
            session, personne.id, cree_par=ID_UTILISATEUR_DEV
        )
        assert _deposer(client_anonyme, jeton, JPEG, nom="photo.jpg").status_code == 201
        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        assert len(corps["pieces_recues"]) == 1
        recue = corps["pieces_recues"][0]
        assert recue["nom_fichier"] == "photo.jpg"
        assert recue["type_piece"] is None
        assert recue["deposee_le"].endswith("Z")
        # Sans type connu, le nom du fichier est le seul titre vrai.
        assert recue["libelle_affiche"] == "photo.jpg"

    def test_une_recue_typee_porte_son_nom_metier(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Le client relit « Justificatif de domicile » et non le
        nom de fichier qu'il a envoyé (qui reste rendu à côté)."""
        _, _, jeton = _lien(session)
        assert _deposer(
            client_anonyme,
            jeton,
            nom="attestation de domicile edf.pdf",
            type_piece="justificatif_domicile",
        ).status_code == 201

        recue = client_anonyme.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"][0]
        assert recue["libelle_affiche"] == "Justificatif de domicile"
        assert recue["nom_fichier"] == "attestation de domicile edf.pdf"

    def test_lien_mort_404_identique_pour_les_trois_causes(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Inconnu, révoqué, expiré : la même réponse OCTET POUR OCTET,
        aucune fuite d'état."""
        reponses = []
        reponses.append(client_anonyme.get("/api/v1/depot/jeton-inconnu"))

        _, lien, jeton = _lien(session)
        lien.revoque_le = datetime.now(timezone.utc)
        session.flush()
        reponses.append(client_anonyme.get(f"/api/v1/depot/{jeton}"))

        _, lien2, jeton2 = _lien(session)
        lien2.expire_le = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.flush()
        reponses.append(client_anonyme.get(f"/api/v1/depot/{jeton2}"))

        for reponse in reponses:
            assert reponse.status_code == 404
            assert reponse.json() == CORPS_LIEN_MORT


class TestPiecesParEtapeDuPipe:
    """Une personne au pipe
    EN COURS ne se voit proposer que l'union des pièces des étapes déjà
    atteintes ; sans pipe en cours, la liste des requises comme avant."""

    def _jeton(self, session, etape=None, statut_opportunite="en_cours"):
        if etape is None:
            personne = make_personne(session)
        else:
            personne, _ = make_prospect_avec_opportunite(
                session, etape=etape, statut_opportunite=statut_opportunite
            )
        _, jeton = lien_depot.creer_lien(
            session, personne.id, cree_par=ID_UTILISATEUR_DEV
        )
        return personne, jeton

    def _attendues(self, client_anonyme, jeton):
        corps = client_anonyme.get(f"/api/v1/depot/{jeton}").json()
        return [p["type"] for p in corps["pieces_attendues"]]

    def test_r_moins_1_ne_demande_rien(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        _, jeton = self._jeton(session, etape="r_moins_1")
        assert self._attendues(client_anonyme, jeton) == []

    def test_r0_demande_cni_avis_et_fiche_de_paie(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        # La pièce d'identité se demande
        # dès R0, comme le mail R0 la liste.
        _, jeton = self._jeton(session, etape="r0")
        assert self._attendues(client_anonyme, jeton) == [
            "piece_identite",
            "avis_imposition",
            "bulletin_salaire",
        ]

    def test_les_manquantes_des_etapes_passees_restent_visibles(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """En r1, les pièces de r0 jamais déposées se demandent toujours ;
        une déposée sort."""
        _, jeton = self._jeton(session, etape="r1")
        assert self._attendues(client_anonyme, jeton) == [
            "piece_identite",
            "justificatif_domicile",
            "avis_imposition",
            "bulletin_salaire",
        ]
        assert _deposer(
            client_anonyme, jeton, type_piece="avis_imposition"
        ).status_code == 201
        assert self._attendues(client_anonyme, jeton) == [
            "piece_identite",
            "justificatif_domicile",
            "bulletin_salaire",
        ]

    def test_r1_ajoute_le_justificatif_de_domicile(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """R1 (découverte, bilan) ajoute le justificatif de domicile, attendu
        par le contrôle LCB-FT du client."""
        _, jeton = self._jeton(session, etape="r1")
        assert self._attendues(client_anonyme, jeton) == [
            "piece_identite",
            "justificatif_domicile",
            "avis_imposition",
            "bulletin_salaire",
        ]

    def test_une_opportunite_perdue_ne_compte_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Hors pipe EN COURS (opportunité perdue) : la liste complète des
        requises, comme un lead."""
        _, jeton = self._jeton(
            session, etape="r1", statut_opportunite="perdue"
        )
        assert self._attendues(client_anonyme, jeton) == [
            "piece_identite",
            "justificatif_domicile",
        ]


class TestDeposer:
    def test_pdf_accepte_et_range_au_dossier(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session)
        reponse = _deposer(client_anonyme, jeton, type_piece="piece_identite")
        assert reponse.status_code == 201
        # `verdicts` : le contrôle de conformité au dépôt ; vide sans
        # contrôle branché, la clé est toujours là.
        assert reponse.json() == {
            "recu": True,
            "deja_presente": False,
            "verdicts": [],
        }
        piece = session.execute(
            sa.select(PieceDossier).where(PieceDossier.personne_id == personne.id)
        ).scalar_one()
        assert piece.deposee_par_client is True
        assert piece.type == "piece_identite"
        assert piece.type_piece == "piece_identite"
        assert piece.televerse_par is None
        assert piece.mime == "application/pdf"
        assert piece.nom_fichier == "cni.pdf"
        assert piece.sha256 is not None
        assert stockage[f"pieces/{piece.id}.pdf"] == PDF

    def test_sans_type_la_piece_entre_en_autre(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """`type` reste l'enum CGP historique : un id du référentiel qui n'y
        existe pas (ou pas de type du tout) entre en `autre`, `type_piece`
        porte l'id fin."""
        personne, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton, JPEG, "photo.jpg").status_code == 201
        assert (
            _deposer(
                client_anonyme, jeton, PNG, "kbis.png", type_piece="kbis"
            ).status_code
            == 201
        )
        types = dict(
            session.execute(
                sa.select(PieceDossier.nom_fichier, PieceDossier.type).where(
                    PieceDossier.personne_id == personne.id
                )
            ).all()
        )
        assert types == {"photo.jpg": "autre", "kbis.png": "autre"}

    def test_le_meme_contenu_nest_pas_duplique(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        personne, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        reponse = _deposer(client_anonyme, jeton, nom="cni-bis.pdf")
        assert reponse.status_code == 201
        assert reponse.json() == {
            "recu": True,
            "deja_presente": True,
            "verdicts": [],
        }
        compte = session.execute(
            sa.select(sa.func.count(PieceDossier.id)).where(
                PieceDossier.personne_id == personne.id
            )
        ).scalar_one()
        assert compte == 1

    def test_magic_bytes_font_foi_pas_le_content_type(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Un .docx (conteneur ZIP) déclaré application/pdf est refusé : on
        ne lit que les octets d'en-tête."""
        _, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/pieces",
            files={"file": ("cv.docx", b"PK\x03\x04 fichier office", "application/pdf")},
        )
        assert reponse.status_code == 415
        assert reponse.json() == {
            "code": "type_fichier_refuse",
            "message": "Ce type de fichier n'est pas accepté : envoyez un "
            "PDF ou une photo (JPEG ou PNG).",
        }

    def test_fichier_vide_refuse(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = _deposer(client_anonyme, jeton, contenu=b"")
        assert reponse.status_code == 400
        assert reponse.json()["code"] == "fichier_vide"

    def test_coupe_au_premier_octet_au_dela_de_25_mo(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        trop_gros = b"%PDF-" + b"0" * TAILLE_MAX_OCTETS
        reponse = _deposer(client_anonyme, jeton, contenu=trop_gros)
        assert reponse.status_code == 413
        assert reponse.json() == {
            "code": "fichier_trop_lourd",
            "message": "Le fichier est trop lourd (maximum 25 Mo).",
        }
        assert stockage == {}

    def test_type_piece_inconnu_refuse(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = _deposer(client_anonyme, jeton, type_piece="passeport_klingon")
        assert reponse.status_code == 422
        assert reponse.json()["code"] == "type_piece_inconnu"

    @staticmethod
    def _deposees(session: SessionSql, personne, nombre: int, il_y_a: timedelta) -> None:
        for rang in range(nombre):
            session.add(
                PieceDossier(
                    personne_id=personne.id,
                    type="autre",
                    nom_fichier=f"piece-{rang}.pdf",
                    chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
                    taille_octets=10,
                    mime="application/pdf",
                    deposee_par_client=True,
                    sha256=f"empreinte-{il_y_a.days}-{rang}",
                    televerse_le=datetime.now(timezone.utc) - il_y_a,
                )
            )
        session.flush()

    def test_plafond_de_30_depots_sur_30_jours(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Au plus 30 dépôts sur une fenêtre glissante de 30 jours."""
        personne, _lien_depot, jeton = _lien(session)
        self._deposees(session, personne, DEPOTS_MAX_PAR_FENETRE, timedelta(days=1))
        reponse = _deposer(client_anonyme, jeton)
        assert reponse.status_code == 429
        assert reponse.json() == {
            "code": "trop_de_pieces",
            "message": "Trop de documents déposés ces dernières semaines : "
            "réessayez dans quelques jours, ou écrivez à votre conseiller.",
        }
        assert stockage == {}

    def test_les_depots_hors_fenetre_ne_comptent_plus(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Les dépôts d'il y a 31 jours n'entament plus rien : le compte
        depuis la création d'un lien que chaque usage prolonge les aurait
        tous vus et aurait refusé (l'ancien plafond de 15 par lien refusait
        dès la seizième)."""
        personne, lien, jeton = _lien(session)
        # Le lien existait déjà alors : l'ancien compte les aurait vues.
        lien.cree_le = datetime.now(timezone.utc) - timedelta(days=40)
        self._deposees(session, personne, DEPOTS_MAX_PAR_FENETRE, timedelta(days=31))
        self._deposees(session, personne, 1, timedelta(days=2))
        reponse = _deposer(client_anonyme, jeton)
        assert reponse.status_code == 201, reponse.text

    def test_le_depot_sur_lien_mort_est_muet(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, lien, jeton = _lien(session)
        lien.revoque_le = datetime.now(timezone.utc)
        session.flush()
        reponse = _deposer(client_anonyme, jeton)
        assert reponse.status_code == 404
        assert reponse.json() == CORPS_LIEN_MORT
        assert stockage == {}


class TestRateLimiting:
    def test_garde_par_ip_fenetre_glissante(self) -> None:
        instant = [0.0]
        garde = GardeParIp(plafond=3, fenetre_secondes=60, horloge=lambda: instant[0])
        assert all(garde.autoriser("10.0.0.1") for _ in range(3))
        assert garde.autoriser("10.0.0.1") is False
        # Une autre adresse n'est pas affectée.
        assert garde.autoriser("10.0.0.2") is True
        # La fenêtre glisse : une minute plus tard, la porte rouvre.
        instant[0] = 61.0
        assert garde.autoriser("10.0.0.1") is True

    def test_garde_ip_429_sur_la_route(
        self, client_anonyme: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        monkeypatch.setattr(depot, "garde_ip", GardeParIp(plafond=2))
        _, _, jeton = _lien(session)
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        reponse = client_anonyme.get(f"/api/v1/depot/{jeton}")
        assert reponse.status_code == 429
        assert reponse.json()["code"] == "trop_de_requetes"

    def test_compteur_par_jeton_en_base(
        self, client_anonyme: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        monkeypatch.setattr(depot, "PLAFOND_REQUETES_HEURE_PAR_JETON", 2)
        _, lien, jeton = _lien(session)
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        reponse = client_anonyme.get(f"/api/v1/depot/{jeton}")
        assert reponse.status_code == 429
        assert reponse.json()["code"] == "trop_de_requetes"
        session.expire_all()
        # Le compteur vit en base : la requête refusée est comptée aussi.
        assert lien.fenetre_requetes == 3
        assert lien.fenetre_debut is not None

    def test_le_refus_du_jeton_dit_le_vrai_delai(
        self, client_anonyme: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """Un message « Réessayez dans quelques minutes. » mentait : l'API
        pouvait rendre encore 429 quatorze minutes plus tard.
        La fenêtre du jeton est fixe et dure une heure : le message dit
        combien il reste."""
        monkeypatch.setattr(depot, "PLAFOND_REQUETES_HEURE_PAR_JETON", 1)
        _, lien, jeton = _lien(session)
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        lien.fenetre_debut = datetime.now(timezone.utc) - timedelta(minutes=14)
        session.commit()
        reponse = client_anonyme.get(f"/api/v1/depot/{jeton}")
        assert reponse.status_code == 429
        assert reponse.json()["message"] == (
            "Trop de demandes sur ce lien. Réessayez dans 46 minutes."
        )

    def test_le_compteur_repart_a_la_fenetre_suivante(
        self, client_anonyme: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        monkeypatch.setattr(depot, "PLAFOND_REQUETES_HEURE_PAR_JETON", 1)
        _, lien, jeton = _lien(session)
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 429
        # La fenêtre d'il y a plus d'une heure est close : le compteur repart.
        lien.fenetre_debut = datetime.now(timezone.utc) - timedelta(hours=2)
        session.commit()
        assert client_anonyme.get(f"/api/v1/depot/{jeton}").status_code == 200
        session.expire_all()
        assert lien.fenetre_requetes == 1


class TestFormePlatePartout:
    """TOUTE erreur du portail sort en forme plate, y compris
    celles que le routeur ne lève pas lui-même."""

    def test_post_sans_fichier(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/pieces", data={"type_piece": "kbis"}
        )
        assert reponse.status_code == 422
        assert reponse.json() == {
            "code": "champs_invalides",
            "message": "Demande mal formée.",
        }

    def test_chemin_sans_route_rend_le_corps_unique(
        self, client_anonyme: TestClient
    ) -> None:
        """Un chemin qui ne matche aucune route du portail est indiscernable
        d'un jeton mort pour le client : même 404, même corps."""
        reponse = client_anonyme.get("/api/v1/depot/x/y/z")
        assert reponse.status_code == 404
        assert reponse.json() == CORPS_LIEN_MORT

    def test_hors_portail_l_enveloppe_ne_change_pas(
        self, client_anonyme: TestClient
    ) -> None:
        reponse = client_anonyme.get("/api/v1/route-inconnue")
        assert reponse.status_code == 404
        assert "erreur" in reponse.json()


class TestVerrouDedupEnBase:
    """La dédup ne repose pas que sur le SELECT de garde : l'index
    unique partiel tranche les courses entre deux POST simultanés."""

    def test_deux_lignes_vivantes_memes_empreintes_refusees(
        self, session: SessionSql
    ) -> None:
        from sqlalchemy.exc import IntegrityError

        personne = make_personne(session)

        def piece(**surcharges):
            return PieceDossier(
                personne_id=personne.id,
                type="autre",
                nom_fichier="x.pdf",
                chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
                taille_octets=1,
                mime="application/pdf",
                deposee_par_client=True,
                sha256="meme-empreinte",
                **surcharges,
            )

        # Une supprimée ne bloque pas une vivante (redépôt après ménage CGP).
        session.add(piece(supprime_le=datetime.now(timezone.utc)))
        session.add(piece())
        session.flush()
        # Deux vivantes : l'index tranche.
        session.add(piece())
        with pytest.raises(IntegrityError):
            session.flush()


class TestPieceSansTexte:
    """Une pièce sans couche texte est reçue comme les autres."""


    def test_une_piece_illisible_ne_casse_pas_le_depot(
        self, client_anonyme: TestClient, session: SessionSql, stockage, monkeypatch
    ) -> None:
        """Une extraction ratée est un silence, jamais une erreur : la
        pièce reçue est le seul résultat qui compte pour le client."""
        _, _, jeton = _lien(session)

        # Un PDF qui s'ouvre mais ne porte aucun texte : un PDF qui ne
        # s'ouvre pas du tout, lui, est refusé au dépôt.
        reponse = _deposer(
            client_anonyme,
            jeton,
            contenu=_pdf(
                "<< /Type /Catalog /Pages 2 0 R >>",
                "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
            ),
            nom="scan.pdf",
        )

        assert reponse.status_code == 201
        assert reponse.json()["recu"] is True


@pytest.fixture
def stockage_complet(monkeypatch) -> dict:
    """Storage en mémoire qui sait aussi RETIRER un objet : la suppression
    par le client doit vider le bucket, pas seulement masquer la ligne."""
    contenus: dict[str, bytes] = {}

    def faux_enregistrer(
        piece_id: uuid.UUID, contenu: bytes, mime: str, extension: str
    ) -> None:
        contenus[f"pieces/{piece_id}{extension}"] = contenu

    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.enregistrer_piece", faux_enregistrer
    )
    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.supprimer_piece",
        lambda chemin: contenus.pop(chemin, None),
    )
    return contenus


def _id_recue(client, jeton) -> str:
    recues = client.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"]
    assert len(recues) == 1
    return recues[0]["id"]


class TestSuppressionParLeClient:
    """Le client retire une pièce qu'il a déposée par erreur : elle
    disparaît de l'espace CGP et du bucket. Un jeton
    ne supprime jamais que les pièces de SON lien."""

    def test_le_client_supprime_sa_piece(
        self, client: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        personne, _, jeton = _lien(session)
        assert _deposer(client, jeton, type_piece="piece_identite").status_code == 201
        piece_id = _id_recue(client, jeton)
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert "piece_identite" not in [p["type"] for p in etat["pieces_manquantes"]]
        assert len(stockage_complet) == 1

        reponse = client.delete(f"/api/v1/depot/{jeton}/pieces/{piece_id}")

        assert reponse.status_code == 204
        session.expire_all()
        # La ligne n'existe plus, le fichier non plus.
        assert session.get(PieceDossier, uuid.UUID(piece_id)) is None
        assert stockage_complet == {}
        assert client.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"] == []
        assert client.get(
            f"/api/v1/personnes/{personne.id}/pieces"
        ).json()["elements"] == []
        # Elle redevient manquante côté CGP, et le compteur retombe.
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["nb_pieces_recues"] == 0
        assert "piece_identite" in [p["type"] for p in etat["pieces_manquantes"]]

    def test_une_trace_au_journal_sans_le_contenu(
        self, client: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        personne, _, jeton = _lien(session)
        assert _deposer(
            client, jeton, nom="edf.pdf", type_piece="justificatif_domicile"
        ).status_code == 201
        piece_id = _id_recue(client, jeton)
        assert client.delete(
            f"/api/v1/depot/{jeton}/pieces/{piece_id}"
        ).status_code == 204

        libelles = [
            e["libelle"]
            for e in client.get(
                f"/api/v1/personnes/{personne.id}/journal"
            ).json()["elements"]
        ]
        jour = date_paris(datetime.now(timezone.utc)).strftime("%d/%m/%Y")
        assert (
            f"Le client a retiré la pièce Justificatif de domicile (edf.pdf) "
            f"déposée le {jour}"
        ) in libelles
        # La ligne « Pièce déposée » est partie avec la pièce.
        assert not any(libelle.startswith("Pièce déposée") for libelle in libelles)


    def test_refus_sur_une_piece_du_cabinet(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        personne, _, jeton = _lien(session)
        piece = PieceDossier(
            personne_id=personne.id, type="autre", nom_fichier="mandat.pdf",
            chemin_stockage="pieces/cabinet.pdf", taille_octets=1,
            mime="application/pdf", deposee_par_client=False,
            televerse_par=ID_UTILISATEUR_DEV,
            televerse_le=datetime.now(timezone.utc) + timedelta(seconds=1),
        )
        session.add(piece)
        session.flush()

        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/{piece.id}")

        assert reponse.status_code == 404
        assert reponse.json()["code"] == "piece_introuvable"
        session.expire_all()
        assert session.get(PieceDossier, piece.id) is not None

    def test_refus_sur_la_piece_d_une_autre_personne(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        _, _, jeton_autre = _lien(session)
        assert _deposer(client_anonyme, jeton_autre).status_code == 201
        piece_autre = _id_recue(client_anonyme, jeton_autre)
        _, _, jeton = _lien(session)

        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/{piece_autre}")

        assert reponse.status_code == 404
        assert reponse.json()["code"] == "piece_introuvable"
        assert len(stockage_complet) == 1
        session.expire_all()
        assert session.get(PieceDossier, uuid.UUID(piece_autre)) is not None

    def test_refus_sur_la_piece_d_un_autre_lien(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        """Le lien suivant ne retire pas ce que l'ancien a reçu : la page ne
        le lui montre d'ailleurs pas."""
        personne, _, ancien = _lien(session)
        assert _deposer(client_anonyme, ancien).status_code == 201
        piece_id = _id_recue(client_anonyme, ancien)
        _, jeton = lien_depot.creer_lien(
            session, personne.id, cree_par=ID_UTILISATEUR_DEV
        )

        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/{piece_id}")

        assert reponse.status_code == 404
        assert reponse.json()["code"] == "piece_introuvable"
        # L'ancien jeton est mort : le message unique du lien mort.
        mort = client_anonyme.delete(f"/api/v1/depot/{ancien}/pieces/{piece_id}")
        assert mort.status_code == 404
        assert mort.json() == CORPS_LIEN_MORT
        session.expire_all()
        assert session.get(PieceDossier, uuid.UUID(piece_id)) is not None

    def test_refus_avec_un_jeton_revoque(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        _, lien, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece_id = _id_recue(client_anonyme, jeton)
        lien.revoque_le = datetime.now(timezone.utc)
        session.flush()

        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/{piece_id}")

        assert reponse.status_code == 404
        assert reponse.json() == CORPS_LIEN_MORT
        assert len(stockage_complet) == 1

    def test_identifiant_mal_forme_rend_le_meme_404(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        _, _, jeton = _lien(session)
        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/pas-un-uuid")
        assert reponse.status_code == 404
        assert reponse.json()["code"] == "piece_introuvable"


    def test_refus_sur_une_capture_controlee_par_le_cgp(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton, JPEG, nom="capture.jpg").status_code == 201
        piece_id = uuid.UUID(_id_recue(client_anonyme, jeton))
        session.get(PieceDossier, piece_id).controle_capture = {"coches": ["date"]}
        session.flush()

        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/{piece_id}")

        assert reponse.status_code == 409
        assert reponse.json()["code"] == "piece_deja_traitee"

    def test_refus_sur_une_piece_retiree_par_le_cgp(
        self, client: TestClient, session: SessionSql, stockage_complet
    ) -> None:
        """Soft delete CGP : la pièce n'est plus au dossier, le
        client ne l'atteint plus."""
        personne, _, jeton = _lien(session)
        assert _deposer(client, jeton).status_code == 201
        piece_id = _id_recue(client, jeton)
        assert client.delete(f"/api/v1/pieces/{piece_id}").status_code == 204

        reponse = client.delete(f"/api/v1/depot/{jeton}/pieces/{piece_id}")

        assert reponse.status_code == 404
        assert reponse.json()["code"] == "piece_introuvable"


    def test_un_retrait_compte_au_quota_de_depots(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet,
        monkeypatch,
    ) -> None:
        """Déposer puis retirer en boucle ne fait pas sauter la borne."""
        monkeypatch.setattr(depot, "DEPOTS_MAX_PAR_FENETRE", 1)
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece_id = _id_recue(client_anonyme, jeton)
        assert client_anonyme.delete(
            f"/api/v1/depot/{jeton}/pieces/{piece_id}"
        ).status_code == 204

        reponse = _deposer(client_anonyme, jeton, JPEG, nom="photo.jpg")

        assert reponse.status_code == 429
        assert reponse.json()["code"] == "trop_de_pieces"

    def test_panne_storage_apres_le_retrait_rend_204(
        self, client_anonyme: TestClient, session: SessionSql, stockage_complet,
        monkeypatch, caplog,
    ) -> None:
        """La ligne est partie et commitée : la panne du bucket se journalise
        (objet à balayer), le client n'a rien à refaire."""
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece_id = _id_recue(client_anonyme, jeton)

        def panne(chemin):
            raise RuntimeError("Storage en maintenance")

        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.supprimer_piece", panne
        )

        reponse = client_anonyme.delete(f"/api/v1/depot/{jeton}/pieces/{piece_id}")

        assert reponse.status_code == 204
        session.expire_all()
        assert session.get(PieceDossier, uuid.UUID(piece_id)) is None
        assert "objet Storage resté en place" in caplog.text




class TestPieceHorsDemande:
    """Une pièce reconnue comme n'étant AUCUNE des pièces demandées se
    signale au client sur sa ligne (`hors_demande`), pour qu'il la retire
    s'il s'est trompé de fichier. Prudence : seule une lecture SÛRE parle."""

    def _reconnue(
        self, session, piece_id: str, type_lu: str, certitude="sure", type_declare=None,
    ):
        piece = session.get(PieceDossier, uuid.UUID(piece_id))
        piece.lecture_json = {
            "source": "texte", "type_lu": type_lu, "certitude": certitude,
        } | ({"type_declare": type_declare} if type_declare else {})
        piece.type_piece = type_lu
        session.flush()

    def _hors_demande(self, client, jeton) -> str | None:
        return client.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"][0][
            "hors_demande"
        ]

    def test_le_type_choisi_par_le_client_n_est_jamais_une_erreur(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        self._reconnue(
            session, _id_recue(client_anonyme, jeton), "kbis", type_declare="kbis"
        )
        assert self._hors_demande(client_anonyme, jeton) is None

    def test_une_piece_du_parcours_de_vente_n_est_jamais_une_erreur(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """La liste attendue se recalcule ; un bulletin demandé en R0 ne
        devient pas une erreur après coup."""
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        self._reconnue(session, _id_recue(client_anonyme, jeton), "bulletin_salaire")
        assert self._hors_demande(client_anonyme, jeton) is None

    def test_une_lecture_probable_ne_dit_rien(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        self._reconnue(
            session, _id_recue(client_anonyme, jeton), "kbis", certitude="probable"
        )
        assert self._hors_demande(client_anonyme, jeton) is None

    def test_une_lecture_sans_certitude_ne_dit_rien(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        """Clé absente : silence."""
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece = session.get(PieceDossier, uuid.UUID(_id_recue(client_anonyme, jeton)))
        piece.lecture_json = {"source": "texte", "type_lu": "kbis"}
        session.flush()
        assert self._hors_demande(client_anonyme, jeton) is None

    def test_une_piece_reconnue_hors_demande_se_signale(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        piece_id = _id_recue(client_anonyme, jeton)
        self._reconnue(session, piece_id, "kbis")

        recue = client_anonyme.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"][0]

        assert recue["id"] == piece_id
        assert recue["hors_demande"] == "Extrait Kbis / RCS"

    def test_une_piece_demandee_ne_se_signale_pas(
        self, client_anonyme: TestClient, session: SessionSql, stockage
    ) -> None:
        _, _, jeton = _lien(session)
        assert _deposer(client_anonyme, jeton).status_code == 201
        self._reconnue(session, _id_recue(client_anonyme, jeton), "rib")

        recue = client_anonyme.get(f"/api/v1/depot/{jeton}").json()["pieces_recues"][0]

        assert recue["hors_demande"] is None
