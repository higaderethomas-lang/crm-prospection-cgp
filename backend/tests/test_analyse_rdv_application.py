"""Application au bilan : hiérarchie champ vide / conflit,
ajout sans retrait, dédup patrimoine contre la fiche du moment, fusion
additive de la connaissance client, résumé appendu. Pur, zéro base."""

from app.services.analyse_rdv.application import (
    appendre_resume, appliquer_analyse, retirer_si_intacte,
)
from app.services.analyse_rdv.extraction import ObservationsPatrimoine, ResultatExtraction


def _resultat(champs=None, listes=None, patrimoine=None, connaissance="", resume=""):
    return ResultatExtraction(
        champs=champs or {},
        listes=listes or {},
        patrimoine=patrimoine or ObservationsPatrimoine(),
        connaissance=connaissance,
        resume=resume,
    )


def _obs(champ, valeur, certitude="affirme", citation="dit au RDV"):
    return {champ: {"valeur": valeur, "certitude": certitude, "citation": citation}}


class TestScalaires:
    def test_champ_vide_ecrit_et_trace_applique_si_affirme(self):
        donnees = {"personne1": {"profession": ""}}
        app = appliquer_analyse(
            donnees, _resultat(champs=_obs("personne1.profession", "Architecte"))
        )
        assert donnees["personne1"]["profession"] == "Architecte"
        assert [(p.champ, p.statut) for p in app.propositions] == [
            ("personne1.profession", "applique")
        ]

    def test_champ_vide_ecrit_quand_meme_mais_a_confirmer_si_approximatif(self):
        donnees = {}
        app = appliquer_analyse(
            donnees,
            _resultat(
                champs=_obs("liquidites", "200000", certitude="approximatif")
            ),
        )
        # Écrit quand même : la pastille côté front signale l'approximation.
        assert donnees["liquidites"] == "200000"
        assert app.propositions[0].statut == "a_confirmer"

    def test_champ_occupe_valeur_differente_conflit_sans_ecriture(self):
        donnees = {"impotRevenu": "4800"}
        app = appliquer_analyse(
            donnees, _resultat(champs=_obs("impotRevenu", "6000"))
        )
        assert donnees["impotRevenu"] == "4800"  # le bilan n'a pas bougé
        conflit = app.propositions[0]
        assert conflit.statut == "conflit"
        assert conflit.valeur == "6000"
        assert conflit.valeur_actuelle == "4800"

    def test_parts_entendues_contre_les_parts_retenues_conflit(self):
        # `nbPartsSaisi` est vide sur la plupart des fiches, mais les
        # parts RETENUES (`nbParts`, de l'état civil) existent : des parts
        # entendues différentes se tranchent, elles ne s'écrivent pas seules.
        donnees = {"nbParts": "2.5"}
        app = appliquer_analyse(donnees, _resultat(champs=_obs("nbPartsSaisi", "2")))
        assert "nbPartsSaisi" not in donnees
        assert [(p.champ, p.statut, p.valeur_actuelle) for p in app.propositions] == [
            ("nbPartsSaisi", "conflit", "2.5")
        ]

    def test_parts_entendues_egales_aux_retenues_rien(self):
        donnees = {"nbParts": "2"}
        app = appliquer_analyse(donnees, _resultat(champs=_obs("nbPartsSaisi", "2")))
        assert app.propositions == []
        assert "nbPartsSaisi" not in donnees

    def test_parts_entendues_sans_parts_retenues_ecrites(self):
        donnees = {}
        appliquer_analyse(donnees, _resultat(champs=_obs("nbPartsSaisi", "2")))
        assert donnees["nbPartsSaisi"] == "2"

    def test_champ_occupe_identique_rien(self):
        # Même chose écrite autrement (« 4 200 » vs « 4200 ») : ni conflit
        # ni proposition.
        donnees = {"impotRevenu": "4 200", "ville": "Annecy"}
        app = appliquer_analyse(
            donnees,
            _resultat(champs={**_obs("impotRevenu", "4200"), **_obs("ville", "ANNECY")}),
        )
        assert app.propositions == []
        assert donnees["impotRevenu"] == "4 200"

    def test_booleen_false_compte_comme_vide(self):
        donnees = {"residencePrincipaleLocataire": False}
        app = appliquer_analyse(
            donnees,
            _resultat(champs=_obs("residencePrincipaleLocataire", True)),
        )
        assert donnees["residencePrincipaleLocataire"] is True
        assert app.propositions[0].valeur == "true"

    def test_booleen_occupe_contredit_conflit(self):
        donnees = {"ifi": True}
        app = appliquer_analyse(donnees, _resultat(champs=_obs("ifi", False)))
        assert donnees["ifi"] is True
        assert app.propositions[0].statut == "conflit"
        assert app.propositions[0].valeur_actuelle == "true"


