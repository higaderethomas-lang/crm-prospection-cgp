"""L'épargne de précaution et le montant mobilisable (bloc 9.4).

L'épargne de précaution s'indique au bilan : elle permet, dans la base
client, de filtrer les personnes qui en ont trop peu.

Ce que ces tests tiennent :
- l'affectation est PARTIELLE (un livret n'est pas tout ou rien) ;
- le montant qui alimente une proposition est le MOBILISABLE, pas le total ;
- la cible se calcule ou se dit, et le statut se décide aux bornes exactes ;
- « non renseignée » n'est pas « insuffisante » : un dossier vide n'est pas
  un client en danger.
"""

import pytest

from app.services import bilan_precaution as precaution
from app.services import parametres_bilan

P = parametres_bilan.defauts()


def _fiche(**champs):
    return {"liquiditesSupports": [], **champs}


def _support(**champs):
    return {"id": "s1", "type": "livret_a", "solde": "40 000", **champs}


def _salaire(net: str) -> list[dict]:
    """Une ligne de revenu saisie en net : la base de la précaution proposée
    (6 mois de revenus nets récurrents)."""
    return [{"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
             "montant_net": net}]


# --- L'affectation, partielle par nature ----------------------------------


def test_l_affectation_est_partielle() -> None:
    """« Sur un livret A de 40 000 euros, le client peut n'affecter que
    20 000 euros à la précaution, le reste étant mobilisable. »"""
    fiche = _fiche(liquiditesSupports=[
        _support(precaution=True, montant_precaution="20 000"),
    ])
    resume = precaution.synthese(fiche, P)
    assert resume["liquidites_totales"] == 40000.0
    assert resume["affectee"] == 20000.0
    assert resume["mobilisable"] == 20000.0


def test_une_affectation_ne_depasse_jamais_le_solde() -> None:
    """Sinon la précaution existerait plus que l'argent."""
    fiche = _fiche(liquiditesSupports=[
        _support(solde="10 000", precaution=True, montant_precaution="30 000"),
    ])
    resume = precaution.synthese(fiche, P)
    assert resume["affectee"] == 10000.0
    assert resume["mobilisable"] == 0.0


def test_un_support_non_affecte_est_entierement_mobilisable() -> None:
    fiche = _fiche(liquiditesSupports=[_support(montant_precaution="20 000")])
    # `precaution` faux : le montant saisi ne compte pas, la case commande.
    assert precaution.synthese(fiche, P)["affectee"] == 0.0
    assert precaution.synthese(fiche, P)["mobilisable"] == 40000.0


# --- La cible -------------------------------------------------------------


def test_la_cible_proposee_compte_les_mois_de_revenus() -> None:
    """Même règle que l'écran (`precautionProposee`) : sans épargne de
    précaution souhaitée, la cible est de
    6 mois de revenus nets récurrents, et l'excédent est ce que les
    disponibilités dépassent de la cible. Le serveur ne doit pas compter
    3 mois de charges et imprimer « Insuffisante » quand l'écran montre un
    excédent."""
    fiche = _fiche(
        liquiditesSupports=[_support()],
        revenus=_salaire("60 000"),
        chargesEmprunt="78 000", loyerCharges="12 000",
    )
    resume = precaution.synthese(fiche, P)
    # Le crédit n'est pas une charge courante (E4) : les deux termes restent
    # servis à part (tableau des charges, capacité d'épargne).
    assert resume["charges_courantes_annuelles"] == 12000.0
    assert resume["charge_emprunt_annuelle"] == 78000.0
    assert resume["decaissements_annuels"] == 90000.0
    # Six mois de revenus par défaut : 60 000 / 12 * 6, et non 3 mois de charges.
    assert resume["cible"] == 30000.0
    assert resume["cible_mode"] == "proposee"
    assert resume["cible_proposee"] == 30000.0
    assert resume["mois_de_revenus"] == 6
    assert resume["cible_renseignee"] is True
    # 40 000 de disponibilités pour 30 000 de cible : conforme. L'excédent,
    # lui, ne se dit que sur une précaution saisie (`excedentPrecaution` rend
    # null sans elle) : la proposée en grisé n'en a pas.
    assert resume["ecart"] == 10000.0
    assert resume["excedent"] is None
    assert resume["statut"] == precaution.CONFORME


def test_la_cible_proposee_s_arrondit_a_l_euro_comme_l_ecran() -> None:
    """`Math.round(20 000 / 12 * 7)` = 11 667 sur l'écran."""
    fiche = _fiche(liquiditesSupports=[_support()], revenus=_salaire("20 000"))
    parametres = parametres_bilan.fusionner({"revenus": {"mois_epargne_precaution": 7}})
    assert precaution.synthese(fiche, parametres)["cible"] == 11667.0


