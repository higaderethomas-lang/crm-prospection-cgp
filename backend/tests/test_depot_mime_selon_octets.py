"""Le type stocké et servi est celui des OCTETS, pas celui que le client
annonce.

Sans ce contrôle, sur la porte du conseiller : un vrai PDF
renommé `pdf_renomme.jpg` par le navigateur se stockait `mime:
image/jpeg`, et `GET /pieces/{id}/contenu` servait ensuite
`Content-Type: image/jpeg` sur un flux commençant par `%PDF-1.4` ; le cas
inverse (PNG nommé `.pdf`, servi `application/pdf`) se mesurait aussi. Le
nom du fichier et le content-type de la part viennent tous les deux du
client : leur concordance ne dit rien du contenu.

Le portail PUBLIC tranchait déjà sur les octets (`detecter_type`),
mais en REFUSANT. Le contrôle commun s'aligne sur la même table de
signatures et corrige au lieu de refuser : derrière une session, un
conseiller dont le fichier est mal nommé ne doit pas être bloqué, c'est le
type annoncé qui est faux.
"""

import io
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services import depot_fichier
from tests.factories import make_personne
from tests.test_pieces_dossier import _mock_stockage_pieces

PDF = b"%PDF-1.4 vrai document"
PNG = b"\x89PNG\r\n\x1a\n vraie image"


def _televerser(
    client: TestClient, personne_id: uuid.UUID, nom: str, contenu: bytes, mime: str
) -> dict:
    reponse = client.post(
        f"/api/v1/personnes/{personne_id}/pieces",
        data={"type": "piece_identite"},
        files={"fichier": (nom, contenu, mime)},
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def test_un_pdf_renomme_en_jpg_ne_se_sert_pas_en_image(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le cas mesuré : le fichier est accepté (il est légitime), mais ce
    qui est stocké et servi dit `application/pdf`, comme ses octets."""
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    corps = _televerser(
        client, personne.id, "pdf_renomme.jpg", PDF, "image/jpeg"
    )
    assert corps["mime"] == "application/pdf"

    # Et à la relecture, l'en-tête HTTP dit la même chose que les octets.
    contenu = client.get(f"/api/v1/pieces/{corps['id']}/contenu")
    assert contenu.status_code == 200
    assert contenu.content.startswith(b"%PDF-")
    assert contenu.headers["content-type"] == "application/pdf"

    # La clé Storage suit le contenu, pas le nom : l'objet déposé ne
    # traîne pas une extension qui ment à qui inspecte le bucket.
    assert list(stockage) == [f"pieces/{corps['id']}.pdf"]


def test_une_image_renommee_en_pdf_ne_se_sert_pas_en_pdf(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le cas inverse, mesuré lui aussi : PNG annoncé `application/pdf`."""
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    corps = _televerser(
        client, personne.id, "image_renommee.pdf", PNG, "application/pdf"
    )
    assert corps["mime"] == "image/png"

    contenu = client.get(f"/api/v1/pieces/{corps['id']}/contenu")
    assert contenu.headers["content-type"] == "image/png"
    assert list(stockage) == [f"pieces/{corps['id']}.png"]


def test_un_contenu_non_reconnu_se_refuse_comme_au_portail(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un fichier texte renommé `faux.pdf` entrait au dossier comme pièce PDF, sans un mot, quand le portail
    refusait le même fichier au client. Il se refuse désormais ici aussi, et
    le refus garde `details.mime` : c'est par lui que l'écran du dossier
    reconnaît un refus de type."""
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre"},
        files={"fichier": ("faux.pdf", b"contenu sans signature", "application/pdf")},
    )
    assert reponse.status_code == 422, reponse.text
    erreur = reponse.json()["erreur"]
    assert "PDF" in erreur["message"]
    assert erreur["details"] == {"mime": "application/pdf"}
    assert stockage == {}


def test_un_fichier_vide_se_refuse_sans_cle_technique(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "autre"},
        files={"fichier": ("vide.pdf", b"", "application/pdf")},
    )
    assert reponse.status_code == 422
    assert not reponse.json()["erreur"].get("details")


def test_la_correction_est_dans_le_controle_commun(
    session: SessionSql,
) -> None:
    """Donc l'attestation de RC pro du cabinet en hérite sans une ligne de
    plus : les deux portes de dépôt passent par `controler_et_lire`, et il
    n'existe qu'un seul jeu de règles."""

    class _Fichier:
        """Double minimal d'`UploadFile` : les seuls attributs lus par le
        contrôle commun."""

        def __init__(self, filename: str, content_type: str, contenu: bytes) -> None:
            self.filename = filename
            self.content_type = content_type
            self.size = len(contenu)
            self.file = io.BytesIO(contenu)

    contenu, mime, extension = depot_fichier.controler_et_lire(
        _Fichier("attestation.jpeg", "image/jpeg", PDF)  # type: ignore[arg-type]
    )
    assert contenu == PDF
    assert (mime, extension) == ("application/pdf", ".pdf")
