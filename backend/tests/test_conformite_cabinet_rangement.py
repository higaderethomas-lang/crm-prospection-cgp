"""Rangement d'une pièce déposée en lot (dépôt groupé, 2026-11-02) : le type,
la personne, le partenaire. Jamais de réseau : l'étage 2 est doublé."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app.services.conformite_cabinet import rangement
from app.services.conformite_cabinet.mappage import PIECES

TOUS = [p.code for p in PIECES]
MARTIN = (uuid.uuid4(), "Julien", "MARTIN")
DUBOIS = (uuid.uuid4(), "Claire", "DUBOIS")
LEROY = (uuid.uuid4(), "Paul", "LEROY")
MOREAU = (uuid.uuid4(), "Paul", "MOREAU")
HORIZON = (uuid.uuid4(), "Horizon AM")
BELVEDERE = (uuid.uuid4(), "Belvedere Gestion")


@pytest.fixture(autouse=True)
def sans_cle(monkeypatch):
    """Par défaut, pas de clé : l'étage 1 seul."""
    monkeypatch.setattr(rangement, "configure", lambda: False)


def _ranger(nom_fichier, texte="", codes=None, personnes=None, partenaires=None):
    return rangement.ranger(
        nom_fichier,
        texte,
        TOUS if codes is None else codes,
        [MARTIN] if personnes is None else personnes,
        [HORIZON] if partenaires is None else partenaires,
    )


# --- Étage 1 : le nom du fichier -------------------------------------------

NOMS = [
    ("Attestation ORIAS 2026.pdf", "attestation_orias"),
    ("Attestation RC pro 2026-2027.pdf", "rc_pro"),
    ("attestation_rc_pro.pdf", "rc_pro"),
    ("Responsabilité civile professionnelle.pdf", "rc_pro"),
    ("Extrait Kbis.pdf", "kbis"),
    ("Statuts.pdf", "statuts"),
    ("Organigramme.pdf", "organigramme"),
    ("Casier judiciaire.pdf", "casier_judiciaire"),
    ("Bulletin n°3.pdf", "casier_judiciaire"),
    ("Attestation habilitation carte T.pdf", "attestation_habilitation"),
    ("Formation DDA 15h 2026.pdf", "formation"),
    ("Adhésion 2026.pdf", "adhesion_association"),
    ("Garantie financière.pdf", "garantie_financiere"),
    ("Attestation de non-maniement de fonds.pdf", "garantie_financiere"),
    ("Classification des risques LCB-FT.pdf", "classification_lcbft"),
    ("Procédures internes.pdf", "procedures_internes"),
    ("Registre et procédure des réclamations.pdf", "registre_reclamations"),
    ("Politique et registre des conflits d'intérêts.pdf", "politique_conflits"),
    ("Registre RGPD et mentions d'information.pdf", "registre_rgpd"),
    ("Convention de courtage Horizon AM.pdf", "conventions_partenaires"),
    ("Analyse de marché 2026.pdf", "analyse_marche"),
    ("Programme d'activité CIF.pdf", "programme_activite"),
]


@pytest.mark.parametrize(("nom", "code"), NOMS)
def test_code_par_nom_de_fichier(nom, code):
    assert _ranger(nom).code == code


def test_tous_les_codes_ont_un_motif():
    assert {code for _nom, code in NOMS} == set(TOUS)


# --- Étage 1 : le titre du texte -------------------------------------------