def test_le_nombre_de_mois_de_revenus_est_un_reglage() -> None:
    parametres = parametres_bilan.fusionner({"revenus": {"mois_epargne_precaution": 3}})
    fiche = _fiche(liquiditesSupports=[_support()], revenus=_salaire("60 000"))
    resume = precaution.synthese(fiche, parametres)
    assert resume["cible"] == 15000.0
    assert resume["mois_de_revenus"] == 3


def test_le_reglage_des_mois_de_charges_ne_fait_plus_la_cible() -> None:
    """Le réglage `precaution.mois_de_charges` reste lu par le front et la
    base client : il ne doit plus avoir un second sens sur la cible."""
    parametres = parametres_bilan.fusionner({"precaution": {"mois_de_charges": 12}})
    fiche = _fiche(liquiditesSupports=[_support()], revenus=_salaire("60 000"),
                   loyerCharges="12 000")
    assert precaution.synthese(fiche, parametres)["cible"] == 30000.0
    assert "mois_de_charges" not in precaution.synthese(fiche, parametres)


def test_sans_revenu_ni_souhait_la_cible_n_est_pas_renseignee() -> None:
    """Rien à proposer sans revenu connu (`precautionProposee` rend null) :
    la cible n'est pas un zéro, et le document n'imprime pas « Cible 0 € »."""
    fiche = _fiche(liquiditesSupports=[_support()], loyerCharges="12 000")
    resume = precaution.synthese(fiche, P)
    assert resume["cible"] == 0.0
    assert resume["cible_renseignee"] is False
    assert resume["cible_mode"] == ""
    assert resume["excedent"] is None
    assert resume["statut"] == precaution.NON_RENSEIGNEE


def test_les_trois_cases_d_une_charge_comptent_toutes() -> None:
    """Un montant du foyer se saisit en trois cases : n'en lire
    qu'une sous-estimerait les charges, donc la cible."""
    fiche = _fiche(
        liquiditesSupports=[_support()],
        loyerCharges="6 000", loyerChargesPersonne1="3 000", loyerChargesPersonne2="3 000",
    )
    assert precaution.synthese(fiche, P)["charges_courantes_annuelles"] == 12000.0


def test_l_epargne_de_precaution_souhaitee_prime_sur_la_proposee() -> None:
    """Le cas type : « le client a 130 000 euros de côté et souhaite en
    laisser 25 000 en précaution ». La valeur saisie (« Épargne de précaution
    souhaitée », `epargnePrecaution`) prime sur les 6 mois de revenus."""
    fiche = _fiche(
        liquiditesSupports=[_support(solde="130 000")],
        revenus=_salaire("60 000"),
        epargnePrecaution="25 000",
    )
    resume = precaution.synthese(fiche, P)
    assert resume["cible"] == 25000.0
    assert resume["cible_mode"] == "souhaitee"
    assert resume["affectee"] == 25000.0
    # L'excédent de l'écran : 130 000 - 25 000, le chiffre qui ouvre la
    # discussion sur l'épargne investie ; c'est aussi le mobilisable.
    assert resume["excedent"] == 105000.0
    assert resume["mobilisable"] == 105000.0
    assert resume["statut"] == precaution.EXCEDENTAIRE
    # Sans synthèse des revenus fournie, elle ne se recalcule pas pour rien
    # (la dénormalisation repasse ici à chaque enregistrement automatique) ;
    # fournie, la cible proposée est servie à côté : le conseiller voit ce
    # que l'outil aurait dit.
    assert resume["cible_proposee"] is None
    from app.services import bilan_revenus

    avec_revenus = precaution.synthese(fiche, P, bilan_revenus.synthese(fiche, P))
    assert avec_revenus["cible"] == 25000.0
    assert avec_revenus["cible_proposee"] == 30000.0


def test_une_cible_manuelle_d_avant_reste_lue_sans_souhait_saisi() -> None:
    """`precautionCibleMode` / `precautionCibleManuelle` ont quitté l'écran ;
    une fiche d'avant qui les porte garde sa cible plutôt que la proposée."""
    fiche = _fiche(
        liquiditesSupports=[_support(solde="130 000")],
        revenus=_salaire("60 000"),
        precautionCibleMode="manuelle", precautionCibleManuelle="20 000",
    )
    resume = precaution.synthese(fiche, P)
    assert resume["cible"] == 20000.0
    assert resume["cible_mode"] == "manuelle"


# --- Le statut, aux bornes exactes ----------------------------------------


