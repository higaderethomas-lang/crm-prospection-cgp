"""Le moteur LCB-FT : couperets réglementaires, score, trois issues.

CE QUE CE FICHIER TIENT, et c'est la raison d'être du moteur : **un réglage de
barème ne peut pas désarmer une obligation réglementaire**. La procédure déclenche
en tout ou rien (PPE dès le 1er €, non-résident, 150 K€), le score ne gradue
que ce que les couperets n'ont pas déjà tranché. Chaque couperet est donc
testé ISOLÉ, sur un dossier par ailleurs au plancher du score : s'il cesse un
jour de mordre seul, c'est ici que ça se voit.

Aucune base, aucun réseau : le moteur est une fonction pure.
"""

import pytest



from app.services import lcbft


# Un dossier au PLANCHER du score : rien à signaler, aucun couperet. C'est la
# base sur laquelle on pose un seul cas à la fois.
DOSSIER_PROPRE: dict = {
    "identite_verifiee": True,
    "residence_fiscale": "france",
    "pays_liste": "aucun",
    "ppe": "non",
    "situation_professionnelle": "salarie",
    "origine_fonds": "revenus_activite",
    "origine_fonds_justifiee": "oui",
    "entree_en_relation": "face_a_face",
    "coherence_patrimoine": "coherent",
    "secteur_activite_sensible": False,
    "tiers_payeur": False,
    "operation_complexe": False,
    "montant_versement": 20_000,
    "montant_versement_12_mois": 20_000,
    "gel_avoirs": "aucune_correspondance",
}


def _resultat(**surcharges):
    return lcbft.scorer({**DOSSIER_PROPRE, **surcharges})


# Chaque cas de la procédure qui doit déclencher la vigilance renforcée À LUI
# SEUL, avec le motif que le moteur doit nommer.
COUPERETS_RENFORCEE = [
    ({"ppe": "client"}, "ppe"),
    ({"ppe": "proche"}, "ppe"),
    ({"ppe": "beneficiaire_effectif"}, "ppe"),
    ({"residence_fiscale": "ue_eee"}, "non_resident"),
    ({"residence_fiscale": "hors_ue"}, "non_resident"),
    ({"pays_liste": "surveillance_renforcee"}, "pays_haut_risque"),
    ({"tiers_payeur": True}, "tiers_payeur"),
    ({"operation_complexe": True}, "operation_complexe"),
    ({"gel_avoirs": "correspondance_a_lever"}, "correspondance_gel_ouverte"),
    ({"gel_avoirs": "indisponible"}, "criblage_indisponible"),
]


@pytest.mark.parametrize("surcharge,motif", COUPERETS_RENFORCEE)
def test_chaque_couperet_declenche_seul_la_vigilance_renforcee(
    surcharge: dict, motif: str
) -> None:
    """LE test du moteur. Le dossier est au plancher du score : seul le couperet
    peut expliquer la bascule. Un barème remonté ne doit rien y changer."""
    resultat = _resultat(**surcharge)

    assert resultat.niveau == "renforcee", surcharge
    assert motif in [c.motif for c in resultat.couperets]


@pytest.mark.parametrize("surcharge,motif", COUPERETS_RENFORCEE)
def test_un_couperet_mord_meme_avec_un_score_au_plancher(
    surcharge: dict, motif: str
) -> None:
    """Le corollaire, dit séparément parce que c'est LUI qui protège du
    réglage de barème : le score reste sous le seuil, et le niveau bascule
    quand même."""
    resultat = _resultat(**surcharge)

    assert resultat.score < resultat.seuil_renforcee
    assert resultat.niveau == "renforcee"


def test_un_dossier_sans_couperet_ni_score_est_en_vigilance_normale() -> None:
    resultat = _resultat()

    assert resultat.niveau == "normale"
    assert resultat.couperets == []
    assert resultat.score < resultat.seuil_renforcee


# --- Les trois cas de refus -----------------------------------------------


COUPERETS_REFUS = [
    ({"pays_liste": "appel_action"}, "pays_appel_action"),
    ({"origine_fonds_justifiee": "refus"}, "origine_fonds_refusee"),
    ({"gel_avoirs": "correspondance_retenue"}, "gel_avoirs_retenu"),
]


@pytest.mark.parametrize("surcharge,motif", COUPERETS_REFUS)
def test_les_cas_de_refus_proposent_le_refus(surcharge: dict, motif: str) -> None:
    resultat = _resultat(**surcharge)

    assert resultat.niveau == "refus_propose"
    assert motif in [c.motif for c in resultat.couperets]


def test_le_niveau_de_refus_se_nomme_propose_jamais_refus() -> None:
    """Le mot EST le sujet : l'outil propose, un
    humain ferme une relation. Un jour où quelqu'un renommerait la valeur en
    « refus », l'écran deviendrait une décision automatique."""
    assert "refus" not in lcbft.NIVEAUX
    assert "refus_propose" in lcbft.NIVEAUX