BANDEAU = "SPÉCIMEN DE TEST : DOCUMENT FICTIF\n"
TITRES = [
    ("Attestation d'immatriculation\nNuméro ORIAS 22 001 234", "attestation_orias"),
    ("Attestation d'assurance de responsabilité civile\nprofessionnelle", "rc_pro"),
    ("Extrait K bis\nGreffe", "kbis"),
    ("Statuts de la société\nArticle 1", "statuts"),
    ("Organigramme\nPrésident", "organigramme"),
    ("Bulletin n° 3 du casier judiciaire\nNom MARTIN", "casier_judiciaire"),
    ("Attestation d'habilitation (carte T)\nPersonne habilitée", "attestation_habilitation"),
    ("Attestation de formation continue (DDA)\nDurée 15 heures", "formation"),
    ("Attestation d'adhésion à une association professionnelle", "adhesion_association"),
    ("Attestation de garantie financière\nMontant 115 000", "garantie_financiere"),
    ("Classification des risques LCB-FT\nDocument interne", "classification_lcbft"),
    ("Recueil des procédures internes\nVersion 2026", "procedures_internes"),
    ("Procédure et registre des réclamations\nRegistre 2026", "registre_reclamations"),
    ("Politique de gestion des conflits d'intérêts\nRegistre", "politique_conflits"),
    ("Registre des traitements et mentions d'information", "registre_rgpd"),
    ("Convention de distribution et de courtage\nHorizon AM", "conventions_partenaires"),
    ("Traçabilité de l'analyse de marché\nAssureurs comparés", "analyse_marche"),
]


@pytest.mark.parametrize(("texte", "code"), TITRES)
def test_code_par_titre_du_texte(texte, code):
    assert _ranger("scan_0042.pdf", BANDEAU + texte).code == code


def test_le_titre_l_emporte_sur_le_corps():
    texte = BANDEAU + "Statuts de la société\nArticle 2. Objet : formation et conseil."
    assert _ranger("document.pdf", texte).code == "statuts"


def test_le_nom_du_fichier_l_emporte_sur_le_texte():
    assert _ranger("Statuts.pdf", "Organigramme\nPrésident").code == "statuts"


def test_information_n_est_pas_formation():
    assert _ranger("Mentions d'information.pdf").code is None


def test_egalite_non_tranchee():
    r = _ranger("Statuts et organigramme.pdf")
    assert r.code is None
    assert sorted(r.candidats) == ["organigramme", "statuts"]
    assert r.certitude == "a_confirmer"
    assert r.motif


def test_egalite_sur_une_meme_ligne_du_texte():
    r = _ranger("document.pdf", "Statuts et organigramme du cabinet\nArticle 1")
    assert r.code is None
    assert sorted(r.candidats) == ["organigramme", "statuts"]


def test_rien_de_reconnu():
    r = _ranger("scan_0042.pdf", "Bonjour")
    assert r.code is None
    assert r.candidats == []
    assert r.motif == "Type de pièce non reconnu"


def test_code_non_exige_motif():
    codes = [c for c in TOUS if c != "garantie_financiere"]
    r = _ranger("Garantie financière.pdf", codes=codes)
    assert r.code is None
    assert r.motif == (
        "Pièce non demandée pour ce cabinet : "
        "Garantie financière ou attestation de non-maniement de fonds"
    )


def test_seuls_les_codes_exiges_sont_candidats():
    """« Formation adhésion » : l'adhésion n'est pas exigée, la formation l'est."""
    codes = [c for c in TOUS if c != "adhesion_association"]
    assert _ranger("Formation adhesion.pdf", codes=codes).code == "formation"


# --- Personne --------------------------------------------------------------


def test_personne_unique_au_cabinet():
    r = _ranger("Formation DDA 2026.pdf", personnes=[MARTIN])
    assert r.code == "formation"
    assert r.utilisateur_id == MARTIN[0]
    assert r.certitude == "a_confirmer"


def test_personne_unique_nommee_est_sure():
    r = _ranger("Formation DDA 2026 - Julien MARTIN.pdf", personnes=[MARTIN])
    assert r.utilisateur_id == MARTIN[0]
    assert r.certitude == "sure"


def test_deux_personnes_aucune_nommee():
    r = _ranger("Formation DDA 2026.pdf", personnes=[MARTIN, DUBOIS])
    assert r.code == "formation"
    assert r.utilisateur_id is None
    assert r.certitude == "a_confirmer"
    assert r.motif == "Personne concernée non retrouvée"


def test_nom_trouve_dans_le_nom_du_fichier():
    r = _ranger("Formation DDA - Dubois.pdf", personnes=[MARTIN, DUBOIS])
    assert r.utilisateur_id == DUBOIS[0]
    assert r.certitude == "sure"


def test_nom_trouve_dans_le_texte_sans_accent_mots_entiers():
    texte = "Attestation de formation continue\nStagiaire Claire Dubois"
    r = _ranger("scan.pdf", texte, personnes=[MARTIN, DUBOIS])
    assert r.utilisateur_id == DUBOIS[0]


