"""Consommation Mistral des Réglages : agrégats SQL du
journal du coût (`appel_ia`), périmètre de la route, conseiller journalisé."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import httpx
import pytest

from app.config import reglages
from app.models.organisation import Cabinet, Reseau, UtilisateurCabinet
from app.models.plateforme import AppelIA
from app.services import mistral_ocr
from app.services.horloge import FUSEAU_PARIS
from app.services.ia import consommation, plafond
from tests.factories import make_cabinet, make_utilisateur
from tests.socle import ID_CABINET_DEV, ID_RESEAU_DEV

# Une année sans appel réel dans aucune base de test : seuls ceux du test comptent.
MAINTENANT = datetime(2031, 11, 13, 15, 0, tzinfo=FUSEAU_PARIS)


def _paris(*morceaux: int) -> datetime:
    return datetime(*morceaux, tzinfo=FUSEAU_PARIS)


def _appel(session, le, cabinet_id, utilisateur_id, appelant, modele, cout, **compteurs):
    session.add(
        AppelIA(
            le=le,
            fournisseur="mistral",
            modele=modele,
            appelant=appelant,
            cout_eur_ht=cout,
            cabinet_id=cabinet_id,
            utilisateur_id=utilisateur_id,
            **compteurs,
        )
    )


@pytest.fixture
def jeu(session):
    """Cabinet A (deux conseillers), cabinet B, un appel hors cabinet."""
    a, b = make_cabinet(session), make_cabinet(session)
    marie = make_utilisateur(session, a, nom="Dupont", prenom="Marie")
    sophie = make_utilisateur(session, a, nom="Martin", prenom="Sophie")
    large, ocr, voxtral = "mistral-large-2512", "mistral-ocr-4-1", "voxtral-mini-2602"
    pieces = "services/mistral_ocr.py:_analyser_justificatif"
    # Aujourd'hui.
    _appel(session, _paris(2031, 11, 13, 10), a.id, marie.id, pieces, ocr, 0.01, pages=3)
    _appel(session, _paris(2031, 11, 13, 11), a.id, marie.id, pieces, large, 0.002,
           jetons_entree=1000, jetons_sortie=200)
    # Dans les sept jours.
    _appel(session, _paris(2031, 11, 10, 9), a.id, sophie.id,
           "services/analyse_rdv/extraction.py:extraire_rdv", large, 0.5,
           jetons_entree=5000, jetons_sortie=1000)
    _appel(session, _paris(2031, 11, 10, 9), a.id, sophie.id,
           "routers/analyse_rdv.py:analyser", voxtral, 0.03, secondes_audio=600)
    # Dans le mois, hors des sept jours, sans conseiller (avant la colonne).
    _appel(session, _paris(2031, 11, 2, 9), a.id, None,
           "scripts/outil.py:rediger", large, 1.0,
           jetons_entree=2000, jetons_sortie=3000)
    # Le 1er à 0 h 30 à Paris (le 31 octobre en UTC) : novembre.
    _appel(session, _paris(2031, 11, 1, 0, 30), a.id, marie.id,
           "services/mistral_ocr.py:_analyser_avis_imposition", large, 0.25,
           jetons_entree=100, jetons_sortie=10)
    # Le mois précédent, à 23 h 30 à Paris.
    _appel(session, _paris(2031, 10, 31, 23, 30), a.id, marie.id, "scripts/x.py:y", large, 2.0,
           jetons_entree=7, jetons_sortie=3)
    # Ailleurs : jamais dans le cabinet A.
    _appel(session, _paris(2031, 11, 13, 9), b.id, None, pieces, large, 9.0)
    _appel(session, _paris(2031, 11, 13, 9), None, None, pieces, large, 4.0)
    # Demain : hors de toute période.
    _appel(session, _paris(2031, 11, 14, 9), a.id, marie.id, pieces, large, 50.0)
    session.flush()
    return {"a": a, "b": b, "marie": marie, "sophie": sophie}


def test_agregats_par_periode_du_cabinet(session, jeu):
    rendu = consommation.consommation(session, cabinets=[jeu["a"].id], maintenant=MAINTENANT)
    p = rendu["periodes"]
    assert p["aujourd_hui"] == {
        "appels": 2, "jetons_entree": 1000, "jetons_sortie": 200, "pages": 3,
        "secondes_audio": 0.0, "cout_eur_ht": pytest.approx(0.012),
    }
    assert p["sept_jours"] == {
        "appels": 4, "jetons_entree": 6000, "jetons_sortie": 1200, "pages": 3,
        "secondes_audio": 600.0, "cout_eur_ht": pytest.approx(0.542),
    }
    assert p["mois_en_cours"] == {
        "appels": 6, "jetons_entree": 8100, "jetons_sortie": 4210, "pages": 3,
        "secondes_audio": 600.0, "cout_eur_ht": pytest.approx(1.792),
    }
    assert p["mois_precedent"] == {
        "appels": 1, "jetons_entree": 7, "jetons_sortie": 3, "pages": 0,
        "secondes_audio": 0.0, "cout_eur_ht": pytest.approx(2.0),
    }
    assert (rendu["jours_ecoules"], rendu["jours_du_mois"]) == (13, 30)
    assert rendu["projection_mois_eur_ht"] == pytest.approx(1.792 / 13 * 30)
    assert rendu["tarifs_du"] == date(2026, 10, 31)
    assert rendu["plafond_journalier_eur_ht"] == reglages.ia_plafond_journalier_eur_ht


def test_repartition_du_mois_par_usage(session, jeu):
    rendu = consommation.consommation(session, cabinets=[jeu["a"].id], maintenant=MAINTENANT)
    usages = {u["usage"]: (u["appels"], round(u["cout_eur_ht"], 6)) for u in rendu["par_usage"]}
    assert usages == {
        "autre": (1, 1.0),
        "analyse_rdv": (1, 0.5),
        "avis_imposition": (1, 0.25),
        "transcription": (1, 0.03),
        "pieces": (2, 0.012),
    }
    assert [u["usage"] for u in rendu["par_usage"]][0] == "autre"
    assert rendu["par_usage"][0]["libelle"] == "Autres usages"


def test_repartition_du_mois_par_conseiller(session, jeu):
    rendu = consommation.consommation(session, cabinets=[jeu["a"].id], maintenant=MAINTENANT)
    conseillers = {
        c["utilisateur_id"]: (c["prenom"], c["appels"], round(c["cout_eur_ht"], 6))
        for c in rendu["par_conseiller"]
    }
    assert conseillers == {
        jeu["marie"].id: ("Marie", 3, 0.262),
        jeu["sophie"].id: ("Sophie", 2, 0.53),
        None: (None, 1, 1.0),
    }


def test_courbe_des_trente_jours(session, jeu):
    rendu = consommation.consommation(session, cabinets=[jeu["a"].id], maintenant=MAINTENANT)
    jours = rendu["par_jour"]
    assert len(jours) == 30
    assert (jours[0]["jour"], jours[-1]["jour"]) == (date(2031, 10, 15), date(2031, 11, 13))
    par_jour = {j["jour"]: (j["appels"], round(j["cout_eur_ht"], 6)) for j in jours}
    assert par_jour[date(2031, 11, 13)] == (2, 0.012)
    assert par_jour[date(2031, 11, 10)] == (2, 0.53)
    assert par_jour[date(2031, 11, 1)] == (1, 0.25)
    assert par_jour[date(2031, 10, 31)] == (1, 2.0)
    assert par_jour[date(2031, 11, 12)] == (0, 0.0)


def test_tous_les_cabinets_comptent_le_hors_cabinet(session, jeu):
    rendu = consommation.consommation(session, cabinets=None, maintenant=MAINTENANT)
    assert rendu["periodes"]["aujourd_hui"]["appels"] == 4
    assert rendu["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(13.012)


def test_un_conseiller_de_plusieurs_cabinets_lit_ses_appels_hors_cabinet(session, jeu):
    """Ses appels n'ont pas de cabinet sûr (`plafond._cabinet_unique`) : ils
    comptent pour lui, jamais ceux d'un autre hors cabinet (4,00 du jeu)."""
    _appel(session, _paris(2031, 11, 13, 12), None, jeu["marie"].id,
           "services/mistral_ocr.py:analyser_piece", "mistral-large-2512", 0.7)
    session.flush()
    rendu = consommation.consommation(
        session, cabinets=[jeu["a"].id], hors_cabinet_de=jeu["marie"].id, maintenant=MAINTENANT
    )
    assert rendu["periodes"]["aujourd_hui"]["appels"] == 3
    assert rendu["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(0.712)


def test_la_vue_personnelle_ne_compte_que_ses_appels(session, jeu):
    """Un conseiller ne voit que SA
    consommation, chiffres compris, et aucune ventilation nominative."""
    rendu = consommation.consommation(
        session, cabinets=[jeu["a"].id], seulement_de=jeu["marie"].id, maintenant=MAINTENANT
    )
    p = rendu["periodes"]
    assert (p["aujourd_hui"]["appels"], p["aujourd_hui"]["cout_eur_ht"]) == (2, pytest.approx(0.012))
    assert (p["sept_jours"]["appels"], p["sept_jours"]["cout_eur_ht"]) == (2, pytest.approx(0.012))
    assert (p["mois_en_cours"]["appels"], p["mois_en_cours"]["cout_eur_ht"]) == (3, pytest.approx(0.262))
    assert (p["mois_precedent"]["appels"], p["mois_precedent"]["cout_eur_ht"]) == (1, pytest.approx(2.0))
    assert {u["usage"] for u in rendu["par_usage"]} == {"pieces", "avis_imposition"}
    par_jour = {j["jour"]: j["appels"] for j in rendu["par_jour"]}
    assert par_jour[date(2031, 11, 10)] == 0  # les appels de Sophie
    assert par_jour[date(2031, 11, 13)] == 2
    assert rendu["projection_mois_eur_ht"] == pytest.approx(0.262 / 13 * 30)
    assert rendu["par_conseiller"] == []


def test_un_usage_se_lit_sur_l_appelant():
    assert consommation.usage_de("services/conformite_cabinet/lecture.py:lire", "mistral-large-2512") == "conformite_cabinet"
    assert consommation.usage_de("routers/analyse_rdv.py:analyser", "voxtral-mini-2602") == "transcription"
    assert consommation.usage_de("routers/depot.py:analyser_piece", "mistral-ocr-4-1") == "pieces"
    assert consommation.usage_de("services/nouveau.py:f", "mistral-large-2512") == "autre"


# --- Route -------------------------------------------------------------------


def test_un_conseiller_ne_lit_pas_un_autre_cabinet(client, session, utilisateur_dev):
    autre = make_cabinet(session)
    reponse = client.get(f"/api/v1/reglages/ia/consommation?cabinet_id={autre.id}")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_un_conseiller_lit_son_cabinet(client, session, utilisateur_dev):
    assert utilisateur_dev.role_global is None
    reponse = client.get("/api/v1/reglages/ia/consommation")
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [c["id"] for c in corps["cabinets"]] == [str(ID_CABINET_DEV)]
    assert corps["cabinet_id"] == str(ID_CABINET_DEV)
    assert len(corps["par_jour"]) == 30
    assert corps["tarifs_du"] == "2026-10-31"
    reponse = client.get(f"/api/v1/reglages/ia/consommation?cabinet_id={ID_CABINET_DEV}")
    assert reponse.status_code == 200


def test_l_admin_groupe_choisit_le_cabinet(client, session, utilisateur_dev):
    utilisateur_dev.role_global = "admin_groupe"
    autre = make_cabinet(session)
    _appel(session, datetime.now(FUSEAU_PARIS), autre.id, None,
           "services/mistral_ocr.py:analyser_piece", "mistral-ocr-4-1", 0.04, pages=10)
    session.flush()
    reponse = client.get(f"/api/v1/reglages/ia/consommation?cabinet_id={autre.id}")
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["cabinet_id"] == str(autre.id)
    assert str(autre.id) in [c["id"] for c in corps["cabinets"]]
    assert corps["periodes"]["aujourd_hui"]["pages"] == 10
    assert corps["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(0.04)


def test_l_admin_groupe_sur_un_cabinet_inexistant_404(client, session, utilisateur_dev):
    utilisateur_dev.role_global = "admin_groupe"
    session.flush()
    reponse = client.get(f"/api/v1/reglages/ia/consommation?cabinet_id={uuid.uuid4()}")
    assert reponse.status_code == 404


def test_l_admin_groupe_sans_cabinet_lit_tout(client, session, utilisateur_dev):
    utilisateur_dev.role_global = "admin_groupe"
    make_cabinet(session)
    session.flush()
    corps = client.get("/api/v1/reglages/ia/consommation").json()
    assert corps["cabinet_id"] is None
    assert corps["vue"] == "cabinet"
    assert len(corps["cabinets"]) > 1


# --- Route : qui voit quoi ---------------------------------------------------


@pytest.fixture
def cabinet_dev_a_deux(session, utilisateur_dev, monkeypatch):
    """Le cabinet de dev en 2031 : le compte de dev (0,07 aujourd'hui) et
    Sophie Martin (5,00 aujourd'hui). Rend Sophie et le rattachement du
    compte de dev, titulaire par le seed, pour que le test pose son rôle."""
    from app.routers import reglages as route

    monkeypatch.setattr(route, "maintenant_paris", lambda: MAINTENANT)
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    sophie = make_utilisateur(session, cabinet, nom="Martin", prenom="Sophie")
    large, pieces = "mistral-large-2512", "services/mistral_ocr.py:analyser_piece"
    _appel(session, _paris(2031, 11, 13, 9), ID_CABINET_DEV, utilisateur_dev.id, pieces, large, 0.07)
    _appel(session, _paris(2031, 11, 13, 10), ID_CABINET_DEV, sophie.id,
           "scripts/outil.py:rediger", large, 5.0)
    session.flush()
    return {
        "rattachement": session.get(UtilisateurCabinet, (utilisateur_dev.id, ID_CABINET_DEV)),
        "sophie": sophie,
    }


def _lire(client, cabinet_id=None):
    filtre = f"?cabinet_id={cabinet_id}" if cabinet_id else ""
    reponse = client.get(f"/api/v1/reglages/ia/consommation{filtre}")
    assert reponse.status_code == 200, reponse.text
    return reponse


def _seulement_les_siens(reponse):
    corps = reponse.json()
    assert corps["vue"] == "personnelle"
    assert corps["par_conseiller"] == []
    assert "Sophie" not in reponse.text and "Martin" not in reponse.text
    assert corps["periodes"]["aujourd_hui"]["appels"] == 1
    assert corps["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(0.07)
    assert corps["periodes"]["mois_en_cours"]["cout_eur_ht"] == pytest.approx(0.07)
    assert [u["usage"] for u in corps["par_usage"]] == ["pieces"]
    assert corps["par_jour"][-1]["cout_eur_ht"] == pytest.approx(0.07)
    assert corps["projection_mois_eur_ht"] == pytest.approx(0.07 / 13 * 30)


def test_un_conseiller_ne_lit_que_sa_consommation(client, session, cabinet_dev_a_deux):
    cabinet_dev_a_deux["rattachement"].role = "conseiller"
    session.flush()
    _seulement_les_siens(_lire(client))
    _seulement_les_siens(_lire(client, ID_CABINET_DEV))


@pytest.mark.parametrize("role", ["assistante", "responsable_conformite"])
def test_les_autres_roles_du_cabinet_ne_lisent_que_la_leur(client, session, cabinet_dev_a_deux, role):
    cabinet_dev_a_deux["rattachement"].role = role
    session.flush()
    _seulement_les_siens(_lire(client))


def test_le_responsable_de_reseau_ne_lit_que_la_sienne(client, session, utilisateur_dev, cabinet_dev_a_deux):
    """Il voit les cabinets de son réseau sans les administrer : vue
    personnelle."""
    cabinet_dev_a_deux["rattachement"].role = "conseiller"
    utilisateur_dev.role_global = "responsable_reseau"
    session.get(Reseau, ID_RESEAU_DEV).responsable_id = utilisateur_dev.id
    session.flush()
    _seulement_les_siens(_lire(client, ID_CABINET_DEV))


def test_le_titulaire_lit_son_cabinet_par_conseiller(client, session, utilisateur_dev, cabinet_dev_a_deux):
    assert cabinet_dev_a_deux["rattachement"].role == "titulaire"
    corps = _lire(client).json()
    assert corps["vue"] == "cabinet"
    assert corps["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(5.07)
    assert {c["prenom"] for c in corps["par_conseiller"]} == {"Compte", "Sophie"}


def test_le_titulaire_sans_cabinet_choisi_ne_lit_que_la_sienne(client, session, utilisateur_dev, cabinet_dev_a_deux):
    """Rattaché à un second cabinet comme conseiller : sans `cabinet_id`, la
    lecture couvre un cabinet qu'il n'administre pas, donc vue personnelle ;
    il choisit son cabinet pour la vue du cabinet."""
    autre = make_cabinet(session)
    session.add(UtilisateurCabinet(utilisateur_id=utilisateur_dev.id, cabinet_id=autre.id, role="conseiller"))
    # Hors cabinet : le sien compte, celui de Sophie jamais.
    sophie = cabinet_dev_a_deux["sophie"]
    pieces = "services/mistral_ocr.py:analyser_piece"
    _appel(session, _paris(2031, 11, 13, 11), None, utilisateur_dev.id, pieces, "mistral-large-2512", 0.2)
    _appel(session, _paris(2031, 11, 13, 11), None, sophie.id, pieces, "mistral-large-2512", 3.0)
    session.flush()
    corps = _lire(client).json()
    assert corps["vue"] == "personnelle" and corps["par_conseiller"] == []
    assert corps["periodes"]["aujourd_hui"]["appels"] == 2
    assert corps["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(0.27)
    assert _lire(client, autre.id).json()["vue"] == "personnelle"
    assert _lire(client, ID_CABINET_DEV).json()["vue"] == "cabinet"


def test_l_admin_groupe_lit_le_cabinet_par_conseiller(client, session, utilisateur_dev, cabinet_dev_a_deux):
    cabinet_dev_a_deux["rattachement"].role = "conseiller"
    utilisateur_dev.role_global = "admin_groupe"
    session.flush()
    corps = _lire(client, ID_CABINET_DEV).json()
    assert corps["vue"] == "cabinet"
    assert corps["periodes"]["aujourd_hui"]["cout_eur_ht"] == pytest.approx(5.07)
    assert {c["prenom"] for c in corps["par_conseiller"]} == {"Compte", "Sophie"}


# --- Journal : le conseiller de l'appel ---------------------------------------


def test_l_appel_journalise_le_conseiller_de_la_requete(journal_ia_hors_base):
    utilisateur_id, cabinet_id = uuid.uuid4(), uuid.uuid4()
    jeton = plafond._REQUETE.set({"utilisateur": utilisateur_id, "cabinet": cabinet_id})
    try:
        mistral_ocr.ClientMistral._journaliser(
            "mistral-large-2512",
            {"usage": {"prompt_tokens": 10, "completion_tokens": 2}},
            False,
        )
    finally:
        plafond._REQUETE.reset(jeton)
    (appel,) = journal_ia_hors_base
    assert (appel.utilisateur_id, appel.cabinet_id) == (utilisateur_id, cabinet_id)


def _demander_par_l_ancrage():
    client = mistral_ocr.ClientMistral(
        transport=httpx.MockTransport(
            lambda requete: httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps({})}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 5},
                },
            )
        )
    )
    mistral_ocr._extraire_ancre(client, "texte", mistral_ocr.ChampsJustificatifDomicile)


def test_l_ancrage_laisse_l_appelant_a_qui_l_a_demande(journal_ia_hors_base, monkeypatch):
    """La conformité du cabinet passe par `_extraire_ancre` : sans lui dans la
    porte, son appel se comptait en « Lecture des pièces »."""
    monkeypatch.setattr(mistral_ocr.cle_mistral, "cle_active", lambda: "cle-de-test")
    monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)
    _demander_par_l_ancrage()
    (appel,) = journal_ia_hors_base
    assert appel.appelant.endswith("test_consommation_ia.py:_demander_par_l_ancrage")