def test_un_cas_de_refus_l_emporte_sur_un_couperet_de_renforcee() -> None:
    """Les deux mordent : le plus grave gagne, et les deux motifs restent
    écrits. Perdre le second appauvrirait l'examen renforcé."""
    resultat = _resultat(ppe="client", origine_fonds_justifiee="refus")

    assert resultat.niveau == "refus_propose"
    motifs = [c.motif for c in resultat.couperets]
    assert "origine_fonds_refusee" in motifs
    assert "ppe" in motifs


# --- Le score, pour ce que les couperets ne tranchent pas -------------------


def test_le_score_seul_peut_faire_basculer_en_renforcee() -> None:
    """Sinon le score ne servirait à rien et le questionnaire ne serait qu'une
    liste de cases. Les points d'attention de la procédure qui ne sont
    pas des déclencheurs vivent ici : relation à distance, secteur sensible,
    patrimoine incohérent."""
    resultat = _resultat(
        entree_en_relation="distance",
        secteur_activite_sensible=True,
        coherence_patrimoine="incoherent",
    )

    assert resultat.couperets == []
    assert resultat.score >= resultat.seuil_renforcee
    assert resultat.niveau == "renforcee"


def test_la_relation_a_distance_est_un_point_de_score_pas_un_couperet() -> None:
    """La procédure ne la cite pas parmi les cas où remplir le RLAB 2, mais
    parmi les points d'attention. En faire un couperet mettrait tous les
    expatriés en renforcée d'office, ce que la procédure ne demande pas."""
    resultat = _resultat(entree_en_relation="distance")

    assert resultat.couperets == []
    assert resultat.score > 0


# --- Ce que la renforcée impose --------------------------------------------


def test_la_visio_n_est_due_qu_a_distance_sous_vigilance_renforcee() -> None:
    """Visio obligatoire à la souscription en
    vigilance renforcée, quand l'entrée en relation s'est faite à distance
    (doctrine de `conformite_etapes.CASE_VISIO`). Un client vu en face à face
    n'a pas à être revu en visio."""
    assert _resultat(ppe="client", entree_en_relation="distance").visio_requise is True
    assert _resultat(ppe="client").visio_requise is False
    assert _resultat(entree_en_relation="distance").visio_requise is False
    assert _resultat().visio_requise is False


def test_les_justificatifs_sont_ceux_que_le_formulaire_rlab2_marque_d_un_asterisque() -> None:
    """La procédure pose la légende « * = justificatif » sans marquer de
    cas ; le formulaire RLAB 2 les marque. On suit le formulaire : PPE,
    tiers payeur, opération atypique, non-résident."""
    assert _resultat(ppe="client").justificatifs_requis == ["ppe"]
    assert _resultat(tiers_payeur=True, tiers_identite="M. X").justificatifs_requis == [
        "tiers_payeur"
    ]


# --- Un questionnaire incomplet ne dit jamais « normale » ------------------


def test_un_questionnaire_vide_ne_rend_pas_la_vigilance_normale() -> None:
    """« Pas de RLAB = pas d'exécution » : un feu vert sur un questionnaire
    vide serait le pire défaut possible de ce module. Les questions
    obligatoires manquantes sont nommées, et le niveau ne peut pas être
    « normale »."""
    resultat = lcbft.scorer({})

    assert resultat.manquants != []
    assert resultat.niveau != "normale"


def test_les_reponses_obligatoires_manquantes_sont_des_erreurs_de_validation() -> None:
    """Contrairement aux trois autres questionnaires, où une réponse vide est
    ignorée : ici l'absence de réponse EST le défaut. `valider` refuse donc en
    422, et aucune ligne opposable ne se fige sur un dossier à trous."""
    assert lcbft.erreurs_de_validation({}) != []
    assert lcbft.erreurs_de_validation(DOSSIER_PROPRE) == []


def test_une_valeur_hors_referentiel_est_refusee() -> None:
    erreurs = lcbft.erreurs_de_validation({**DOSSIER_PROPRE, "ppe": "peut_etre"})

    assert "ppe" in erreurs


# --- La surface partagée avec les trois autres questionnaires --------------


def test_le_module_expose_la_meme_surface_que_les_autres_questionnaires() -> None:
    """`services/questionnaires_envois.MODELES` appelle `erreurs_de_validation`
    et `scorer` sans cas particulier : un modèle qui n'aurait pas les deux
    casserait le dispatch à l'exécution, pas à l'import."""
    assert callable(lcbft.definition_formulaire)
    assert callable(lcbft.erreurs_de_validation)
    assert callable(lcbft.scorer)


