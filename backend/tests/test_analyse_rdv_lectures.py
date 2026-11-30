"""Gardes de l'analyse de rendez-vous.

Un chiffre n'est posé que s'il est DIT dans la phrase du client ; une somme voulue n'est
pas un avoir ; une écriture autre de la même valeur n'est pas un conflit ; un morceau
illisible n'est pas perdu en silence ; un nombre du résumé vient du transcript ; une
coordonnée du cabinet ou d'un tiers n'est pas celle du client. Extracteurs = stubs, zéro
réseau.
"""

import pytest

from app.services.analyse_rdv.ancrage import (
    citation_retrouvee,
    forme_texte,
    sans_coordonnees_de_tiers,
)
from app.services.analyse_rdv.application import appliquer_analyse
from app.services.analyse_rdv.decoupage import extraire_morceaux, fusionner_champs
from app.services.analyse_rdv.extraction import (
    ObservationsPatrimoine,
    ResultatExtraction,
    extraire_champs_et_questionnaire,
    extraire_patrimoine,
    extraire_resume,
    extraire_tout,
    Extracteurs,
)
from app.services.mistral_ocr import SortieIllisible
from app.services.texte.fausses_contradictions import (
    dates_compatibles,
    montants_proches,
    nationalites_equivalentes,
    sans_valeur,
    telephones_equivalents,
    textes_compatibles,
)


def _stub(reponse: dict):
    return lambda morceau: reponse


def _rien(morceau):
    return {}


def _patrimoine(transcript: str, **listes) -> ObservationsPatrimoine:
    return extraire_patrimoine(transcript, _stub(listes))


# --- Règle 1 : les chiffres du patrimoine oral sont dits dans la phrase ---------------


class TestPatrimoineAncre:
    TRANSCRIPT = (
        "Client : j'ai un PEA chez Valorneo avec 85 000 euros dessus. "
        "On a une maison à Annecy qui vaut 450 000, on avait emprunté 300 000 euros "
        "et il nous reste 180 000 à rembourser. "
        "Le studio de Rangueil est loué 650 euros par mois. "
        "J'ai une SCI familiale valorisée à 300 000, j'en ai 50 %.\n"
        "00:13:37 Julien GARNIER\n"
        "Ma fille Léa est née en 2015 et elle est à charge."
    )

    def test_chiffre_absent_de_la_phrase_tombe_la_ligne_reste(self):
        obs = _patrimoine(self.TRANSCRIPT, placementsFinanciers=[{
            "type": "PEA", "etablissement": "Valorneo", "encours": 95000,
            "citation": "j'ai un PEA chez Valorneo avec 85 000 euros dessus",
        }])
        assert len(obs.placementsFinanciers) == 1
        assert obs.placementsFinanciers[0].encours is None
        assert obs.placementsFinanciers[0].type == "PEA"

    def test_chiffre_dit_reste(self):
        obs = _patrimoine(self.TRANSCRIPT, placementsFinanciers=[{
            "type": "PEA", "etablissement": "Valorneo", "encours": 85000,
            "citation": "j'ai un PEA chez Valorneo avec 85 000 euros dessus",
        }])
        assert obs.placementsFinanciers[0].encours == 85000

    def test_phrase_introuvable_tous_les_chiffres_tombent(self):
        obs = _patrimoine(self.TRANSCRIPT, biensImmobiliers=[{
            "type": "Résidence principale", "description": "maison à Annecy",
            "valeur": 450000, "creditRestant": 180000,
            "citation": "notre maison d'Annecy vaut bien 450 000 euros",
        }])
        bien = obs.biensImmobiliers[0]
        assert bien.description == "maison à Annecy"
        assert (bien.valeur, bien.creditRestant, bien.citation) == (None, None, None)

    def test_citation_abregee_et_en_tete_de_tour(self):
        # « [...] » coupe la phrase ; l'en-tête « 00:13:37 Julien GARNIER » ne
        # sépare pas deux paroles.
        assert citation_retrouvee(
            "j'ai une SCI familiale [...] j'en ai 50 %", forme_texte(self.TRANSCRIPT)
        )
        assert citation_retrouvee(
            "j'en ai 50 %. Ma fille Léa est née en 2015", forme_texte(self.TRANSCRIPT)
        )

    def test_capital_restant_exige_reste_et_differe_de_l_emprunte(self):
        citation = (
            "on avait emprunté 300 000 euros et il nous reste 180 000 à rembourser"
        )
        juste = _patrimoine(self.TRANSCRIPT, creditsEnCours=[{
            "type": "Immobilier RP", "capitalRestant": 180000, "citation": citation,
        }])
        assert juste.creditsEnCours[0].capitalRestant == 180000
        emprunte = _patrimoine(self.TRANSCRIPT, creditsEnCours=[{
            "type": "Immobilier RP", "capitalRestant": 300000, "citation": citation,
        }])
        assert emprunte.creditsEnCours[0].capitalRestant is None
        sans_reste = _patrimoine(self.TRANSCRIPT, biensImmobiliers=[{
            "type": "Résidence principale", "description": "maison à Annecy",
            "creditRestant": 300000,
            "citation": "on avait emprunté 300 000 euros",
        }])
        assert sans_reste.biensImmobiliers[0].creditRestant is None
        dois = _patrimoine("Client : je dois encore 120 000 sur la maison.", creditsEnCours=[{
            "type": "Immobilier RP", "capitalRestant": 120000,
            "citation": "je dois encore 120 000 sur la maison",
        }])
        assert dois.creditsEnCours[0].capitalRestant == 120000

    def test_loyer_a_douze_fois_un_nombre_dit_est_annuel(self):
        obs = _patrimoine(self.TRANSCRIPT, biensImmobiliers=[{
            "type": "Immobilier locatif", "description": "studio de Rangueil",
            "loyerMensuel": 7800, "periodicite": "mensuel",
            "citation": "Le studio de Rangueil est loué 650 euros par mois",
        }])
        bien = obs.biensImmobiliers[0]
        assert (bien.loyerMensuel, bien.periodicite) == (7800, "annuel")
        donnees: dict = {}
        appliquer_analyse(donnees, ResultatExtraction({}, {}, obs, "", ""))
        assert donnees["biensImmobiliers"][0]["loyerMensuel"] == "650"

    def test_valorisation_et_parts_de_societe(self):
        obs = _patrimoine(self.TRANSCRIPT, societes=[{
            "forme": "SCI", "valorisation": 150000, "parts": 50,
            "citation": "J'ai une SCI familiale valorisée à 300 000, j'en ai 50 %",
        }])
        assert obs.societes[0].valorisation is None
        assert obs.societes[0].parts == 50

    def test_annee_de_naissance_gardee_seulement_si_dite(self):
        dite = _patrimoine(self.TRANSCRIPT, enfants=[{
            "prenom": "Léa", "anneeNaissance": "2015",
            "citation": "Ma fille Léa est née en 2015",
        }])
        assert dite.enfants[0].anneeNaissance == "2015"
        calculee = _patrimoine(self.TRANSCRIPT, enfants=[{
            "prenom": "Léa", "anneeNaissance": "2014",
            "citation": "Ma fille Léa est née en 2015",
        }])
        assert calculee.enfants[0].anneeNaissance is None

    def test_ligne_sans_citation_passe_comme_avant(self):
        obs = _patrimoine(self.TRANSCRIPT, placementsFinanciers=[{
            "type": "PEA", "etablissement": "Valorneo", "encours": 95000,
        }])
        assert obs.placementsFinanciers[0].encours == 95000


