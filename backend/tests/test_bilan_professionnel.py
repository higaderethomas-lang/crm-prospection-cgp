"""Bilan professionnel : trois règles de saisie.

- l'étiquette « Patrimoine professionnel » revient au bilan personnel,
  seulement si l'état civil dit Dirigeant ou TNS. L'écran lit le statut du
  conjoint qui a sa propre fiche dans `membres_bilan[].statut_pro`.
- des AGA et des BSPCE se saisissent dans le patrimoine personnel
  (`titresAttribues`), d'une société qui n'est pas forcément la sienne, et
  comptent dans les titres de sociétés comme les autres titres.
- « Placement de trésorerie » est le premier objectif d'une personne
  morale ; l'ancien libellé suggère toujours le même module.

Roster fictif fermé : Géraldine et Pierre Vasseur ; sociétés de fixture déjà
au roster des tests (Bellerive Gestion, Haubert AM).
"""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services import bilan_foyer
from app.services.rapports import bilan, donnees_bilan
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

AU = date(2026, 11, 15)

TITRES = [
    {"id": "t1", "type": "AGA", "societe": "Haubert AM", "nombre": "1200",
     "valeur": "36 000", "attribution": "Commun"},
    {"id": "t2", "type": "BSPCE", "societe": "Bellerive Gestion", "nombre": "",
     "valeur": "14000", "attribution": "Commun"},
]


def _rassembler(session: SessionSql, utilisateur: Utilisateur, donnees: dict):
    personne = make_personne(session, nom="Vasseur", prenom="Géraldine", statut="client")
    session.flush()
    make_fiche_patrimoniale(session, personne, donnees)
    session.flush()
    return donnees_bilan.rassembler(session, utilisateur, personne, au=AU)


def _chiffres(html: str) -> str:
    return html.replace(" ", " ").replace(" ", " ")


def test_les_aga_et_bspce_comptent_dans_les_titres_de_societes(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un salarié sans société : ses AGA et BSPCE font le patrimoine
    professionnel du document, et le net."""
    donnees = _rassembler(session, utilisateur_dev, {"titresAttribues": TITRES})
    assert donnees.patrimoine.professionnel == 50_000
    assert donnees.patrimoine.net == 50_000
    assert donnees.patrimoine.renseigne
    assert ("Titres de sociétés", 50_000) in [
        (poche.libelle, poche.montant) for poche in donnees.patrimoine.poches
    ]


def test_les_titres_attribues_s_ajoutent_a_la_quote_part_des_societes(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _rassembler(session, utilisateur_dev, {
        "societes": [{"id": "s1", "nom": "Bellerive Gestion", "forme": "SAS",
                      "valorisation": "200000", "parts": "50", "attribution": "Commun"}],
        "titresAttribues": [{**TITRES[1], "societeId": "s1"}],
    })
    assert donnees.patrimoine.professionnel == 100_000 + 14_000


def test_le_bilan_imprime_porte_une_ligne_par_titre_attribue(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _chiffres(bilan.construire_html(
        _rassembler(session, utilisateur_dev, {"titresAttribues": TITRES})
    ))
    tableau = html.split("Titres de sociétés<span")[1].split("</table>")[0]
    assert "Haubert AM" in tableau and "AGA" in tableau and "1 200 titres" in tableau
    assert "Bellerive Gestion" in tableau and "BSPCE" in tableau
    assert "36 000 €" in tableau and "14 000 €" in tableau
    # Le total du tableau est celui de la synthèse.
    assert "50 000 €" in tableau


def test_une_ligne_vide_ne_compte_pas_et_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _rassembler(session, utilisateur_dev, {"titresAttribues": [
        {"id": "t3", "type": "AGA", "societe": "", "nombre": "", "valeur": "",
         "attribution": "Commun"},
    ]})
    assert donnees.patrimoine.professionnel == 0
    assert "Titres de sociétés<span" not in bilan.construire_html(donnees)


def test_les_titres_attribues_sont_communs_au_foyer() -> None:
    """Comme les sociétés et les placements : saisis une fois pour le foyer,
    avec leur pastille Monsieur, Madame ou Commun."""
    assert "titresAttribues" in bilan_foyer.CLES_PATRIMOINE
    assert "titresAttribues" in bilan_foyer.CLES_COMMUNES


def test_membres_bilan_porte_le_statut_professionnel_de_chacun(
    client: TestClient, session: SessionSql
) -> None:
    """le statut du conjoint vit sur SA fiche ; l'écran du porteur le lit
    ici pour décider de l'étiquette « Patrimoine professionnel »."""
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    make_foyer(session, geraldine, pierre)
    session.flush()
    make_fiche_patrimoniale(session, geraldine, {
        "personne1": {"prenom": "Géraldine", "statutPro": "Salarié(e)"},
        "liquidites": "1000",
    })
    make_fiche_patrimoniale(session, pierre, {
        "personne1": {"prenom": "Pierre", "statutPro": "Dirigeant(e) de société"},
    })
    session.commit()
    reponse = client.get(f"/api/v1/personnes/{geraldine.id}/fiche-patrimoniale")
    assert reponse.status_code == 200
    statuts = {m["personne_id"]: m["statut_pro"] for m in reponse.json()["membres_bilan"]}
    assert statuts == {str(geraldine.id): "Salarié(e)", str(pierre.id): "Dirigeant(e) de société"}


def test_l_ancien_libelle_se_lit_sous_le_nouveau_dans_les_documents() -> None:
    """Avant tout réenregistrement de la fiche, le document dit le même mot
    que l'écran (`LIBELLES_REPRIS` du front)."""
    lignes = bilan_foyer.objectifs_detailles({"objectifs": [
        {"libelle": "Placer la trésorerie disponible", "horizon": "Court terme (< 3 ans)", "montant": "80000"},
        "Placer la trésorerie disponible",
    ]})
    assert [ligne.libelle for ligne in lignes] == ["Placement de trésorerie"] * 2
    assert lignes[0].montant == "80000"


