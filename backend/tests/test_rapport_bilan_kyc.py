"""Le bilan se lit en visuels : la cascade et les barres portent les
chiffres des tableaux, et le pied porte les mentions du cabinet."""

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV
from app.services.rapports import bilan, charte, donnees_bilan, formats, graphiques
from tests.factories import (
    completer_fiche_cabinet, make_fiche_patrimoniale, make_foyer, make_personne,
)
from tests.test_rapport_bilan import _bilan_dense
from tests.lisible import lisible

AU = date(2026, 8, 27)
QUAND = datetime(2026, 8, 20, 10, 0, tzinfo=timezone.utc)


def _dossier(session: SessionSql, fiche: dict | None = None):
    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_personne(session, nom="Vasseur", prenom="Géraldine", statut="prospect")
    session.flush()
    make_fiche_patrimoniale(session, personne, fiche if fiche is not None else _bilan_dense())
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="prospect")
    make_foyer(session, personne, conjoint)
    session.flush()
    return personne


def _rendre(session: SessionSql, utilisateur: Utilisateur, **sur) -> str:
    personne = _dossier(session, **sur)
    return bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur, personne, au=AU)
    )


class TestKyc:
    def test_les_deux_recueils_s_impriment(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        fiche = _bilan_dense()
        fiche["personne1"]["niveauEtudes"] = "bac_5"
        fiche["personne1"]["assurancesDetenues"] = "Multirisque habitation, prévoyance TNS"
        html = _rendre(session, utilisateur_dev, fiche=fiche)
        # Le niveau d'études n'a pas de champ à l'écran ; une valeur stockée ne
        # s'imprime pas.
        assert "Niveau d'études" not in html and "Bac + 5 et plus" not in html
        # Les contrats d'assurance ne se saisissent pas à l'état civil : une
        # ancienne valeur ne s'imprime pas.
        assert "Contrats d'assurance détenus" not in html
        assert "Multirisque habitation, prévoyance TNS" not in html


class TestVisuels:
    def test_la_cascade_les_barres_et_les_jauges(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        assert "Du patrimoine brut au patrimoine net" in html
        assert "aria-label='Du patrimoine brut au patrimoine net'" in html
        assert ">Patrimoine net</text>" in html
        # Les barres de la capacité d'épargne, dans la colonne (viewBox 260).
        assert "viewBox='0 0 260" in html
        assert "Revenus nets</text>" in html
        # Celle de l'endettement contre le seuil n'est pas dans le document signé ;
        # celle des disponibilités ne se trace que contre une précaution SAISIE,
        # jamais la proposée, et cette fiche n'en saisit pas.
        assert lisible(f"Seuil du cabinet : {formats.pourcent(35, 1)}") not in lisible(html)
        assert 'aria-label="Disponibilités"' not in html

    def test_le_pied_porte_les_mentions_du_cabinet(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        feuilles = html.split("<article class='page'>")[1:]
        assert feuilles
        for feuille in feuilles:
            assert "Immatriculé à l'ORIAS sous le n° 12 345 678 (www.orias.fr)" in feuille
            assert "Bilan patrimonial · Géraldine et Pierre VASSEUR" in feuille


class TestGraphiques:
    """Les SVG sont purs : ce qu'ils écrivent se lit sans les regarder."""

    def test_la_cascade_etiquette_chaque_barre_et_ignore_le_vide(self) -> None:
        svg = graphiques.cascade(
            [("Immobilier", 450000), ("Financier", 0), ("Dettes", -180000)],
            "Patrimoine net", 270000,
        )
        assert svg.count("<rect") == 3
        assert "Financier" not in svg
        # **Le moins typographique, collé à son nombre.** La barre
        # composerait « - » + le montant en valeur absolue : un trait d'union
        # ASCII suivi d'une espace, qui se lisait comme une puce de liste sous
        # la cascade du bilan, à côté des taux en « −19,5 % ». `formats.euros`
        # pose le signe lui-même, comme `pourcent` et `decimal`.
        assert "−180" in svg and "- 180" not in svg
        assert "Dettes" in svg and "Patrimoine net" in svg
        assert graphiques.cascade([("Rien", 0)], "Net", 0) == ""

    def test_les_barres_disent_la_valeur_inconnue_et_la_negative(self) -> None:
        svg = graphiques.barres_horizontales([
            ("Revenus", 90000, "#000"), ("Capacité", None, "#000"), ("Déficit", -5000, "#000"),
        ])
        assert "Revenus</text>" in svg
        assert charte.AMBRE in svg
        assert svg.count("<rect") == 5  # 3 fonds + 2 barres


def _debordements(html: str) -> list:
    """Le corps de chaque feuille contre son pied, mesuré dans Chromium
    (même garde que `test_rapport_proposition`) : le seuil est zéro pixel."""
    from app.services.navigateur import page_imprimee

    with page_imprimee(html) as page:
        debordements = page.evaluate(
            """() => [...document.querySelectorAll('.page')].map((page, index) => {
                const corps = page.querySelector('.corps');
                const pied = page.querySelector('.pied');
                if (!corps || !pied) return {page: index + 1, depassement: 0};
                return {
                    page: index + 1,
                    depassement: Math.round(
                        corps.getBoundingClientRect().bottom
                        - pied.getBoundingClientRect().top
                    ),
                };
            }).filter(mesure => mesure.depassement > 0)"""
        )
    return debordements


def test_aucune_feuille_ne_passe_sous_un_pied_a_mentions_longues(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le pied à mentions est plus haut qu'un pied d'une ligne : la réserve
    de `RESERVE_PIED_MENTIONS_MM` doit couvrir des mentions longues (site,
    adresse de cabinet à rallonge), sinon la dernière ligne d'une feuille
    pleine s'imprime sous le filet."""
    personne = _dossier(session)
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    cabinet.nom = "Cabinet de développement et de conseil patrimonial du Rhône"
    cabinet.adresse = "Immeuble Le Quadrilobe, 12 rue de la Bourse, entrée B, 75002 Paris"
    cabinet.site_internet = "https://cabinet-de-developpement-conseil-patrimonial.exemple.test"
    session.flush()
    html = bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)
    )
    assert _debordements(html) == []


class TestRelectureDirigeant:
    """Un dirigeant de holding : ce que le bilan signé pourrait dire de
    travers."""

    def test_la_tranche_marginale_ne_double_pas_son_signe(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        fiche = _bilan_dense()
        fiche["tmi"] = "41%"
        html = _rendre(session, utilisateur_dev, fiche=fiche)
        # Espace insécable : le document ne coupe pas un pourcentage en fin
        # de ligne (charte).
        assert "41 %" in html
        assert "41% %" not in html