def test_nom_dans_un_autre_mot_ne_compte_pas():
    texte = "Attestation de formation continue\nStagiaire MARTINSON"
    r = _ranger("scan.pdf", texte, personnes=[MARTIN, DUBOIS])
    assert r.utilisateur_id is None


def test_le_prenom_departage_un_homonyme():
    leroy_bis = (uuid.uuid4(), "Claire", "LEROY")
    r = _ranger("Formation - Paul LEROY.pdf", personnes=[LEROY, leroy_bis])
    assert r.utilisateur_id == LEROY[0]


def test_prenom_seul_ne_suffit_pas():
    r = _ranger("Formation - Paul.pdf", personnes=[LEROY, MOREAU])
    assert r.utilisateur_id is None


def test_casier_trouve_sa_personne():
    texte = "Bulletin n° 3 du casier judiciaire\nNom DUBOIS\nPrénom Claire"
    r = _ranger("scan.pdf", texte, personnes=[MARTIN, DUBOIS])
    assert (r.code, r.utilisateur_id) == ("casier_judiciaire", DUBOIS[0])


def test_aucune_personne_au_cabinet():
    r = _ranger("Formation DDA.pdf", personnes=[])
    assert r.utilisateur_id is None
    assert r.certitude == "a_confirmer"


def test_piece_sans_personne_n_en_porte_pas():
    r = _ranger("Statuts - Julien MARTIN.pdf", personnes=[MARTIN])
    assert r.utilisateur_id is None
    assert r.certitude == "sure"


# --- Partenaire ------------------------------------------------------------


def test_partenaire_trouve():
    r = _ranger("Convention de courtage.pdf", "Convention de courtage\nEntre Belvedere Gestion et",
                partenaires=[HORIZON, BELVEDERE])
    assert r.code == "conventions_partenaires"
    assert r.assureur_id == BELVEDERE[0]
    assert r.certitude == "sure"


def test_partenaire_absent():
    r = _ranger("Convention de courtage - Assureur Fictif Vie.pdf", partenaires=[HORIZON])
    assert r.code == "conventions_partenaires"
    assert r.assureur_id is None
    assert r.certitude == "a_confirmer"
    assert r.motif == "Partenaire non retrouvé parmi les assureurs du cabinet"


def test_partenaire_seul_n_est_pas_choisi_par_defaut():
    """Contrairement à la personne : une convention d'un assureur hors
    périmètre ne se pose pas sur le seul partenaire du cabinet."""
    r = _ranger("Convention de courtage.pdf", partenaires=[HORIZON])
    assert r.assureur_id is None


# --- Étage 2 : le modèle ----------------------------------------------------


class FauxModele:
    def __init__(self, reponse=None, erreur=None):
        self.reponse, self.erreur, self.demandes = reponse, erreur, []

    @property
    def messages(self):
        return self

    def create(self, **demande):
        self.demandes.append(demande)
        if self.erreur:
            raise self.erreur
        texte = json.dumps(self.reponse)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=texte)])


@pytest.fixture
def modele(monkeypatch):
    def poser(reponse=None, erreur=None):
        faux = FauxModele(reponse, erreur)
        monkeypatch.setattr(rangement, "configure", lambda: True)
        monkeypatch.setattr(rangement, "_client", lambda: faux)
        return faux

    return poser


def test_llm_non_configure_etage_1_seul(monkeypatch):
    monkeypatch.setattr(rangement, "_client", lambda: pytest.fail("aucun appel sans clé"))
    assert _ranger("scan.pdf", "Bonjour").code is None


def test_llm_tranche_ce_que_l_etage_1_laisse(modele):
    faux = modele({"code": "statuts"})
    r = _ranger("scan.pdf", "Acte constitutif de la société")
    assert r.code == "statuts"
    assert r.certitude == "a_confirmer"
    assert len(faux.demandes) == 1


def test_llm_pas_consulte_si_l_etage_1_a_tranche(modele):
    faux = modele({"code": "kbis"})
    assert _ranger("Statuts.pdf").code == "statuts"
    assert faux.demandes == []


