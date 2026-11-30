"""L'état civil lu sur une pièce d'identité : UN prénom d'usage, les autres
au bilan, et la casse d'écriture (défaut constaté en usage réel).

Ce que le défaut donnait : une carte d'identité déposée, la lecture
acceptée, et un prénom d'usage qui valait « BERNARD ANDRE » sur la carte du
pipe comme en tête de fiche. Deux causes en une : la pièce porte l'état
civil COMPLET là où `personne.prenom` est le prénom d'usage, et la
casse d'une pièce est celle d'une machine.

Les fixtures sont fictives. Le client « Bernard André Lefevre » sert deux fois : deux
prénoms à séparer, et un « ANDRE » sans accent que la translittération de
la pièce ne rendra jamais.
"""


import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.crm import FichePatrimoniale
from app.models.depot import PropositionExtraction
from app.services import mistral_ocr
from app.services.lecture_pieces import mrz as mod_mrz
from app.services.lecture_pieces.etat_civil import (
    casse_nom_propre,
    decouper_prenoms,
)
from tests.factories import make_personne
from tests.pieces_echantillons import AUJOURDHUI, _pdf_sans_texte, mrz_td1
from tests.test_ocr_propositions import _piece

# Le client fictif de tout ce fichier.
NOM = "LEFEVRE"
PRENOMS = "BERNARD ANDRE"


class TestDecouperPrenoms:
    """`personne.prenom` est le prénom d'USAGE : le premier de la pièce, et
    lui seul.

    LE RESTE N'A PLUS DE DESTINATION (deuxième et troisième prénoms
    supprimés, aucun partenaire ne les exige) : la case du bilan qui les recevait est retirée. La découpe, elle, reste -
    c'est elle qui empêche « BERNARD ANDRE » d'atterrir entier dans le prénom
    d'usage, le défaut d'origine."""

    def test_deux_prenoms_de_la_mrz_se_separent(self):
        """Le défaut d'origine, dans sa forme la plus courte."""
        lue = mod_mrz.lire_mrz(mrz_td1(nom=NOM, prenoms=PRENOMS), AUJOURDHUI)
        assert lue is not None
        assert decouper_prenoms(lue.prenoms) == ("Bernard", "Andre")

    def test_un_seul_prenom_ne_laisse_rien_de_cote(self):
        assert decouper_prenoms("JULIEN") == ("Julien", None)

    def test_les_autres_prenoms_se_lisent_separes_par_des_virgules(self):
        """La fonction rend toujours les deux moitiés : elle sert d'abord à
        ISOLER l'usage, et son second retour n'est plus consommé. Le tenir ici
        garde la découpe vérifiable, et rebrancher une destination un jour ne
        demandera pas de la réécrire."""
        decoupe = decouper_prenoms("BERNARD ANDRE MARCEL")
        assert decoupe == ("Bernard", "Andre, Marcel")

    def test_un_prenom_compose_reste_un_seul_prenom(self):
        """Le trait d'union tient les deux moitiés ensemble : c'est le
        prénom d'usage entier, pas un prénom et un second prénom."""
        assert decouper_prenoms("JEAN-PAUL MARIE") == ("Jean-Paul", "Marie")

    def test_une_virgule_de_la_piece_separe_comme_un_blanc(self):
        """Une bande de lecture automatique sépare par des chevrons, un OCR
        de la zone imprimée rend parfois des virgules : même découpe."""
        assert decouper_prenoms("BERNARD, ANDRE") == ("Bernard", "Andre")

    def test_rien_a_lire_ne_propose_rien(self):
        assert decouper_prenoms(None) == (None, None)
        assert decouper_prenoms("   ") == (None, None)

    def test_les_accents_de_la_piece_ne_s_inventent_pas(self):
        """Limite assumée : une pièce translittère, « ANDRE » y vaut peut-être
        « André » et rien dans le document ne permet de trancher. On rend ce
        qui est écrit ; le conseiller corrige sur la fiche, qui fait foi."""
        assert decouper_prenoms("ANDRE") == ("Andre", None)