# --- Règle 2 : le chiffre d'une valeur scalaire est dans sa citation --------------------


class TestScalaireDit:
    TRANSCRIPT = (
        "Client : je gagne 4 200 net par mois. On habite au 12 rue des Lilas, 74000 "
        "Annecy. On a 2,5 parts et deux personnes à charge. J'ai 30 000 sur le compte "
        "courant. Je suis né le 19 octobre 1975. Ma femme est née en 1978."
    )

    def _champs(self, reponse: dict) -> dict:
        champs, _ = extraire_champs_et_questionnaire(self.TRANSCRIPT, _stub(reponse), _rien)
        return champs

    def test_montant_absent_de_la_citation_tombe(self):
        champs = self._champs({
            "liquidites": {"valeur": 50000, "certitude": "affirme",
                           "citation": "J'ai 30 000 sur le compte courant"},
        })
        assert "liquidites" not in champs

    def test_montant_dit_reste(self):
        champs = self._champs({
            "liquidites": {"valeur": 30000, "certitude": "affirme",
                           "citation": "J'ai 30 000 sur le compte courant"},
        })
        assert champs["liquidites"]["valeur"] == "30000"

    def test_montant_annuel_deja_multiplie_n_est_pas_remultiplie(self):
        champs = self._champs({
            "personne1.revenuAnnuel": {
                "valeur": 50400, "certitude": "affirme", "periodicite": "mensuel",
                "citation": "je gagne 4 200 net par mois",
            },
        })
        assert champs["personne1.revenuAnnuel"]["valeur"] == "50400"

    def test_code_postal_parts_et_personnes_a_charge(self):
        champs = self._champs({
            "codePostal": {"valeur": "74100", "citation": "12 rue des Lilas, 74000 Annecy"},
            "nbParts": {"valeur": 3, "citation": "On a 2,5 parts"},
            "personnesACharge": {"valeur": 2, "citation": "deux personnes à charge"},
        })
        assert "codePostal" not in champs
        assert "nbParts" not in champs
        assert champs["personnesACharge"]["valeur"] == "2"
        zero, _ = extraire_champs_et_questionnaire(
            "Client : nous n'avons pas d'enfant à charge.",
            _stub({"personnesACharge": {"valeur": 0,
                                        "citation": "nous n'avons pas d'enfant à charge"}}),
            _rien,
        )
        assert zero["personnesACharge"]["valeur"] == "0"

    def test_date_de_naissance_exige_jour_mois_et_annee(self):
        champs = self._champs({
            "personne1.dateNaissance": {"valeur": "19/10/1975",
                                        "citation": "Je suis né le 19 octobre 1975"},
            "personne2.dateNaissance": {"valeur": "01/01/1978",
                                        "citation": "Ma femme est née en 1978"},
        })
        assert champs["personne1.dateNaissance"]["valeur"] == "19/10/1975"
        assert "personne2.dateNaissance" not in champs

    def test_citation_introuvable_ecartee(self):
        # Le contrôle ne lit plus les 40 premiers caractères : une fin inventée
        # derrière un début vrai ne passe plus.
        champs = self._champs({
            "liquidites": {"valeur": 30000,
                           "citation": "J'ai 30 000 sur le compte courant et autant ailleurs"},
        })
        assert "liquidites" not in champs


