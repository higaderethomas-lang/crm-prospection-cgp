"""Conformité du cabinet CIF : pièces exigées, seuils, formation, ORIAS."""

from datetime import date, datetime, timezone
from decimal import Decimal

from app.models.conformite_cabinet import PieceCabinet
from app.services.conformite_cabinet.evaluation import controles_legaux, evaluer
from app.services.conformite_cabinet.mappage import (
    AGREMENTS,
    HEURES_FORMATION,
    SEUILS_RC_PRO,
    agrements_detenus,
    bloc_de,
    pieces_exigees,
)
from tests.factories import make_cabinet, make_utilisateur

AUJOURDHUI = date(2026, 9, 15)


def _cabinet(session, *agrements, **champs):
    cabinet = make_cabinet(session)
    for a in agrements:
        setattr(cabinet, f"agrement_{a}", True)
    for cle, valeur in champs.items():
        setattr(cabinet, cle, valeur)
    session.flush()
    return cabinet


def _codes(cabinet):
    return [p.code for p, _ in pieces_exigees(cabinet)]


def _formation(session, cabinet, utilisateur, heures):
    piece = PieceCabinet(
        cabinet_id=cabinet.id, type_piece="formation", etat="validee",
        fichier_cle="pieces-cabinet/f.pdf", nom_fichier="f.pdf", mime="application/pdf",
        taille_octets=10, depose_le=datetime(2025, 5, 1, tzinfo=timezone.utc),
        utilisateur_id=utilisateur.id, heures=Decimal(heures),
        date_document=date(2025, 5, 1), statuts_couverts=["cif"],
    )
    session.add(piece)
    session.flush()


def test_constantes_cif():
    assert AGREMENTS == ("cif", "coa", "carte_t")
    assert SEUILS_RC_PRO["cif"] == (150_000, 300_000)
    assert HEURES_FORMATION["cif"] == 7


def test_cif_seul_exige_le_socle(session):
    cabinet = _cabinet(session, "cif", encaisse_des_fonds=False)
    codes = set(_codes(cabinet))
    assert {
        "attestation_orias", "rc_pro", "classification_lcbft", "kbis",
        "programme_activite", "garantie_financiere", "formation",
    } <= codes
    assert not {"attestation_habilitation", "analyse_marche"} & codes


def test_cif_et_coa_range_les_pieces_communes_sous_cif(session):
    cabinet = _cabinet(session, "cif", "coa")
    detenus = agrements_detenus(cabinet)
    blocs = {p.code: bloc_de(ag, detenus, p) for p, ag in pieces_exigees(cabinet)}
    assert blocs["programme_activite"] == "cif"
    assert blocs["attestation_orias"] == "cif"
    assert blocs["rc_pro"] == "cif"
    assert blocs["kbis"] == "socle"


def test_rc_pro_seuils_cif(session):
    cabinet = _cabinet(session, "cif")
    raisons = controles_legaux(
        "rc_pro", {"montant_sinistre": 100_000, "montant_annee": 300_000}, cabinet, ["cif"],
        AUJOURDHUI,
    )
    assert len(raisons) == 1
    assert "100 000 €" in raisons[0] and "< 150 000 €" in raisons[0] and "(CIF)" in raisons[0]


def test_formation_cif_7h(session):
    cabinet = _cabinet(session, "cif")
    sept = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    six = make_utilisateur(session, cabinet, role="conseiller", nom="Martin", prenom="Sophie")
    _formation(session, cabinet, sept, "7")
    _formation(session, cabinet, six, "6")
    ligne = next(
        l for b in evaluer(session, cabinet, AUJOURDHUI).blocs for l in b.lignes
        if l.code == "formation_cif"
    )
    statuts = {d["libelle"]: d["statut"] for d in ligne.detail}
    assert statuts == {"Paul Dupont": "conforme", "Sophie Martin": "incomplet"}
    assert ligne.libelle == "Formation CIF 2025 : 1 personne sur 2 à 7 h"


def test_orias_sans_categorie_cif(session):
    cabinet = _cabinet(session, "cif", "coa")
    raisons = controles_legaux(
        "attestation_orias", {"categories": ["coa"]}, cabinet, ["cif", "coa"], AUJOURDHUI
    )
    assert raisons == ["Attestation ORIAS : catégorie CIF absente"]


def test_coa_seul_liste_inchangee(session):
    cabinet = _cabinet(session, "coa", encaisse_des_fonds=False)
    assert _codes(cabinet) == [
        "attestation_orias", "rc_pro", "adhesion_association", "formation",
        "classification_lcbft", "procedures_internes", "registre_reclamations",
        "politique_conflits", "registre_rgpd", "conventions_partenaires", "kbis", "statuts",
        "organigramme", "casier_judiciaire",
    ]
    cabinet.encaisse_des_fonds = True
    session.flush()
    assert "garantie_financiere" in _codes(cabinet)


def test_registre_orias_controle_aussi_la_categorie_cif():
    from app.services.registre_orias import INSCRIT, CategorieOrias, InscriptionOrias, alertes_cabinet

    inscrit = InscriptionOrias(
        numero="26000011", siren="999000011", denomination=None, statut=INSCRIT,
        consulte_le="2026-09-15", categories=(CategorieOrias("COA", "COA", INSCRIT),),
    )
    assert alertes_cabinet(inscrit, ["cif"]) == [
        "Registre ORIAS : catégorie CIF absente au registre (le n° 26000011 porte COA)"
    ]
    assert alertes_cabinet(inscrit, ["cif", "coa"]) == alertes_cabinet(inscrit, ["cif"])


def test_lecture_reconnait_le_statut_cif():
    from app.services.conformite_cabinet.lecture import _normaliser_statuts

    assert _normaliser_statuts(["Formation AMF", "IAS"]) == ["cif", "coa"]


def _adhesion(session, cabinet, association, numero="A123"):
    from app.services.conformite_cabinet.validation import _ecrire_fiche

    piece = PieceCabinet(
        cabinet_id=cabinet.id, type_piece="adhesion_association", etat="validee",
        fichier_cle="pieces-cabinet/a.pdf", nom_fichier="a.pdf", mime="application/pdf",
        taille_octets=10,
    )
    _ecrire_fiche(cabinet, piece, {"association": association, "numero_adherent": numero})


def test_adhesion_endya_ne_change_pas_l_association_cif(session):
    cabinet = _cabinet(session, "cif", association_cif="anacofi", numero_adherent_cif="X1")
    _adhesion(session, cabinet, "Endya")
    assert cabinet.association_cif == "anacofi"
    assert cabinet.numero_adherent_cif == "X1"


def test_adhesion_cncef_renseigne_la_fiche_cif(session):
    cabinet = _cabinet(session, "cif")
    _adhesion(session, cabinet, "CNCEF Patrimoine")
    assert cabinet.association_cif == "cncef"
    assert cabinet.numero_adherent_cif == "A123"
    assert cabinet.association is None and cabinet.numero_cncef is None


def test_adhesion_coa_seul_inchangee(session):
    cabinet = _cabinet(session, "coa")
    _adhesion(session, cabinet, "Endya")
    assert cabinet.association == "endya" and cabinet.numero_cncef == "A123"
    assert cabinet.association_cif is None and cabinet.numero_adherent_cif is None
