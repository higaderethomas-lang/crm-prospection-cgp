"""Pièces justificatives du dossier client : téléversement, lecture,
liste, retrait."""

import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.organisation import Utilisateur
from app.models.reglementaire import PieceDossier
from app.routers.fiche_personne import televerser_piece
from app.services.depot_fichier import TAILLE_MAX_OCTETS as TAILLE_MAX_PIECE_OCTETS
from tests.factories import make_cabinet, make_personne


def _mock_stockage_pieces(monkeypatch) -> dict:
    """Remplace `stockage_documents.enregistrer_piece`/`lire_piece` par un
    stockage en mémoire, même patron que `_mock_stockage_documents` dans
    `test_reglementaire.py` : ces tests exercent le routeur, pas le détail du
    stockage Storage lui-même."""
    stockage: dict[str, bytes] = {}

    def faux_enregistrer(
        piece_id: uuid.UUID, contenu: bytes, mime: str, extension: str
    ) -> None:
        stockage[f"pieces/{piece_id}{extension}"] = contenu

    def faux_lire(chemin: str) -> bytes | None:
        return stockage.get(chemin)

    monkeypatch.setattr(
        "app.routers.fiche_personne.stockage_documents.enregistrer_piece", faux_enregistrer
    )
    monkeypatch.setattr(
        "app.routers.fiche_personne.stockage_documents.lire_piece", faux_lire
    )
    return stockage


def _compter_pieces(session: SessionSql, personne_id: uuid.UUID) -> int:
    return session.execute(
        sa.select(sa.func.count())
        .select_from(PieceDossier)
        .where(PieceDossier.personne_id == personne_id)
    ).scalar_one()


