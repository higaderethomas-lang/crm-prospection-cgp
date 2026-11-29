"""L'âge de départ envisagé et la pension de retraite estimée (d'après Info
Retraite) se saisissent ensemble dans l'étiquette Revenus, une ligne par
personne. Le bilan imprimé les suit : ils sont dans la section des revenus,
pas dans le bloc d'état civil, une valeur par personne, le conjoint d'un
foyer lu sur SA fiche (une personne = une ligne). Vide, rien ne s'imprime.

Roster fictif fermé : Bruno GUILLOT et Denis DOUCET.
"""

from datetime import timedelta

from sqlalchemy.orm import Session as SessionSql

from app.services.rapports import bilan, donnees_bilan
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne


def _bloc(**personne: str) -> str:
    return bilan._bloc_membre({"nom": "GUILLOT", "prenom": "Bruno", **personne}, "Déclarant")


def _html(section: bilan.Section | None) -> str:
    """Le HTML de la section, espaces insécables des montants rendus simples."""
    assert section is not None
    html = "".join(bloc.html for bloc in section.blocs)
    return html.replace(" ", " ").replace("\xa0", " ")


def test_l_etat_civil_n_imprime_plus_ni_depart_ni_pension() -> None:
    html = _bloc(ageDepartRetraite="64", pensionRetraiteEstimee="28000")
    assert "Départ à la retraite" not in html
    assert "Pension de retraite" not in html


def _seul(session: SessionSql, **personne1: str):
    bruno = make_personne(session, nom="Guillot", prenom="Bruno")
    make_fiche_patrimoniale(session, bruno, {
        "personne1": {"civilite": "M.", "nom": "Guillot", "prenom": "Bruno", **personne1},
    })
    return bruno


def test_les_revenus_impriment_depart_et_pension(session: SessionSql, utilisateur_dev) -> None:
    bruno = _seul(session, ageDepartRetraite="64", pensionRetraiteEstimee="28 000")
    donnees = donnees_bilan.rassembler(session, utilisateur_dev, bruno)
    flux = _html(bilan._section_flux(donnees))
    assert "Retraite envisagée" in flux
    assert "départ à 64 ans" in flux
    # Stockée par an, imprimée par mois (28 000 / 12).
    assert "pension estimée 2 333 € par mois" in flux
    etat_civil = _html(bilan._section_etat_civil(donnees))
    assert "64 ans" not in etat_civil
    assert "28 000" not in etat_civil


def test_l_age_seul_s_imprime_sans_pension(session: SessionSql, utilisateur_dev) -> None:
    bruno = _seul(session, ageDepartRetraite="64")
    flux = _html(bilan._section_flux(donnees_bilan.rassembler(session, utilisateur_dev, bruno)))
    assert "départ à 64 ans" in flux
    assert "par an" not in flux and "par mois" not in flux


def test_sans_age_ni_pension_rien_ne_s_imprime(session: SessionSql, utilisateur_dev) -> None:
    bruno = _seul(session)
    flux = bilan._section_flux(donnees_bilan.rassembler(session, utilisateur_dev, bruno))
    assert flux is None or "Retraite envisagée" not in _html(flux)


def _foyer(session: SessionSql):
    """Bruno porte le bilan ; Denis a SA fiche. Le bloc `personne2` de
    Bruno garde une copie d'avant (63 ans, 20 000 €) : elle ne compte pas."""
    bruno = make_personne(session, nom="Guillot", prenom="Bruno")
    denis = make_personne(session, nom="Doucet", prenom="Denis")
    # Le porteur est le plus ancien (`created_at`, puis `id`) : créés dans la
    # même transaction, les deux ont le même `created_at` et l'`id` (uuid4)
    # tirerait le porteur au hasard (test instable).
    bruno.created_at = denis.created_at - timedelta(days=1)
    make_foyer(session, bruno, denis)
    make_fiche_patrimoniale(session, bruno, {
        "personne1": {"civilite": "M.", "nom": "Guillot", "prenom": "Bruno",
                      "ageDepartRetraite": "64", "pensionRetraiteEstimee": "28 000"},
        "personne2": {"civilite": "M.", "nom": "Doucet", "prenom": "Denis",
                      "ageDepartRetraite": "63", "pensionRetraiteEstimee": "20 000"},
    })
    make_fiche_patrimoniale(session, denis, {
        "personne1": {"civilite": "M.", "nom": "Doucet", "prenom": "Denis",
                      "ageDepartRetraite": "62", "pensionRetraiteEstimee": "31 000"},
    })
    return bruno, denis


def test_en_foyer_chacun_depuis_sa_fiche(session: SessionSql, utilisateur_dev) -> None:
    bruno, denis = _foyer(session)
    for porte in (bruno, denis):
        donnees = donnees_bilan.rassembler(session, utilisateur_dev, porte)
        flux = _html(bilan._section_flux(donnees))
        assert "départ à 64 ans" in flux and "2 333 € par mois" in flux
        assert "départ à 62 ans" in flux and "2 583 € par mois" in flux
        assert "63 ans" not in flux and "20 000" not in flux
        # Le bilan retraite lit le même âge, sur la fiche du conjoint.
        droits = donnees.retraite["par_titulaire"]["personne2"]["droits"]
        assert droits["age_depart_souhaite"] == "62"
