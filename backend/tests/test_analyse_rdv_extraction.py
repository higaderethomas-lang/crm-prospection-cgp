"""Extraction validée : annualisation en code, vocabulaires
fermés, déduplication du patrimoine. Extracteurs = stubs, zéro réseau."""

import pytest

from app.services.analyse_rdv.extraction import (
    extraire_champs_et_questionnaire,
    extraire_connaissance,
    extraire_patrimoine,
    extraire_resume,
)

# Le transcript porte TOUTES les citations que les stubs renvoient, et ce
# n'est pas de la décoration : une valeur dont la
# citation ne se retrouve pas dans le transcript est REJETÉE (fermeture de
# la porte à l'invention, `extraction._citation_du_transcript`). Une fixture
# qui citerait un passage absent décrirait une entrée que la production
# refuse.
TRANSCRIPT = (
    "Conseiller : bonjour. Client : bonjour, faisons le point. "
    "je gagne 4 200 net par mois, 12 500 de loyer à l'année, "
    "900 de loyer par mois, 1 200 de crédit par mois, 100 000 euros par an. "
    "je suis né le 19 octobre 2001, j'ai un PEA depuis 2015, "
    "je dirige ma société, je veux préparer ma retraite."
)


def _stub(reponse: dict):
    return lambda morceau: reponse


def _rien(morceau):
    return {}


class TestAnnualisation:
    def test_mensuel_vers_annuel_multiplie_par_douze(self):
        # « Je gagne 4 200 net » : recopié tel quel, ce chiffre deviendrait
        # un revenu ANNUEL de 4 200 €. Le modèle dit la périodicité, le
        # code fait la multiplication, jamais le modèle.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "personne1.revenuAnnuel": {
                    "valeur": 4200,
                    "certitude": "affirme",
                    "citation": "je gagne 4 200 net par mois",
                    "periodicite": "mensuel",
                }
            }),
            _rien,
        )
        assert champs["personne1.revenuAnnuel"]["valeur"] == "50400"

    def test_annuel_vers_mensuel_divise_par_douze_arrondi_entier(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "loyerRP": {
                    "valeur": 12500,
                    "certitude": "affirme",
                    "citation": "12 500 de loyer à l'année",
                    "periodicite": "annuel",
                }
            }),
            _rien,
        )
        assert champs["loyerRP"]["valeur"] == "1042"

    def test_autres_charges_dites_au_mois_annualisees_pour_la_ligne_de_charge(self):
        # La charge dictée devient une LIGNE
        # `autresChargesLignes` (montant annuel, `application.py`). Elle est
        # annualisée ici, comme les autres charges du foyer.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "autresCharges": {
                    "valeur": 900,
                    "certitude": "affirme",
                    "citation": "900 de loyer par mois",
                    "periodicite": "mensuel",
                }
            }),
            _rien,
        )
        assert champs["autresCharges"]["valeur"] == "10800"

    def test_loyer_charges_dit_au_mois_multiplie_par_douze(self):
        # Le front somme `loyerCharges` dans les charges ANNUELLES du foyer
        # (FicheClient, carte « Charges annuelles ») : un loyer dit au mois
        # doit donc être annualisé, pas recopié.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "loyerCharges": {
                    "valeur": 900,
                    "certitude": "affirme",
                    "citation": "900 de loyer par mois",
                    "periodicite": "mensuel",
                }
            }),
            _rien,
        )
        assert champs["loyerCharges"]["valeur"] == "10800"

    def test_charges_emprunt_dites_au_mois_multipliees_par_douze(self):
        # Le front étiquette « Charges d'emprunt (annuel) » : une mensualité
        # dite au mois est annualisée en code.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "chargesEmprunt": {
                    "valeur": 1200,
                    "certitude": "affirme",
                    "citation": "1 200 de crédit par mois",
                    "periodicite": "mensuel",
                }
            }),
            _rien,
        )
        assert champs["chargesEmprunt"]["valeur"] == "14400"

    def test_periodicite_conforme_au_champ_inchangee(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "impotRevenu": {"valeur": 3600, "periodicite": "annuel"},
                "loyerRP": {"valeur": 900, "periodicite": "mensuel"},
            }),
            _rien,
        )
        assert champs["impotRevenu"]["valeur"] == "3600"
        assert champs["loyerRP"]["valeur"] == "900"

    def test_montant_sans_periodicite_cible_jamais_converti(self):
        # `liquidites` n'est ni annuel ni mensuel : la périodicité dite ne
        # déclenche aucun calcul.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({"liquidites": {"valeur": 30000, "periodicite": "mensuel"}}),
            _rien,
        )
        assert champs["liquidites"]["valeur"] == "30000"