def test_la_definition_ne_descend_pas_le_bareme_au_navigateur() -> None:
    """Même règle que les trois autres : le front pose les questions,
    il ne sait pas ce qu'elles pèsent. Sinon le barème se lit dans l'onglet
    réseau, et un client averti compose ses réponses."""
    definition = lcbft.definition_formulaire()

    assert "points" not in repr(definition)
    assert str(lcbft.SEUIL_RENFORCEE) not in repr(definition)


# --- Le versement ne se demande plus ------------------------------------------


# Un dossier propre, au plancher : le second bloc s'ajoute par-dessus.
REPONSES_PROPRES: dict = {
    "identite_verifiee": True,
    "residence_fiscale": "france",
    "pays_liste": "aucun",
    "ppe": "non",
    "situation_professionnelle": "salarie",
    "origine_fonds": "revenus_activite",
    "origine_fonds_justifiee": "oui",
    "entree_en_relation": "face_a_face",
    "coherence_patrimoine": "coherent",
    "secteur_activite_sensible": False,
    "tiers_payeur": False,
    "operation_complexe": False,
    "montant_versement": 20_000,
    "montant_versement_12_mois": 20_000,
    "gel_avoirs": "aucune_correspondance",
}


def test_la_gravite_du_criblage_suit_le_moteur_et_ne_derive_pas() -> None:
    """`GRAVITE_CRIBLAGE` sert à REFUSER une réponse de criblage moins sévère
    que le registre (`lcbft_controle.verifier_le_criblage`). Écrite à la main,
    elle dériverait du jour où un état changerait de couperet : ce test la
    confronte au moteur, état par état.

    Le rang qu'elle donne doit être l'ordre du NIVEAU que le moteur en tire :
    rien pour « aucune correspondance », une vigilance renforcée pour une
    correspondance ouverte comme pour un registre indisponible, un refus
    proposé pour une correspondance retenue."""
    rangs = {niveau: rang for rang, niveau in enumerate(lcbft.NIVEAUX)}
    attendue = {
        etat: rangs[_resultat(gel_avoirs=etat).niveau]
        for etat, _ in lcbft.CRIBLAGE
    }

    assert lcbft.GRAVITE_CRIBLAGE == attendue
    # Et les quatre états du référentiel y sont, sans un de plus.
    assert set(lcbft.GRAVITE_CRIBLAGE) == {etat for etat, _ in lcbft.CRIBLAGE}


# --- Questions conditionnelles -----------------------------------------------


def test_une_ppe_sans_fonction_ne_se_fige_pas() -> None:
    from app.services import lcbft

    reponses = {**REPONSES_PROPRES, "ppe": "proche"}
    assert {"ppe_fonction", "ppe_lien"} <= set(lcbft.erreurs_de_validation(reponses))
    reponses |= {"ppe_fonction": "Députée", "ppe_lien": "Soeur du client"}
    assert lcbft.erreurs_de_validation(reponses) == []


def test_un_tiers_payeur_se_nomme() -> None:
    from app.services import lcbft

    reponses = {**REPONSES_PROPRES, "tiers_payeur": True}
    assert "tiers_identite" in lcbft.erreurs_de_validation(reponses)
    reponses["tiers_identite"] = "SCI Guillot, SIREN 531902492"
    assert lcbft.erreurs_de_validation(reponses) == []


def test_hors_condition_la_question_n_est_ni_posee_ni_exigee() -> None:
    from app.services import lcbft

    assert lcbft.erreurs_de_validation(dict(REPONSES_PROPRES)) == []
    definition = {q["cle"]: q for q in lcbft.definition_formulaire()["questions"]}
    assert definition["ppe_lien"]["si"] == {"cle": "ppe", "valeurs": ["proche"]}
    assert definition["tiers_identite"]["obligatoire"] is True


def test_une_conditionnelle_manquante_n_est_jamais_normale() -> None:
    from app.services import lcbft

    resultat = lcbft.scorer({**REPONSES_PROPRES, "tiers_payeur": True})
    assert resultat.niveau == "renforcee"
    assert "tiers_identite" in resultat.manquants


def test_une_reponse_hors_condition_est_refusee() -> None:
    from app.services import lcbft

    reponses = {**REPONSES_PROPRES, "ppe_fonction": "Maire"}
    assert "ppe_fonction" in lcbft.erreurs_de_validation(reponses)


@pytest.mark.parametrize(
    ("reponses", "cas"),
    [
        ({"residence_fiscale": "hors_ue"}, "non_resident"),
        ({"operation_complexe": True}, "operation_complexe"),
    ],
)
def test_chaque_cas_marque_d_un_asterisque_exige_son_justificatif(reponses, cas) -> None:
    """Le justificatif est une propriété du cas : il ne peut plus être oublié
    d'une liste tenue à part."""
    resultat = lcbft.scorer(reponses)
    assert cas in resultat.justificatifs_requis
    assert next(c for c in resultat.couperets if c.motif == cas).justificatif is True