def test_televerser_puis_relister(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "piece_identite"},
        files={"fichier": ("cni.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    )
    assert reponse.status_code == 201
    cree = reponse.json()
    assert cree["type"] == "piece_identite"
    assert cree["nom_fichier"] == "cni.pdf"
    assert cree["taille_octets"] == len(b"%PDF-1.4 contenu")
    assert cree["mime"] == "application/pdf"
    assert cree["televerse_par_nom"] == "Compte DÉVELOPPEMENT"

    liste = client.get(f"/api/v1/personnes/{personne.id}/pieces")
    assert liste.status_code == 200
    elements = liste.json()["elements"]
    assert len(elements) == 1
    assert elements[0]["id"] == cree["id"]
    assert elements[0]["nom_fichier"] == "cni.pdf"
    assert elements[0]["taille_octets"] == len(b"%PDF-1.4 contenu")
    assert elements[0]["type"] == "piece_identite"


def test_lire_contenu_rend_exactement_les_octets_envoyes(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    contenu_attendu = b"%PDF-1.4 un vrai contenu de test"
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "rib"},
        files={"fichier": ("rib.pdf", contenu_attendu, "application/pdf")},
    ).json()

    reponse = client.get(f"/api/v1/pieces/{cree['id']}/contenu")
    assert reponse.status_code == 200
    assert reponse.content == contenu_attendu
    assert reponse.headers["content-type"] == "application/pdf"


def test_televerser_type_hors_enum_422(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "type_inconnu"},
        files={"fichier": ("cni.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    assert _compter_pieces(session, personne.id) == 0


@pytest.mark.parametrize(
    ("nom_fichier", "mime"),
    [("notes.txt", "text/plain"), ("archive.zip", "application/zip")],
)
def test_televerser_mime_hors_liste_422_sans_ligne_creee(
    client: TestClient,
    session: SessionSql,
    monkeypatch,
    nom_fichier: str,
    mime: str,
) -> None:
    """MIME et taille sont validés avant tout appel Storage : le contrôle
    n'est pas seulement 422, il ne doit laisser aucune ligne en base."""
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre"},
        files={"fichier": (nom_fichier, b"contenu quelconque", mime)},
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    assert _compter_pieces(session, personne.id) == 0
    # Le refus a lieu avant tout appel Storage : rien n'est parti à l'upload.
    assert stockage == {}


@pytest.mark.parametrize(
    "content_type",
    [
        "application/pdf; charset=binary",
        "application/pdf;charset=binary",
        "APPLICATION/PDF",
        " application/pdf ",
    ],
)
def test_televerser_content_type_avec_parametres_ou_casse_accepte(
    client: TestClient, session: SessionSql, monkeypatch, content_type: str
) -> None:
    """`UploadFile.content_type` rend l'en-tête de la part tel quel, paramètres
    compris : un webview mobile ou un client non navigateur envoie
    `application/pdf; charset=binary` pour un PDF parfaitement valide.
    Comparer cette chaîne brute à la liste blanche le refusait en 422. Le MIME rendu et stocké est le MIME normalisé : ce
    qui a été validé est ce qui est conservé, jamais la chaîne du client."""
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "piece_identite"},
        files={"fichier": ("cni.pdf", b"%PDF-1.4 contenu", content_type)},
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["mime"] == "application/pdf"
    session.expire_all()
    ligne = session.get(PieceDossier, uuid.UUID(reponse.json()["id"]))
    assert ligne is not None
    assert ligne.mime == "application/pdf"


def test_televerser_fichier_trop_volumineux_422_sans_ligne_creee(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    contenu_11_mo = b"x" * (11 * 1024 * 1024)
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre"},
        files={"fichier": ("gros.pdf", contenu_11_mo, "application/pdf")},
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    assert _compter_pieces(session, personne.id) == 0
    assert stockage == {}


def test_retirer_piece_disparait_de_la_liste_mais_reste_en_base(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "avis_imposition"},
        files={"fichier": ("avis.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    ).json()

    suppression = client.delete(f"/api/v1/pieces/{cree['id']}")
    assert suppression.status_code == 204

    liste = client.get(f"/api/v1/personnes/{personne.id}/pieces").json()
    assert liste["elements"] == []

    session.expire_all()
    ligne = session.get(PieceDossier, uuid.UUID(cree["id"]))
    assert ligne is not None
    assert ligne.supprime_le is not None

    # Idempotent : rejouer le DELETE rend 404, jamais 500.
    rejeu = client.delete(f"/api/v1/pieces/{cree['id']}")
    assert rejeu.status_code == 404


def test_lire_contenu_piece_supprimee_404(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "rib"},
        files={"fichier": ("rib.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    ).json()
    client.delete(f"/api/v1/pieces/{cree['id']}")

    reponse = client.get(f"/api/v1/pieces/{cree['id']}/contenu")
    assert reponse.status_code == 404


def test_pieces_hors_perimetre_404_sur_les_quatre_endpoints(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    autre = make_cabinet(session)
    personne = make_personne(session, statut="client", cabinet_id=autre.id)
    piece = PieceDossier(
        personne_id=personne.id,
        type="rib",
        nom_fichier="rib.pdf",
        chemin_stockage="pieces/hors-perimetre.pdf",
        taille_octets=10,
        mime="application/pdf",
    )
    session.add(piece)
    session.flush()
    avant = _compter_pieces(session, personne.id)

    reponse_creation = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "rib"},
        files={"fichier": ("rib.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    )
    assert reponse_creation.status_code == 404
    assert reponse_creation.json()["erreur"]["code"] == "introuvable"

    reponse_liste = client.get(f"/api/v1/personnes/{personne.id}/pieces")
    assert reponse_liste.status_code == 404

    reponse_contenu = client.get(f"/api/v1/pieces/{piece.id}/contenu")
    assert reponse_contenu.status_code == 404

    reponse_suppression = client.delete(f"/api/v1/pieces/{piece.id}")
    assert reponse_suppression.status_code == 404

    session.expire_all()
    apres = _compter_pieces(session, personne.id)
    assert apres == avant
    ligne = session.get(PieceDossier, piece.id)
    assert ligne.supprime_le is None


def test_panne_storage_sort_en_503(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Une panne du stockage disque (disque plein, droits) n'est pas un bug
    de l'API : 503, et aucune ligne ne naît."""
    personne = make_personne(session, statut="client")

    def televerser_en_panne(*_args, **_kwargs):
        raise OSError("disque plein")

    monkeypatch.setattr(
        "app.services.stockage_documents.stockage_fichiers.televerser", televerser_en_panne
    )
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "rib"},
        files={"fichier": ("rib.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    )
    assert reponse.status_code == 503
    assert reponse.json()["erreur"]["code"] == "stockage_indisponible"
    assert _compter_pieces(session, personne.id) == 0


def test_liste_ordre_total_meme_horodatage(
    client: TestClient, session: SessionSql
) -> None:
    """Deux pièces téléversées dans la même transaction partagent
    `televerse_le` (défaut `now()` = `transaction_timestamp()`) : le
    départage se fait sur `id` décroissant, sinon l'ordre devient celui du
    plan Postgres."""
    personne = make_personne(session, statut="client")
    meme_instant = sa.func.now()
    identifiants = sorted(uuid.uuid4() for _ in range(2))
    for identifiant in identifiants:
        session.add(
            PieceDossier(
                id=identifiant,
                personne_id=personne.id,
                type="autre",
                nom_fichier="piece.pdf",
                chemin_stockage=f"pieces/{identifiant}.pdf",
                taille_octets=10,
                mime="application/pdf",
                televerse_le=meme_instant,
            )
        )
    session.flush()

    elements = client.get(f"/api/v1/personnes/{personne.id}/pieces").json()["elements"]
    assert [e["id"] for e in elements] == [str(i) for i in reversed(identifiants)]


class _FauxFichierGeant:
    """Simule un fichier bien plus gros que le plafond, sans jamais
    l'allouer : la preuve porte sur la borne passee a `read()`, pas sur le
    fait qu'un vrai fichier de plusieurs Go tiendrait en RAM de test. Un
    `read()` sans borne (ou negatif, meme convention que `io`/`SpooledTemporaryFile` :
    lire tout) declenche l'assertion plutot que de rendre un contenu -
    exactement le comportement qui chargeait 2 Go en RAM avant correction."""

    def __init__(self) -> None:
        self.appels: list[int] = []

    def read(self, taille: int = -1) -> bytes:
        self.appels.append(taille)
        assert taille is not None and taille >= 0, (
            "read() appele sans borne : la RAM du process n'est plus protegee "
            "contre un fichier declarant un `size` absent ou mensonger."
        )
        return b"x" * taille


class _FauxUploadFile:
    """Double minimal d'`UploadFile` : seuls les attributs lus par
    `televerser_piece` (`filename`, `content_type`, `size`, `file`)."""

    def __init__(
        self, filename: str, content_type: str, size: int | None, file: object
    ) -> None:
        self.filename = filename
        self.content_type = content_type
        self.size = size
        self.file = file


def test_televerser_lecture_bornee_meme_si_size_absent_ou_menteur(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """`fichier.size` peut etre absent (`None`)
    ou ne pas refleter la realite. Meme dans ce cas, `televerser_piece` ne
    doit jamais lire le fichier sans borne - c'est ce qui faisait tenir 2 Go
    en RAM avant correction, jusqu'a l'OOM. Appel direct de la fonction du
    routeur (hors TestClient) : c'est le seul moyen d'observer precisement
    l'argument passe a `read()`, un test HTTP ne peut pas l'espionner."""
    personne = make_personne(session, statut="client")
    fichier_geant = _FauxFichierGeant()
    faux = _FauxUploadFile("gros.pdf", "application/pdf", None, fichier_geant)

    with pytest.raises(ErreurApi) as exc_info:
        # `type_piece=None` explicite : hors résolution FastAPI, le défaut
        # serait l'objet Form(None), pas None.
        televerser_piece(
            personne.id,
            session,
            utilisateur_dev,
            "autre",
            faux,
            None,
        )  # type: ignore[arg-type]

    assert exc_info.value.http_status == 422
    assert exc_info.value.code == "champs_invalides"
    # Un seul appel a read(), explicitement borne au plafond + 1 : jamais un
    # read() par defaut qui aurait charge un fichier de plusieurs Go.
    assert fichier_geant.appels == [TAILLE_MAX_PIECE_OCTETS + 1]
    assert _compter_pieces(session, personne.id) == 0


def test_type_piece_du_referentiel_optionnel(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le CGP peut typer sa pièce au référentiel des pièces : une CNI typée par lui n'est plus redemandée au client par le
    portail. Sans type_piece, rien ne change (pièce non typée)."""
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "piece_identite", "type_piece": "piece_identite"},
        files={"fichier": ("cni.pdf", b"%PDF-1.4 contenu", "application/pdf")},
    )
    assert reponse.status_code == 201
    assert reponse.json()["type_piece"] == "piece_identite"
    assert reponse.json()["deposee_par_client"] is False

    liste = client.get(f"/api/v1/personnes/{personne.id}/pieces").json()
    assert liste["elements"][0]["type_piece"] == "piece_identite"
    assert liste["elements"][0]["deposee_par_client"] is False

    hors_referentiel = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre", "type_piece": "passeport_klingon"},
        files={"fichier": ("x.pdf", b"%PDF-1.4 x", "application/pdf")},
    )
    assert hors_referentiel.status_code == 422


def test_libelle_affiche_porte_le_nom_metier(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """La fiche lit « Justificatif de domicile », pas
    « attestation de domicileEDF.pdf ». Le fichier, lui, garde son nom."""
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre", "type_piece": "justificatif_domicile"},
        files={
            "fichier": (
                "attestation de domicileEDF.pdf",
                b"%PDF-1.4 contenu",
                "application/pdf",
            )
        },
    )
    assert reponse.status_code == 201
    assert reponse.json()["libelle_affiche"] == "Justificatif de domicile"
    # Le nom d'origine ne bouge pas : le client a envoyé CE fichier-là.
    assert reponse.json()["nom_fichier"] == "attestation de domicileEDF.pdf"

    liste = client.get(f"/api/v1/personnes/{personne.id}/pieces").json()
    assert liste["elements"][0]["libelle_affiche"] == "Justificatif de domicile"


def test_libelle_affiche_sans_type_fin_retombe_sur_l_enum_puis_le_fichier(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Les deux replis de la cascade du nom métier, sur le chemin CGP qui ne
    pose que l'enum grossier : « rib » est un id du référentiel, « autre » non."""
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    avec_enum = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "rib"},
        files={"fichier": ("scan01.pdf", b"%PDF-1.4 a", "application/pdf")},
    )
    assert avec_enum.json()["libelle_affiche"] == "RIB"

    sans_rien = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre"},
        files={"fichier": ("carte ID.pdf", b"%PDF-1.4 b", "application/pdf")},
    )
    assert sans_rien.json()["libelle_affiche"] == "carte ID.pdf"


class TestDepotDuConseiller:
    """Constaté en production : le type présélectionné était redemandé une
    fois les pièces déposées."""

    def test_le_type_choisi_au_depot_reste_sur_la_piece(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """Le défaut le plus visible : le conseiller choisissait
        « Avis d'imposition » et sa pièce s'affichait « Sans type ». Le
        front n'envoyait que l'enum grossier, et c'est le type FIN
        que la fiche affiche."""
        _mock_stockage_pieces(monkeypatch)
        personne = make_personne(session, statut="client")
        cree = client.post(
            f"/api/v1/personnes/{personne.id}/pieces",
            data={"type": "avis_imposition", "type_piece": "avis_imposition"},
            files={"fichier": ("avis.pdf", b"%PDF-1.4 contenu", "application/pdf")},
        ).json()
        assert cree["type_piece"] == "avis_imposition"
        assert cree["libelle_affiche"] == "Avis d'imposition"


def test_un_fichier_vide_se_refuse_aussi_cote_conseiller(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un fichier de 0 octet passait ici.

    La pièce d'identité comptait alors comme déposée sur du vide. Le portail,
    lui, refusait déjà (`fichier_vide`, 400) - mais dans son propre handler,
    à côté de l'appel au contrôle commun, alors que ce contrôle est présenté
    par ses deux appelants comme « celui de TOUTE porte de dépôt ». Il bornait
    la taille par le haut et jamais par le bas.

    La garde est descendue dans `depot_fichier.controler_et_lire`, donc les
    deux portes en héritent : le conseiller ne peut plus déposer ce que le
    client ne peut pas déposer.
    """
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "piece_identite"},
        files={"fichier": ("vide.pdf", b"", "application/pdf")},
    )
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["message"] == "Le fichier est vide."

    # Rien n'est entré au dossier.
    assert client.get(
        f"/api/v1/personnes/{personne.id}/pieces"
    ).json()["elements"] == []