@pytest.mark.parametrize(
    "affectee,attendu",
    [
        (0, precaution.INSUFFISANTE),
        (9999, precaution.INSUFFISANTE),
        # Exactement la cible : conforme, la borne est inclusive.
        (10000, precaution.CONFORME),
        (10001, precaution.CONFORME),
        # 150 % de la cible : encore conforme.
        (15000, precaution.CONFORME),
        # Au-delà : du cash qui dort, et le signal commercial inverse.
        (15001, precaution.EXCEDENTAIRE),
    ],
)
def test_le_statut_se_decide_aux_bornes_exactes(affectee: float, attendu: str) -> None:
    assert precaution.statut(affectee, 10000, P) == attendu


def test_sans_cible_on_ne_prononce_pas() -> None:
    assert precaution.statut(50000, 0, P) == precaution.NON_RENSEIGNEE


def test_non_renseignee_n_est_pas_insuffisante() -> None:
    """« Les inclure ferait passer pas de données pour client en danger. »
    C'est aussi la valeur de filtre la plus utile au démarrage : les fiches
    à compléter."""
    # Aucune liquidité dite : on ne sait rien.
    assert precaution.synthese(_fiche(revenus=_salaire("60 000")), P)["statut"] == precaution.NON_RENSEIGNEE
    # Des liquidités, mais ni souhait ni revenu : la cible vaudrait zéro et
    # tout serait « conforme », ce qui dirait d'un dossier vide qu'il va bien.
    assert precaution.synthese(_fiche(liquiditesSupports=[_support()]), P)["statut"] == precaution.NON_RENSEIGNEE


# --- Ce que la proposition doit lire --------------------------------------


def test_le_mobilisable_alimente_la_proposition_pas_le_total() -> None:
    """Le scénario type : 450 000 de liquidités dont une partie en
    précaution. Recommander 450 000 serait un défaut d'adéquation."""
    fiche = _fiche(liquiditesSupports=[
        _support(id="a", solde="40 000", precaution=True, montant_precaution="20 000"),
        _support(id="b", type="compte_courant", solde="410 000"),
    ], chargesEmprunt="78 000", loyerCharges="12 000")
    resume = precaution.synthese(fiche, P)
    assert resume["liquidites_totales"] == 450000.0
    assert resume["mobilisable"] == 430000.0


def test_une_recommandation_qui_entame_la_precaution_est_signalee() -> None:
    """Point de contrôle réglementaire : on SIGNALE, on ne bloque pas. Le
    client peut puiser dans sa précaution en connaissance de cause, et c'est
    la trace du constat qui est opposable."""
    fiche = _fiche(
        liquiditesSupports=[_support(solde="100 000", precaution=True,
                                     montant_precaution="30 000")],
        loyerCharges="120 000",
    )
    assert precaution.entame_la_precaution(fiche, 70000, P) is None
    alerte = precaution.entame_la_precaution(fiche, 85000, P)
    assert alerte["entame"] == 15000.0
    assert alerte["mobilisable"] == 70000.0


def test_l_alerte_se_compare_au_versement_initial_et_son_parametre_le_dit() -> None:
    """**Le paramètre porte son périmètre**.

    Il s'appelait `montant_investi` et reçoit `proposition.montant_pu` : le
    versement INITIAL, BRUT de droits d'entrée. Trois autres grandeurs du
    dossier répondaient au même mot, dont deux nettes et une qui ajoute douze
    mois de versements programmés. Le nom se tient en l'appelant : ce test
    passe l'argument par mot-clé, et un renommage silencieux le casse.
    """
    fiche = _fiche(
        liquiditesSupports=[_support(solde="100 000", precaution=True,
                                     montant_precaution="30 000")],
        loyerCharges="120 000",
    )
    alerte = precaution.entame_la_precaution(
        fiche, versement_initial_brut=85000, parametres=P
    )
    assert alerte["entame"] == 15000.0
    # **LA CLÉ AUSSI.** Elle s'appelait
    # `montant_investi` et son lecteur imprime « le versement initial » : le
    # nom mentait sur les deux tableaux
    # à la fois, puisque ce n'est ni un investi ni un net. Le mot « investi »
    # désigne quatre grandeurs différentes dans le dossier du client ; aucune
    # n'est celle-ci.
    assert alerte["versement_initial_brut"] == 85000
    assert "montant_investi" not in alerte


