"""Le DER multistatuts : un cabinet CIF (seul ou avec l'agrément COA) voit son
statut, son association, la nature de son conseil et le médiateur de l'AMF ;
un cabinet COA seul garde un DER identique, au caractère près, à
l'instantané pris avant le statut CIF."""

from pathlib import Path

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import mentions
from tests.lisible import lisible
from tests.test_rapport_der import _cabinet, _rendre

REFERENCE = Path(__file__).parent / "fixtures" / "der_coa_reference.html"

CIF = {
    "agrement_cif": True,
    "association_cif": "cncef",
    "numero_adherent_cif": "CIF-4521",
    "conseil_cif_independant": False,
    "numero_cncef": "A-778",
    "mediateur_nom": "La Médiation de l'Assurance",
}


def test_der_coa_seul_inchange(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    """Instantané pris avant tout changement, pour la date et la fiche de
    `_rendre` : le rendu ne porte ni identifiant ni horodatage, il se
    compare tel quel."""
    html = _rendre(session, utilisateur_dev, agrement_cif=False)
    assert html == REFERENCE.read_text(encoding="utf-8")


def test_der_cif_coa(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=True, **CIF))
    assert "conseiller en investissements financiers" in texte
    assert (
        "CNCEF Patrimoine, association agréée par l'Autorité des marchés financiers"
        in texte
    )
    assert "CIF-4521" in texte
    assert "conseil non indépendant" in texte
    assert "Médiateur de l'AMF" in texte
    assert "17 place de la Bourse" in texte
    assert "courtier d'assurance" in texte
    assert "La Médiation de l'Assurance" in texte


def test_der_cif_seul(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=False, **CIF))
    assert "conseiller en investissements financiers" in texte
    assert "Médiateur de l'AMF" in texte
    assert "courtier d'assurance" not in texte
    assert "catégorie" not in texte.lower()
    assert "Médiation de l'Assurance" not in texte
    assert "Niveau de conseil" not in texte
    assert "surcommissions" not in texte


def test_der_cif_independant(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(
        session, utilisateur_dev, **{**CIF, "conseil_cif_independant": True}
    ))
    assert "conseil indépendant" in texte
    assert "conseil non indépendant" not in texte
    assert "rémunérations de tiers" in texte
    assert "reversées intégralement au client" in texte


def test_pied_de_page_cif(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    cabinet = _cabinet(session, **{**CIF, "agrement_coa": True})
    assert mentions.orias(mentions.depuis_cabinet(cabinet)).endswith(
        "en qualité de courtier d'assurance et de conseiller en investissements financiers"
    )
    cabinet = _cabinet(session, agrement_coa=False)
    assert mentions.orias(mentions.depuis_cabinet(cabinet)).endswith(
        "en qualité de conseiller en investissements financiers"
    )
    cabinet = _cabinet(session, agrement_cif=False, agrement_coa=True)
    assert mentions.orias(mentions.depuis_cabinet(cabinet)).endswith(
        "en qualité de courtier d'assurance"
    )


def test_la_charte_vaut_pour_les_der_cif(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Ni cadratin ni ponctuation détachable dans les trois formes du DER CIF."""
    from app.services.navigateur import page_imprimee
    from tests.test_charte_documents import _PONCTUATION_DETACHEE, TIRETS_INTERDITS

    for coa, independant in ((True, False), (False, True), (False, False)):
        html = _rendre(
            session, utilisateur_dev,
            **{**CIF, "agrement_coa": coa, "conseil_cif_independant": independant},
        )
        assert not any(tiret in html for tiret in TIRETS_INTERDITS)
        with page_imprimee(html) as page:
            assert not page.evaluate(_PONCTUATION_DETACHEE)
