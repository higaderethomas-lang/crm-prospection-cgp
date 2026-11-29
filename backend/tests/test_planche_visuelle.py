"""Planche de rendu : tous les documents produits, en HTML, pour l'oeil.

Outil de relecture visuelle, pas un test de non-régression - ce que la charte
garantit vraiment est tenu par `test_charte_documents.py`, qui tourne toujours.
Celui-ci ne s'exécute que sur demande :

    PLANCHE=/chemin/de/sortie pytest tests/test_planche_visuelle.py -s

Il écrit un HTML par document, avec le cas nourri de
`documents_de_reference.py`. Les ouvrir dans un navigateur en média
d'impression donne exactement ce que le PDF rendra.

`PLANCHE_PDF=1` en plus imprime chaque document par le même atelier Chromium
que la production (`services/reglementaire.rendre_pdf`). C'est plus lent -
compter une seconde par document - mais c'est la seule sortie qui montre les
coupes de feuille telles que le client les recevra : un aperçu HTML ouvert au
navigateur ne pagine pas comme l'impression.
"""

import os
import pathlib

import pytest
from sqlalchemy.orm import Session as SessionSql

from tests import documents_de_reference as reference

_dossier_planche = os.environ.get("PLANCHE")
_avec_pdf = os.environ.get("PLANCHE_PDF") == "1"

pytestmark = pytest.mark.skipif(not _dossier_planche, reason="planche visuelle sur demande")


def _ecrire(nom: str, html: str) -> None:
    dossier = pathlib.Path(_dossier_planche)
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / f"{nom}.html").write_text(html, encoding="utf-8")
    if _avec_pdf:
        from app.services.reglementaire import rendre_pdf

        (dossier / f"{nom}.pdf").write_bytes(rendre_pdf(html))
    print(f"[planche] {nom} : {html.count(chr(60) + 'article')} feuille(s)")


@pytest.mark.parametrize("nom", sorted(reference.SUR_SESSION))
def test_planche_sur_session(session: SessionSql, nom: str) -> None:
    _ecrire(nom, reference.SUR_SESSION[nom](session))


@pytest.mark.parametrize("nom", sorted(reference.SUR_UTILISATEUR))
def test_planche_sur_utilisateur(
    session: SessionSql, utilisateur_dev, nom: str
) -> None:
    _ecrire(nom, reference.SUR_UTILISATEUR[nom](session, utilisateur_dev))


@pytest.mark.parametrize("nom", sorted(reference.SANS_CONTEXTE))
def test_planche_sans_contexte(nom: str) -> None:
    _ecrire(nom, reference.SANS_CONTEXTE[nom]())
