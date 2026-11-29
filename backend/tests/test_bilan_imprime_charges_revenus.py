"""Charges et revenus, côté bilan imprimé.

« Charges annuelles du foyer » en trois lignes, Charges récurrentes
(taxe foncière comprise), Emprunts (mensualités x 12), Fiscalité, qui somment
le total. Le foyer de démo, refait à la main :
- récurrentes : 1 000 de taxe foncière + 2 400 de pension versée + 6 000
  d'emploi à domicile + 1 200 de prévoyance = 10 600 € ;
- emprunts : 2 600 €/mois x 12 = 31 200 € ; fiscalité : 5 657 € ;
- total : 47 457 €.
La pension, stockée en €/an, s'imprime en €/mois.
La colonne des revenus dit « Net imposable ».
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from tests.test_rapport_bilan import _paire, _rendre

CORPUS = Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json"


def _foyer_de_demo() -> dict:
    cas = json.loads(CORPUS.read_text(encoding="utf-8"))["bilan_ecran_imprime"]["cas"]
    return next(c for c in cas if c["nom"].startswith("Le foyer de démo refait à la main"))["fiche"]


def _nombre(texte: str) -> int:
    return int("".join(c for c in texte if c.isdigit()))


def test_les_trois_lignes_du_foyer_de_demo_somment_le_total(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, _foyer_de_demo())
    recurrentes = _nombre(_paire(html, "Charges récurrentes"))
    emprunts = _nombre(_paire(html, "Emprunts"))
    fiscalite = _nombre(_paire(html, "Fiscalité"))
    total = _nombre(_paire(html, "Total"))
    assert (recurrentes, emprunts, fiscalite, total) == (10600, 31200, 5657, 47457)
    assert recurrentes + emprunts + fiscalite == total
    assert "Charges immobilières" not in html
    # Plus de précision entre parenthèses.
    assert "(loyer, taxe foncière" not in html and "(mensualités sur 12 mois)" not in html


def test_la_pension_s_imprime_par_mois(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = {
        **_foyer_de_demo(),
        "personne1": {"prenom": "Karine", "nom": "Ferrand", "pensionRetraiteEstimee": "24000"},
    }
    html = _rendre(session, utilisateur_dev, donnees)
    texte = html.replace(" ", " ").replace("\xa0", " ")
    assert "pension estimée 2 000 € par mois" in texte
    assert "par an" not in texte.split("Retraite envisagée")[1].split("</table>")[0]


def test_la_colonne_des_revenus_dit_net_imposable(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, _foyer_de_demo())
    assert "Net imposable</th>" in html
    assert "Net avant impôt" not in html