class TestAutresChargesEnLigne:
    """L'analyse écrivait l'ancienne clé scalaire
    `autresCharges`, qu'une fiche neuve n'affiche plus que comme « Autre
    (ancienne saisie) ». La charge dictée devient une LIGNE de
    `autresChargesLignes` (`{id, libelle, montant}`, montant annuel), la forme
    que `FicheClient.tsx` lit et édite."""

    def test_la_charge_dictee_devient_une_ligne_et_jamais_la_cle_scalaire(self):
        donnees = {}
        app = appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800")))
        assert "autresCharges" not in donnees
        (ligne,) = donnees["autresChargesLignes"]
        assert ligne["montant"] == "1800" and ligne["libelle"] == "Autres charges" and ligne["id"]
        assert [(p.champ, p.valeur, p.statut) for p in app.propositions] == [
            ("autresChargesLignes", "1800", "applique")
        ]

    def test_s_ajoute_aux_lignes_saisies_sans_doubler_la_meme(self):
        donnees = {"autresChargesLignes": [{"id": "l1", "libelle": "Scolarité", "montant": "3 000"}]}
        appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800")))
        assert [l["montant"] for l in donnees["autresChargesLignes"]] == ["3 000", "1800"]
        # Redite au rendez-vous suivant : ni double ligne, ni proposition.
        app = appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1 800")))
        assert len(donnees["autresChargesLignes"]) == 2 and app.propositions == []

    def test_une_ancienne_saisie_scalaire_identique_ne_cree_pas_de_ligne(self):
        donnees = {"autresCharges": "1 800"}
        app = appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800")))
        assert "autresChargesLignes" not in donnees and app.propositions == []

    def test_ecarter_la_proposition_retire_la_ligne_si_elle_est_intacte(self):
        donnees = {}
        appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800", certitude="approximatif")))
        assert retirer_si_intacte(donnees, "autresChargesLignes", "1800") is True
        assert donnees["autresChargesLignes"] == []
        # Renommée par le CGP entre-temps : sa correction prime, rien ne bouge.
        appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800", certitude="approximatif")))
        donnees["autresChargesLignes"][0]["libelle"] = "Pension du chien"
        assert retirer_si_intacte(donnees, "autresChargesLignes", "1800") is False
        assert len(donnees["autresChargesLignes"]) == 1

    def test_une_ligne_a_trois_montants_se_compare_par_son_total(self):
        """Une charge saisie au nom de Monsieur et Madame
        (1 000 + 800) porte déjà les 1 800 dictés : pas de seconde ligne."""
        donnees = {"autresChargesLignes": [
            {"id": "l1", "libelle": "Garde", "montant": "", "montantPersonne1": "1 000", "montantPersonne2": "800"},
        ]}
        app = appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800")))
        assert len(donnees["autresChargesLignes"]) == 1 and app.propositions == []

    def test_ecarter_garde_une_ligne_repartie_par_le_cgp(self):
        """Une part posée au nom d'une personne : la ligne n'est plus intacte."""
        donnees = {}
        appliquer_analyse(donnees, _resultat(champs=_obs("autresCharges", "1800", certitude="approximatif")))
        donnees["autresChargesLignes"][0]["montantPersonne2"] = "200"
        assert retirer_si_intacte(donnees, "autresChargesLignes", "1800") is False
        assert len(donnees["autresChargesLignes"]) == 1

    def test_une_valeur_ecartee_ne_revient_pas(self):
        donnees = {}
        app = appliquer_analyse(
            donnees, _resultat(champs=_obs("autresCharges", "1800")),
            ecartees={("autresChargesLignes", "1800")},
        )
        assert "autresChargesLignes" not in donnees and app.propositions == []