def test_un_versement_finance_par_les_placements_n_entame_pas_la_precaution() -> None:
    """Cas d'un dossier : 35 000 EUR de
    liquidités dont 30 000 affectés à la précaution, 427 950 EUR de
    placements. Un versement de 300 000 EUR ne doit pas s'annoncer « entame votre
    épargne de précaution » sur un mobilisable de 5 000 EUR, dans le
    paragraphe même où le conseiller justifiait l'écart par la précaution
    conservée. Elle n'est entamée que si le versement dépasse tout le
    patrimoine financier qui n'y est pas affecté."""
    fiche = _fiche(
        liquiditesSupports=[_support(solde="35 000", precaution=True,
                                     montant_precaution="30 000")],
        placementsFinanciers=[
            {"id": "av", "encours": "320 000"},
            {"id": "pea", "encours": "85 000"},
            {"id": "la", "encours": "22 950"},
        ],
        loyerCharges="120 000",
    )
    assert precaution.entame_la_precaution(fiche, 300000, P) is None
    alerte = precaution.entame_la_precaution(fiche, 450000, P)
    assert alerte["mobilisable"] == 432950.0
    assert alerte["entame"] == 17050.0


def test_sans_precaution_renseignee_aucune_alerte_n_est_inventee() -> None:
    """Alerter sur un dossier vide ferait crier au loup sur toute la base."""
    assert precaution.entame_la_precaution(_fiche(), 500000, P) is None


# --- Rétrocompatibilité ---------------------------------------------------


def test_les_liquidites_d_avant_le_bloc_se_lisent_en_supports() -> None:
    """Trois cases scalaires : elles restent écrites, elles se
    lisent comme des supports sans affectation. La précaution d'une fiche
    ancienne vaut zéro parce que personne ne l'a dite, pas parce qu'on l'a
    perdue."""
    fiche = {"liquidites": "50 000", "liquiditesPersonne1": "10 000", "loyerCharges": "24 000"}
    resume = precaution.synthese(fiche, P)
    assert resume["liquidites_totales"] == 60000.0
    assert [s["titulaire"] for s in resume["supports"]] == ["foyer", "personne1"]
    assert resume["affectee"] == 0.0
    # Ni souhait ni revenu connu : pas de cible, donc pas de verdict.
    assert resume["statut"] == precaution.NON_RENSEIGNEE
    # Un revenu connu propose la cible, et le verdict se prononce.
    avec_revenu = precaution.synthese({**fiche, "revenus": _salaire("60 000")}, P)
    assert avec_revenu["cible"] == 30000.0
    assert avec_revenu["statut"] == precaution.EXCEDENTAIRE


def test_des_qu_un_support_est_saisi_les_anciennes_cases_ne_se_projettent_plus() -> None:
    """Sinon les liquidités seraient comptées deux fois."""
    fiche = {"liquidites": "50 000", "liquiditesSupports": [_support(solde="40 000")]}
    assert precaution.synthese(fiche, P)["liquidites_totales"] == 40000.0


def test_un_bilan_vide_ne_leve_pas() -> None:
    for fiche in ({}, {"liquiditesSupports": None}, {"liquiditesSupports": ["x"]}):
        resume = precaution.synthese(fiche, P)
        assert resume["mobilisable"] == 0.0
        assert resume["statut"] == precaution.NON_RENSEIGNEE


def test_les_cas_de_reference_du_statut_sont_partages_avec_le_front() -> None:
    """`tests/fixtures/cas_reference_bilan.json`, lu ici et (sa copie) par
    `frontend/src/test/bilan-precaution.test.ts`. Le front affiche le
    statut pendant la saisie, le serveur le sert à la base client : ils ne
    peuvent pas dire deux choses du même dossier."""
    import json
    from pathlib import Path

    corpus = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
        .read_text(encoding="utf-8")
    )
    assert len(corpus["precaution"]) >= 6
    for cas in corpus["precaution"]:
        assert precaution.statut(cas["affectee"], cas["cible"], P) == cas["statut"], cas["nom"]


# --- Les mensualités de crédit entrent dans la cible (9.4) ----------------


def test_les_mensualites_du_bloc_credits_entrent_dans_les_decaissements() -> None:
    """« Les charges courantes viennent du bloc charges ET DES MENSUALITÉS
    DE CRÉDIT. » Les décaissements restent servis (tableau des charges,
    capacité d'épargne) ; ils ne font plus la cible de précaution, qui suit
    l'écran (souhaitée, sinon 6 mois de revenus)."""
    fiche = _fiche(
        liquiditesSupports=[_support(solde="40 000", precaution=True, montant_precaution="8 000")],
        loyerCharges="6 000", autresCharges="12 000",
        credits=[{"id": "c1", "type": "immo_rp", "mensualite": "1 109,20",
                  "periodicite": "mensuelle"}],
    )
    resume = precaution.synthese(fiche, P)
    # 6 000 + 12 000 de charges courantes, 13 310,40 de mensualités à part.
    assert resume["charges_courantes_annuelles"] == 18000.0
    assert round(resume["charge_emprunt_annuelle"], 2) == 13310.40
    assert round(resume["decaissements_annuels"], 2) == 31310.40
    # Les 8 000 affectés sur le support d'avant restent une affectation
    # (mobilisable 32 000), pas un souhait : sans case saisie ni revenu, il
    # n'y a pas de cible, comme à l'écran qui ne lit que les trois cases.
    assert resume["affectee"] == 8000.0
    assert resume["mobilisable"] == 32000.0
    assert resume["cible"] == 0.0
    assert resume["statut"] == precaution.NON_RENSEIGNEE