def test_llm_hors_des_codes_exiges_ignore(modele):
    modele({"code": "garantie_financiere"})
    codes = [c for c in TOUS if c != "garantie_financiere"]
    assert _ranger("scan.pdf", "Bonjour", codes=codes).code is None


def test_llm_en_erreur_ne_leve_pas(modele):
    modele(erreur=RuntimeError("injoignable"))
    r = _ranger("Statuts et organigramme.pdf")
    assert r.code is None
    assert sorted(r.candidats) == ["organigramme", "statuts"]


def test_llm_jamais_sur_un_casier(modele):
    """RGPD art. 10 : un texte qui parle de casier judiciaire ne part pas au modèle."""
    faux = modele({"code": "statuts"})
    _ranger("scan.pdf", "Statuts et organigramme\nextrait du casier judiciaire")
    assert faux.demandes == []


# --- L'en-tête n'est pas le titre ----------------------


def test_rc_pro_sous_un_en_tete_orias():
    texte = ("ARDOISE PATRIMOINE - SAS - ORIAS 12345678\nAttestation d'assurance\n"
             "Responsabilite civile professionnelle")
    assert _ranger("scan.pdf", texte).code == "rc_pro"


def test_convention_sous_un_en_tete_association():
    texte = ("Cabinet Ardoise, membre de l'association CNCEF\nConvention de courtage\n"
             "Entre Horizon AM et le cabinet")
    r = _ranger("scan.pdf", texte)
    assert (r.code, r.assureur_id) == ("conventions_partenaires", HORIZON[0])


def test_orias_et_association_seuls_ne_font_un_titre_qu_au_nom_du_fichier():
    assert _ranger("scan.pdf", "N° ORIAS : 22 001 234\nBonjour").code is None
    assert _ranger("scan.pdf", "Association CNCEF\nBonjour").code is None
    assert _ranger("ORIAS.pdf").code == "attestation_orias"
    assert _ranger("Association CNCEF 2026.pdf").code == "adhesion_association"


def test_ligne_d_identifiants_sautee():
    """« ORIAS 12345678 - RC pro conforme » est un pied de lettre, pas un titre."""
    texte = "ORIAS 12345678 - RC pro et garantie financière conformes\nStatuts de la société"
    assert _ranger("scan.pdf", texte).code == "statuts"


def test_nom_et_titre_en_desaccord_a_confirmer():
    r = _ranger("Statuts.pdf", BANDEAU + "Organigramme\nPrésident")
    assert r.code == "statuts"
    assert r.certitude == "a_confirmer"
    assert r.motif == "Le titre du document indique : Organigramme"


def test_nom_et_titre_d_accord_sur():
    r = _ranger("Statuts.pdf", BANDEAU + "Statuts de la société\nArticle 1")
    assert (r.code, r.certitude) == ("statuts", "sure")


def test_titre_que_le_corps_dement_a_confirmer():
    """Un titre isolé contre un autre type répété dans le corps : signal faible."""
    texte = ("Statuts\nRegistre des réclamations 2026\nRéclamation n° 1\n"
             "Réclamation n° 2\n")
    r = _ranger("scan.pdf", texte)
    assert (r.code, r.certitude) == ("statuts", "a_confirmer")


def test_titre_net_reste_sur():
    r = _ranger("scan.pdf", BANDEAU + "Extrait Kbis\nDénomination ACME\nSIREN 901 234 567")
    assert (r.code, r.certitude) == ("kbis", "sure")


def test_code_au_nom():
    exiges = set(TOUS)
    assert rangement.code_au_nom("Extrait Kbis.pdf", exiges) == "kbis"
    assert rangement.code_au_nom("scan_0042.pdf", exiges) is None
    assert rangement.code_au_nom("Statuts et organigramme.pdf", exiges) is None
    assert rangement.code_au_nom("Casier judiciaire.pdf", exiges) == "casier_judiciaire"


def test_llm_pas_appele_sans_texte(modele):
    """Le seul nom du fichier, déjà jugé, ne repart pas au modèle."""
    faux = modele({"code": "statuts"})
    assert _ranger("scan.pdf", "  ").code is None
    assert faux.demandes == []
