"""Injection de formule CSV dans l'export du journal.

Une note du journal est saisie par le conseiller et n'est pas bornée en tête :
une note « =HYPERLINK(...) » s'exécuterait à l'ouverture du fichier dans
Excel. L'export neutralise une cellule qui commence par `= + - @`
(`routers/journal.cellule_csv`).
"""

import csv
import io

from sqlalchemy.orm import Session as SessionSql
from starlette.testclient import TestClient

from app.models.activite import Interaction
from tests.factories import make_personne


def test_l_export_du_journal_neutralise_une_formule(
    session: SessionSql, client: TestClient
) -> None:
    """Une note qui commence par un signe de formule sort préfixée d'une
    apostrophe : Excel l'affiche en texte, ne l'exécute pas."""
    charge = "=cmd|'/c calc'!a0"
    personne = make_personne(session)
    session.add(Interaction(personne_id=personne.id, texte=charge))
    session.flush()

    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal/export")
    assert reponse.status_code == 200, reponse.text

    corps = reponse.text.lstrip("﻿")
    lignes = list(csv.reader(io.StringIO(corps), delimiter=";"))
    cellules = [c for ligne in lignes for c in ligne if "cmd" in c]
    assert cellules, lignes
    assert all(c.startswith("'=") for c in cellules), cellules