def test_la_charge_d_emprunt_n_est_jamais_comptee_deux_fois() -> None:
    """Un foyer en cours de reprise porte les deux : le champ d'avant ET le
    bloc neuf. Les additionner doublerait sa charge, donc sa cible."""
    avec_les_deux = precaution.charge_emprunt_annuelle({
        "loyerCharges": "6 000", "chargesEmprunt": "13 310",
        "credits": [{"id": "c1", "mensualite": "1 109,20"}],
    })
    assert round(avec_les_deux, 2) == 13310.40  # le bloc crédits l'emporte
    # Sans bloc crédits, c'est le champ d'avant qui porte la charge.
    assert precaution.charge_emprunt_annuelle({
        "loyerCharges": "6 000", "chargesEmprunt": "13 310",
    }) == 13310.0
    # Et dans les deux cas, le loyer reste seul dans les charges courantes.
    assert precaution.charges_courantes_annuelles({
        "loyerCharges": "6 000", "chargesEmprunt": "13 310",
    }) == 6000.0


def test_des_credits_seuls_suffisent_a_renseigner_les_charges() -> None:
    """Sinon un foyer qui n'a saisi que ses crédits resterait « non
    renseigné », alors qu'on connaît sa charge la plus lourde."""
    assert precaution.charges_renseignees({"credits": [{"id": "c", "mensualite": "800"}]}) is True
    assert precaution.charges_renseignees({}) is False


def test_un_credit_termine_ne_compte_plus_dans_la_charge_d_emprunt() -> None:
    """Même règle que `revenu_du_foyer.credit_en_cours` : le foyer ne
    rembourse plus un prêt dont la date de fin
    est passée. Le bloc reste rempli : le champ d'avant ne revient pas."""
    fiche = {
        "chargesEmprunt": "6 000",
        "credits": [
            {"id": "c", "mensualite": "800"},
            {"id": "auto", "mensualite": "500", "date_fin": "2025-06-01"},
        ],
    }
    assert precaution.charge_emprunt_annuelle(fiche) == 9600.0


# --- Le crédit n'est pas une charge courante -----------------------------------


def test_deux_mille_de_charges_et_un_credit_a_quinze_cents_ne_font_pas_trois_mille_cinq_cents() -> None:
    """Le critère : « saisir 2 000 euros de charges
    et un crédit à 1 500 euros de mensualité. Vérifier que le total charges
    affiché n'est pas 3 500, et que le taux d'endettement utilise bien la
    mensualité »."""
    from app.services import bilan_credits

    fiche = _fiche(
        autresCharges="24 000",  # 2 000 par mois
        credits=[{"id": "c1", "type": "immo_rp", "mensualite": "1 500",
                  "periodicite": "mensuelle"}],
    )
    resume = precaution.synthese(fiche, P)
    assert resume["charges_courantes_annuelles"] == 24000.0
    assert resume["charge_emprunt_annuelle"] == 18000.0
    assert resume["decaissements_annuels"] == 42000.0
    assert precaution.charges_courantes_annuelles(fiche) / 12 == 2000.0

    # Le taux d'endettement rapporte LA MENSUALITÉ au revenu mensuel.
    credits = bilan_credits.synthese(fiche, {"net_recurrent": 60000.0, "net_locatif": 0.0}, P)
    assert credits["mensualites_avec_assurance"] == 1500.0
    assert round(credits["taux_endettement_pct"], 1) == 30.0