class TestCertitude:
    def test_certitude_absente_vaut_suppose(self):
        # Jamais None : sans certitude dite, on retient la plus prudente
        # (suppose -> a_confirmer, pastille front), et le schéma de sortie peut
        # garantir une certitude non nulle.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"ville": {"valeur": "Annecy"}}), _rien
        )
        assert champs["ville"]["certitude"] == "suppose"

    def test_certitude_hors_vocabulaire_vaut_suppose(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({"ville": {"valeur": "Annecy", "certitude": "sur"}}),
            _rien,
        )
        assert champs["ville"]["certitude"] == "suppose"

    def test_valeur_nue_vaut_suppose(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"ville": "Annecy"}), _rien
        )
        assert champs["ville"]["certitude"] == "suppose"


class TestChampsTexte:
    def test_flottant_recopie_sans_perte(self):
        # `nbParts` est un Input libre du front : « 1,5 part » doit rendre
        # « 1.5 », pas « 2 » (l'arrondi entier des montants n'a rien à
        # faire sur un champ texte).
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "nbParts": {"valeur": 1.5},
                "personnesACharge": {"valeur": 2.5},
            }),
            _rien,
        )
        assert champs["nbParts"]["valeur"] == "1.5"
        assert champs["personnesACharge"]["valeur"] == "2.5"

    def test_flottant_entier_sans_point_zero(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"nbParts": {"valeur": 3.0}}), _rien
        )
        assert champs["nbParts"]["valeur"] == "3"

    def test_entier_recopie_en_chaine(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"personnesACharge": {"valeur": 2}}), _rien
        )
        assert champs["personnesACharge"]["valeur"] == "2"


class TestVocabulairesFermes:
    """`horizonPlacement` servait d'exemple ici autrefois : il a
    quitté l'extraction (l'horizon vit par ligne d'objectif,
    l'écran n'a plus de case unique où le corriger). La règle, elle, ne
    dépend pas d'un exemple : `tmi` la tient aussi bien."""

    def test_valeur_hors_vocabulaire_rejetee(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "personne1.statutPro": {"valeur": "Salarié"},  # sans (e)
                "tmi": {"valeur": "trente pour cent"},
            }),
            _rien,
        )
        assert "personne1.statutPro" not in champs
        assert "tmi" not in champs

    def test_valeur_exacte_acceptee_accents_compris(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "personne1.statutPro": {"valeur": "Salarié(e)"},
                "tmi": {"valeur": "30%", "certitude": "affirme"},
            }),
            _rien,
        )
        assert champs["personne1.statutPro"]["valeur"] == "Salarié(e)"
        assert champs["tmi"]["valeur"] == "30%"

    def test_liste_multi_filtree_au_vocabulaire(self):
        _, listes = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _rien,
            _stub({
                "objectifs": {
                    "valeur": ["Préparer sa retraite", "Devenir très riche"],
                    "citation": "je veux préparer ma retraite",
                }
            }),
        )
        assert [e["valeur"] for e in listes["objectifs"]] == ["Préparer sa retraite"]


