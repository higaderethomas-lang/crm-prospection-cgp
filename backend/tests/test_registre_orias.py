"""Le numéro ORIAS vérifié au registre public, à la validation de
l'attestation.

AUCUN APPEL RÉSEAU : le site est simulé par `httpx.MockTransport`, qui sert
des pages publiques coupées à ce que le connecteur lit (`fixtures/orias/`),
noms, dénominations et numéros fictifs :
  - un intermédiaire inscrit (n° 26000011, SIREN 999 000 011 : COA, COBSP, CIF) ;
  - un courtier radié (n° 07000022, SIREN 999 000 022 : COA supprimé le 07/03/2025) ;
  - un SIREN hors registre, dont la page de détail sert un GABARIT.
"""

import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.models.conformite_cabinet import PieceCabinet
from app.models.organisation import Utilisateur
from tests.socle import ID_UTILISATEUR_DEV
from app.services import registre_orias
from app.services.conformite_cabinet.evaluation import evaluer
from app.services.conformite_cabinet.validation import CorpsValidation, valider
from app.services.registre_orias import (
    INSCRIT,
    RADIE,
    SUPPRIME,
    InscriptionOrias,
    OriasIndisponible,
    OriasIntrouvable,
    alertes_cabinet,
    categories_detail,
    consulter,
    lignes_resultat,
    numero_du_detail,
)
from tests.factories import make_cabinet

ORIAS = Path(__file__).parent / "fixtures" / "orias"
AUJOURDHUI = date(2026, 11, 7)


def _page(nom: str) -> str:
    return (ORIAS / nom).read_text(encoding="utf-8")


def _sans_coa(page: str) -> str:
    """La ligne du tableau sans sa catégorie COA (inscrit en COBSP et CIF)."""
    return re.sub(r"<div>\s*<a [^>]*>COA</a>.*?</div>", "", page, count=1, flags=re.S)


class FauxOrias:
    """Sert l'accueil, la recherche et le détail ; compte les requêtes ; refuse
    tout autre hôte. Chaque page : un nom de fixture, un texte, une réponse
    httpx ou une exception."""

    def __init__(self, recherche="resultats_cif.html", detail="detail_cif.html",
                 accueil="accueil.html"):
        self.accueil, self.recherche, self.detail = accueil, recherche, detail
        self.requetes: list[httpx.Request] = []

    def _servir(self, quoi) -> httpx.Response:
        if isinstance(quoi, httpx.Response):
            return quoi
        if isinstance(quoi, Exception):
            raise quoi
        texte = _page(quoi) if quoi.endswith(".html") else quoi
        return httpx.Response(200, text=texte)

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        assert requete.url.host == "www.orias.fr", requete.url
        self.requetes.append(requete)
        if requete.method == "GET" and requete.url.path == "/":
            return self._servir(self.accueil)
        if requete.method == "POST" and requete.url.path == "/home/resultSearch":
            return self._servir(self.recherche)
        if requete.method == "GET" and requete.url.path.startswith("/home/showIntermediaire/"):
            return self._servir(self.detail)
        raise AssertionError(f"adresse inattendue : {requete.method} {requete.url}")


@pytest.fixture
def brancher(monkeypatch):
    def _brancher(faux: FauxOrias) -> FauxOrias:
        monkeypatch.setattr(registre_orias, "TRANSPORT", httpx.MockTransport(faux))
        return faux

    return _brancher


# --- Lecture des pages -------------------------------------------------------


def test_lignes_resultat_inscrit_et_radie():
    (ligne,) = lignes_resultat(_page("resultats_cif.html"))
    assert (ligne.numero, ligne.statut, ligne.siren) == ("26000011", INSCRIT, "999000011")
    assert [c.code for c in ligne.categories] == ["COA", "COBSP", "CIF"]
    (radie,) = lignes_resultat(_page("resultats_radie.html"))
    assert radie.statut == RADIE
    assert [(c.code, c.statut) for c in radie.categories] == [("COA", SUPPRIME)]
    assert lignes_resultat(_page("resultats_aucun.html")) == []


def test_categories_du_detail_datees_et_gabarit_sans_numero():
    codes = {c.code: (c.statut, c.date) for c in categories_detail(_page("detail_cif.html"))}
    assert codes["COA"] == (INSCRIT, "2017-12-15")
    assert numero_du_detail(_page("detail_cif.html")) == "26000011"
    assert [(c.code, c.statut, c.date) for c in categories_detail(_page("detail_radie.html"))] == [
        ("COA", SUPPRIME, "2025-03-07")
    ]
    assert numero_du_detail(_page("detail_inconnu.html")) == ""