def test_un_credit_trimestriel_assure_compte_son_assurance_par_mois() -> None:
    """Crédit trimestriel, échéance 4 500, assurance 50 par MOIS : la charge
    d'emprunt est celle du bloc crédits (12 x la mensualité équivalente,
    18 600), pas 4 x (4 500 + 50) = 18 200. La prime est mensuelle, elle ne
    se compte pas par échéance ; le bilan ne connaît qu'un chiffre, celui du
    taux d'endettement."""
    from app.services import bilan_credits

    fiche = _fiche(
        credits=[{"id": "c1", "type": "professionnel", "mensualite": "4 500",
                  "periodicite": "trimestrielle",
                  "assurance": {"prime_mensuelle": "50"}}],
    )
    assert precaution.charge_emprunt_annuelle(fiche) == 18600.0
    credits = bilan_credits.synthese(fiche, {"net_recurrent": 120000.0, "net_locatif": 0.0}, P)
    assert round(credits["mensualites_avec_assurance"] * 12, 2) == 18600.0


def test_la_capacite_d_epargne_deduit_les_deux_termes() -> None:
    """Hors des charges courantes ne veut pas dire hors de la capacité
    d'épargne : ce qui part en mensualité ne s'épargne pas."""
    fiche = _fiche(autresCharges="24 000",
                   credits=[{"id": "c1", "mensualite": "1 500"}])
    assert precaution.decaissements_annuels(fiche) == 42000.0


# --- Le loyer de la résidence principale remonte dans les charges (E3) -----


def test_le_loyer_de_la_residence_principale_remonte_dans_les_charges() -> None:
    """Saisi au patrimoine immobilier (case « Locataire de la résidence
    principale », loyer mensuel), il n'arrivait nulle part : ni dans les
    charges de l'écran, ni dans celles du document."""
    fiche = _fiche(residencePrincipaleLocataire=True, loyerRP="1 200",
                   autresCharges="6 000")
    resume = precaution.synthese(fiche, P)
    assert resume["loyer_residence_principale_annuel"] == 14400.0
    assert resume["charges_courantes_annuelles"] == 20400.0
    # Un loyer seul suffit à dire que les charges sont renseignées.
    assert precaution.charges_renseignees(
        _fiche(residencePrincipaleLocataire=True, loyerRP="1 200")
    ) is True


def test_un_loyer_sans_la_case_locataire_ne_compte_pas() -> None:
    """La case décochée, le loyer resté dans le champ n'est plus un loyer :
    l'écran ne le montre plus, le bilan ne le compte plus."""
    fiche = {"residencePrincipaleLocataire": False, "loyerRP": "1 200"}
    assert precaution.charges_courantes_annuelles(fiche) == 0.0
    assert precaution.charges_renseignees(fiche) is False


def test_la_precaution_saisie_aux_trois_cases_compte_comme_affectee() -> None:
    """Le tableau des supports a quitté l'écran ; la précaution se dit
    aux trois cases. Un foyer qui en a dit 34 000 ne doit pas s'imprimer
    « Affectée : 0 » sur son bilan signé."""
    fiche = _fiche(
        liquiditesPersonne1="35 000", liquiditesPersonne2="8 000",
        epargnePrecautionPersonne1="22 000", epargnePrecautionPersonne2="12 000",
        loyerCharges="24 000",
    )
    resume = precaution.synthese(fiche, P)
    assert resume["affectee"] == 34000.0
    assert resume["liquidites_totales"] == 43000.0
    assert resume["mobilisable"] == 9000.0
    # La précaution souhaitée est la cible : 43 000 de disponibilités pour
    # 34 000 souhaités, 9 000 d'excédent, conforme (sous 150 %).
    assert resume["cible"] == 34000.0
    assert resume["excedent"] == 9000.0
    assert resume["statut"] == precaution.CONFORME


def test_les_disponibilites_en_lignes_comptent_comme_liquidites() -> None:
    """Comptes courants et livrets se saisissent en
    lignes, dans `placementsFinanciers`. Ils restent des liquidités."""
    fiche = {"placementsFinanciers": [
        {"type": "Compte courant", "encours": "10 000"},
        {"type": "", "bloc": "disponibilites", "encours": "5 000"},
        {"type": "Assurance-vie", "encours": "100 000"},
    ]}
    resume = precaution.synthese(fiche)
    assert resume["liquidites_totales"] == 15_000


def test_une_disponibilite_en_ligne_ne_compte_pas_deux_fois_a_l_entame() -> None:
    fiche = {
        "placementsFinanciers": [{"type": "Livret A", "encours": "50 000"}],
        "epargnePrecaution": "10 000",
        "precautionCibleMode": "manuelle",
        "precautionCibleManuelle": "10 000",
    }
    assert precaution.entame_la_precaution(fiche, 40_000) is None
    assert precaution.entame_la_precaution(fiche, 60_000) is not None