class TestObjectifsDeLEcran:
    """Un client a dit ses objectifs, l'onglet Objectifs est resté vide.
    L'analyse proposait encore l'ancienne liste (« Préparer la retraite », « Constituer un capital »...) et
    rejetait tout libellé qui n'y était pas mot pour mot."""

    def test_le_vocabulaire_est_celui_de_l_onglet_objectifs(self):
        """Jumelle de `OBJECTIFS_PERSONNE_PHYSIQUE` (frontend/src/lib/objectifs.ts) :
        une liste qui diverge de l'écran pose des lignes que le menu ne sait
        pas montrer."""
        import re
        from pathlib import Path

        from app.services.analyse_rdv.vocabulaires import OBJECTIFS

        source = (
            Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "objectifs.ts"
        ).read_text(encoding="utf-8")
        bloc = source.split("OBJECTIFS_PERSONNE_PHYSIQUE = [", 1)[1].split("]", 1)[0]
        assert tuple(re.findall(r'"([^"]+)"', bloc)) == OBJECTIFS

    @pytest.mark.parametrize(
        ("dit", "attendu"),
        [
            # Les anciens libellés, encore produits par habitude.
            ("Préparer la retraite", "Préparer sa retraite"),
            ("Constituer un capital", "Faire fructifier un capital"),
            ("Constituer un capital pour les enfants", "Préparer la transmission de son patrimoine"),
            ("Transmettre le patrimoine", "Préparer la transmission de son patrimoine"),
            ("Diversifier les placements", "Diversifier son patrimoine"),
            ("Générer des revenus complémentaires", "Percevoir des revenus complémentaires"),
            ("Protéger la famille / Prévoyance", "Protéger sa famille"),
            ("Réduire la fiscalité", "Réduire sa fiscalité"),
            ("Financer un projet immobilier", "Financer un projet"),
            # Une formulation proche d'un objectif proposé.
            ("préparer ma retraite", "Préparer sa retraite"),
            ("payer moins d'impôts", "Réduire sa fiscalité"),
            ("acheter une résidence secondaire", "Acquérir sa résidence principale ou secondaire"),
            ("investir dans un appartement locatif", "Investir dans l'immobilier locatif"),
            ("protéger mes enfants en cas de décès", "Protéger sa famille"),
            ("transmettre à mes enfants", "Préparer la transmission de son patrimoine"),
            ("faire fructifier mon épargne", "Faire fructifier un capital"),
            ("avoir un complément de revenus", "Percevoir des revenus complémentaires"),
            ("financer les études des enfants", "Financer un projet"),
            # Déjà exact.
            ("Diversifier son patrimoine", "Diversifier son patrimoine"),
        ],
    )
    def test_un_objectif_proche_est_ramene_a_celui_de_l_ecran(self, dit, attendu):
        _, listes = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _rien,
            _stub({"objectifs": {"valeur": [dit], "citation": None}}),
        )
        assert [e["valeur"] for e in listes["objectifs"]] == [attendu]

    def test_sans_objectif_proche_rien_n_est_propose(self):
        _, listes = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _rien,
            _stub({"objectifs": {
                "valeur": ["Devenir très riche", "Optimiser la trésorerie d'entreprise"],
                "citation": None,
            }}),
        )
        assert "objectifs" not in listes

    def test_deux_formulations_du_meme_objectif_ne_font_qu_une_ligne(self):
        _, listes = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _rien,
            _stub({"objectifs": {
                "valeur": ["Préparer la retraite", "préparer ma retraite", "Réduire sa fiscalité"],
                "citation": None,
            }}),
        )
        assert [e["valeur"] for e in listes["objectifs"]] == [
            "Préparer sa retraite", "Réduire sa fiscalité",
        ]

    def test_les_champs_de_l_ancien_questionnaire_ne_sont_plus_proposes(self):
        """Retirés avec l'ancien questionnaire maison de la fiche : le vrai questionnaire se remplit AVEC le client
        pendant le rendez-vous, déduire son profil du transcript dans la
        même heure n'apportait rien."""
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _rien,
            _stub({
                "q1Risque": {"valeur": "Équilibré", "certitude": "affirme"},
                "q1PerteMax": {"valeur": "10%"},
                "q1ExpPEA": {"valeur": True, "citation": "j'ai un PEA depuis 2015"},
            }),
        )
        assert champs == {}

    def test_tmi_vocabulaire_ferme_du_select_front(self):
        # Le front saisit la TMI par un Select (0% | 11% | 30% | 41% | 45%) :
        # « 30 » sans le % ou une tranche inventée serait une valeur que le
        # Select ne sait pas afficher.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"tmi": {"valeur": "30%"}}), _rien
        )
        assert champs["tmi"]["valeur"] == "30%"
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"tmi": {"valeur": "30"}}), _rien
        )
        assert "tmi" not in champs
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"tmi": {"valeur": "14%"}}), _rien
        )
        assert "tmi" not in champs

    def test_champ_inconnu_ignore(self):
        champs, listes = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"patrimoineTotal": {"valeur": 1000000}}), _rien
        )
        assert champs == {} and listes == {}


