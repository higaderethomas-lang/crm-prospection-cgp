"""`POST /cabinets/{id}/pieces/rangement` (dépôt groupé) : un
fichier par appel, rangé en brouillon `lue` ou rendu « à ranger » sans rien
stocker. Jamais de réseau : texte, OCR et extraction sont doublés."""

import pytest
import sqlalchemy as sa

from app.models.conformite_cabinet import PieceCabinet
from app.models.organisation import Utilisateur
from app.services.conformite_cabinet.lecture import Lecture
from tests.factories import make_assureur, make_cabinet, make_reseau, make_utilisateur
from tests.conftest import signer_jeton
from tests.test_conformite_cabinet_api import admin, stockage  # noqa: F401 - fixtures

ROUTEUR = "app.routers.conformite_cabinet"


def _entetes(utilisateur: Utilisateur) -> dict[str, str]:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


@pytest.fixture
def doubles(monkeypatch):
    """Texte du PDF, clé, OCR et extraction doublés ; le test pose `texte`,
    `cle`, `ocr`. `appels` trace ce qui serait parti à Mistral."""

    class Doubles:
        texte = ""
        cle = False
        ocr = "texte ocr"
        valeurs = {"heures": 15}
        appels: list = []

    d = Doubles()
    d.appels = []

    class FauxClient:
        def ocr(self, contenu, mime):
            d.appels.append(("ocr", mime))
            return d.ocr

    def lire_depuis_texte(texte, code):
        d.appels.append(("extraire", code, texte))
        return Lecture(dict(d.valeurs), "ocr")

    monkeypatch.setattr(f"{ROUTEUR}.texte_pdf_borne", lambda contenu: d.texte)
    monkeypatch.setattr(f"{ROUTEUR}.mistral_ocr.configure", lambda: d.cle)
    monkeypatch.setattr(f"{ROUTEUR}.mistral_ocr.ClientMistral", FauxClient)
    monkeypatch.setattr(f"{ROUTEUR}.lecture.lire_depuis_texte", lire_depuis_texte)
    monkeypatch.setattr(f"{ROUTEUR}.plafond.noter_cabinet", lambda c: d.appels.append(("plafond", c)))
    # L'étage 2 du rangement suit la même clé, et ne part jamais.
    monkeypatch.setattr(f"{ROUTEUR}.rangement.configure", lambda: d.cle)
    monkeypatch.setattr(
        f"{ROUTEUR}.rangement._interroger_modele", lambda *a: d.appels.append(("modele",))
    )
    return d


def _ranger(client, cabinet, nom="piece.pdf", headers=None):
    return client.post(
        f"/api/v1/cabinets/{cabinet.id}/pieces/rangement",
        files={"fichier": (nom, b"%PDF-1.7 x", "application/pdf")},
        headers=headers,
    )


def _declarer_coa(client, cabinet, headers=None):
    corps = {
        "agrement_coa": True, "agrement_carte_t": False, "categorie_orias_assurance": "coa",
        "association": None, "encaisse_des_fonds": False, "categorie_courtier": "b",
        "niveau_conseil": 1, "evaluation_periodique_souscrite": False,
        "assureurs_plus_33_pct": [],
    }
    r = client.put(f"/api/v1/cabinets/{cabinet.id}/agrements", json=corps, headers=headers)
    assert r.status_code == 200, r.text


def _pieces(session, cabinet):
    return session.execute(
        sa.select(PieceCabinet).where(PieceCabinet.cabinet_id == cabinet.id)
    ).scalars().all()


def test_range_cree_le_brouillon_avec_code_et_personne(session, client, admin, stockage, doubles):
    cabinet = make_cabinet(session)
    make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN", prenom="Julien")
    dubois = make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="DUBOIS",
                               prenom="Claire")
    _declarer_coa(client, cabinet)
    doubles.cle = True
    doubles.texte = "Attestation de formation continue (DDA)\nStagiaire Claire DUBOIS"
    r = _ranger(client, cabinet, "scan_0042.pdf")
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["statut"] == "range"
    assert corps["code"] == "formation"
    assert corps["utilisateur_id"] == str(dubois.id)
    assert corps["certitude"] == "sure"
    assert corps["nom_fichier"] == "scan_0042.pdf"
    assert corps["mode"] == "ocr" and corps["valeurs_lues"] == {"heures": 15}
    piece = session.get(PieceCabinet, corps["piece_id"])
    assert (piece.etat, piece.type_piece, piece.utilisateur_id) == ("lue", "formation", dubois.id)
    assert piece.nom_fichier == "scan_0042.pdf"
    assert f"pieces-cabinet/{piece.id}" in stockage
    # Le texte de la couche PDF sert à l'extraction : aucun OCR.
    assert ("extraire", "formation", doubles.texte) in doubles.appels
    assert not any(a[0] == "ocr" for a in doubles.appels)
    assert ("plafond", cabinet.id) in doubles.appels


