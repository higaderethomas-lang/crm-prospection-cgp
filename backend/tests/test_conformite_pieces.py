"""Les règles de conformité d'une pièce.

Aucune base, aucun réseau : `controler` est pure, on lui passe la pièce, la
lecture, la personne et le jour. Chaque règle a son cas POSITIF et son cas
NÉGATIF : une règle qui ne sait pas se taire ne sert à rien, le CGP cesse
de lire des verdicts qui sortent toujours.

La persistance et les endpoints sont testés à part
(`test_conformite_pieces_endpoints.py`), avec Postgres.
"""

import dataclasses
from dataclasses import dataclass
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.services import conformite_pieces
from app.services.conformite_pieces import (
    CODE_SANS_CONCLUSION,
    compter_faces,
    controler,
    est_piece_identite,
)
from app.services.lecture_pieces import LecturePiece
from app.services.normalisation_identite import (
    memes_personnes,
    normaliser_nom,
    tokens_nom,
)
from tests.test_depot_conformite import JPEG, PDF_DEUX_PAGES, PDF_UNE_PAGE

AUJOURDHUI = date(2026, 8, 17)


@dataclass
class PieceStub:
    """Ce que `controler` lit d'une pièce : son type déclaré, rien d'autre."""

    type_piece: str | None = "piece_identite"
    type: str = "autre"


@dataclass
class PersonneStub:
    nom: str | None = "Mercier"
    prenom: str | None = "Julien"
    date_naissance: date | None = date(1987, 2, 14)
    ville: str | None = "Lyon"
    code_postal: str | None = "69002"


def cni(**surcharges) -> LecturePiece:
    """Lecture d'une pièce d'identité au nom du client, valide, par défaut."""
    valeurs = {
        "source": "mrz",
        "type_lu": "piece_identite",
        "type_declare": "piece_identite",
        "nom": "MERCIER",
        "prenoms": "JULIEN",
        "date_naissance": date(1987, 2, 14),
        "date_expiration": date(2030, 2, 14),
    } | surcharges
    return LecturePiece(**valeurs)


def justif(**surcharges) -> LecturePiece:
    """Lecture d'un justificatif au nom du client, récent, par défaut."""
    valeurs = {
        "source": "texte",
        "type_lu": "justificatif_domicile",
        "type_declare": "justificatif_domicile",
        "titulaire": "Julien MERCIER",
        "adresse": "42 rue de la Republique",
        "code_postal": "69002",
        "ville": "LYON",
        "date_document": date(2026, 7, 12),
        "emetteur": "SCI Les Tilleuls",
    } | surcharges
    return LecturePiece(**valeurs)


def codes(verdicts) -> list[str]:
    return [v.code for v in verdicts]


def _controler(lecture, personne=None, piece=None):
    declare = lecture.type_declare if lecture is not None else "piece_identite"
    return controler(
        piece or PieceStub(type_piece=declare),
        lecture,
        personne or PersonneStub(),
        AUJOURDHUI,
    )


# ---------------------------------------------------------------------------
# Normalisation : le socle de toutes les comparaisons
# ---------------------------------------------------------------------------


class TestNormalisation:
    def test_accents_casse_et_ponctuation_ne_font_pas_deux_noms(self):
        assert normaliser_nom("LEFÈVRE") == normaliser_nom("Lefevre")
        assert normaliser_nom("Mercier-Dupont") == normaliser_nom("mercier dupont")

    def test_civilites_et_connecteurs_ne_sont_pas_des_tokens(self):
        assert tokens_nom("M. et Mme MERCIER") == {"mercier"}

    def test_une_initiale_seule_n_identifie_personne(self):
        # Sans cette règle, « J. Mercier » recouperait « Jean Mercier ».
        assert tokens_nom("J. Mercier") == {"mercier"}

    def test_deux_ecritures_du_meme_nom_designent_la_meme_personne(self):
        assert memes_personnes("MERCIER Julien", "Julien Mercier") is True

    def test_un_nom_inconnu_ne_designe_personne(self):
        assert memes_personnes("Julien Mercier", None) is False
        assert memes_personnes("", "Julien Mercier") is False


# ---------------------------------------------------------------------------
# Aucune lecture, aucun verdict sur le contenu
# ---------------------------------------------------------------------------