class TestPatrimoine:
    def test_dedup_etablissement_ecorche_par_la_transcription(self):
        # « Valorno » pour « Valorneo » : la transcription écorche les noms
        # propres, les deux mentions sont le même contrat, et chaque mention
        # complète l'autre.
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "placementsFinanciers": [
                    {"type": "PEA", "etablissement": "Valorneo"},
                    {"type": "PEA", "etablissement": "Valorno", "encours": 60000},
                ]
            }),
        )
        assert len(obs.placementsFinanciers) == 1
        assert obs.placementsFinanciers[0].encours == 60000

    def test_deux_prenoms_dont_l_un_contient_l_autre_fusionnes_dans_un_morceau(self):
        # Le RDV répète un enfant (« Marie », puis « ma fille Marie est née
        # en 2015 ») : chaque mention complète la précédente.
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "enfants": [
                    {"prenom": "Marie"},
                    {"prenom": "Marie", "anneeNaissance": "2015"},
                ]
            }),
        )
        assert len(obs.enfants) == 1
        assert obs.enfants[0].anneeNaissance == "2015"

    def test_type_hors_vocabulaire_devient_autre(self):
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "placementsFinanciers": [{"type": "Plan cousin", "encours": 1000}],
                "creditsEnCours": [{"type": "Prêt familial", "capitalRestant": 5000}],
            }),
        )
        assert obs.placementsFinanciers[0].type == "Autre"
        assert obs.creditsEnCours[0].type == "Autre"

    def test_item_illisible_n_invalide_pas_le_reste(self):
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "placementsFinanciers": [
                    {"type": "PEA", "encours": "soixante mille"},
                    {"type": "Assurance-vie", "encours": 200000},
                ]
            }),
        )
        assert [p.type for p in obs.placementsFinanciers] == ["Assurance-vie"]


class TestConnaissanceEtResume:
    def test_connaissance_rangee_par_rubrique_vides_omises(self):
        texte = extraire_connaissance(
            TRANSCRIPT,
            _stub({
                "projets": ["Cession de la société ACME visée en 2028"],
                "transmission": [],
                "fiscal": ["Sensible à l'IFI"],
            }),
        )
        assert texte == (
            "Projets et échéances\n- Cession de la société ACME visée en 2028"
            "\n\nSensibilité fiscale\n- Sensible à l'IFI"
        )

    def test_resume_en_puces(self):
        resume = extraire_resume(
            TRANSCRIPT,
            _stub({
                "puces": [
                    "RDV bilan avec Julien GARNIER",
                    "Décision : ouvrir un PER avant la fin de l'année",
                ]
            }),
        )
        assert resume == (
            "- RDV bilan avec Julien GARNIER\n"
            "- Décision : ouvrir un PER avant la fin de l'année"
        )

    def test_rien_extrait_rend_vide(self):
        assert extraire_connaissance(TRANSCRIPT, _rien) == ""
        assert extraire_resume(TRANSCRIPT, _rien) == ""