def test_non_reconnu_a_ranger_rien_stocke(session, client, admin, stockage, doubles):
    cabinet = make_cabinet(session)
    _declarer_coa(client, cabinet)
    doubles.texte = "Bonjour"
    r = _ranger(client, cabinet, "scan_0042.pdf")
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["statut"] == "a_ranger"
    assert corps["piece_id"] is None and corps["code"] is None
    assert corps["motif"] == "Type de pièce non reconnu"
    assert _pieces(session, cabinet) == []
    assert stockage == {}


def test_personne_ambigue_a_ranger(session, client, admin, stockage, doubles):
    cabinet = make_cabinet(session)
    make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN", prenom="Julien")
    make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="DUBOIS", prenom="Claire")
    _declarer_coa(client, cabinet)
    r = _ranger(client, cabinet, "Formation DDA 2026.pdf")
    corps = r.json()
    assert (corps["statut"], corps["code"], corps["utilisateur_id"]) == ("a_ranger", "formation", None)
    assert corps["motif"] == "Personne concernée non retrouvée"
    assert _pieces(session, cabinet) == []


def test_convention_trouve_son_partenaire(session, client, admin, stockage, doubles):
    cabinet = make_cabinet(session)
    horizon = make_assureur(session, nom="Horizon AM", perimetre_cabinet=cabinet.id)
    make_assureur(session, nom="Belvedere Gestion", perimetre_cabinet=cabinet.id)
    _declarer_coa(client, cabinet)
    corps = _ranger(client, cabinet, "Convention de courtage - Horizon AM.pdf").json()
    assert corps["statut"] == "range", corps
    assert corps["assureur_id"] == str(horizon.id)
    assert session.get(PieceCabinet, corps["piece_id"]).assureur_id == horizon.id


def test_code_non_exige_a_ranger(session, client, admin, stockage, doubles):
    cabinet = make_cabinet(session)
    _declarer_coa(client, cabinet)
    doubles.texte = "Attestation de garantie financière"
    corps = _ranger(client, cabinet, "Garantie financière.pdf").json()
    assert corps["statut"] == "a_ranger"
    assert corps["motif"].startswith("Pièce non demandée pour ce cabinet : ")


def test_sans_cle_ni_ocr_ni_modele_le_nom_suffit(session, client, admin, stockage, doubles):
    """PDF scanné, pas de clé : le nom du fichier range, la lecture est manuelle
    (l'extraction doublée n'est pas appelée faute de texte)."""
    cabinet = make_cabinet(session)
    _declarer_coa(client, cabinet)
    doubles.texte = ""
    corps = _ranger(client, cabinet, "Extrait Kbis.pdf").json()
    assert (corps["statut"], corps["code"]) == ("range", "kbis")
    assert not any(a[0] in ("ocr", "modele") for a in doubles.appels)


def test_texte_vide_avec_cle_ocr_une_seule_fois(session, client, admin, stockage, doubles):
    """Scan dont le nom range déjà la pièce hors casier : OCR une fois, son
    texte sert à l'extraction."""
    cabinet = make_cabinet(session)
    _declarer_coa(client, cabinet)
    doubles.cle = True
    doubles.ocr = "Extrait Kbis\nDénomination ACME"
    corps = _ranger(client, cabinet, "Extrait Kbis.pdf").json()
    assert (corps["statut"], corps["code"]) == ("range", "kbis")
    assert [a for a in doubles.appels if a[0] == "ocr"] == [("ocr", "application/pdf")]
    assert ("extraire", "kbis", doubles.ocr) in doubles.appels


def test_casier_jamais_a_l_ia(session, client, admin, stockage, doubles):
    """RGPD art. 10 : un casier reconnu au nom du fichier ne part ni à l'OCR
    ni à l'extraction ; brouillon en lecture manuelle."""
    cabinet = make_cabinet(session)
    martin = make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN",
                              prenom="Julien")
    _declarer_coa(client, cabinet)
    doubles.cle = True
    doubles.texte = "Bulletin n° 3 du casier judiciaire\nNom MARTIN"
    corps = _ranger(client, cabinet, "Casier judiciaire - Julien MARTIN.pdf").json()
    assert (corps["statut"], corps["code"], corps["mode"]) == ("range", "casier_judiciaire", "manuel")
    assert corps["utilisateur_id"] == str(martin.id)
    assert corps["valeurs_lues"] == {}
    assert not any(a[0] in ("ocr", "extraire", "modele") for a in doubles.appels)