class TestPasDeLecturePasDeVerdict:
    def test_lecture_absente_dit_qu_elle_ne_conclut_pas(self):
        """Le silence de `controler` ne vaut PAS « pièce conforme » : il vaut
        « rien n'a pu être vérifié », et il se dit. Une photo de CNI passe
        par là."""
        (verdict,) = controler(PieceStub(), None, PersonneStub(), AUJOURDHUI)
        assert verdict.code == CODE_SANS_CONCLUSION
        # Rien n'est demandé : ni au conseiller (information), ni au client
        # (un verdict sans texte client ne sort pas du portail).
        assert verdict.gravite == "information"
        assert verdict.texte_client is None

    def test_piece_valide_au_bon_nom_ne_rend_rien(self):
        assert _controler(cni()) == []

    def test_justificatif_recent_au_bon_nom_ne_rend_rien(self):
        assert _controler(justif()) == []

    def test_aucune_lecture_ne_bloque_jamais(self):
        """Sans lecture, le compte des faces est le seul à parler, et il ne
        bloque pas : la doctrine de prudence du portail repose là-dessus."""
        for faces in (None, 0, 1, 2):
            verdicts = controler(PieceStub(), None, PersonneStub(), AUJOURDHUI, faces)
            assert all(v.gravite != "bloquant" for v in verdicts)


# ---------------------------------------------------------------------------
# Péremption de la pièce d'identité
# ---------------------------------------------------------------------------


class TestPeremptionIdentite:
    def test_cni_expiree_est_bloquante_et_parle_au_client(self):
        verdicts = _controler(cni(date_expiration=date(2024, 2, 14)))
        assert codes(verdicts) == ["cni_expiree"]
        verdict = verdicts[0]
        assert verdict.gravite == "bloquant"
        assert "14/02/2024" in verdict.texte_client
        assert "en cours de validité" in verdict.texte_client
        assert verdict.champ == "date_expiration"

    def test_cni_expirant_demain_est_encore_expiree_le_lendemain(self):
        # Bornes à la journée près : la veille de l'expiration, rien.
        assert codes(_controler(cni(date_expiration=AUJOURDHUI))) == [
            "cni_expire_bientot"
        ]
        assert codes(_controler(cni(date_expiration=date(2026, 8, 16)))) == [
            "cni_expiree"
        ]

    def test_cni_qui_expire_bientot_est_une_information_muette_pour_le_client(self):
        """La pièce est ENCORE valable : le client n'a aucun nouveau titre à
        transmettre, il n'y a rien à lui demander."""
        limite = date(2027, 2, 1)  # à moins de 180 jours du 17/08/2026
        verdicts = _controler(cni(date_expiration=limite))
        assert codes(verdicts) == ["cni_expire_bientot"]
        assert verdicts[0].gravite == "information"
        assert verdicts[0].texte_client is None

    def test_cni_largement_valide_ne_dit_rien(self):
        assert _controler(cni(date_expiration=date(2030, 2, 14))) == []

    def test_seuil_des_180_jours(self):
        seuil = conformite_pieces.SEUIL_EXPIRATION_PROCHE_JOURS
        assert seuil == 180
        assert _controler(cni(date_expiration=AUJOURDHUI + timedelta(days=seuil))) == []
        assert codes(
            _controler(cni(date_expiration=AUJOURDHUI + timedelta(days=seuil - 1)))
        ) == ["cni_expire_bientot"]

    def test_date_d_expiration_non_lue_est_un_avertissement(self):
        """La lecture a abouti mais le champ manque : c'est un fait, pas une
        supposition. Seul cas où l'on parle d'un champ absent."""
        verdicts = _controler(cni(date_expiration=None))
        assert codes(verdicts) == ["date_illisible"]
        assert verdicts[0].gravite == "avertissement"
        assert verdicts[0].champ == "date_expiration"


# ---------------------------------------------------------------------------
# Fraîcheur du justificatif
# ---------------------------------------------------------------------------