# --- Règle 3 : une somme voulue ou mise de côté n'est pas un avoir ----------------------


class TestSommesVoulues:
    TRANSCRIPT = (
        "Client : J'ai 40 000 euros sur mon livret A et je souhaite garder 60 000 euros "
        "pour les travaux de la cuisine."
    )
    CITATION = (
        "J'ai 40 000 euros sur mon livret A et je souhaite garder 60 000 euros pour les "
        "travaux"
    )

    def test_seul_le_livret_a_reste(self):
        obs = _patrimoine(self.TRANSCRIPT, placementsFinanciers=[
            {"type": "Livret A", "encours": 40000, "citation": self.CITATION},
            {"type": "Livret A", "etablissement": "travaux", "encours": 60000,
             "citation": self.CITATION},
            {"type": "Autre", "encours": 60000,
             "citation": "je souhaite garder 60 000 euros pour les travaux"},
        ])
        assert [(p.type, p.encours) for p in obs.placementsFinanciers] == [
            ("Livret A", 40000)
        ]


# --- Règle 5 : la même valeur écrite autrement n'est pas un conflit ---------------------


class TestFaussesContradictions:
    def test_fonctions_pures(self):
        assert sans_valeur("Non précisé") and sans_valeur("N/A") and not sans_valeur(0)
        assert montants_proches("200000", "190000") and not montants_proches("200000", "170000")
        assert telephones_equivalents("+33 6 12 34 56 78", "06.12.34.56.78")
        assert dates_compatibles("12/03/1975", "1975-03-12")
        assert not dates_compatibles("12/03/1975", "13/03/1975")
        assert nationalites_equivalentes("FRA", "française")
        assert nationalites_equivalentes("Français", "Française")
        assert not nationalites_equivalentes("Française", "Belge")
        assert textes_compatibles("architecte", "Architecte libéral")
        assert not textes_compatibles("salarié", "non salarié")
        # Un chiffre ne se tolère pas à une faute près, et
        # une seconde nationalité n'est pas « la même ».
        assert not textes_compatibles("3 rue Hugo", "5 rue Hugo")
        assert not nationalites_equivalentes("Française et américaine", "Française")
        assert not citation_retrouvee("j'ai 15", forme_texte("Client : j'ai 150 000 euros."))

    def test_non_precise_du_dernier_morceau_n_ecrase_rien(self):
        fusion = fusionner_champs([
            {"ville": {"valeur": "Annecy"}},
            {"ville": {"valeur": "Non précisé"}},
        ])
        assert fusion["ville"]["valeur"] == "Annecy"

    def test_non_precise_n_est_pas_ecrit(self):
        champs, _ = extraire_champs_et_questionnaire(
            "Client : bonjour.", _stub({"personne1.profession": {"valeur": "Non précisé"}}),
            _rien,
        )
        assert champs == {}

    @pytest.mark.parametrize(
        ("champ", "au_bilan", "dit"),
        [
            ("liquidites", "200000", "190000"),
            ("personne1.telephone", "0612345678", "+33 6 12 34 56 78"),
            ("personne1.dateNaissance", "1975-03-12", "12/03/1975"),
            ("personne1.nationalite", "Française", "FRA"),
            ("personne1.profession", "Architecte libéral", "architecte"),
        ],
    )
    def test_pas_de_conflit_la_valeur_du_bilan_reste(self, champ, au_bilan, dit):
        donnees: dict = {}
        cible = donnees
        *chemin, feuille = champ.split(".")
        for partie in chemin:
            cible = cible.setdefault(partie, {})
        cible[feuille] = au_bilan
        app = appliquer_analyse(donnees, ResultatExtraction(
            {champ: {"valeur": dit, "certitude": "affirme", "citation": None}},
            {}, ObservationsPatrimoine(), "", "",
        ))
        assert app.propositions == []
        assert cible[feuille] == au_bilan

    def test_ecart_de_plus_de_dix_pour_cent_reste_un_conflit(self):
        donnees = {"liquidites": "200000"}
        app = appliquer_analyse(donnees, ResultatExtraction(
            {"liquidites": {"valeur": "170000", "certitude": "affirme", "citation": None}},
            {}, ObservationsPatrimoine(), "", "",
        ))
        assert [p.statut for p in app.propositions] == ["conflit"]