def test_alertes_cabinet_coa_seulement():
    inscrit = InscriptionOrias(
        numero="26000011", siren="999000011", denomination=None, statut=INSCRIT,
        consulte_le="2026-11-07",
        categories=(registre_orias.CategorieOrias("CIF", "CIF", INSCRIT),),
    )
    assert alertes_cabinet(inscrit, ["coa"]) == [
        "Registre ORIAS : catégorie COA absente au registre (le n° 26000011 porte CIF)"
    ]
    assert alertes_cabinet(inscrit, ["carte_t"]) == []
    radie = InscriptionOrias(
        numero="07000022", siren="999000022", denomination=None, statut=RADIE,
        consulte_le="2026-11-07",
    )
    assert alertes_cabinet(radie, ["coa"]) == ["Registre ORIAS : n° 07000022 radié du registre"]
    assert alertes_cabinet(None, ["coa"]) == []
    # Inscrit sans catégorie lue (balisage changé) : rien ne se conclut.
    muet = InscriptionOrias(
        numero="26000011", siren="999000011", denomination=None, statut=INSCRIT,
        consulte_le="2026-11-07",
    )
    assert alertes_cabinet(muet, ["coa"]) == []
    # Toutes les catégories lues supprimées : radié de fait.
    supprimees = InscriptionOrias(
        numero="26000011", siren="999000011", denomination=None, statut=INSCRIT,
        consulte_le="2026-11-07",
        categories=(registre_orias.CategorieOrias("COA", "COA", SUPPRIME),),
    )
    assert alertes_cabinet(supprimees, ["coa"]) == [
        "Registre ORIAS : n° 26000011 radié du registre"
    ]


def test_un_numero_envoye_en_nombre_ne_leve_pas(brancher):
    brancher(FauxOrias())
    assert registre_orias.lecture_au_registre(26000011)["statut"] == INSCRIT


# --- La source ---------------------------------------------------------------


def test_consulter_un_inscrit_par_son_numero(brancher):
    faux = brancher(FauxOrias())
    inscription = consulter("26 000 011")
    assert (inscription.numero, inscription.siren, inscription.statut) == (
        "26000011", "999000011", INSCRIT,
    )
    assert inscription.detail_lu and inscription.codes_actifs == ("COBSP", "COA", "CIF")
    accueil, recherche, detail = faux.requetes
    corps = recherche.content.decode()
    assert "SYNCHRONIZER_TOKEN=00000000-0000-4000-8000-000000000000" in corps
    assert "valueSaisie=26000011" in corps
    assert detail.url.path == "/home/showIntermediaire/999000011"
    relue = InscriptionOrias.depuis_dict(inscription.en_dict())
    assert relue == inscription


def test_le_gabarit_d_un_siren_inconnu_ne_se_lit_jamais(brancher):
    """Le détail qui ne porte pas le numéro de la ligne (gabarit « radié »
    imaginaire) est ignoré : les catégories restent celles de la ligne."""
    brancher(FauxOrias(detail="detail_inconnu.html"))
    inscription = consulter("26000011")
    assert inscription.statut == INSCRIT and not inscription.detail_lu
    assert inscription.codes_actifs == ("COA", "COBSP", "CIF")


def test_numero_inconnu_introuvable_sans_lire_le_detail(brancher):
    faux = brancher(FauxOrias(recherche="resultats_aucun.html"))
    with pytest.raises(OriasIntrouvable):
        consulter("999 000 033")
    assert [r.url.path for r in faux.requetes] == ["/", "/home/resultSearch"]


@pytest.mark.parametrize(
    "faux",
    [
        FauxOrias(accueil=httpx.Response(403, text="refus")),
        FauxOrias(accueil=httpx.Response(200, text="<html>maintenance</html>")),
        FauxOrias(recherche=httpx.Response(403, text="refus")),
        FauxOrias(recherche=httpx.ConnectError("coupé")),
        FauxOrias(recherche=httpx.ReadTimeout("lent")),
    ],
)
def test_un_orias_muet_ne_conclut_rien(brancher, faux):
    brancher(faux)
    with pytest.raises(OriasIndisponible):
        consulter("26000011")


