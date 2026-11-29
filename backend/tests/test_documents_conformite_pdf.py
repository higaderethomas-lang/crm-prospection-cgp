"""Les documents de conformité, lus sur le PDF RÉEL : le texte que le client
et le contrôleur ont sous les yeux, pas le HTML qui le précède.

- le rapport LCB-FT du SECOND membre d'un foyer ne doit pas dire son
  identité « non renseignée » quand le bilan du même jour l'imprime, ni
  laisser vide le préremplissage de son contrôle : `personne1` du bilan ne
  se lit pas quelle que soit la personne ;
- le rapport LCB-FT d'une personne MORALE ne la traite pas en personne
  physique (« Nationalité », PPE de la société) : SIRET, forme, siège,
  représentant et bénéficiaire effectif ;
- accords (pas de « Nationalité Non renseigné ») et formats du bilan
  (pas de « 2.5 » parts, de dates ISO, de pondération locative sans loyer).
"""

import io
from datetime import date
from decimal import Decimal

import pdfplumber
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import GelAvoirsImport
from app.models.crm import BeneficiaireEffectif, Personne
from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services import bilan_foyer, lcbft_declenchement
from app.services.reglementaire import rendre_pdf
from app.services.rapports import bilan, donnees_bilan, donnees_lcb_ft, rapport_lcb_ft
from tests.factories import (
    completer_fiche_cabinet, make_fiche_patrimoniale, make_foyer, make_personne,
)

AU = date(2026, 10, 20)


def _texte(html: str) -> str:
    """Le texte du PDF imprimé, blancs normalisés : une ligne coupée par la
    mise en page ne doit pas faire échouer une phrase."""
    with pdfplumber.open(io.BytesIO(rendre_pdf(html))) as document:
        texte = "\n".join(page.extract_text() or "" for page in document.pages)
    return " ".join(texte.replace(" ", " ").replace(" ", " ").split())


def _sans_registre(session: SessionSql) -> None:
    session.execute(sa.delete(GelAvoirsImport))
    session.flush()


def _cabinet(session: SessionSql) -> None:
    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))


# ==========================================================================
# Le second membre du foyer
# ==========================================================================


def _couple(session: SessionSql) -> tuple[Personne, Personne]:
    """Karine FERRAND porte le bilan du foyer ; l'état civil de Maxime VERDIER
    est saisi sur SA fiche (« Conjoint saisi sur cette fiche »), Maxime n'a
    pas de fiche propre."""
    karine = make_personne(session, prenom="Karine", nom="Ferrand")
    maxime = make_personne(session, prenom="Maxime", nom="Verdier")
    maxime.code_postal, maxime.ville = "33200", "Bordeaux"
    make_foyer(session, karine, maxime)
    make_fiche_patrimoniale(session, karine, {
        "personne1": {
            "prenom": "Karine", "nom": "Ferrand", "nationalite": "Française",
            "residenceFiscale": "france", "pieceIdentite": "Passeport",
            "ppe": False,
        },
        "personne2": {
            "prenom": "Maxime", "nom": "Verdier", "nationalite": "Française",
            "residenceFiscale": "hors_ue",
            "pieceIdentite": "Carte nationale d'identité", "numPiece": "MW1969",
            "ppe": False, "statutPro": "Salarié(e)",
        },
        "adresse": "7 rue Fondaudège", "codePostal": "33200", "ville": "Bordeaux",
        "tmi": "41",
    })
    return karine, maxime


