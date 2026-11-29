"""Une valeur longue d'un tableau de paires se replie à gauche.

La valeur d'une paire est ferrée à droite ; une valeur qui passe sur
plusieurs lignes le serait aussi, ligne par ligne - une longue raison
sociale sortirait sur trois lignes au bord gauche déchiqueté, un drapeau
collé au bord de la feuille. Elle se replie à gauche, en un seul pavé ;
une valeur qui tient sur une ligne reste au bord droit, comme les montants
voisins.

Mesuré sur un vrai PDF (Chromium, comme tous les documents) : la règle est
une question de géométrie, et le HTML seul ne la prouve pas.
"""
import io

import pdfplumber

from app.services.rapports import blocs, charte
from app.services.reglementaire import rendre_pdf

valeur_longue = (
    "BNP Paribas Asset Management Luxembourg S.A. société de gestion"
    " de portefeuille agréée par la commission de surveillance"
)


def _mots() -> list[dict]:
    html = (
        charte.feuille()
        + "<div style='width:90mm'>"
        + blocs.paires([("Société de gestion", valeur_longue), ("Devise", "EUR")])
        + "</div>"
    )
    with pdfplumber.open(io.BytesIO(rendre_pdf(html))) as document:
        return document.pages[0].extract_words()


def test_une_valeur_longue_se_replie_a_gauche_et_une_courte_reste_a_droite():
    mots = _mots()
    a_valeur = {m for m in valeur_longue.split()}
    debut_valeur = min(m["x0"] for m in mots if m["text"] == "BNP")
    lignes: dict[int, list[dict]] = {}
    for mot in mots:
        if mot["text"] in a_valeur and mot["x0"] >= debut_valeur - 0.5:
            lignes.setdefault(round(mot["top"]), []).append(mot)
    assert len(lignes) >= 2, "la valeur doit tenir sur plusieurs lignes"

    debuts = [min(m["x0"] for m in ligne) for ligne in lignes.values()]
    fins = [max(m["x1"] for m in ligne) for ligne in lignes.values()]
    # Un seul bord gauche : chaque ligne de la valeur commence au même x.
    assert max(debuts) - min(debuts) < 0.5, debuts
    # La valeur courte reste ferrée à droite, au bord de la plus longue ligne.
    eur = next(m for m in mots if m["text"] == "EUR")
    assert eur["x1"] >= max(fins) - 0.5, (eur["x1"], fins)