def test_un_numero_mal_forme_ne_part_pas(brancher):
    faux = brancher(FauxOrias())
    assert registre_orias.lecture_au_registre("123") is None
    assert registre_orias.lecture_au_registre(None) is None
    assert faux.requetes == []


# --- Au geste : validation de l'attestation, puis évaluation ----------------


def _valider_attestation(session, numero="26000011"):
    cabinet = make_cabinet(session)
    cabinet.agrement_coa = True
    session.flush()
    piece = PieceCabinet(
        cabinet_id=cabinet.id, type_piece="attestation_orias", etat="lue",
        fichier_cle="pieces-cabinet/orias.pdf", nom_fichier="orias.pdf",
        mime="application/pdf", taille_octets=10,
        depose_le=datetime(2026, 11, 7, tzinfo=timezone.utc),
    )
    session.add(piece)
    session.flush()
    corps = CorpsValidation(
        valeurs={"numero_orias": numero, "categories": ["coa"]},
        date_document=date(2026, 11, 1),
    )
    valider(session, cabinet, piece, corps, _utilisateur(session), AUJOURDHUI)
    ligne = next(
        l for b in evaluer(session, cabinet, AUJOURDHUI).blocs for l in b.lignes
        if l.code == "attestation_orias"
    )
    return piece, ligne


def _utilisateur(session):
    return session.get(Utilisateur, ID_UTILISATEUR_DEV)


def test_inscrit_en_coa_reste_conforme(session, brancher):
    brancher(FauxOrias())
    piece, ligne = _valider_attestation(session)
    assert piece.valeurs["registre_orias"]["statut"] == INSCRIT
    assert (ligne.statut, ligne.raisons) == ("conforme", [])


def test_radie_au_registre_non_conforme(session, brancher):
    brancher(FauxOrias(recherche="resultats_radie.html", detail="detail_radie.html"))
    piece, ligne = _valider_attestation(session, numero="07000022")
    assert piece.etat == "validee"
    assert piece.valeurs["registre_orias"]["statut"] == RADIE
    assert ligne.statut == "non_conforme"
    assert ligne.raisons == ["Registre ORIAS : n° 07000022 radié du registre"]


def test_sans_coa_au_registre_non_conforme(session, brancher):
    brancher(FauxOrias(recherche=_sans_coa(_page("resultats_cif.html")),
                       detail="detail_inconnu.html"))
    _, ligne = _valider_attestation(session)
    assert ligne.statut == "non_conforme"
    assert ligne.raisons == [
        "Registre ORIAS : catégorie COA absente au registre (le n° 26000011 porte COBSP, CIF)"
    ]


def test_panne_reseau_la_validation_passe_et_journalise(session, brancher, caplog):
    brancher(FauxOrias(recherche=httpx.ConnectError("coupé")))
    with caplog.at_level(logging.WARNING, logger="app.services.registre_orias"):
        piece, ligne = _valider_attestation(session)
    assert piece.etat == "validee"
    assert "registre_orias" not in piece.valeurs
    assert ligne.statut == "conforme"
    assert any("registre_orias: indisponible" in r.getMessage() for r in caplog.records)


def test_numero_introuvable_range_sans_raison(session, brancher):
    """Hors du lot : un numéro que le registre ne connaît pas se range, sans
    raison de non-conformité (question ouverte)."""
    brancher(FauxOrias(recherche="resultats_aucun.html"))
    piece, ligne = _valider_attestation(session, numero="12345678")
    assert piece.valeurs["registre_orias"]["statut"] == "introuvable"
    assert ligne.statut == "conforme"


def test_un_registre_saisi_par_le_client_est_ignore(session):
    """Le conftest coupe le réseau : la valeur envoyée ne se range pas."""
    cabinet = make_cabinet(session)
    cabinet.agrement_coa = True
    piece = PieceCabinet(
        cabinet_id=cabinet.id, type_piece="attestation_orias", etat="lue",
        fichier_cle="pieces-cabinet/orias.pdf", nom_fichier="orias.pdf",
        mime="application/pdf", taille_octets=10,
        depose_le=datetime(2026, 11, 7, tzinfo=timezone.utc),
    )
    session.add(piece)
    session.flush()
    corps = CorpsValidation(
        valeurs={"numero_orias": "26000011", "categories": ["coa"],
                 "registre_orias": {"statut": RADIE, "numero": "26000011"}},
        date_document=date(2026, 11, 1),
    )
    valider(session, cabinet, piece, corps, _utilisateur(session), AUJOURDHUI)
    assert "registre_orias" not in piece.valeurs