class TestFraicheurJustificatif:
    def test_justificatif_de_plus_de_trois_mois_est_bloquant(self):
        verdicts = _controler(justif(date_document=date(2026, 1, 10)))
        assert codes(verdicts) == ["justificatif_trop_vieux"]
        assert verdicts[0].gravite == "bloquant"
        assert "10/01/2026" in verdicts[0].texte_client
        assert "moins de 3 mois" in verdicts[0].texte_client

    def test_justificatif_de_moins_de_trois_mois_ne_dit_rien(self):
        assert _controler(justif(date_document=date(2026, 7, 12))) == []

    def test_seuil_des_90_jours(self):
        seuil = conformite_pieces.SEUIL_JUSTIFICATIF_JOURS
        assert seuil == 90
        assert _controler(justif(date_document=AUJOURDHUI - timedelta(days=seuil))) == []
        assert codes(
            _controler(justif(date_document=AUJOURDHUI - timedelta(days=seuil + 1)))
        ) == ["justificatif_trop_vieux"]

    def test_une_piece_annuelle_tient_un_an(self):
        """Une attestation d'assurance habitation ou un échéancier n'existe
        qu'une fois par an : trois mois la refuseraient onze mois sur
        douze."""
        for nature in ("attestation_assurance_habitation", "echeancier"):
            assert _controler(
                justif(date_document=AUJOURDHUI - timedelta(days=200), nature=nature)
            ) == []
            verdicts = _controler(
                justif(date_document=AUJOURDHUI - timedelta(days=366), nature=nature)
            )
            assert codes(verdicts) == ["justificatif_trop_vieux"]
            assert "moins d'un an" in verdicts[0].texte_client

    def test_une_nature_courante_ou_inconnue_garde_trois_mois(self):
        for nature in ("facture_energie", None, "inconnue"):
            assert codes(
                _controler(justif(date_document=AUJOURDHUI - timedelta(days=91), nature=nature))
            ) == ["justificatif_trop_vieux"]

    def test_date_d_emission_non_lue_est_un_avertissement(self):
        verdicts = _controler(justif(date_document=None))
        assert codes(verdicts) == ["date_illisible"]
        assert verdicts[0].champ == "date_document"
        assert verdicts[0].texte_client is None


# ---------------------------------------------------------------------------
# Pièce au nom d'un tiers
# ---------------------------------------------------------------------------


class TestPieceTiers:
    def test_justificatif_au_nom_d_un_tiers_est_bloquant(self):
        verdicts = _controler(justif(titulaire="Bernard LEFEVRE"))
        assert "piece_tiers" in codes(verdicts)
        verdict = next(v for v in verdicts if v.code == "piece_tiers")
        assert verdict.gravite == "bloquant"
        assert "Bernard LEFEVRE" in verdict.texte_client
        assert "attestation d'hébergement" in verdict.texte_client

    def test_piece_d_identite_d_un_tiers_ne_reclame_pas_une_attestation(self):
        """Même code, texte adapté au support : proposer une attestation
        d'hébergement à qui a déposé la CNI de son conjoint n'a aucun sens."""
        verdicts = _controler(cni(nom="ROUX", prenoms="CAMILLE"))
        verdict = next(v for v in verdicts if v.code == "piece_tiers")
        assert "attestation" not in verdict.texte_client
        assert "votre propre pièce d'identité" in verdict.texte_client

    def test_un_seul_token_partage_suffit_a_rattacher_la_piece(self):
        """Ce verdict est bloquant : un faux positif renverrait un vrai client
        déposer une pièce qu'il a déjà. Nom d'usage marital, ordre inversé,
        prénom composé : rien de tout cela n'est une pièce de tiers."""
        assert "piece_tiers" not in codes(_controler(justif(titulaire="M. et Mme MERCIER")))
        assert "piece_tiers" not in codes(_controler(cni(nom="ROUX", prenoms="JULIEN")))
        assert "piece_tiers" not in codes(
            _controler(justif(titulaire="Julien Pierre MERCIER"))
        )

    def test_accents_et_casse_ne_font_pas_un_tiers(self):
        personne = PersonneStub(nom="Lefèvre", prenom="Bernard")
        assert "piece_tiers" not in codes(
            _controler(justif(titulaire="BERNARD LEFEVRE"), personne)
        )

    def test_fiche_sans_nom_exploitable_ne_conclut_pas(self):
        personne = PersonneStub(nom=None, prenom=None)
        assert "piece_tiers" not in codes(_controler(justif(), personne))

    def test_piece_sans_nom_lu_ne_conclut_pas(self):
        assert "piece_tiers" not in codes(_controler(justif(titulaire=None)))

    def test_une_piece_de_tiers_n_ajoute_pas_de_divergence_d_etat_civil(self):
        """Doubler le verdict bloquant d'avertissements noierait le seul
        message utile : « ce n'est pas sa pièce »."""
        verdicts = _controler(
            cni(nom="ROUX", prenoms="CAMILLE", date_naissance=date(1979, 9, 3))
        )
        assert "identite_divergente" not in codes(verdicts)