def test_casier_refuse_a_qui_n_a_pas_le_droit(session, client, stockage, doubles):
    cabinet = make_cabinet(session)
    titulaire = make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN",
                                 prenom="Julien")
    moi = make_utilisateur(session, cabinet=cabinet, role="conseiller", nom="DUBOIS",
                           prenom="Claire")
    _declarer_coa(client, cabinet, headers=_entetes(titulaire))
    doubles.texte = "Bulletin n° 3 du casier judiciaire"
    r = _ranger(client, cabinet, "Casier judiciaire - Claire DUBOIS.pdf", headers=_entetes(moi))
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["statut"] == "a_ranger" and corps["piece_id"] is None
    assert corps["motif"] == "Pièce réservée au titulaire du cabinet ou à l'administrateur"
    assert _pieces(session, cabinet) == [] and stockage == {}
    # Sa propre formation, oui.
    corps = _ranger(client, cabinet, "Formation - Claire DUBOIS.pdf", headers=_entetes(moi)).json()
    assert corps["statut"] == "range" and corps["utilisateur_id"] == str(moi.id)


def test_lecteur_seul_403_et_autre_reseau_404(session, client, stockage, doubles):
    chef = make_utilisateur(session, cabinet=None, role_global="responsable_reseau")
    cabinet = make_cabinet(session, reseau=make_reseau(session, responsable_id=chef.id))
    assert _ranger(client, cabinet, "Statuts.pdf", headers=_entetes(chef)).status_code == 403
    autre = make_cabinet(session)
    assert _ranger(client, autre, "Statuts.pdf", headers=_entetes(chef)).status_code == 404
    assert _pieces(session, cabinet) == [] and stockage == {}


def test_fichier_hors_liste_blanche_422(session, client, admin, stockage, doubles):
    cabinet = make_cabinet(session)
    r = client.post(
        f"/api/v1/cabinets/{cabinet.id}/pieces/rangement",
        files={"fichier": ("x.exe", b"MZ", "application/octet-stream")},
    )
    assert r.status_code == 422


@pytest.mark.parametrize("nom", ["scan_0012.pdf", "Casier judiciaire - Julien MARTIN.pdf",
                                 "Statuts et organigramme.pdf"])
def test_scan_sans_nom_parlant_jamais_a_l_ocr(session, client, admin, stockage, doubles, nom):
    """Un fichier sans couche texte ne
    part à l'OCR que si son nom le range déjà hors casier ; sinon « à ranger »
    ligne par ligne, rien stocké, rien envoyé."""
    cabinet = make_cabinet(session)
    make_utilisateur(session, cabinet=cabinet, role="titulaire", nom="MARTIN", prenom="Julien")
    _declarer_coa(client, cabinet)
    doubles.cle = True
    doubles.texte = ""
    corps = _ranger(client, cabinet, nom).json()
    assert corps["statut"] == "a_ranger" and corps["piece_id"] is None
    assert corps["motif"] == (
        "Document scanné sans texte : déposez-le depuis sa ligne de la checklist"
    )
    assert not any(a[0] in ("ocr", "extraire", "modele") for a in doubles.appels)
    assert _pieces(session, cabinet) == [] and stockage == {}


def test_extraction_en_panne_brouillon_manuel(session, client, admin, stockage, doubles,
                                              monkeypatch):
    """Le rangement trouvé n'est pas perdu, la pièce se
    dépose en lecture manuelle."""
    from app.services import mistral_ocr

    def en_panne(texte, code):
        raise mistral_ocr.ErreurMistral("panne")

    monkeypatch.setattr(f"{ROUTEUR}.lecture.lire_depuis_texte", en_panne)
    cabinet = make_cabinet(session)
    _declarer_coa(client, cabinet)
    doubles.cle = True
    doubles.texte = "Extrait Kbis"
    corps = _ranger(client, cabinet, "Extrait Kbis.pdf").json()
    assert (corps["statut"], corps["mode"], corps["valeurs_lues"]) == ("range", "manuel", {})
    assert session.get(PieceCabinet, corps["piece_id"]).etat == "lue"


def test_le_nom_range_est_sur(session, client, admin, stockage, doubles):
    """Même règle qu'aux pièces du dossier (`nom_de_piece_sur`) : ni chemin, ni caractère bidirectionnel."""
    cabinet = make_cabinet(session)
    _declarer_coa(client, cabinet)
    doubles.texte = ""
    corps = _ranger(client, cabinet, "../../Extrait ‮Kbis.pdf").json()
    assert corps["nom_fichier"] == "Extrait Kbis.pdf"
    assert session.get(PieceCabinet, corps["piece_id"]).nom_fichier == "Extrait Kbis.pdf"