class TestChoixMultiples:
    def test_objectifs_ajoutes_sans_jamais_retirer(self):
        donnees = {"objectifs": ["Transmettre le patrimoine"]}
        app = appliquer_analyse(
            donnees,
            _resultat(
                listes={
                    "objectifs": [
                        {
                            "valeur": "Préparer la retraite",
                            "certitude": "affirme",
                            "citation": "je veux préparer ma retraite",
                        },
                        {
                            "valeur": "Transmettre le patrimoine",
                            "certitude": "affirme",
                            "citation": None,
                        },
                    ]
                }
            ),
        )
        # L'existant reste TEL QU'IL EST STOCKÉ (chaîne nue d'une fiche
        # d'avant les lignes d'objectif), le nouveau s'ajoute EN LIGNE avec un
        # horizon et un montant à remplir au rendez-vous, et le
        # déjà-présent ne fait pas de proposition.
        assert donnees["objectifs"] == [
            "Transmettre le patrimoine",
            {"libelle": "Préparer la retraite", "horizon": "", "montant": ""},
        ]
        assert [p.valeur for p in app.propositions] == ["Préparer la retraite"]

    def test_un_objectif_deja_pose_en_ligne_ne_revient_pas_en_double(self):
        """La déduplication se fait sur le LIBELLÉ : sans elle, une
        chaîne ne serait jamais « dans » une liste de lignes, et chaque
        analyse rajouterait le même objectif."""
        donnees = {
            "objectifs": [
                {"libelle": "Préparer la retraite", "horizon": "5 ans", "montant": "50000"},
            ]
        }
        app = appliquer_analyse(
            donnees,
            _resultat(
                listes={
                    "objectifs": [
                        {"valeur": "Préparer la retraite", "certitude": "affirme",
                         "citation": None},
                    ]
                }
            ),
        )
        assert donnees["objectifs"] == [
            {"libelle": "Préparer la retraite", "horizon": "5 ans", "montant": "50000"},
        ]
        assert app.propositions == []

    def test_un_ancien_libelle_au_bilan_ne_double_pas_l_objectif_de_l_ecran(self):
        """Une fiche à l'ancienne liste d'objectifs porte « Préparer la
        retraite » ; l'analyse dit « Préparer sa retraite ». C'est le même
        objectif : pas de seconde ligne, pas de proposition."""
        donnees = {
            "objectifs": [
                {"libelle": "Préparer la retraite", "horizon": "Long terme (> 8 ans)", "montant": ""},
            ]
        }
        app = appliquer_analyse(
            donnees,
            _resultat(
                listes={
                    "objectifs": [
                        {"valeur": "Préparer sa retraite", "certitude": "affirme", "citation": None},
                        {"valeur": "Réduire sa fiscalité", "certitude": "affirme", "citation": None},
                    ]
                }
            ),
        )
        assert donnees["objectifs"] == [
            {"libelle": "Préparer la retraite", "horizon": "Long terme (> 8 ans)", "montant": ""},
            {"libelle": "Réduire sa fiscalité", "horizon": "", "montant": ""},
        ]
        assert [p.valeur for p in app.propositions] == ["Réduire sa fiscalité"]

    def test_ecarter_une_proposition_retire_bien_la_ligne(self):
        """Écarter une proposition `a_confirmer` retire du bilan ce
        que l'analyse y avait écrit. Défaut corrigé : le retrait
        comparait une CHAÎNE à une liste devenue liste de lignes, ne trouvait
        rien, et l'objectif restait au bilan - donc sur le DER et sur le
        bilan PDF."""
        donnees = {
            "objectifs": [
                {"libelle": "Transmettre le patrimoine", "horizon": "", "montant": ""},
                {"libelle": "Préparer la retraite", "horizon": "", "montant": ""},
            ]
        }
        assert retirer_si_intacte(donnees, "objectifs", "Préparer la retraite") is True
        assert donnees["objectifs"] == [
            {"libelle": "Transmettre le patrimoine", "horizon": "", "montant": ""},
        ]

    def test_ecarter_marche_encore_sur_une_fiche_d_avant(self):
        donnees = {"objectifs": ["Transmettre le patrimoine", "Préparer la retraite"]}
        assert retirer_si_intacte(donnees, "objectifs", "Préparer la retraite") is True
        assert donnees["objectifs"] == ["Transmettre le patrimoine"]
        # Un objectif que le bilan ne porte pas : rien ne bouge.
        assert retirer_si_intacte(donnees, "objectifs", "Réduire la fiscalité") is False

    def test_experience_cochee_jamais_decochee(self):
        donnees = {"q1ExpPEA": False, "q1ExpAssuranceVie": True}
        app = appliquer_analyse(
            donnees,
            _resultat(
                champs={
                    **_obs("q1ExpPEA", True),
                    **_obs("q1ExpAssuranceVie", True),
                }
            ),
        )
        assert donnees["q1ExpPEA"] is True
        # Déjà cochée : aucune proposition, aucun conflit.
        assert [p.champ for p in app.propositions] == ["q1ExpPEA"]


