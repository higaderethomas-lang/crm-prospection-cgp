"""`Content-Disposition: attachment` sur le téléchargement public d'une pièce
(`services/securite_fichiers.py`).

Sans cela : `f'inline; filename="{piece.nom_fichier}"'`, non échappé. `nom_fichier`
vient d'un dépôt CLIENT non authentifié (`routers/depot.py::deposer_piece`) :
un octet de contrôle (CRLF) dans le nom casserait la construction de
l'en-tête (500 par pièce), et un nom accepté tel quel aurait pu injecter un
en-tête HTTP. `entete_disposition` échappe (RFC 6266) et pose systématiquement
`attachment`, jamais `inline`.

La pièce est posée directement en base (pas par upload) : un nom de fichier
avec CRLF ne survit pas forcément à l'encodage multipart du client de test,
et ce n'est de toute façon pas ce que ce test verrouille - seul le rendu de
l'en-tête au téléchargement est en jeu ici.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot
from tests.factories import make_personne

CONTENU = b"%PDF-1.4 une piece deposee par le client"


def _piece_au_dossier(
    session: SessionSql, personne_id: uuid.UUID, nom_fichier: str
) -> PieceDossier:
    piece = PieceDossier(
        id=uuid.uuid4(),
        personne_id=personne_id,
        type="autre",
        nom_fichier=nom_fichier,
        chemin_stockage="pieces/peu-importe.pdf",
        taille_octets=len(CONTENU),
        mime="application/pdf",
        televerse_par=None,
        deposee_par_client=True,
    )
    session.add(piece)
    session.flush()
    return piece


def test_piece_servie_en_attachment_nom_avec_octet_de_controle(
    client_anonyme: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un nom de fichier avec CRLF ne casse plus la réponse (avant : 500) et
    ne sort jamais en `inline` : le client ne doit lire le fichier client que
    depuis son propre navigateur, jamais dans la session du CGP."""
    personne = make_personne(session)
    _, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    piece = _piece_au_dossier(session, personne.id, "releve\r\nX-Injecte: oui.pdf")
    session.commit()
    monkeypatch.setattr("app.routers.depot.stockage_documents.lire_piece", lambda chemin: CONTENU)

    reponse = client_anonyme.get(f"/api/v1/depot/{jeton}/documents/piece/{piece.id}")

    assert reponse.status_code == 200
    entete = reponse.headers["content-disposition"]
    assert entete.startswith("attachment;")
    assert "inline" not in entete
    # Le CR et le LF sont retirés du nom (`nom_de_piece_sur`), et `quote()`
    # encoderait ce qui resterait : aucun
    # octet de contrôle ne survit dans l'en-tête posé sur le fil.
    assert "\r" not in entete and "\n" not in entete
    assert "%0D" not in entete and "%0A" not in entete
    assert "releveX-Injecte" in entete


def test_piece_servie_sans_composant_de_chemin(
    client_anonyme: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un nom à composants de chemin ne ressort que par son DERNIER segment.

    Mesuré : `../../../etc/passwd.pdf` sortirait tel quel, `quote()` laissant
    passer le `/` (il est dans son `safe` par défaut). Le stockage, lui, est
    sain (`pieces/{uuid}{ext}`, le nom client n'y entre jamais) : c'est le
    navigateur du conseiller qu'on ne veut pas voir écrire hors de son
    dossier de téléchargement."""
    personne = make_personne(session)
    _, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    piece = _piece_au_dossier(session, personne.id, "../../../etc/passwd.pdf")
    session.commit()
    monkeypatch.setattr("app.routers.depot.stockage_documents.lire_piece", lambda chemin: CONTENU)

    reponse = client_anonyme.get(f"/api/v1/depot/{jeton}/documents/piece/{piece.id}")

    assert reponse.status_code == 200
    entete = reponse.headers["content-disposition"]
    assert entete == 'attachment; filename="passwd.pdf"'
    assert ".." not in entete and "/" not in entete


def test_piece_servie_en_attachment_nom_accentue(
    client_anonyme: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Un nom courant (accents) ne casse pas non plus l'en-tête, et reste
    `attachment` : ce n'est pas seulement le cas pathologique qui est couvert."""
    personne = make_personne(session)
    _, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    piece = _piece_au_dossier(session, personne.id, "avis d'imposition été.pdf")
    session.commit()
    monkeypatch.setattr("app.routers.depot.stockage_documents.lire_piece", lambda chemin: CONTENU)

    reponse = client_anonyme.get(f"/api/v1/depot/{jeton}/documents/piece/{piece.id}")

    assert reponse.status_code == 200
    entete = reponse.headers["content-disposition"]
    assert entete.startswith("attachment;")