class TestSecondMembreDuFoyer:
    def test_le_rapport_du_conjoint_imprime_son_identite(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _sans_registre(session)
        _cabinet(session)
        _, maxime = _couple(session)
        texte = _texte(rapport_lcb_ft.construire_html(
            donnees_lcb_ft.rassembler_client(session, utilisateur_dev, maxime, au=AU)
        ))
        assert "Nationalité Française" in texte
        assert "Résidence fiscale Hors Union européenne" in texte
        assert "Carte nationale d'identité n° MW1969" in texte
        assert "7 rue Fondaudège, 33200 Bordeaux" in texte
        identification = texte[:texte.index("CRIBLAGE DU REGISTRE")]
        assert "renseign" not in identification

    def test_le_controle_du_conjoint_se_preremplit_et_se_declenche(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        karine, maxime = _couple(session)
        de_martin = lcbft_declenchement.declenchement_client(
            session, utilisateur_dev, maxime
        )
        assert de_martin.prefill["residence_fiscale"] == "hors_ue"
        assert de_martin.prefill["situation_professionnelle"] == "salarie"
        assert "residence_fiscale_etrangere" in {m.motif for m in de_martin.motifs}
        # Le porteur garde la lecture du conjoint, inchangée.
        de_karen = lcbft_declenchement.declenchement_client(
            session, utilisateur_dev, karine
        )
        assert de_karen.prefill["residence_fiscale"] == "france"
        assert "residence_fiscale_etrangere_conjoint" in {
            m.motif for m in de_karen.motifs
        }

    def test_un_conjoint_saisi_sans_prenom_declenche_toujours(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """La lecture par membre exige le même prénom ; un fait qui déclenche
        saisi « sans prénom » chez le porteur ne se perd pas pour autant."""
        karine, maxime = _couple(session)
        make_fiche_patrimoniale(session, karine, {
            "personne1": {"prenom": "Karine", "residenceFiscale": "france"},
            "personne2": {"ppe": True, "residenceFiscale": "ue_eee"},
            "tmi": "41",
        })
        de_karen = lcbft_declenchement.declenchement_client(
            session, utilisateur_dev, karine
        )
        assert {"ppe_conjoint", "residence_fiscale_etrangere_conjoint"} <= {
            m.motif for m in de_karen.motifs
        }
        assert de_karen.prefill["ppe"] == "proche"


# ==========================================================================
# La personne morale
# ==========================================================================


def _societe(session: SessionSql, ppe_dirigeante: bool = False) -> Personne:
    karine = make_personne(session, prenom="Karine", nom="Ferrand")
    make_fiche_patrimoniale(session, karine, {
        "personne1": {
            "prenom": "Karine", "nom": "Ferrand", "nationalite": "Française",
            "residenceFiscale": "france", "ppe": ppe_dirigeante,
        },
        "societes": [{
            "id": "s-bellerive", "nom": "Bellerive Gestion", "forme": "SAS",
            "siret": "81245678900012", "activite": "Conseil de gestion",
            "siegeAdresse": "3 place Gambetta", "siegeCodePostal": "33000",
            "siegeCommune": "Bordeaux",
        }],
    })
    societe = Personne(
        cabinet_id=ID_CABINET_DEV, conseiller_id=ID_UTILISATEUR_DEV,
        statut="prospect", nature="morale", nom="Bellerive Gestion",
        dirigeant_id=karine.id, societe_origine_id="s-bellerive",
        code_postal="33200", ville="Bordeaux",
    )
    session.add(societe)
    session.flush()
    session.add(BeneficiaireEffectif(
        societe_id=societe.id, personne_id=karine.id, part_detenue=Decimal("100"),
    ))
    session.flush()
    return societe


def _rapport_societe(session, utilisateur, societe) -> str:
    _sans_registre(session)
    _cabinet(session)
    return _texte(rapport_lcb_ft.construire_html(
        donnees_lcb_ft.rassembler_client(session, utilisateur, societe, au=AU)
    ))


class TestPersonneMorale:
    def test_la_societe_s_identifie_en_personne_morale(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        texte = _rapport_societe(session, utilisateur_dev, _societe(session))
        assert "Dénomination Bellerive Gestion" in texte
        assert "Forme juridique SAS" in texte
        assert "SIRET 81245678900012" in texte
        assert "Siège 3 place Gambetta, 33000 Bordeaux" in texte
        # Une société n'a ni nationalité ni résidence fiscale de particulier.
        assert "Nationalité" not in texte
        assert "Résidence fiscale" not in texte
        assert "Date de naissance" not in texte

    def test_representant_et_beneficiaires_effectifs_sont_nommes(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        texte = _rapport_societe(session, utilisateur_dev, _societe(session))
        assert "Représentant légal Karine FERRAND, Représentant légal" not in texte
        assert "Représentant légal Karine FERRAND" in texte
        assert "BÉNÉFICIAIRES EFFECTIFS" in texte
        assert "Karine FERRAND 100 % du capital" in texte

    def test_la_detention_directe_de_l_audit_couvre_le_dirigeant(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le dirigeant naît bénéficiaire effectif sans part
        (`creer_societe`) : la société détenue à 100 % en direct ne doit pas
        dire « 0 % du capital couvert ». L'audit la porte."""
        societe = _societe(session)
        fiche = bilan_foyer.lire_bilan(
            session, utilisateur_dev, session.get(Personne, societe.dirigeant_id)
        )
        fiche["societes"][0]["parts"] = "100"
        make_fiche_patrimoniale(
            session, session.get(Personne, societe.dirigeant_id), fiche
        )
        session.execute(sa.update(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id
        ).values(part_detenue=None))
        session.flush()
        texte = _rapport_societe(session, utilisateur_dev, societe)
        assert "Karine FERRAND 100 % du capital" in texte

    def test_la_qualite_saisie_sur_la_fiche_societe_s_imprime(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        societe = _societe(session)
        make_fiche_patrimoniale(session, societe, {"qualiteRepresentant": "Présidente"})
        texte = _rapport_societe(session, utilisateur_dev, societe)
        assert "Représentant légal Karine FERRAND, présidente" in texte

    def test_la_ppe_se_lit_sur_les_personnes_physiques(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        texte = _rapport_societe(
            session, utilisateur_dev, _societe(session, ppe_dirigeante=True)
        )
        # Plus de « déclaré par le client » pour la société elle-même.
        assert "déclaré par le client" not in texte
        assert "ses bénéficiaires effectifs et son représentant légal" in texte
        assert "Karine FERRAND Oui, selon sa déclaration" in texte

    def test_sans_beneficiaire_effectif_le_manque_se_dit(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        societe = _societe(session)
        session.execute(sa.delete(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id
        ))
        session.flush()
        texte = _rapport_societe(session, utilisateur_dev, societe)
        assert "Aucun bénéficiaire effectif n'est rattaché à la société" in texte


# ==========================================================================
# Accords et formats
# ==========================================================================


class TestAccordsDuRapportClient:
    def test_un_nom_feminin_prend_l_accord(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _sans_registre(session)
        _cabinet(session)
        personne = make_personne(session, prenom="Serge", nom="Clement")
        texte = _texte(rapport_lcb_ft.construire_html(
            donnees_lcb_ft.rassembler_client(session, utilisateur_dev, personne, au=AU)
        ))
        assert "Nationalité Non renseignée à ce jour" in texte
        assert "Résidence fiscale Non renseignée à ce jour" in texte
        assert "Pièce d'identité retenue : non renseignée à ce jour" in texte
        assert "déclaration non renseignée à ce jour" in texte
        assert "Non renseigné " not in texte


# ==========================================================================
# Les formats du bilan
# ==========================================================================


def _bilan(session, utilisateur, revenus: list[dict]) -> str:
    _cabinet(session)
    personne = make_personne(session, prenom="Karine", nom="Ferrand")
    make_fiche_patrimoniale(session, personne, {
        "personne1": {"prenom": "Karine", "nom": "Ferrand", "revenuAnnuel": ""},
        # L'imprimé recalcule les parts, le `nbParts` stocké n'y est pas
        # lu ; la virgule se vérifie sur les parts saisies depuis l'avis.
        "nbParts": "2.5", "nbPartsSaisi": "2.5",
        "placementsFinanciers": [
            {"type": "PER", "etablissement": "Assureur Luxembourg Exemple",
             "encours": "64 000", "dateOuverture": "2020-11-03",
             "attribution": "personne1"},
        ],
        "revenus": revenus,
        "credits": [
            {"id": "c1", "type": "immo_rp", "libelle": "Prêt résidence principale",
             "titulaire": "personne1", "nature": "amortissable",
             "periodicite": "mensuelle", "capital_initial": "300 000",
             "taux_nominal_pct": "1.90", "duree_mois": "240",
             "date_deblocage": "2019-09-01"},
        ],
    })
    return _texte(bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur, personne, au=AU)
    ))


SALAIRE = {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
           "libelle": "Salaire", "montant_brut": "72 000"}
LOYERS = {"id": "r2", "titulaire": "foyer", "categorie": "fonciers",
          "libelle": "Loyers", "montant_brut": "11 760", "regime": "micro_foncier"}


class TestFormatsDuBilan:
    def test_parts_dates_et_ponderation(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        texte = _bilan(session, utilisateur_dev, [SALAIRE])
        assert "Nombre de parts 2,5" in texte
        assert "03/11/2020" in texte
        assert "2020-11-03" not in texte
        assert "Revenus locatifs pondérés" not in texte

    def test_la_ponderation_quitte_le_document_signe_avec_la_jauge(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """La jauge d'endettement et sa note de méthode ne s'impriment pas,
        loyers ou non."""
        texte = _bilan(session, utilisateur_dev, [SALAIRE, LOYERS])
        assert "Revenus locatifs pondérés" not in texte
