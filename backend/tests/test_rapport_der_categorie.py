"""Le DER cite l'article L. 521-2 II 1° de sa catégorie de courtier et, pour la
catégorie c, dit l'assureur qui pèse plus d'un tiers du chiffre d'affaires
(modèle CNCEF d'avril 2026). Roster fictif : Henri Bertin."""

import pytest
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from tests.lisible import lisible
from tests.test_rapport_der import _rendre


@pytest.mark.parametrize("categorie,lettre", [("a", "a"), ("b", "b"), ("c", "c")])
def test_la_categorie_cite_son_article(
    session: SessionSql, utilisateur_dev: Utilisateur, categorie: str, lettre: str
) -> None:
    html = lisible(_rendre(session, utilisateur_dev, categorie_courtier=categorie))
    assert f"article L. 521-2, II, 1°, {lettre}, du Code des assurances" in html


def test_categorie_c_avec_un_assureur_au_dessus_du_tiers(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = lisible(_rendre(
        session, utilisateur_dev, categorie_courtier="c", niveau_conseil=2,
        assureurs_plus_33_pct=["Assureur Vie Exemple"],
    ))
    assert "supérieur à 33 %" in html
    assert "l'entreprise d'assurance Assureur Vie Exemple" in html


def test_plusieurs_assureurs_au_dessus_du_tiers_s_accordent(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = lisible(_rendre(
        session, utilisateur_dev, categorie_courtier="c", niveau_conseil=2,
        assureurs_plus_33_pct=["Assureur Vie Exemple", "Assureur Suisse Exemple"],
    ))
    assert "les entreprises d'assurance Assureur Vie Exemple, Assureur Suisse Exemple" in html


def test_categorie_c_sans_assureur_au_dessus_du_tiers_ne_dit_rien(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = lisible(_rendre(
        session, utilisateur_dev, categorie_courtier="c", niveau_conseil=2,
    ))
    assert "supérieur à 33 %" not in html


def test_le_tiers_ne_se_dit_que_pour_la_categorie_c(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = lisible(_rendre(
        session, utilisateur_dev, categorie_courtier="b",
        assureurs_plus_33_pct=["Assureur Vie Exemple"],
    ))
    assert "supérieur à 33 %" not in html