def test_les_charges_d_un_bien_renseignent_les_charges() -> None:
    """Seule la taxe foncière d'un bien (reprise sur la ligne « Taxes
    foncières ») compte encore. Ses charges au réel
    sont déduites de son loyer, elles ne renseignent pas les charges du foyer."""
    assert not precaution.charges_renseignees(
        {"biensImmobiliers": [{"regimeFiscalLoyers": "reel", "chargesDeductibles": "3 000"}]}
    )
    assert precaution.charges_renseignees({"biensImmobiliers": [{"taxeFonciere": "900"}]})
    assert not precaution.charges_renseignees(
        {"biensImmobiliers": [{"regimeFiscalLoyers": "micro", "chargesCopropriete": "3 000"}]}
    )


def test_sous_des_supports_stockes_une_disponibilite_n_est_pas_retiree_du_disponible() -> None:
    """Support 10 000, livret 40 000, assurance-vie 100 000,
    soit 150 000 disponibles et non 110 000."""
    fiche = {
        "liquiditesSupports": [{"id": "s", "type": "compte_courant", "solde": "10 000"}],
        "placementsFinanciers": [
            {"type": "Livret A", "encours": "40 000"},
            {"type": "Assurance-vie", "encours": "100 000"},
        ],
        "epargnePrecaution": "1",
        "precautionCibleMode": "manuelle",
        "precautionCibleManuelle": "1",
    }
    assert precaution.entame_la_precaution(fiche, 140_000) is None


def test_autres_charges_lignes_comptent_dans_les_charges_courantes():
    """Les lignes « Autre » ajoutées avec le « + »
    s'ajoutent à la première, et suffisent à dire que les charges sont saisies."""
    from app.services import bilan_precaution

    fiche = {
        "autresCharges": "500",
        "autresChargesLignes": [
            {"id": "a", "libelle": "Cantine", "montant": "1 200"},
            {"id": "b", "libelle": "Abonnements", "montant": "600"},
            {"id": "c", "libelle": "", "montant": ""},
        ],
    }
    assert bilan_precaution.autres_charges_lignes_annuelles(fiche) == 1800
    assert bilan_precaution.charges_courantes_annuelles(fiche) == 2300
    assert bilan_precaution.charges_renseignees({"autresChargesLignes": fiche["autresChargesLignes"]})
    assert not bilan_precaution.charges_renseignees({})
    assert bilan_precaution.autres_charges_lignes_annuelles({"autresChargesLignes": "n'importe quoi"}) == 0


def test_une_autre_charge_porte_trois_montants():
    """Monsieur, Madame, Commun, comme les lignes
    prédéfinies ; `montant` est la case commune, une ligne d'avant (montant
    unique) se lit commune. Jumelle de `montantAutreCharge` (`lib/bilan-precaution`)."""
    from app.services import bilan_precaution

    ligne = lambda **champs: {"id": "a", "libelle": "Garde", "montant": "", **champs}  # noqa: E731
    assert bilan_precaution.montant_autre_charge(ligne(montantPersonne1="1 200")) == 1200
    assert bilan_precaution.montant_autre_charge(ligne(montantPersonne2="600")) == 600
    assert bilan_precaution.montant_autre_charge(
        ligne(montantPersonne1="100", montantPersonne2="200", montant="300")) == 600
    assert bilan_precaution.montant_autre_charge(ligne()) == 0
    assert bilan_precaution.montant_autre_charge({"id": "e", "libelle": "Ancienne", "montant": "500"}) == 500
    assert bilan_precaution.montant_autre_charge(
        ligne(montantPersonne1="1 000 000", montantPersonne2="2 500 000", montant="500 000")) == 4_000_000
    fiche = {"autresChargesLignes": [
        ligne(id="a", montantPersonne1="1200"), ligne(id="b", montantPersonne2="600"),
        ligne(id="c", montantPersonne1="100", montantPersonne2="200", montant="300"),
        ligne(id="d"), {"id": "e", "libelle": "Ancienne", "montant": "500"},
    ]}
    assert bilan_precaution.autres_charges_lignes_annuelles(fiche) == 2900
    assert bilan_precaution.charges_courantes_annuelles(fiche) == 2900
    assert bilan_precaution.charges_du_foyer(fiche, 0.0) == {
        "recurrentes": 2900, "emprunts": 0, "fiscales": 0, "total": 2900}
    assert bilan_precaution.charges_renseignees({"autresChargesLignes": [ligne(montantPersonne2="50")]})
    assert not bilan_precaution.charges_renseignees({"autresChargesLignes": [ligne()]})


def test_le_compte_a_terme_est_une_disponibilite():
    """« CAT (compte à terme) » rejoint les types de
    disponibilités bancaires ; jumelle de `TYPES_PAR_BLOC.disponibilites`."""
    from app.services import bilan_precaution

    assert "CAT (compte à terme)" in bilan_precaution.TYPES_DISPONIBILITES
    assert bilan_precaution.bloc_du_placement({"type": "CAT (compte à terme)"}) == "disponibilites"