class TestCasseNomPropre:
    """Une capitale par mot, le reste en bas de casse. Ce que l'écran fait
    des capitales est son affaire (`frontend/src/lib/noms.ts`)."""

    def test_un_nom_simple(self):
        assert casse_nom_propre("LEFEVRE") == "Lefevre"

    def test_un_nom_compose_garde_ses_deux_capitales(self):
        assert casse_nom_propre("DUPONT-DURAND") == "Dupont-Durand"

    def test_la_lettre_apres_l_apostrophe_reprend_la_capitale(self):
        assert casse_nom_propre("O'BRIEN") == "O'Brien"

    def test_l_apostrophe_d_un_nom_italien_aussi(self):
        assert casse_nom_propre("D'ANGELO") == "D'Angelo"

    def test_l_apostrophe_typographique_vaut_l_apostrophe_droite(self):
        assert casse_nom_propre("O’BRIEN") == "O’Brien"

    def test_une_particule_reste_en_bas_de_casse(self):
        """Règle : les particules d'une liste fermée s'écrivent en bas de
        casse, l'article qui suit garde sa capitale (usage français,
        « de La Rochefoucauld »)."""
        attendu = "de La Rochefoucauld-Montmorency"
        assert casse_nom_propre("DE LA ROCHEFOUCAULD-MONTMORENCY") == attendu

    def test_une_particule_neerlandaise_aussi(self):
        assert casse_nom_propre("VAN DEN BERG") == "van den Berg"

    def test_les_accents_deja_presents_survivent(self):
        """La casse se pose SUR les accents : une pièce qui les porte (la
        zone imprimée d'un passeport, un avis) ne les perd pas ici."""
        assert casse_nom_propre("DÉSIRÉ") == "Désiré"

    def test_rien_a_lire_ne_rend_rien(self):
        assert casse_nom_propre(None) is None
        assert casse_nom_propre("  ") is None


class ClientFactice:
    """Le fournisseur d'OCR, qui rend l'état civil tel qu'il est imprimé sur
    une carte : tout en capitales, tous les prénoms dans le même champ."""

    def __init__(self, *args, **kwargs):
        pass

    def ocr(self, contenu, mime):
        return "peu importe : c'est `extraire` qui rend les champs"

    def extraire(self, texte, schema):
        return {
            "nom": NOM,
            "prenom": PRENOMS,
            "date_naissance": "1962-03-04",
            "date_expiration": None,
        }


@pytest.fixture
def ocr_de_carte(monkeypatch):
    monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientFactice)
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")
    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.lire_piece",
        # PDF structurellement VALIDE (fix round 2/3, `lecture_pdf_bornee`
        # l'exige) mais sans couche texte : la bande MRZ locale ne doit pas
        # se lire, sinon la cascade ne tomberait jamais sur `ClientFactice`
        # et ces tests ne vérifieraient plus l'OCR qu'ils exercent.
        lambda chemin: _pdf_sans_texte(),
    )


class TestExtractionDeLaPiece:
    """La découpe se fait sur la PROPOSITION : ce que le conseiller lit
    avant d'accepter est exactement ce qui sera écrit."""

    def test_l_analyse_rend_le_prenom_d_usage_SEUL(self, ocr_de_carte):
        """Le coeur du sujet : la pièce porte « BERNARD ANDRE », la
        proposition ne porte que « Bernard ». Les prénoms suivants ne sont
        pas proposés - ils n'ont plus de case où aller - mais ils ne
        contaminent pas non plus le prénom d'usage."""
        champs = mistral_ocr.analyser_piece(
            b"%PDF-1.4 carte", "application/pdf", "piece_identite"
        )
        assert champs["nom"] == "Lefevre"
        assert champs["prenom"] == "Bernard"
        assert "personne1.autresPrenoms" not in champs

    def test_aucune_cible_ne_vise_les_autres_prenoms(self):
        cibles = mistral_ocr.CIBLES_PAR_TYPE["piece_identite"]
        assert "prenom" in cibles
        assert "personne1.autresPrenoms" not in cibles