# --- Règle 6 : un morceau illisible n'est pas perdu en silence --------------------------


class TestMorceauxPerdus:
    def test_relance_une_fois(self):
        # Une erreur de l'extracteur hors client Mistral se relance ; une
        # `SortieIllisible` non, sa seconde demande a déjà eu lieu
        # (voir `test_analyse_rdv_decoupage`).
        appels = []

        def extraire(m):
            appels.append(m)
            if len(appels) == 1:
                raise ValueError("schéma non respecté")
            return {"vu": m}

        resultats = extraire_morceaux(["seul"], extraire)
        assert resultats == [{"vu": "seul"}] and resultats.perdus == []
        assert len(appels) == 2

    def test_morceau_long_relu_en_deux_moities(self):
        long = "Le client a un PEA chez Valorneo. " * 200  # ~6 800 caractères

        def extraire(m):
            if len(m) > 5000:
                raise SortieIllisible("réponse coupée")
            return {"taille": len(m)}

        resultats = extraire_morceaux([long], extraire)
        assert len(resultats) == 2 and resultats.perdus == []

    def test_rang_perdu_compte_sur_un_entretien_long(self):
        def extraire(m):
            if m == "b":
                raise RuntimeError("panne")
            return {"vu": m}

        resultats = extraire_morceaux(["a", "b", "c"], extraire)
        assert resultats == [{"vu": "a"}, None, {"vu": "c"}]
        assert resultats.perdus == [1]

    def test_passages_perdus_remontent_dans_le_resultat(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.analyse_rdv.extraction.decouper", lambda t: ["a", "b"]
        )

        def resume(m):
            if m == "b":
                raise RuntimeError("panne")
            return {"puces": []}

        resultat = extraire_tout("a b", Extracteurs(_rien, _rien, _rien, _rien, resume))
        assert resultat.passages_perdus == 1


# --- Règle 8 : un nombre du résumé vient du transcript ---------------------------------


class TestResumeVerifie:
    def test_puce_au_nombre_invente_tombe(self):
        # Incident constaté : « 300 millions » résumé en « 300 000 € ».
        transcript = (
            "Client : ma société pèse 300 millions de chiffre d'affaires, j'ai 52 ans, "
            "je pars à la retraite dans 8 ans."
        )
        resume = extraire_resume(transcript, _stub({"puces": [
            "Chiffre d'affaires de la société : 300 000 €",
            "Chiffre d'affaires de la société : 300 millions",
            "Client de 52 ans",
            "Horizon : 8 ans",
            "Souhaite préparer sa retraite",
        ]}))
        assert resume.splitlines() == [
            "- Chiffre d'affaires de la société : 300 millions",
            "- Client de 52 ans",
            "- Horizon : 8 ans",
            "- Souhaite préparer sa retraite",
        ]


# --- Règle 9 : la coordonnée du cabinet ou d'un tiers n'est pas celle du client ---------


class TestCoordonneesDeTiers:
    def test_cabinet_conseiller_et_tiers_retires(self):
        champs = {
            "personne1.telephone": {"valeur": "04 50 00 00 01", "citation": None},
            "personne1.email": {"valeur": "Conseil@Cabinet.fr", "citation": None},
            "personne2.telephone": {"valeur": "06 11 22 33 44",
                                    "citation": "ma femme, c'est le 06 11 22 33 44"},
        }
        sans_coordonnees_de_tiers(champs, {"+33 4 50 00 00 01"}, {"conseil@cabinet.fr"})
        assert list(champs) == ["personne2.telephone"]

        tiers = {
            "personne1.telephone": {"valeur": "06 99 88 77 66",
                                    "citation": "le numéro de mon comptable, 06 99 88 77 66"},
            "personne1.email": {"valeur": "julien@exemple.fr",
                                "citation": "mon mail c'est julien@exemple.fr"},
        }
        sans_coordonnees_de_tiers(tiers, set(), set())
        assert list(tiers) == ["personne1.email"]