def test_l_ifi_et_la_cehr_cochees_comptent_aux_charges_annuelles():
    """Cochées, elles comptent comme l'impôt sur le revenu
    (total « Charges annuelles du foyer » de l'écran) ; décochées, le montant est ignoré."""
    base = {"impotRevenu": "8 000", "ifi": True, "ifiMontant": "4 200", "cehr": True, "cehrMontant": "3 500"}
    assert precaution.charges_courantes_annuelles(base) == 15_700
    assert precaution.charges_courantes_annuelles({**base, "ifi": False, "cehr": False}) == 8_000


# --- Charges des biens et taxes foncières -------------------------------------


def test_la_ligne_taxes_foncieres_du_foyer_fait_foi() -> None:
    """Saisie une fois, sur la ligne du foyer : la taxe d'un bien n'y
    s'ajoute plus (jamais deux fois)."""
    fiche = {
        "taxeFonciere": "2 000",
        "biensImmobiliers": [{"type": "Résidence principale", "taxeFonciere": "1 500"}],
    }
    assert precaution.taxes_foncieres_annuelles(fiche) == 2000
    assert precaution.charges_courantes_annuelles(fiche) == 2000


def test_ligne_vide_elle_reprend_les_taxes_des_biens() -> None:
    fiche = {"biensImmobiliers": [
        {"type": "Résidence principale", "taxeFonciere": "1 500"},
        {"type": "Investissement locatif", "taxeFonciere": "900"},
    ]}
    assert precaution.taxes_foncieres_annuelles(fiche) == 2400
    assert precaution.charges_courantes_annuelles(fiche) == 2400


def test_une_case_de_membre_suffit_a_remplir_la_ligne() -> None:
    fiche = {"taxeFoncierePersonne1": "300", "biensImmobiliers": [{"taxeFonciere": "1 500"}]}
    assert precaution.taxes_foncieres_annuelles(fiche) == 300


def test_residence_principale_et_micro_n_ont_plus_de_charges() -> None:
    fiche = {"biensImmobiliers": [
        {"type": "Résidence principale", "chargesCopropriete": "1 200", "autresChargesBien": "400"},
        {"type": "Investissement locatif", "regimeFiscalLoyers": "micro",
         "chargesCopropriete": "900", "fraisGestion": "700", "chargesDeductibles": "5 000"},
    ]}
    assert precaution.charges_courantes_annuelles(fiche) == 0


def test_au_reel_les_charges_deductibles_ne_s_ajoutent_pas() -> None:
    """Déduites du loyer du bien, elles ne s'ajoutent pas aussi aux charges
    courantes du bilan imprimé."""
    fiche = {"biensImmobiliers": [{
        "type": "Investissement locatif", "regimeFiscalLoyers": "reel",
        "chargesDeductibles": "3 000", "chargesCopropriete": "900",
    }]}
    assert precaution.charges_courantes_annuelles(fiche) == 0


def test_au_reel_sans_saisie_le_detail_d_avant_est_repris_hors_taxe_fonciere() -> None:
    """La taxe foncière du bien part sur la ligne du foyer ; les charges
    déductibles reprennent copropriété, gestion et assurance (1 700), déduites
    du loyer seulement : 1 200 de charges courantes."""
    bien = {
        "type": "Investissement locatif", "regimeFiscalLoyers": "reel", "loyerAnnuel": "14 400",
        "taxeFonciere": "1 200", "chargesCopropriete": "900", "fraisGestion": "700",
        "autresChargesBien": "100",
    }
    from app.services import bilan_revenus

    assert bilan_revenus.charges_deductibles_du_bien(bien) == 1700
    assert precaution.charges_courantes_annuelles({"biensImmobiliers": [bien]}) == 1200
    # La ligne de revenus fonciers du bien, au réel, lit la même reprise
    # côté serveur.
    [loyers] = bilan_revenus.lignes_du_bilan({"biensImmobiliers": [bien]})
    assert loyers["montant_brut"] == 14_400
    assert loyers["abattement"] == "frais_reels"
    assert loyers["frais_reels"] == 1700
    # Une saisie, même à zéro, fait foi.
    assert bilan_revenus.charges_deductibles_du_bien({**bien, "chargesDeductibles": "0"}) == 0
    # La résidence principale n'a aucune charge de bien, même restée « au réel ».
    assert bilan_revenus.charges_deductibles_du_bien({**bien, "type": "Résidence principale"}) == 0