class TestSociete:
    """Le patrimoine professionnel est une LISTE.

    Le modèle continue de répondre par champ (c'est tout ce qu'un
    transcript sait dire) ; la recomposition en ligne se fait en code, et
    les quatre champs plats d'hier ne sont plus jamais écrits : l'écran ne
    les lit plus."""

    def test_une_societe_entendue_devient_une_ligne(self):
        donnees = {}
        app = appliquer_analyse(
            donnees,
            _resultat(
                champs={
                    **_obs("nomSociete", "Belvedere Gestion"),
                    **_obs("formeSociete", "SAS"),
                    **_obs("valorisationSociete", "250000"),
                }
            ),
        )
        assert donnees["societes"] == [
            {
                "nom": "Belvedere Gestion",
                "forme": "SAS",
                "valorisation": "250000",
                "parts": "",
                "attribution": "Commun",
            }
        ]
        assert app.patrimoine_ajoute == 1
        # Les champs plats ne sont plus écrits : l'écran ne les lit plus.
        assert "nomSociete" not in donnees
        # Une ligne de patrimoine ne produit pas de proposition, comme les
        # placements et les crédits : elle est ajoutée, elle se corrige à
        # l'écran.
        assert app.propositions == []

    def test_meme_societe_a_un_second_rendez_vous_ne_double_pas(self):
        donnees = {
            "societes": [
                {"nom": "Belvedere Gestion", "forme": "", "valorisation": "250000", "parts": ""}
            ]
        }
        app = appliquer_analyse(
            donnees,
            _resultat(
                champs={**_obs("nomSociete", "belvedere gestion"), **_obs("formeSociete", "SAS")}
            ),
        )
        assert len(donnees["societes"]) == 1
        # La ligne se COMPLÈTE, mais rien n'a été ajouté au patrimoine.
        assert donnees["societes"][0]["forme"] == "SAS"
        assert app.patrimoine_ajoute == 0

    def test_un_champ_deja_rempli_n_est_jamais_ecrase(self):
        donnees = {
            "societes": [
                {"nom": "Belvedere Gestion", "forme": "SARL", "valorisation": "", "parts": ""}
            ]
        }
        appliquer_analyse(
            donnees,
            _resultat(
                champs={
                    **_obs("nomSociete", "Belvedere Gestion"),
                    **_obs("formeSociete", "SAS"),
                    **_obs("valorisationSociete", "250000"),
                }
            ),
        )
        assert donnees["societes"][0]["forme"] == "SARL"
        assert donnees["societes"][0]["valorisation"] == "250000"

    def test_un_montant_seul_ne_cree_jamais_une_societe(self):
        # Une valorisation orpheline ne décrit aucune entreprise : elle ne
        # ferait que gonfler un patrimoine sous une ligne sans identité.
        donnees = {}
        app = appliquer_analyse(
            donnees, _resultat(champs=_obs("valorisationSociete", "250000"))
        )
        assert donnees.get("societes") is None
        assert app.patrimoine_ajoute == 0

    def test_un_montant_seul_complete_la_societe_unique_du_bilan(self):
        donnees = {
            "societes": [
                {"nom": "Belvedere Gestion", "forme": "SAS", "valorisation": "", "parts": ""}
            ]
        }
        appliquer_analyse(
            donnees, _resultat(champs=_obs("valorisationSociete", "250000"))
        )
        assert donnees["societes"][0]["valorisation"] == "250000"

    def test_sans_nom_et_plusieurs_societes_on_ne_devine_pas(self):
        donnees = {
            "societes": [
                {"nom": "Belvedere Gestion", "forme": "SAS", "valorisation": "", "parts": ""},
                {
                    "nom": "Manufacture Vercors",
                    "forme": "SARL",
                    "valorisation": "",
                    "parts": "",
                },
            ]
        }
        appliquer_analyse(
            donnees, _resultat(champs=_obs("valorisationSociete", "250000"))
        )
        assert [s["valorisation"] for s in donnees["societes"]] == ["", ""]