# ---------------------------------------------------------------------------
# Divergences (le CGP tranche, rien ne part au client)
# ---------------------------------------------------------------------------


class TestIdentiteDivergente:
    def test_prenom_divergent_est_un_avertissement_muet_pour_le_client(self):
        verdicts = _controler(cni(prenoms="JULES"))
        divergences = [v for v in verdicts if v.code == "identite_divergente"]
        assert [v.champ for v in divergences] == ["prenom"]
        assert divergences[0].gravite == "avertissement"
        assert divergences[0].texte_client is None

    def test_date_de_naissance_divergente(self):
        verdicts = _controler(cni(date_naissance=date(1988, 2, 14)))
        divergence = next(v for v in verdicts if v.code == "identite_divergente")
        assert divergence.champ == "date_naissance"
        assert "14/02/1988" in divergence.texte_cgp
        assert "14/02/1987" in divergence.texte_cgp

    def test_nom_de_naissance_contre_nom_d_usage(self):
        """La MRZ porte le nom de NAISSANCE, la fiche souvent un nom d'usage
        marital. L'écart est réel et ne déclenche pas `piece_tiers` (le
        prénom recoupe) : sans cette règle il passerait inaperçu."""
        verdicts = _controler(cni(nom="ROUX", prenoms="JULIEN"))
        divergence = next(v for v in verdicts if v.code == "identite_divergente")
        assert divergence.champ == "nom"

    def test_la_particule_fait_partie_du_nom(self):
        """Le mot partagé tairait l'écart entre deux noms (`meme_nom`)."""
        personne = PersonneStub(nom="Vasseur", prenom="Remi")
        verdicts = _controler(cni(nom="DE VASSEUR", prenoms="REMI"), personne)
        divergence = next(v for v in verdicts if v.code == "identite_divergente")
        assert divergence.champ == "nom"
        assert "piece_tiers" not in codes(verdicts)

    def test_le_nom_ecrit_avec_sa_mention_ne_diverge_pas(self):
        personne = PersonneStub(nom="Durand", prenom="Claire")
        assert "identite_divergente" not in codes(
            _controler(cni(nom="MARTIN epse DURAND", prenoms="CLAIRE"), personne)
        )

    def test_prenom_d_usage_ne_diverge_pas_du_prenom_complet(self):
        assert "identite_divergente" not in codes(_controler(cni(prenoms="JULIEN PIERRE")))

    def test_casse_et_accents_ne_divergent_pas(self):
        personne = PersonneStub(nom="Lefèvre", prenom="Bernard")
        assert "identite_divergente" not in codes(
            _controler(cni(nom="LEFEVRE", prenoms="BERNARD"), personne)
        )

    def test_champ_absent_d_un_cote_ne_diverge_pas(self):
        assert "identite_divergente" not in codes(_controler(cni(prenoms=None)))
        assert "identite_divergente" not in codes(
            _controler(cni(), PersonneStub(date_naissance=None))
        )


class TestAdresseDivergente:
    def test_code_postal_divergent(self):
        verdicts = _controler(justif(code_postal="75011", ville="PARIS"))
        assert codes(verdicts) == ["adresse_divergente"]
        assert verdicts[0].gravite == "avertissement"
        assert verdicts[0].champ == "code_postal"
        assert verdicts[0].texte_client is None

    def test_ville_divergente_quand_le_code_postal_manque(self):
        verdicts = _controler(justif(code_postal=None, ville="PARIS"))
        assert codes(verdicts) == ["adresse_divergente"]
        assert verdicts[0].champ == "ville"

    def test_meme_adresse_ecrite_autrement_ne_diverge_pas(self):
        assert _controler(justif(ville="LYON")) == []

    def test_fiche_sans_adresse_ne_conclut_pas(self):
        personne = PersonneStub(ville=None, code_postal=None)
        assert "adresse_divergente" not in codes(_controler(justif(), personne))


# ---------------------------------------------------------------------------
# Type inattendu, et lecture seulement probable
# ---------------------------------------------------------------------------