class TestFormeDeLaReponse:
    """Le modèle répond en NICHÉ là où le prompt demande du plat.

    Constaté en test réel (transcript audio d'un RDV) :
    `mistral-medium` rend `{"personne1": {"dateNaissance": {...}}}` au lieu
    de `{"personne1.dateNaissance": {...}}`, alors que le prompt liste des
    clés en dot-path. Le tri par clé ne reconnaissait rien et jetait le
    BLOC ENTIER : état civil, situation professionnelle et revenu du
    client disparaissaient du bilan sans une ligne dans les propositions.
    Le déballage défensif de la réponse vit ici (doctrine des prompts).
    """

    def test_bloc_personne_niche_est_aplati_en_dot_path(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "personne1": {
                    "dateNaissance": {
                        "valeur": "19/10/2001",
                        "certitude": "affirme",
                        "citation": "je suis né le 19 octobre 2001",
                    },
                    "statutPro": {
                        "valeur": "Dirigeant(e) de société",
                        "certitude": "affirme",
                        "citation": "je dirige ma société",
                    },
                    "revenuAnnuel": {
                        "valeur": 100000,
                        "certitude": "affirme",
                        "citation": "100 000 euros par an",
                        "periodicite": "annuel",
                    },
                }
            }),
            _rien,
        )
        assert champs["personne1.dateNaissance"]["valeur"] == "19/10/2001"
        assert champs["personne1.statutPro"]["valeur"] == "Dirigeant(e) de société"
        assert champs["personne1.revenuAnnuel"]["valeur"] == "100000"
        assert champs["personne1.dateNaissance"]["citation"] == (
            "je suis né le 19 octobre 2001"
        )

    def test_bloc_niche_sans_enveloppe_est_aplati_aussi(self):
        # Le modèle oublie parfois l'enveloppe {"valeur", "certitude"} : la
        # valeur nue est déjà acceptée à plat, elle doit l'être nichée.
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"personne1": {"prenom": "Olivier", "nom": "Mercier"}}), _rien
        )
        assert champs["personne1.prenom"]["valeur"] == "Olivier"
        assert champs["personne1.nom"]["valeur"] == "Mercier"
        # Certitude inconnue : la plus prudente (pastille côté front).
        assert champs["personne1.prenom"]["certitude"] == "suppose"

    def test_deux_morceaux_nichent_chacun_leur_part_du_bloc(self):
        # Sur un RDV long, l'aplatissement doit précéder la FUSION : deux
        # blocs `personne1` fusionnés en l'état, le dernier morceau écrase
        # l'autre en entier et la moitié de l'état civil se perd.
        long = "Client : bonjour, faisons le point sur ma situation. " * 600
        assert len(long) > 24000
        par_morceau = iter(
            [
                {"personne1": {"nom": {"valeur": "Mercier", "certitude": "affirme"}}},
                {
                    "personne1": {
                        "dateNaissance": {"valeur": "19/10/2001", "certitude": "affirme"}
                    }
                },
            ]
        )
        champs, _ = extraire_champs_et_questionnaire(
            long, lambda morceau: next(par_morceau, {}), _rien
        )
        assert champs["personne1.nom"]["valeur"] == "Mercier"
        assert champs["personne1.dateNaissance"]["valeur"] == "19/10/2001"

    def test_bloc_niche_hors_registre_reste_ignore(self):
        # Aplatir n'ouvre aucune porte : une clé inconnue est toujours
        # jetée, l'extraction ne corrompt jamais le bilan.
        champs, listes = extraire_champs_et_questionnaire(
            TRANSCRIPT, _stub({"inconnu": {"champ": "valeur"}}), _rien
        )
        assert champs == {} and listes == {}


class TestBiensDistincts:
    """Deux biens CHIFFRÉS différemment ne sont pas le même bien.

    Constaté : « un appartement étudiant à Ramonville à
    76 000 » et « un autre à 86 000 » (décrit « appartement étudiant »)
    n'en faisaient qu'un, le second était perdu sans trace. L'inclusion de
    libellé suffisait à les confondre, alors que leurs valeurs se
    contredisent.
    """

    def test_description_incluse_mais_valeurs_differentes_font_deux_biens(self):
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "biensImmobiliers": [
                    {
                        "type": "Investissement locatif",
                        "description": "appartement étudiant à Ramonville",
                        "valeur": 76000,
                    },
                    {
                        "type": "Investissement locatif",
                        "description": "appartement étudiant",
                        "valeur": 86000,
                    },
                ]
            }),
        )
        assert [b.valeur for b in obs.biensImmobiliers] == [76000, 86000]

    def test_meme_bien_repete_par_le_chevauchement_fusionne_toujours(self):
        # Le doublon du chevauchement garde son sens : même libellé, même
        # valeur, une seule ligne, complétée par l'autre mention.
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "biensImmobiliers": [
                    {"type": "Résidence principale", "description": "maison à Toulouse"},
                    {
                        "type": "Résidence principale",
                        "description": "maison à Toulouse",
                        "valeur": 500000,
                    },
                ]
            }),
        )
        assert len(obs.biensImmobiliers) == 1
        assert obs.biensImmobiliers[0].valeur == 500000

    def test_valeur_corrigee_sur_le_meme_libelle_ne_duplique_pas(self):
        # « 200 000, enfin plutôt 250 000 » sur le MÊME bien : une
        # correction, pas un second appartement.
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "biensImmobiliers": [
                    {
                        "type": "Investissement locatif",
                        "description": "studio à Rangueil",
                        "valeur": 200000,
                    },
                    {
                        "type": "Investissement locatif",
                        "description": "studio à Rangueil",
                        "valeur": 250000,
                    },
                ]
            }),
        )
        assert len(obs.biensImmobiliers) == 1

    def test_placement_dont_l_encours_a_bouge_ne_double_pas(self):
        # Un PEA qui a pris de la valeur reste UN PEA : la règle des
        # montants ne vaut que pour l'immobilier, où le libellé désigne un
        # lieu (dupliquer un placement gonflerait le patrimoine).
        obs = extraire_patrimoine(
            TRANSCRIPT,
            _stub({
                "placementsFinanciers": [
                    {"type": "PEA", "etablissement": "Valorneo", "encours": 60000},
                    {"type": "PEA", "etablissement": "Valorneo", "encours": 80000},
                ]
            }),
        )
        assert len(obs.placementsFinanciers) == 1