class TestPatrimoine:
    def test_mon_pea_ne_double_pas_un_pea_existant(self):
        # Sans établissement, le TYPE tranche : c'est le même contrat, sauf
        # preuve du contraire (défaut connu : le patrimoine doublait).
        donnees = {
            "placementsFinanciers": [
                {"type": "PEA", "etablissement": "Valorneo", "encours": "60000"}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {"placementsFinanciers": [{"type": "PEA", "encours": 60000}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0
        assert len(donnees["placementsFinanciers"]) == 1

    def test_meme_etablissement_type_different_ajoute(self):
        # Un PEA chez Valorneo ne bloque pas l'ajout d'une assurance-vie
        # chez Valorneo : l'établissement seul ne suffit pas, le TYPE doit
        # être compatible (même règle que la dédup des morceaux).
        donnees = {
            "placementsFinanciers": [
                {"type": "PEA", "etablissement": "Valorneo", "encours": "60000"}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "placementsFinanciers": [
                    {"type": "Assurance-vie", "etablissement": "Valorneo",
                     "encours": 30000}
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 1
        assert [p["type"] for p in donnees["placementsFinanciers"]] == [
            "PEA",
            "Assurance-vie",
        ]

    def test_meme_etablissement_sans_type_dit_non_duplique(self):
        # « mon contrat chez Valorneo » sans type : on ne peut pas trancher,
        # dupliquer un montant est plus grave qu'omettre.
        donnees = {
            "placementsFinanciers": [
                {"type": "PEA", "etablissement": "Valorneo", "encours": "60000"}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {"placementsFinanciers": [{"etablissement": "Valorneo"}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0

    def test_etablissement_ecorche_reconnu_contre_la_fiche(self):
        donnees = {
            "placementsFinanciers": [
                {"type": "PEA", "etablissement": "Valorneo", "encours": "60000"}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {"placementsFinanciers": [{"type": "PEA", "etablissement": "Valorno"}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0

    def test_nouveau_placement_ajoute_a_la_forme_du_front(self):
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "placementsFinanciers": [
                    {
                        "type": "Assurance-vie",
                        "etablissement": "Banque Exemple",
                        "encours": 200000,
                    }
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 1
        assert donnees["placementsFinanciers"] == [
            {
                "type": "Assurance-vie",
                "etablissement": "Banque Exemple",
                "encours": "200000",
                "dateOuverture": "",
                "attribution": "Commun",
            }
        ]

    def test_mensualite_dite_a_l_annee_divisee_par_douze(self):
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "creditsEnCours": [
                    {
                        "type": "Immobilier RP",
                        "capitalRestant": 150000,
                        "mensualite": 14400,
                        "periodicite": "annuel",
                    }
                ]
            }
        )
        appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert donnees["creditsEnCours"][0]["mensualite"] == "1200"

    def test_enfant_homonyme_ecarte_prenom_proche_ajoute(self):
        # Égalité du prénom, pas inclusion : « Jean-Paul » n'est pas
        # « Jean », les deux enfants coexistent. « marie » = « Marie ».
        donnees = {
            "enfants": [
                {"prenom": "Jean", "anneeNaissance": "2010", "aCharge": True},
                {"prenom": "Marie", "anneeNaissance": "2013", "aCharge": True},
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "enfants": [
                    {"prenom": "Jean-Paul", "anneeNaissance": "2016"},
                    {"prenom": "marie"},
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 1
        assert [e["prenom"] for e in donnees["enfants"]] == [
            "Jean",
            "Marie",
            "Jean-Paul",
        ]
        # Défaut du front quand le RDV ne dit pas la charge.
        assert donnees["enfants"][2]["aCharge"] is True

    def test_credit_du_meme_type_non_duplique(self):
        donnees = {
            "creditsEnCours": [
                {"type": "Consommation", "capitalRestant": "8000", "mensualite": "",
                 "echeanceFin": "", "attribution": "Commun"}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {"creditsEnCours": [{"type": "Consommation", "capitalRestant": 8000}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0


class TestBiensDistinctsContreLaFiche:
    """Contre la FICHE, le libellé tranche SEUL : l'asymétrie est voulue.

    Dans un même transcript, deux chiffres dits coup sur coup sont deux
    biens, et l'extraction les garde tous les deux (le second appartement
    étudiant). D'un rendez-vous à l'autre, c'est l'inverse :
    le même bien se fait réévaluer, et en faire une seconde ligne
    gonflerait le patrimoine sans que personne le voie.
    """

    def test_un_bien_reevalue_au_rendez_vous_suivant_ne_double_pas(self):
        # « Mon appartement étudiant, je l'estime plutôt à 80 000 » : c'est
        # le même appartement, pas un second.
        donnees = {
            "biensImmobiliers": [
                {
                    "type": "Investissement locatif",
                    "description": "Appartement étudiant à Ramonville",
                    "valeur": "76000",
                }
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "biensImmobiliers": [
                    {
                        "type": "Investissement locatif",
                        "description": "appartement étudiant",
                        "valeur": 80000,
                    }
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0
        assert [b["valeur"] for b in donnees["biensImmobiliers"]] == ["76000"]

    def test_les_deux_appartements_du_meme_rdv_entrent_bien_tous_les_deux(self):
        # Le cas signalé : les deux lignes arrivent DISTINCTES de
        # l'extraction, et la fiche vide les prend toutes les deux.
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {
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
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 2
        assert [b["valeur"] for b in donnees["biensImmobiliers"]] == ["76000", "86000"]

    def test_meme_bien_au_rendez_vous_suivant_ne_double_pas(self):
        # Même libellé : c'est le même bien, sa valeur a bougé ou pas.
        donnees = {
            "biensImmobiliers": [
                {
                    "type": "Résidence principale",
                    "description": "Maison à Toulouse",
                    "valeur": "500000",
                }
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "biensImmobiliers": [
                    {
                        "type": "Résidence principale",
                        "description": "maison à Toulouse",
                        "valeur": 520000,
                    }
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0


class TestSocietesEntendues:
    """Plusieurs sociétés par rendez-vous.

    Un client qui dirige sa société ET détient une SCI en cite deux : le
    prompt n'en retenait qu'une, et la SCI n'entrait nulle part alors que
    le front la range dans le patrimoine professionnel (« SAS, SARL,
    SCI… »).
    """

    def test_deux_societes_entendues_font_deux_lignes(self):
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "societes": [
                    {"nom": "Belvedere Gestion", "forme": "SAS", "valorisation": 250000},
                    {"nom": "Manufacture Vercors", "forme": "SCI"},
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 2
        assert donnees["societes"] == [
            {
                "nom": "Belvedere Gestion",
                "forme": "SAS",
                "valorisation": "250000",
                "parts": "",
                "attribution": "Commun",
            },
            {
                "nom": "Manufacture Vercors",
                "forme": "SCI",
                "valorisation": "",
                "parts": "",
                "attribution": "Commun",
            },
        ]

    def test_societe_deja_au_bilan_se_complete_sans_doubler(self):
        donnees = {
            "societes": [
                {"nom": "Belvedere Gestion", "forme": "", "valorisation": "", "parts": ""}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {"societes": [{"nom": "belvedere gestion", "forme": "SAS"}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0
        assert donnees["societes"][0]["forme"] == "SAS"

    def test_societe_sans_nom_ne_se_verse_pas_dans_la_societe_voisine(self):
        # « Je dirige Belvedere Gestion, et j'ai aussi une SCI » : deux
        # sociétés au MÊME rendez-vous. Sans nom, la SCI est identifiée par
        # sa FORME ; la verser dans la SAS (« une seule société au bilan
        # reçoit ce qu'on a entendu ») la ferait disparaître.
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "societes": [
                    {"nom": "Belvedere Gestion", "forme": "SAS"},
                    {"forme": "SCI"},
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 2
        assert [(s["nom"], s["forme"]) for s in donnees["societes"]] == [
            ("Belvedere Gestion", "SAS"),
            ("", "SCI"),
        ]

    def test_deux_societes_sans_nom_de_meme_forme_ne_se_confondent_pas(self):
        # « J'ai deux SCI, une à 300 000 et une à 150 000 » : deux lignes.
        # Verser la seconde dans la première (dont la valorisation est déjà
        # remplie) la ferait disparaître sans trace.
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {
                "societes": [
                    {"forme": "SCI", "valorisation": 300000},
                    {"forme": "SCI", "valorisation": 150000},
                ]
            }
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 2
        assert [s["valorisation"] for s in donnees["societes"]] == ["300000", "150000"]

    def test_meme_forme_sans_nom_a_un_second_rendez_vous_ne_double_pas(self):
        # « Ma SCI » redite au rendez-vous suivant : la forme la retrouve.
        donnees = {
            "societes": [
                {"nom": "", "forme": "SCI", "valorisation": "", "parts": ""}
            ]
        }
        patrimoine = ObservationsPatrimoine.model_validate(
            {"societes": [{"forme": "SCI", "valorisation": 120000}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert app.patrimoine_ajoute == 0
        assert donnees["societes"][0]["valorisation"] == "120000"

    def test_le_pourcentage_de_detention_s_ecrit_sans_decimale_inutile(self):
        # La case « % de détention » est un texte que le conseiller relit :
        # « 50 », jamais « 50.0 ».
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {"societes": [{"nom": "Belvedere Gestion", "forme": "SAS", "parts": 50}]}
        )
        appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert donnees["societes"][0]["parts"] == "50"

    def test_societe_sans_identite_n_est_jamais_creee(self):
        # Même règle que le champ plat : un montant seul ne décrit aucune
        # entreprise.
        donnees = {}
        patrimoine = ObservationsPatrimoine.model_validate(
            {"societes": [{"valorisation": 250000}]}
        )
        app = appliquer_analyse(donnees, _resultat(patrimoine=patrimoine))
        assert donnees.get("societes") is None
        assert app.patrimoine_ajoute == 0


class TestConnaissanceClient:
    def test_nouvelle_cle_ecrite_meme_absente_du_json(self):
        donnees = {}
        notes = "Projets et échéances\n- Cession de la société ACME visée en 2028"
        app = appliquer_analyse(donnees, _resultat(connaissance=notes))
        assert donnees["connaissanceClient"] == notes
        assert app.connaissance_client == notes

    def test_fusion_additive_puces_absentes_seulement(self):
        donnees = {
            "connaissanceClient": (
                "Projets et échéances\n- Cession de la société ACME visée en 2028"
            )
        }
        appliquer_analyse(
            donnees,
            _resultat(
                connaissance=(
                    "Projets et échéances\n"
                    "- Cession de la société ACME visée en 2028\n"
                    "- Achat d'une résidence secondaire\n\n"
                    "Sensibilité fiscale\n- Sensible à l'IFI"
                )
            ),
        )
        assert donnees["connaissanceClient"] == (
            "Projets et échéances\n"
            "- Cession de la société ACME visée en 2028\n"
            "- Achat d'une résidence secondaire\n\n"
            "Sensibilité fiscale\n- Sensible à l'IFI"
        )

    def test_sans_note_l_existant_ne_bouge_pas(self):
        donnees = {"connaissanceClient": "Projets et échéances\n- Un projet"}
        appliquer_analyse(donnees, _resultat(connaissance=""))
        assert donnees["connaissanceClient"] == "Projets et échéances\n- Un projet"


class TestResume:
    def test_appendu_au_commentaire_sans_ecraser(self):
        commentaire = appendre_resume(
            "RDV riche, client motivé.", "- Décision : ouvrir un PER"
        )
        assert commentaire == (
            "RDV riche, client motivé.\n\n"
            "Résumé du rendez-vous (IA) :\n- Décision : ouvrir un PER"
        )

    def test_commentaire_vide_le_bloc_seul(self):
        assert appendre_resume(None, "- Une puce") == (
            "Résumé du rendez-vous (IA) :\n- Une puce"
        )

    def test_resume_vide_ne_touche_pas_le_commentaire(self):
        assert appendre_resume("Note du CGP.", "  ") == "Note du CGP."

    def test_bloc_identique_deja_present_pas_reappendu(self):
        # Re-dépôt du même transcript : le même résumé ne s'appende jamais
        # deux fois.
        une_fois = appendre_resume("Note du CGP.", "- Décision : ouvrir un PER")
        deux_fois = appendre_resume(une_fois, "- Décision : ouvrir un PER")
        assert deux_fois == une_fois

    def test_resume_different_appendu_normalement(self):
        une_fois = appendre_resume(None, "- Puce du premier RDV")
        deux_fois = appendre_resume(une_fois, "- Puce du second RDV")
        assert deux_fois.count("Résumé du rendez-vous (IA) :") == 2
        assert "- Puce du second RDV" in deux_fois

    def test_append_sous_la_limite_intact(self):
        commentaire = "Note du CGP. " * 20  # ~260 caractères, loin de la borne
        resultat = appendre_resume(commentaire, "- Décision : ouvrir un PER")
        assert resultat == (
            f"{commentaire.strip()}\n\n"
            "Résumé du rendez-vous (IA) :\n- Décision : ouvrir un PER"
        )

    def test_total_borne_a_la_limite_du_patch_commentaire(self):
        # Le PATCH commentaire borne à 4000 : l'append ne doit
        # jamais produire une valeur que le CGP ne pourrait pas resauver.
        # Le RÉSUMÉ se tronque (marqueur en fin), jamais l'écrit du CGP.
        commentaire = "x" * 3800
        resultat = appendre_resume(commentaire, "- " + "puce factuelle " * 40)
        assert len(resultat) <= 4000
        assert resultat.startswith(commentaire)
        assert "Résumé du rendez-vous (IA) :" in resultat
        assert resultat.endswith("[...]")
        # Rejouable par le PATCH commentaire : la valeur passe la validation.
        from app.schemas.prospects import CorpsCommentaireRendezVous

        assert (
            CorpsCommentaireRendezVous(commentaire=resultat).commentaire
            == resultat
        )

    def test_sans_place_utile_rien_n_est_appendu(self):
        # Un commentaire déjà à ras de la borne : mieux vaut ne rien
        # appendre que charcuter ce que le CGP a écrit.
        commentaire = "x" * 3995
        assert appendre_resume(commentaire, "- Une puce") == commentaire