class TestTypeInattendu:
    def test_facture_deposee_en_case_piece_d_identite(self):
        lecture = justif(type_declare="piece_identite")
        verdicts = controler(
            PieceStub(type_piece="piece_identite"), lecture, PersonneStub(), AUJOURDHUI
        )
        verdict = next(v for v in verdicts if v.code == "type_inattendu")
        assert verdict.gravite == "avertissement"
        assert verdict.texte_client is None

    def test_type_conforme_ne_dit_rien(self):
        assert "type_inattendu" not in codes(_controler(justif()))
        assert "type_inattendu" not in codes(_controler(cni()))

    def test_une_piece_non_typee_ne_declenche_rien(self):
        """Le type `autre` et l'absence de type ne prétendent rien : les
        confronter à la lecture sortirait un verdict sur chaque pièce
        historique du CGP."""
        for stub in (PieceStub(type_piece=None, type="autre"), PieceStub(type_piece="")):
            assert "type_inattendu" not in codes(
                controler(stub, cni(), PersonneStub(), AUJOURDHUI)
            )

    def test_passeport_depose_en_piece_d_identite_est_conforme(self):
        lecture = cni(type_document="passeport")
        assert "type_inattendu" not in codes(_controler(lecture))

    def test_une_lecture_probable_ne_juge_pas_la_piece(self):
        """Un bloc d'adresse seul (lecture PROBABLE) ne dit ni écart de type,
        ni justificatif périmé, ni pièce d'un tiers, ni adresse divergente :
        la pièce garde l'abstention, le CGP la nomme."""
        lecture = justif(
            certitude="probable",
            type_declare="rib",
            titulaire="Bernard LEFEVRE",
            date_document=date(2020, 1, 10),
            code_postal="75011",
        )
        verdicts = controler(PieceStub(type_piece="rib"), lecture, PersonneStub(), AUJOURDHUI)
        assert codes(verdicts) == [CODE_SANS_CONCLUSION]


# ---------------------------------------------------------------------------
# Recto-verso d'une carte d'identité
# ---------------------------------------------------------------------------


class TestFaceManquante:
    """Un recto envoyé sans le verso doit se dire.

    La règle ne lit RIEN : elle compte des faces (`faces_identite`, calculé
    en base par l'appelant). C'est ce qui la rend possible sur la photo
    qu'aucun lecteur local ne sait ouvrir, et c'est aussi pourquoi elle ne
    bloque jamais."""

    def _faces(self, faces, lecture=None, piece=None):
        return codes(
            controler(
                piece or PieceStub(type_piece="piece_identite"),
                lecture,
                PersonneStub(),
                AUJOURDHUI,
                faces,
            )
        )

    def test_une_seule_face_est_un_avertissement_qui_parle_au_client(self):
        (verdict,) = controler(
            PieceStub(type_piece="piece_identite"), None, PersonneStub(), AUJOURDHUI, 1,
        )
        assert verdict.code == "cni_face_manquante"
        # Jamais bloquant : la première face est bonne, et rien ne prouve
        # que ce n'est pas un passeport (aucune lecture ici).
        assert verdict.gravite == "avertissement"
        # Une alerte ne part au client que si elle appelle une PIÈCE : ici
        # elle en appelle une, et elle dit laquelle.
        assert verdict.texte_client and "autre face" in verdict.texte_client

    # Ces deux cas comptent des faces SANS LECTURE : la règle des faces se
    # tait, et c'est alors l'abstention qui parle.
    def test_deux_faces_ne_disent_rien(self):
        assert self._faces(2) == [CODE_SANS_CONCLUSION]

    def test_faces_non_comptees_ne_disent_rien(self):
        """`None` veut dire « je ne sais pas compter » (fichier illisible,
        pièce qui n'est pas une pièce d'identité), jamais « c'est bon »."""
        assert self._faces(None) == [CODE_SANS_CONCLUSION]

    def test_un_passeport_lu_en_une_page_ne_dit_rien(self):
        """Sa page photo porte tout, MRZ comprise : il n'y a pas de seconde
        face à réclamer, et la MRZ TD3 le prouve (clés vérifiées)."""
        assert self._faces(1, lecture=cni(type_document="passeport")) == []

    def test_une_carte_lue_en_une_face_le_dit(self):
        assert "cni_face_manquante" in self._faces(
            1, lecture=cni(type_document="cni")
        )

    def test_un_titre_de_sejour_se_depose_aussi_des_deux_cotes(self):
        assert "cni_face_manquante" in self._faces(
            1, lecture=cni(type_document="titre_sejour")
        )

    def test_le_verdict_ne_couvre_pas_la_peremption(self):
        """Une face manquante n'excuse pas une pièce périmée : les deux
        verdicts sortent, le bloquant en tête."""
        assert self._faces(
            1, lecture=cni(date_expiration=date(2024, 3, 12))
        ) == ["cni_expiree", "cni_face_manquante"]

    def test_le_compte_des_faces_est_structurel(self):
        assert compter_faces(PDF_UNE_PAGE, "application/pdf") == 1
        assert compter_faces(PDF_DEUX_PAGES, "application/pdf") == 2
        assert compter_faces(JPEG, "image/jpeg") == 1
        assert compter_faces(b"%PDF-1.4 tronque", "application/pdf") is None
        assert compter_faces(b"texte", "text/plain") is None
        assert conformite_pieces.FACES_CARTE_IDENTITE == 2

    def test_la_lecture_tranche_sinon_le_type_declare(self):
        """Une CNI déposée sans rien préciser en est une ; une quittance
        déposée en case « pièce d'identité » n'en est pas une."""
        assert est_piece_identite(SimpleNamespace(type_piece="piece_identite", type="autre"), None)
        assert est_piece_identite(SimpleNamespace(type_piece=None, type="piece_identite"), None)
        assert not est_piece_identite(SimpleNamespace(type_piece=None, type="autre"), None)
        assert est_piece_identite(SimpleNamespace(type_piece=None, type="autre"), cni())
        assert not est_piece_identite(
            SimpleNamespace(type_piece="piece_identite", type="autre"),
            justif(type_declare="piece_identite"),
        )