class TestCitationVerifiee:
    """La porte fermée à l'invention.

    Le prompt exige un extrait MOT POUR MOT du transcript ; rien ne le
    vérifiait. Un patrimoine que personne n'a énoncé arrivait avec un
    passage que personne n'a prononcé, et les deux entraient au bilan.
    """

    def test_une_valeur_dont_la_citation_est_absente_est_REJETEE(self):
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({
                "personne1.revenuAnnuel": {
                    "valeur": 250000,
                    "certitude": "affirme",
                    "citation": "je gagne 250 000 euros par an chez Bercy",
                }
            }),
            _rien,
        )
        assert "personne1.revenuAnnuel" not in champs

    def test_la_meme_valeur_passe_quand_le_transcript_la_porte(self):
        """Le contre-test : sans lui, un rejet systématique aurait l'air
        d'une garde qui marche."""
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT + " je gagne 250 000 euros par an chez Bercy.",
            _stub({
                "personne1.revenuAnnuel": {
                    "valeur": 250000,
                    "certitude": "affirme",
                    "citation": "je gagne 250 000 euros par an chez Bercy",
                }
            }),
            _rien,
        )
        assert champs["personne1.revenuAnnuel"]["valeur"] == "250000"

    def test_la_ponctuation_et_les_accents_ne_font_pas_rejeter(self):
        """Un transcript est de la PAROLE mise en texte : sa ponctuation est
        celle du transcripteur. Comparer à la virgule près rejetterait des
        lectures justes."""
        champs, _ = extraire_champs_et_questionnaire(
            "Client : alors, je gagne 250 000 euros par an, chez Bercy !",
            _stub({
                "personne1.revenuAnnuel": {
                    "valeur": 250000,
                    "certitude": "affirme",
                    "citation": "je gagne 250 000 euros par an chez Bercy",
                }
            }),
            _rien,
        )
        assert champs["personne1.revenuAnnuel"]["valeur"] == "250000"

    def test_une_citation_ABSENTE_ne_fait_rien_rejeter(self):
        """Le contrôle porte sur ce que le modèle AFFIRME avoir lu, pas sur
        son silence : sans cette borne, un extracteur qui omet le champ
        verrait toutes ses lectures jetées."""
        champs, _ = extraire_champs_et_questionnaire(
            TRANSCRIPT,
            _stub({"personne1.revenuAnnuel": {"valeur": 50400, "certitude": "affirme"}}),
            _rien,
        )
        assert champs["personne1.revenuAnnuel"]["valeur"] == "50400"


def test_une_date_de_naissance_complete_dite_est_gardee_sinon_l_annee():
    """Les personnes rattachées portent une date complète."""
    from app.services.analyse_rdv.ancrage import _naissance_dite

    assert _naissance_dite("14/03/2010", "Damien est né le 14 mars 2010") == "14/03/2010"
    # Le jour n'est pas dit : seule l'année, dite, est retenue.
    assert _naissance_dite("14/03/2010", "Damien est né en 2010") == "2010"
    # L'âge n'est pas un jour, et le mois n'est pas dit : pas de date inventée.
    assert _naissance_dite("14/03/2010", "Damien, 14 ans, né en 2010") == "2010"
    assert _naissance_dite("2010", "Damien est né en 2010") == "2010"
    # Une année jamais dite (calculée depuis un âge) tombe.
    assert _naissance_dite("2010", "Damien a 16 ans") is None