class TestGatePrenoms:
    """Le clic du conseiller, et où chaque valeur atterrit."""

    def _analyser(self, client, session, personne=None):
        personne = personne or make_personne(session, nom="Lefevre")
        piece = _piece(session, personne.id, type_piece="piece_identite")
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 200, reponse.text
        return personne, {e["champ"]: e for e in reponse.json()["elements"]}

    def test_le_bandeau_montre_ce_qui_sera_ecrit(
        self, client: TestClient, session: SessionSql, ocr_de_carte
    ):
        _, par_champ = self._analyser(client, session)
        assert par_champ["prenom"]["valeur"] == "Bernard"
        assert "personne1.autresPrenoms" not in par_champ

    def test_accepter_ecrit_l_usage_sur_la_personne_et_RIEN_au_bilan(
        self, client: TestClient, session: SessionSql, ocr_de_carte
    ):
        personne, par_champ = self._analyser(client, session)
        assert (
            client.post(
                f"/api/v1/propositions-extraction/{par_champ['prenom']['id']}"
                "/accepter"
            ).status_code
            == 200
        )
        session.expire_all()
        # Le prénom d'usage, celui des listes, de la recherche et des mails.
        assert personne.prenom == "Bernard"
        # Et rien n'a été écrit au bilan pour les prénoms suivants : accepter
        # une pièce ne crée plus de fiche patrimoniale pour eux seuls.
        fiche = session.get(FichePatrimoniale, personne.id)
        assert (fiche.donnees if fiche else {}).get("personne1", {}).get(
            "autresPrenoms"
        ) is None

    def test_le_prenom_d_usage_deja_en_place_ne_se_repropose_pas(
        self, client: TestClient, session: SessionSql, ocr_de_carte
    ):
        """La garde « déjà en place, pas reproposé » retrouve son sens : avant la découpe, une fiche
        déjà juste se voyait reproposer « BERNARD ANDRE » à chaque passe."""
        personne = make_personne(session, nom="Lefevre", prenom="Bernard")
        _, par_champ = self._analyser(client, session, personne)
        assert "prenom" not in par_champ

    def test_une_fiche_qui_PORTE_deja_des_autres_prenoms_les_garde(
        self, client: TestClient, session: SessionSql, ocr_de_carte
    ):
        """La clé reste STOCKÉE sur les fiches qui la portent : elle est
        déployée, et l'analyse d'une pièce ne doit ni la reproposer ni
        l'effacer. Elle cesse d'être saisie, elle ne disparaît pas des
        fiches d'hier."""
        personne = make_personne(session, nom="Lefevre")
        session.add(
            FichePatrimoniale(
                personne_id=personne.id,
                donnees={"personne1": {"autresPrenoms": "Andre"}},
            )
        )
        session.flush()
        _, par_champ = self._analyser(client, session, personne)
        assert "personne1.autresPrenoms" not in par_champ
        session.expire_all()
        donnees = session.get(FichePatrimoniale, personne.id).donnees
        assert donnees["personne1"]["autresPrenoms"] == "Andre"

    def test_rien_ne_s_ecrit_avant_le_clic(
        self, client: TestClient, session: SessionSql, ocr_de_carte
    ):
        personne, _ = self._analyser(client, session)
        session.expire_all()
        # Le prénom de la fiche, celui d'avant le dépôt, n'a pas bougé.
        assert personne.prenom == "Julien"
        assert session.get(FichePatrimoniale, personne.id) is None
        # Bornée à CETTE personne. Sans le filtre, le compte
        # portait sur toute la table et virait au rouge sur une base de
        # développement qui porte des propositions déjà tranchées : un test
        # qui dépend des données d'à côté ne dit plus rien de son sujet.
        #
        # La gate garde tout ici : ce que le fournisseur d'OCR rend (nom,
        # prénom, date de naissance) attend le clic. Seuls les trois champs
        # que la BANDE vérifie s'écrivent seuls, et la pièce de ce test n'a pas de bande lisible.
        assert (
            session.execute(
                sa.select(sa.func.count(PropositionExtraction.id)).where(
                    PropositionExtraction.personne_id == personne.id,
                    PropositionExtraction.statut != "proposee",
                )
            ).scalar_one()
            == 0
        )