# ---------------------------------------------------------------------------
# Échéances lues : pièce d'identité à renouveler
# ---------------------------------------------------------------------------


def test_une_identite_se_renouvelle_a_trente_jours_de_son_expiration():
    jour = date(2026, 11, 7)
    assert conformite_pieces.identite_a_renouveler({"date_expiration": "2026-12-07"}, jour)
    assert conformite_pieces.identite_a_renouveler({"date_expiration": "2020-01-01"}, jour)
    assert not conformite_pieces.identite_a_renouveler({"date_expiration": "2026-12-08"}, jour)
    # Une expiration non lue ne s'invente pas.
    assert not conformite_pieces.identite_a_renouveler({}, jour)
    assert not conformite_pieces.identite_a_renouveler(None, jour)


# ---------------------------------------------------------------------------
# Forme du verdict
# ---------------------------------------------------------------------------


class TestFormeDuVerdict:
    def test_les_bloquants_sortent_en_tete(self):
        verdicts = _controler(
            justif(
                titulaire="Bernard LEFEVRE",
                date_document=date(2026, 1, 10),
                code_postal="75011",
                ville="PARIS",
            )
        )
        gravites = [v.gravite for v in verdicts]
        assert gravites == sorted(
            gravites, key=lambda g: ["bloquant", "avertissement", "information"].index(g)
        )
        assert gravites[0] == "bloquant"

    def test_un_verdict_est_immuable(self):
        """Le code est une identité, pas un champ qu'on retouche en chemin."""
        verdict = _controler(cni(date_expiration=date(2024, 2, 14)))[0]
        with pytest.raises(dataclasses.FrozenInstanceError):
            verdict.code = "autre_chose"

    @pytest.mark.parametrize(
        "lecture",
        [
            cni(date_expiration=date(2024, 2, 14)),
            cni(date_expiration=None),
            cni(prenoms="JULES"),
            justif(date_document=date(2026, 1, 10)),
            justif(titulaire="Bernard LEFEVRE"),
            justif(code_postal="75011"),
        ],
    )
    def test_tout_verdict_porte_un_texte_cgp_non_vide(self, lecture):
        for verdict in _controler(lecture):
            assert verdict.texte_cgp.strip()
            assert verdict.gravite in ("bloquant", "avertissement", "information")

    def test_seuls_les_verdicts_qui_appellent_une_piece_parlent_au_client(self):
        """Une divergence de données ne part JAMAIS au client, le conseiller
        tranche seul. La nature est attachée là où le verdict est produit,
        jamais devinée en relisant le texte."""
        muets = {
            "identite_divergente",
            "adresse_divergente",
            "date_illisible",
            "type_inattendu",
            "cni_expire_bientot",
        }
        lectures = [
            cni(prenoms="JULES"),
            cni(date_expiration=None),
            cni(date_expiration=date(2027, 2, 1)),
            justif(code_postal="75011"),
            justif(date_document=None),
            justif(type_declare="piece_identite"),
        ]
        for lecture in lectures:
            for verdict in _controler(lecture):
                if verdict.code in muets:
                    assert verdict.texte_client is None, verdict.code
                else:
                    assert verdict.texte_client
