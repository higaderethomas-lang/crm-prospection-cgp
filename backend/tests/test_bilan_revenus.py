"""Les revenus du foyer par CATÉGORIE FISCALE.

Il est essentiel de savoir si un revenu relève des traitements et salaires,
des BNC ou des BIC. Un montant global par personne ne le dit pas.

Ce que ces tests tiennent :
- l'abattement dépend de la catégorie ET du régime, et il est borné ;
- ce que le patrimoine professionnel et les biens locatifs savent déjà
  REMONTE ici, sans ressaisie et sans être stocké deux fois ;
- une fiche d'avant ce bloc reste lisible, son montant global projeté en
  une ligne, jamais perdu ni compté deux fois ;
- le conseiller peut reprendre la main sur une ligne dérivée sans perdre la
  remontée automatique des autres.
"""

import pytest
import sqlalchemy as sa

from app.models.organisation import UtilisateurCabinet
from app.services import bilan_revenus as revenus
from app.services import parametres_bilan

P = parametres_bilan.defauts()


@pytest.fixture
def pilotage_conformite(session, utilisateur_dev):
    """Les PUT de paramètres-bilan sont gardés : ces
    tests jugent la validation, pas la garde (tenue par
    `test_reglages_garde_parametres.py`)."""
    session.execute(
        sa.update(UtilisateurCabinet)
        .where(UtilisateurCabinet.utilisateur_id == utilisateur_dev.id)
        .values(responsable_conformite=True)
    )
    session.flush()


def _ligne(**champs):
    return {"id": "l1", "titulaire": "personne1", "montant_brut": "0", **champs}


# --- Abattements ----------------------------------------------------------


def test_le_salaire_porte_l_abattement_de_dix_pour_cent() -> None:
    calcul = revenus.abattement(
        _ligne(categorie=revenus.TRAITEMENTS_SALAIRES, montant_net="60 000"), P
    )
    assert calcul["methode"] == "forfaitaire"
    assert calcul["montant"] == 6000.0
    assert calcul["base_imposable"] == 54000.0


def test_l_abattement_du_salaire_est_PLAFONNÉ() -> None:
    """Un très haut revenu n'abat pas 10 % sans fin : c'est le plafond de la
    loi de finances (240 000 euros de revenus)."""
    plafond = P["revenus"]["traitements_salaires"]["plafond_euros"]
    calcul = revenus.abattement(
        _ligne(categorie=revenus.TRAITEMENTS_SALAIRES, montant_net="240000"), P
    )
    assert calcul["montant"] == plafond
    assert calcul["base_imposable"] == 240000.0 - plafond


def test_l_abattement_du_salaire_a_un_PLANCHER_mais_jamais_plus_que_le_revenu() -> None:
    plancher = P["revenus"]["traitements_salaires"]["plancher_euros"]
    assert revenus.abattement(
        _ligne(categorie=revenus.TRAITEMENTS_SALAIRES, montant_net="1000"), P
    )["montant"] == plancher
    # Un revenu inférieur au plancher : on n'abat pas plus qu'on ne gagne.
    petit = revenus.abattement(
        _ligne(categorie=revenus.TRAITEMENTS_SALAIRES, montant_net="200"), P
    )
    assert petit["montant"] == 200.0
    assert petit["base_imposable"] == 0.0


def test_jamais_plus_imposable_que_percu_sur_un_salaire_ou_un_benefice() -> None:
    """65 000 EUR brut et 50 700 net ne sortent pas 58 500 imposables ; un BNC
    à la déclaration contrôlée de 180 000 EUR de recettes pour 125 000 de
    bénéfice ne sort pas 180 000. Sinon le bilan signé imprimerait « Net
    imposable 238 500 EUR » sous « Net perçu 175 700 EUR »."""
    fiche = {"revenus": [
        {"id": "e", "titulaire": "personne2", "categorie": revenus.TRAITEMENTS_SALAIRES,
         "montant_brut": "65 000", "montant_net": "50 700"},
        {"id": "c", "titulaire": "personne1", "categorie": revenus.BNC,
         "regime": "declaration_controlee",
         "montant_brut": "180 000", "montant_net": "125 000"},
    ]}
    s = revenus.synthese(fiche)
    salaire, bnc = s["lignes"]
    assert salaire["imposable"] == 45630.0
    assert bnc["imposable"] == 125000.0
    assert s["foyer"]["imposable"] <= s["foyer"]["net"]


def test_chaque_micro_a_son_taux() -> None:
    """Le régime, pas seulement la catégorie : un BNC au réel n'abat rien,
    au micro il abat 34 %."""
    cas = [
        (revenus.BNC, "micro_bnc", None, 34),
        (revenus.BNC, "declaration_controlee", None, 0),
        (revenus.BIC, "micro_bic", "vente", 71),
        (revenus.BIC, "micro_bic", "service", 50),
        (revenus.BIC, "micro_bic", "lmnp", 50),
        (revenus.BIC, "reel", "lmnp", 0),
        (revenus.FONCIERS, "micro_foncier", None, 30),
        (revenus.FONCIERS, "reel", None, 0),
        (revenus.BA, "micro_ba", None, 87),
    ]
    for categorie, regime, sous_type, attendu_pct in cas:
        calcul = revenus.abattement(
            _ligne(categorie=categorie, regime=regime, sous_type=sous_type,
                   montant_brut="100000"), P
        )
        assert calcul["montant"] == 100000.0 * attendu_pct / 100, (categorie, regime)


def test_les_dividendes_n_abattent_qu_au_bareme() -> None:
    """L'abattement de 40 % est la contrepartie du barème progressif : au
    PFU, régime de droit commun, il n'existe pas. Se tromper là-dessus fait
    un revenu imposable faux dans un document signé."""
    au_pfu = revenus.abattement(
        _ligne(categorie=revenus.RCM_DIVIDENDES, regime="pfu", montant_brut="50000"), P
    )
    au_bareme = revenus.abattement(
        _ligne(categorie=revenus.RCM_DIVIDENDES, regime="bareme", montant_brut="50000"), P
    )
    assert au_pfu["montant"] == 0.0
    assert au_bareme["montant"] == 20000.0


def test_les_frais_reels_remplacent_l_abattement_et_ne_le_depassent_pas() -> None:
    calcul = revenus.abattement(
        _ligne(categorie=revenus.TRAITEMENTS_SALAIRES, montant_net="60000",
               abattement="frais_reels", frais_reels="9 500"), P
    )
    assert calcul == {
        "methode": "frais_reels", "taux_pct": None,
        "montant": 9500.0, "base_imposable": 50500.0,
    }
    # Des frais supérieurs au revenu ne créent pas un revenu négatif.
    assert revenus.abattement(
        _ligne(categorie=revenus.TRAITEMENTS_SALAIRES, montant_net="1000",
               abattement="frais_reels", frais_reels="5000"), P
    )["base_imposable"] == 0.0


def test_un_cabinet_qui_change_un_taux_change_le_calcul() -> None:
    """Les taux ne sont pas en dur dans le calcul : c'est toute la raison
    d'être de `parametres_bilan`."""
    surcharge = parametres_bilan.fusionner(
        {"revenus": {"micro_bnc": {"abattement_pct": 50, "plancher_euros": 0}}}
    )
    calcul = revenus.abattement(
        _ligne(categorie=revenus.BNC, regime="micro_bnc", montant_brut="100000"), surcharge
    )
    assert calcul["montant"] == 50000.0


# --- Ce qui remonte : les loyers des biens, et rien d'autre -------------


def _fiche_dirigeant(statut: str, **extra):
    return {
        "societes": [{
            "id": "s1", "nom": "Bellerive Gestion", "attribution": "personne1",
            "statutSocialDirigeant": statut, "remunerationDirigeant": "80 000",
            "dividendesPercus": "20 000",
        }],
        **extra,
    }


def test_seuls_les_loyers_remontent_jamais_les_revenus_professionnels() -> None:
    """La rémunération et les dividendes
    du bilan société ne remontent plus, le `revenuAnnuel` de l'état civil ne
    se projette plus ; seuls les loyers des biens remontent. Jumelle de
    `lignesDerivees` / `lignesDuBilan` côté écran."""
    fiche = _fiche_dirigeant(
        "TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)",
        personne1={"revenuAnnuel": "60 000"},
        personne2={"revenuAnnuel": "45 000"},
        biensImmobiliers=[{"description": "Studio Lambert", "loyerAnnuel": "9 600", "attribution": "Commun"}],
    )
    assert [l["source"] for l in revenus.lignes_derivees(fiche)] == ["bien:0:loyer"]
    synthese = revenus.synthese(fiche)
    assert [l["origine"] for l in synthese["lignes"]] == ["bien_locatif"]
    assert synthese["foyer"]["brut"] == 9600.0


def test_sous_tous_les_statuts_rien_ne_remonte_des_societes() -> None:
    """Quel que soit le statut social, la société ne fabrique plus de ligne de
    revenu. « Aucun » se lit toujours (tableau des sociétés, bilan imprimé)."""
    for statut in ("Assimilé salarié", "TNS", "Facturation", "Aucun"):
        assert revenus.lignes_derivees(_fiche_dirigeant(statut)) == [], statut
    assert revenus.sans_revenu_de_dirigeant("Aucun")
    assert not revenus.sans_revenu_de_dirigeant("TNS")
    assert not revenus.sans_revenu_de_dirigeant(None)


def test_un_bien_locatif_genere_sa_ligne_de_revenu_foncier() -> None:
    fiche = {"biensImmobiliers": [
        {"description": "Studio Lambert", "loyerMensuel": "800", "attribution": "Commun"},
        {"description": "Résidence principale", "loyerMensuel": "", "attribution": "Commun"},
    ]}
    [ligne] = revenus.lignes_derivees(fiche)
    assert ligne["categorie"] == revenus.FONCIERS
    assert ligne["montant_brut"] == 9600.0
    assert ligne["regime"] == "micro_foncier"
    assert ligne["titulaire"] == "foyer"


def test_le_regime_choisi_sur_le_bien_commande_la_ligne_de_revenu() -> None:
    """Micro ou réel se choisit sur le bien, la ligne le suit."""
    micro_foncier = {"description": "A", "loyerAnnuel": "20000", "regimeFiscalLoyers": "micro"}
    micro_bic = {"description": "B", "loyerAnnuel": "10000", "regimeLocatif": "bic", "regimeFiscalLoyers": "micro"}
    reel = {"description": "C", "loyerAnnuel": "10000", "regimeFiscalLoyers": "reel", "chargesDeductibles": "4000"}
    a, b, c = revenus.lignes_derivees({"biensImmobiliers": [micro_foncier, micro_bic, reel]})
    assert a["regime"] == "micro_foncier"  # le choix prime sur le seuil par défaut
    assert (b["categorie"], b["regime"]) == (revenus.BIC, "micro_bic")
    assert c["regime"] == "reel"
    assert (c["abattement"], c["frais_reels"]) == ("frais_reels", 4000.0)


def test_au_dela_du_seuil_le_foncier_bascule_au_reel() -> None:
    fiche = {"biensImmobiliers": [{"description": "Immeuble", "loyerMensuel": "2000"}]}
    assert revenus.lignes_derivees(fiche)[0]["regime"] == "reel"


def _fiche_loyer(**extra):
    return {
        "biensImmobiliers": [{"description": "Studio Lambert", "loyerAnnuel": "9 600", "attribution": "Commun"}],
        **extra,
    }


def test_une_ligne_derivee_ne_se_stocke_pas() -> None:
    """Elle se recalcule à chaque lecture : corriger le loyer du bien corrige
    le revenu, sans ressaisie et sans deux vérités."""
    fiche = _fiche_loyer()
    avant = revenus.synthese(fiche)["foyer"]["brut"]
    fiche["biensImmobiliers"][0]["loyerAnnuel"] = "10 600"
    assert revenus.synthese(fiche)["foyer"]["brut"] == avant + 1000
    assert "revenus" not in fiche


def test_une_ligne_saisie_d_avant_qui_reprenait_une_societe_reste_comptee() -> None:
    """Une ligne déjà saisie par le CGP reste. Une reprise d'avant
    (`remplace: "societe:…"`) est une ligne saisie comme une autre, comptée ;
    une reprise de loyer éteint toujours le loyer remonté."""
    fiche = _fiche_dirigeant(
        "Facturation (prestation facturée par une autre entité)",
        biensImmobiliers=[{"description": "Studio Lambert", "loyerAnnuel": "9 600", "attribution": "Commun"}],
    )
    fiche["revenus"] = [
        {
            "id": "manuelle", "remplace": "societe:s1:remuneration", "titulaire": "personne1",
            "categorie": revenus.BIC, "regime": "micro_bic", "sous_type": "service",
            "libelle": "Facturation Bellerive", "montant_brut": "80 000",
        },
        {
            "id": "loyer", "remplace": "bien:0:loyer", "titulaire": "foyer",
            "categorie": revenus.FONCIERS, "montant_brut": "9 000",
        },
    ]
    lignes = revenus.lignes_du_bilan(fiche)
    assert [l.get("id") for l in lignes] == ["manuelle", "loyer"]
    assert revenus.synthese(fiche)["foyer"]["brut"] == 89000.0


def test_un_doublon_saisi_a_la_main_est_SIGNALÉ_pas_supprime() -> None:
    """Deux revenus réels du même ordre existent : personne d'autre que le
    conseiller ne peut trancher."""
    fiche = _fiche_loyer(revenus=[{
        "id": "doublon", "titulaire": "foyer",
        "categorie": revenus.FONCIERS, "montant_brut": "9 600",
    }])
    synthese = revenus.synthese(fiche)
    assert [d["source"] for d in synthese["doublons"]] == ["bien:0:loyer"]
    # Rien n'a été retiré : les deux lignes comptent, l'écran alerte.
    assert synthese["par_categorie"][revenus.FONCIERS]["brut"] == 19200.0


def test_un_doublon_saisi_en_net_seul_est_signale_aussi() -> None:
    """Le net saisi remplace le brut. Une ligne qui
    n'a plus que son net doit rester comparée aux lignes reprises."""
    fiche = _fiche_loyer(revenus=[{
        "id": "doublon", "titulaire": "foyer",
        "categorie": revenus.FONCIERS, "montant_brut": "", "montant_net": "9 600",
    }])
    synthese = revenus.synthese(fiche)
    assert [d["source"] for d in synthese["doublons"]] == ["bien:0:loyer"]


# --- Les fiches d'avant ---------------------------------------------------


def test_une_fiche_d_avant_le_bloc_s_ouvre_vierge() -> None:
    """Le montant global de l'état civil ne se
    projette plus en ligne « Revenu annuel déclaré ». Le CGP saisit chaque
    revenu ; rien n'est inventé."""
    fiche = {"personne1": {"revenuAnnuel": "60 000"}, "personne2": {"revenuAnnuel": "45000"}}
    synthese = revenus.synthese(fiche)
    assert synthese["lignes"] == []
    assert synthese["foyer"]["brut"] == 0.0


def test_des_que_le_bloc_est_rempli_l_ancien_montant_ne_se_projette_plus() -> None:
    """Sinon le revenu serait compté deux fois, et le bilan mentirait du
    simple au double."""
    fiche = {
        "personne1": {"revenuAnnuel": "60 000"},
        "revenus": [{"id": "l1", "titulaire": "personne1",
                     "categorie": revenus.TRAITEMENTS_SALAIRES, "montant_brut": "62 000"}],
    }
    synthese = revenus.synthese(fiche)
    assert synthese["foyer"]["brut"] == 62000.0
    assert all(l["origine"] != "historique" for l in synthese["lignes"])


def test_un_bilan_vide_ne_leve_pas_et_rend_des_zeros() -> None:
    """Aucun champ n'est bloquant : le bilan s'affiche à tous les stades de
    remplissage."""
    for fiche in ({}, {"revenus": []}, {"societes": None}, {"revenus": ["n'importe quoi"]}):
        synthese = revenus.synthese(fiche)
        assert synthese["foyer"] == {"brut": 0.0, "net": 0.0, "imposable": 0.0}


# --- Totaux et ce que les autres blocs y lisent ---------------------------


def test_les_totaux_se_lisent_par_categorie_par_titulaire_et_pour_le_foyer() -> None:
    fiche = {"revenus": [
        {"id": "a", "titulaire": "personne1", "categorie": revenus.TRAITEMENTS_SALAIRES,
         "montant_brut": "60 000", "montant_net": "46 000"},
        {"id": "b", "titulaire": "personne2", "categorie": revenus.BNC,
         "regime": "micro_bnc", "montant_brut": "40 000", "montant_net": "30 000"},
        {"id": "c", "titulaire": "foyer", "categorie": revenus.FONCIERS,
         "regime": "micro_foncier", "montant_brut": "12 000", "montant_net": "12 000"},
    ]}
    s = revenus.synthese(fiche)
    assert s["par_titulaire"]["personne1"]["brut"] == 60000.0
    assert s["par_titulaire"]["personne2"]["brut"] == 40000.0
    assert s["par_titulaire"]["foyer"]["brut"] == 12000.0
    assert s["foyer"]["net"] == 88000.0
    assert s["par_categorie"][revenus.BNC]["imposable"] == 40000.0 * 0.66
    # Ce que le taux d'endettement et la capacité d'épargne viennent lire.
    assert s["net_recurrent"] == 88000.0
    assert s["net_locatif"] == 12000.0
    assert s["brut_locatif"] == 12000.0


def test_les_loyers_bruts_se_lisent_a_part_du_net() -> None:
    """La base de l'endettement retient les loyers BRUTS à 70 % : la
    synthèse les sort à part du net estimé. Une ligne qui n'a que son net
    le porte comme loyer ; une plus-value n'est ni récurrente ni
    locative. Un foncier au seul brut (fiche d'avant, sans net saisi) ne
    compte nulle part, ses loyers non plus."""
    fiche = {"revenus": [
        {"id": "a", "titulaire": "personne1", "categorie": revenus.TRAITEMENTS_SALAIRES,
         "montant_brut": "", "montant_net": "36 000"},
        {"id": "b", "titulaire": "foyer", "categorie": revenus.FONCIERS,
         "regime": "micro_foncier", "montant_brut": "12 000"},
        {"id": "c", "titulaire": "foyer", "categorie": revenus.FONCIERS,
         "regime": "micro_foncier", "montant_brut": "", "montant_net": "6 000"},
        {"id": "d", "titulaire": "foyer", "categorie": revenus.PLUS_VALUES,
         "montant_brut": "50 000"},
    ]}
    s = revenus.synthese(fiche)
    assert s["brut_locatif"] == 6000.0
    assert s["net_locatif"] == pytest.approx(6000)


def test_la_synthese_ne_recalcule_plus_d_impot() -> None:
    """Pas d'impôt estimé à 1 part ; ni l'écran
    ni le document ne le lisaient, et un impôt recalculé risque d'être faux
    devant le client."""
    fiche = {"revenus": [{"id": "a", "titulaire": "personne1",
                          "categorie": revenus.TRAITEMENTS_SALAIRES, "montant_brut": "90 000"}]}
    s = revenus.synthese(fiche)
    # Abattement de 10 % sur le net estimé après cotisations.
    assert round(s["foyer"]["imposable"], 2) == round(90000.0 * 0.78 * 0.9, 2)
    assert not any("impot" in cle for cle in s)
    assert not hasattr(revenus, "impot_revenu_estime_1_part")


def test_le_net_non_saisi_est_estime_et_se_dit() -> None:
    """Le net d'une ligne qui n'a que son brut
    ne compte pas (0, marqué estimé : un tiret à l'écran et à l'imprimé).
    L'imposable estimé, qui ne s'imprime pas, garde le net estimé pour base.

    ESTIMÉ AU TAUX DE LA CATÉGORIE, jamais recopié du brut (sinon « 45 000
    bruts » donnerait un net perçu identique). L'IMPOSABLE suit le net :
    l'abattement de 10 % porte sur le net imposable, après cotisations,
    jamais sur le brut - sinon l'imposable dépasserait le net.
    """
    fiche = {"revenus": [{"id": "a", "titulaire": "personne1",
                          "categorie": revenus.TRAITEMENTS_SALAIRES, "montant_brut": "60 000"}]}
    [ligne] = revenus.synthese(fiche)["lignes"]
    assert (round(ligne["net"]), ligne["net_estime"]) == (0, True)
    assert (round(ligne["imposable"]), ligne["imposable_estime"]) == (42120, True)
    assert revenus.net_estime(60000, revenus.TRAITEMENTS_SALAIRES, P) == pytest.approx(46800)


def test_les_revenus_exceptionnels_ne_sont_pas_recurrents() -> None:
    """On ne prête pas sur une plus-value, et on ne bâtit pas une capacité
    d'épargne dessus."""
    fiche = {"revenus": [
        {"id": "a", "titulaire": "personne1", "categorie": revenus.TRAITEMENTS_SALAIRES,
         "montant_brut": "60 000", "montant_net": "60 000"},
        {"id": "b", "titulaire": "personne1", "categorie": revenus.PLUS_VALUES,
         "montant_brut": "200 000", "montant_net": "200 000"},
    ]}
    s = revenus.synthese(fiche)
    assert s["foyer"]["net"] == 260000.0
    assert s["net_recurrent"] == 60000.0


def test_le_referentiel_sert_le_vocabulaire_ferme() -> None:
    definition = revenus.definition_formulaire()
    codes = [c["code"] for c in definition["categories"]]
    assert revenus.TRAITEMENTS_SALAIRES in codes and revenus.BNC in codes and revenus.BIC in codes
    bic = next(c for c in definition["categories"] if c["code"] == revenus.BIC)
    assert {s["code"] for s in bic["sous_types"]} >= {"lmnp", "lmp"}
    # Le référentiel ne sert JAMAIS les taux : ils vivent dans les paramètres.
    assert "abattement_pct" not in str(definition)


# --- Le référentiel servi au front ----------------------------------------


def test_le_referentiel_bilan_sert_le_vocabulaire_et_les_hypotheses(client) -> None:
    reponse = client.get("/api/v1/referentiel/bilan")
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [c["code"] for c in corps["revenus"]["categories"]][0] == revenus.TRAITEMENTS_SALAIRES
    assert corps["parametres"]["precaution"]["mois_de_charges"] == 3
    assert corps["parametres"]["millesime"] == parametres_bilan.MILLESIME
    # Les hypothèses portent leur libellé : elles s'affichent, elles ne se
    # cachent pas dans le code.
    libelles = {h["cle"]: h["libelle"] for h in corps["hypotheses"]}
    assert "endettement.seuil_max_pct" in libelles
    # ET LEUR DÉFAUT : c'est ce que l'écran de réglage met en
    # `placeholder`, donc ce vers quoi un champ vidé revient. Sans lui, le
    # conseiller efface une surcharge sans savoir ce qu'il retrouve. C'est la
    # valeur du MODULE, pas celle du cabinet : les deux coïncident ici parce
    # qu'aucune surcharge n'est posée, le test suivant les sépare.
    defauts = {h["cle"]: h["defaut"] for h in corps["hypotheses"]}
    assert defauts["endettement.seuil_max_pct"] == 35
    assert all(h["defaut"] is not None for h in corps["hypotheses"])


def test_un_cabinet_surcharge_ses_hypotheses(client, session, utilisateur_dev) -> None:
    """Nul = les défauts ; seules les clés réglées sont stockées, pour qu'un
    défaut corrigé dans le code rattrape les cabinets."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    cabinet.parametres_bilan = {"revenus": {"mois_epargne_precaution": 9}}
    session.flush()
    corps = client.get("/api/v1/referentiel/bilan").json()
    assert corps["parametres"]["revenus"]["mois_epargne_precaution"] == 9
    # Le reste n'a pas bougé.
    assert corps["parametres"]["endettement"]["seuil_max_pct"] == 35
    # LE DÉFAUT NE SUIT PAS LA SURCHARGE : c'est là qu'on retombe en vidant le
    # champ dans l'écran de réglage. S'il valait 9 lui aussi, effacer la
    # surcharge n'aurait plus aucun repère et le champ serait sans retour.
    hypothese = next(
        h for h in corps["hypotheses"] if h["cle"] == "revenus.mois_epargne_precaution"
    )
    assert hypothese["valeur"] == 9
    assert hypothese["defaut"] == 6
    # Un seul réglage de précaution sur l'écran Master : les
    # mois de charges restent lus (front, base client) mais ne s'y règlent plus.
    assert "precaution.mois_de_charges" not in {h["cle"] for h in corps["hypotheses"]}
    assert corps["parametres"]["precaution"]["mois_de_charges"] == 3


# --- Le corpus de référence, partagé avec le front ------------------------


def test_les_cas_de_reference_donnent_le_meme_resultat_qu_au_front() -> None:
    """`tools/cas_reference_bilan.json` est lu par les DEUX suites (celle-ci
    et `frontend/src/test/bilan-revenus.test.ts`).

    Le front calcule pour afficher en direct, le back pour les documents,
    les filtres et la base client : sans ce corpus commun, les deux
    dériveraient et le bilan dirait deux choses selon l'écran qui le
    regarde. Une règle qui change se change dans le corpus d'abord.
    """
    import json
    from pathlib import Path

    corpus = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
        .read_text(encoding="utf-8")
    )
    assert len(corpus["revenus"]) >= 15
    for cas in corpus["revenus"]:
        calcul = revenus.abattement(cas["ligne"], P)
        assert round(calcul["montant"], 2) == cas["abattement"], cas["nom"]
        assert round(calcul["base_imposable"], 2) == cas["imposable"], cas["nom"]


def test_les_abattements_de_dix_pour_cent_se_bornent_sur_le_foyer() -> None:
    """Plancher et plafond posés à chaque ligne
    donneraient deux plafonds à un retraité qui touche deux pensions. Salaires
    bornés par titulaire, pensions plafonnées par FOYER (art. 158, 5-a) et
    réparties au prorata. Corpus partagé avec `bilan-revenus.test.ts`."""
    import json
    from pathlib import Path

    corpus = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "cas_reference_bilan.json")
        .read_text(encoding="utf-8")
    )["revenus_du_foyer"]["cas"]
    for cas in corpus:
        s = revenus.synthese(
            {"revenus": cas["lignes"], "situationMatrimoniale": cas.get("situation", "")}, P
        )
        montants = [round(l["abattement"]["montant"], 2) for l in s["lignes"]]
        assert montants == cas["abattements"], cas["nom"]
        assert round(sum(montants), 2) == cas["total"], cas["nom"]
        for ligne in s["lignes"]:
            assert round(ligne["imposable"], 2) == round(
                ligne["abattement"]["base_imposable"], 2
            ), cas["nom"]
        assert round(s["foyer"]["imposable"], 2) == round(
            sum(float(l["montant_net"]) for l in cas["lignes"]) - cas["total"], 2
        ), cas["nom"]


def test_les_prelevements_sociaux_suivent_l_assiette() -> None:
    """LFSS 2026 : 18,6 % en cas général. Le net d'un revenu foncier est
    le revenu avant impôt, sans les 17,2 % (le paramètre reste)."""
    assert P["revenus"]["prelevements_sociaux_pct"] == 18.6
    assert P["revenus"]["prelevements_sociaux_derogatoires_pct"] == 17.2
    assert revenus.net_estime(10000, revenus.RCM_DIVIDENDES, P) == pytest.approx(8140)
    assert revenus.net_estime(10000, revenus.FONCIERS, P) == 10000


def test_les_hypotheses_se_reglent_par_cabinet(
    client, session, pilotage_conformite
) -> None:
    """« Toutes les hypothèses doivent être affichées ET MODIFIABLES, jamais
    cachées dans le code » : affichées sans être modifiables, elles seraient
    cachées derrière un déploiement."""
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_annuel_pct": 4.5}}},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["parametres"]["retraite"]["rendement_annuel_pct"] == 4.5
    # Le référentiel sert désormais la valeur du cabinet.
    assert client.get("/api/v1/referentiel/bilan").json()[
        "parametres"]["retraite"]["rendement_annuel_pct"] == 4.5
    # Et SEULE la clé réglée est stockée : un défaut corrigé dans le code
    # doit continuer de rattraper ce cabinet.
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_bilan == {
        "retraite": {"rendement_annuel_pct": 4.5}
    }


def test_un_corps_sans_parametres_est_refuse(client, pilotage_conformite) -> None:
    reponse = client.put("/api/v1/reglages/parametres-bilan", json={"rendement": 4})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_une_hypothese_hors_bornes_est_refusee_sans_rien_ecrire(
    client, session, pilotage_conformite
) -> None:
    """Un seuil d'endettement à -5 % ne se stocke pas pour tout le cabinet,
    sans un mot. Bornes à l'écriture : aucun pourcentage, nombre de
    mois ni durée négatifs ; une part du revenu ne dépasse pas 100 %."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    avant = session.get(Cabinet, ID_CABINET_DEV).parametres_bilan
    bareme = [{"jusqu_a_euros": 10000, "taux_pct": 0}, {"jusqu_a_euros": None, "taux_pct": 120}]
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={
            "parametres": {
                "endettement": {"seuil_max_pct": -5, "ponderation_locative_pct": 150},
                "precaution": {"mois_de_charges": -1},
                "retraite": {"duree_restitution_annees": -10},
                "revenus": {
                    "traitements_salaires": {"abattement_pct": -1},
                    "micro_bnc": {"abattement_pct": 150},
                    "bareme_ir_1_part": bareme,
                },
            }
        },
    )
    assert reponse.status_code == 422, reponse.text
    details = reponse.json()["erreur"]["details"]
    assert details["endettement.seuil_max_pct"] == "entre 0 et 100"
    assert details["endettement.ponderation_locative_pct"] == "entre 0 et 100"
    assert details["precaution.mois_de_charges"] == "au moins 0"
    assert details["retraite.duree_restitution_annees"] == "au moins 0"
    # Les taux de la fiscalité des revenus sont des parts du revenu.
    assert details["revenus.traitements_salaires.abattement_pct"] == "entre 0 et 100"
    assert details["revenus.micro_bnc.abattement_pct"] == "entre 0 et 100"
    # Le barème se règle au niveau de la plateforme, jamais par un
    # cabinet (ses bornes : `test_bareme_plateforme.py`).
    assert details["revenus.bareme_ir_1_part"] == "réglé par l'administrateur de la plateforme"
    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_bilan == avant

    # Les bornes elles-mêmes passent (zéro n'est pas un négatif).
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"endettement": {"seuil_max_pct": 100}}},
    )
    assert reponse.status_code == 200, reponse.text


def test_le_referentiel_sert_les_bornes_de_chaque_hypothese(client) -> None:
    """Le champ porte les bornes que le serveur applique."""
    hypotheses = {
        h["cle"]: h for h in client.get("/api/v1/referentiel/bilan").json()["hypotheses"]
    }
    assert (hypotheses["endettement.seuil_max_pct"]["min"],
            hypotheses["endettement.seuil_max_pct"]["max"]) == (0, 100)
    assert (hypotheses["retraite.duree_restitution_annees"]["min"],
            hypotheses["retraite.duree_restitution_annees"]["max"]) == (0, None)


def test_deux_reglages_du_meme_chapitre_se_cumulent(
    client, session, pilotage_conformite
) -> None:
    """Le PUT fusionne à la profondeur que `fusionner` lit (deux niveaux) :
    régler le rendement de restitution aujourd'hui ne renvoie pas à son
    défaut le rendement réglé hier."""
    client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_annuel_pct": 4.5}}},
    )
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_restitution_pct": 3.0}}},
    )
    assert reponse.status_code == 200, reponse.text
    retraite = reponse.json()["parametres"]["retraite"]
    assert retraite["rendement_annuel_pct"] == 4.5
    assert retraite["rendement_restitution_pct"] == 3.0
    # Le stockage porte les DEUX surcharges, rien d'autre.
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_bilan == {
        "retraite": {"rendement_annuel_pct": 4.5, "rendement_restitution_pct": 3.0}
    }


def test_none_efface_la_surcharge_et_rend_le_defaut(
    client, session, pilotage_conformite
) -> None:
    """`None` est le chemin de retour au défaut du produit : la surcharge
    s'efface du JSONB au lieu de s'y enregistrer, et un chapitre vidé
    disparaît."""
    client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_annuel_pct": 4.5}}},
    )
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_annuel_pct": None}}},
    )
    assert reponse.status_code == 200, reponse.text
    # La valeur effective est redevenue le défaut du produit.
    from app.services import parametres_bilan as service_bilan

    defaut = service_bilan.DEFAUTS["retraite"]["rendement_annuel_pct"]
    assert reponse.json()["parametres"]["retraite"]["rendement_annuel_pct"] == defaut
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_bilan == {}


def test_un_scalaire_sous_un_chapitre_est_refuse_sans_rien_ecraser(
    client, session, pilotage_conformite
) -> None:
    """`{"retraite": 5}` écraserait le dict stocké (perte des surcharges
    voisines) puis `fusionner` l'ignorerait - un réglage perdu sans un mot.
    Validé à l'ÉCRITURE."""
    client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_annuel_pct": 4.5}}},
    )
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": 5}},
    )
    assert reponse.status_code == 422, reponse.text
    corps = reponse.json()["erreur"]
    assert corps["code"] == "champs_invalides"
    assert corps["details"]["retraite"] == "objet attendu"
    # La surcharge d'hier est INTACTE : rien ne s'écrit sur un refus.
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_bilan == {
        "retraite": {"rendement_annuel_pct": 4.5}
    }


def test_une_valeur_non_numerique_est_refusee_a_l_ecriture(
    client, pilotage_conformite
) -> None:
    """Une chaîne stockée entrait telle quelle dans les calculs à la
    lecture : chaque bilan du cabinet levait, sans autre issue qu'une
    écriture en base."""
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={"parametres": {"retraite": {"rendement_annuel_pct": "abc"}}},
    )
    assert reponse.status_code == 422, reponse.text
    details = reponse.json()["erreur"]["details"]
    assert details["retraite.rendement_annuel_pct"] == "nombre attendu"


def test_un_bloc_imbrique_se_valide_en_profondeur(
    client, pilotage_conformite
) -> None:
    """La fusion de niveau 2 remplace un bloc de revenus ENTIER : sans
    validation récursive, `{"abattement_pct": true}` entrait au complet
    (`True` est un entier en Python, il aurait valu 1 %)."""
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan",
        json={
            "parametres": {
                "revenus": {"traitements_salaires": {"abattement_pct": True}}
            }
        },
    )
    assert reponse.status_code == 422, reponse.text
    details = reponse.json()["erreur"]["details"]
    assert (
        details["revenus.traitements_salaires.abattement_pct"]
        == "nombre attendu"
    )


def test_le_bareme_se_valide_comme_liste_de_tranches(
    client, session, utilisateur_dev
) -> None:
    """Le barème est la seule LISTE du jeu : une tranche mal formée est
    refusée, une liste bien formée s'enregistre (dernière tranche sans
    plafond, `jusqu_a_euros` nul). Il se règle au niveau de la
    plateforme, par le Master."""
    utilisateur_dev.role_global = "admin_groupe"
    session.flush()
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={
            "parametres": {
                "revenus": {"bareme_ir_1_part": [{"jusqu_a_euros": "x", "taux_pct": 11}]}
            }
        },
    )
    assert reponse.status_code == 422, reponse.text

    bareme = [
        {"jusqu_a_euros": 12000, "taux_pct": 0},
        {"jusqu_a_euros": None, "taux_pct": 30},
    ]
    reponse = client.put(
        "/api/v1/reglages/parametres-bilan-plateforme",
        json={"parametres": {"revenus": {"bareme_ir_1_part": bareme}}},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["parametres"]["revenus"]["bareme_ir_1_part"] == bareme


# --- L'attribution ancrée sur l'identité d'un membre -----------------------
#
# Le front projette les attributions à la lecture, le back lit le JSONB
# BRUT : toute valeur `personne:<uuid>` retomberait ici sur « foyer ».
# Seuls les loyers des biens remontent : c'est par eux que la règle se
# tient.

GERALDINE = "00000000-0000-4000-9000-000000000001"
PIERRE = "00000000-0000-4000-9000-000000000002"
FOYER = (GERALDINE, PIERRE)


def _bien_loue(attribution: str) -> dict:
    return {"biensImmobiliers": [{
        "type": "Investissement locatif", "valeur": "220 000",
        "loyerMensuel": "900", "attribution": attribution,
    }]}


def test_une_attribution_par_IDENTITÉ_nomme_le_bon_membre() -> None:
    [ligne] = revenus.lignes_derivees(_bien_loue(f"personne:{PIERRE}"), FOYER)
    assert ligne["titulaire"] == "personne2"


def test_un_bien_attribué_par_identité_porte_son_loyer_au_bon_membre() -> None:
    [ligne] = revenus.lignes_derivees(_bien_loue(f"personne:{GERALDINE}"), FOYER)
    assert ligne["titulaire"] == "personne1"


def test_un_membre_INCONNU_du_foyer_ne_devient_jamais_quelqu_un_d_autre() -> None:
    """Un membre qui a quitté le foyer, ou une fiche servie sans son foyer :
    la ligne se compte au foyer, jamais chez le mauvais conjoint."""
    fiche = _bien_loue("personne:00000000-0000-4000-9000-000000000099")
    [ligne] = revenus.lignes_derivees(fiche, FOYER)
    assert ligne["titulaire"] == "foyer"
    # Et sans foyer du tout, même règle.
    [sans_foyer] = revenus.lignes_derivees(fiche)
    assert sans_foyer["titulaire"] == "foyer"


def test_la_forme_héritée_reste_lue_telle_quelle() -> None:
    """`personne1` se lit contre la ligne qui PORTE le document, et c'est
    celle que le serveur charge : rétrocompatibilité stricte."""
    [ligne] = revenus.lignes_derivees(_bien_loue("personne2"), FOYER)
    assert ligne["titulaire"] == "personne2"


def test_la_synthèse_porte_le_foyer_jusqu_au_résolveur() -> None:
    """Le paramètre traverse `synthese` et `lignes_du_bilan`, sinon le
    totalisateur par titulaire compte tout au foyer."""
    resume = revenus.synthese(_bien_loue(f"personne:{PIERRE}"), membres=FOYER)
    assert resume["par_titulaire"]["personne2"]["brut"] > 0
    assert resume["par_titulaire"]["foyer"]["brut"] == 0


class TestCategoriesElargies:
    """L'élargissement des catégories de revenus.

    Ce qui manquait n'était pas fiscal mais BUDGÉTAIRE : un conseiller qui
    note « + 400 € de pension alimentaire » ou « RSA » n'avait aucune case et
    rangeait ça dans « Revenus exceptionnels » - une catégorie qui, elle, ne
    compte pas dans le revenu récurrent. Le revenu du ménage s'en trouvait
    sous-évalué, et avec lui la capacité d'épargne et le taux d'endettement.
    """

    def test_les_nouvelles_categories_sont_servies_au_front(self) -> None:
        codes = {c["code"] for c in revenus.definition_formulaire()["categories"]}
        assert {
            "pension_alimentaire", "prestations_sociales", "bourses",
            "droits_auteur", "rachats_assurance_vie", "location_meubles",
            "dons_recus", "divers",
        } <= codes

    def test_le_RSA_ne_paie_PAS_d_impot(self) -> None:
        """Les laisser imposables par défaut aurait fait payer le RSA à un
        client, et l'écran l'aurait affirmé noir sur blanc."""
        detail = revenus.detail_ligne(
            {"categorie": "prestations_sociales", "montant_net": 7_000},
            parametres_bilan.defauts(),
        )

        assert detail["net"] == 7_000
        assert detail["imposable"] == 0
        # Mais il compte dans le budget : c'est un revenu qui dure.
        assert detail["recurrent"] is True

    def test_un_imposable_SAISI_l_emporte_sur_la_liste(self) -> None:
        """Une bourse imposable existe (doctorant financé sur contrat), et
        c'est au conseiller de le dire, pas à la liste."""
        detail = revenus.detail_ligne(
            {
                "categorie": "bourses",
                "montant_brut": 12_000,
                "montant_imposable": 12_000,
            },
            parametres_bilan.defauts(),
        )

        assert detail["imposable"] == 12_000

    def test_une_pension_alimentaire_recue_EST_imposable(self) -> None:
        """Le piège de la liste : une pension reçue s'ajoute au revenu de
        celui qui la touche, avec l'abattement de 10 % des pensions."""
        detail = revenus.detail_ligne(
            {
                "categorie": "pension_alimentaire",
                "montant_brut": 6_000,
                "abattement": "forfaitaire",
            },
            parametres_bilan.defauts(),
        )

        assert detail["imposable"] > 0
        assert detail["imposable"] < 6_000

    def test_un_rachat_d_assurance_vie_n_est_PAS_recurrent(self) -> None:
        """Il ne se reproduit pas l'an prochain, et aucune banque ne prête
        dessus - même règle que les plus-values."""
        detail = revenus.detail_ligne(
            {"categorie": "rachats_assurance_vie", "montant_brut": 30_000},
            parametres_bilan.defauts(),
        )

        assert detail["recurrent"] is False

    def test_les_revenus_DIVERS_sont_recurrents(self) -> None:
        """C'est le fourre-tout d'un revenu qui dure et qu'on ne sait pas
        nommer, pas d'un coup de chance : le ranger avec les exceptionnels
        l'aurait sorti de la capacité d'épargne."""
        detail = revenus.detail_ligne(
            {"categorie": "divers", "montant_brut": 3_000},
            parametres_bilan.defauts(),
        )

        assert detail["recurrent"] is True


class TestDuBrutAuNet:
    """Le net non saisi ne se recopie pas du brut : 45 000 bruts annuels en
    traitements et salaires ne donnent pas un net perçu identique.

    Un salaire brut lu comme un net gonfle le revenu du ménage de près d'un
    quart, et avec lui la capacité d'épargne et le taux d'endettement - deux
    chiffres qui sortent dans un document signé.

    Ce net estimé ne compte pas comme revenu
    (`net` à 0, marqué estimé) ; il reste la base de l'imposable estimé, et ses
    taux se lisent sur `net_estime`.
    """

    def test_un_salaire_brut_laisse_son_net_de_cotisations(self) -> None:
        detail = revenus.detail_ligne(
            {"categorie": "traitements_salaires", "montant_brut": 45_000},
            parametres_bilan.defauts(),
        )

        assert detail["brut"] == 45_000
        assert round(revenus.net_estime(45_000, "traitements_salaires", P)) == 35_100
        assert (detail["net"], detail["net_estime"]) == (0, True)
        # L'abattement de 10 % porte sur le net estimé.
        assert round(detail["imposable"]) == 31_590

    def test_le_net_DECLARE_fait_toujours_foi(self) -> None:
        """L'estimation ne sert qu'à ne pas mentir en attendant."""
        detail = revenus.detail_ligne(
            {
                "categorie": "traitements_salaires",
                "montant_brut": 45_000,
                "montant_net": 34_200,
            },
            parametres_bilan.defauts(),
        )

        assert detail["net"] == 34_200
        assert detail["net_estime"] is False

    def test_chaque_famille_a_SON_taux(self) -> None:
        p = parametres_bilan.defauts()
        # CSG/CRDS/CASA sur une pension ; rien sur le foncier.
        assert round(revenus.net_estime(45_000, "pensions_retraites", p)) == 40_905
        assert round(revenus.net_estime(45_000, "fonciers", p)) == 45_000

    def test_un_revenu_de_TNS_reste_a_net_egal_brut(self) -> None:
        """DÉLIBÉRÉ. Les cotisations d'un BNC varient du simple au double
        selon le statut et la caisse, et le « brut » qu'un client annonce est
        souvent DÉJÀ net de charges : un taux unique y produirait un second
        chiffre faux, moins visible que l'égalité."""
        p = parametres_bilan.defauts()
        for categorie in ("bnc", "bic", "ba", "remuneration_gerance"):
            assert revenus.net_estime(45_000, categorie, p) == 45_000, categorie
            detail = revenus.detail_ligne(
                {"categorie": categorie, "montant_brut": 45_000}, p
            )
            assert (detail["net"], detail["net_estime"]) == (0, True), categorie

    def test_un_taux_absent_ou_aberrant_rend_le_brut(self) -> None:
        """Mieux vaut une égalité visible qu'un chiffre inventé : un
        paramètre vidé ou mal saisi ne doit pas rendre un net négatif."""
        for taux in (0, -5, 120):
            p = parametres_bilan.defauts()
            p["revenus"]["cotisations_salariales_pct"] = taux
            assert revenus.net_estime(45_000, "traitements_salaires", p) == 45_000, taux


def test_l_epargne_de_precaution_se_propose_a_six_mois_de_revenus() -> None:
    assert P["revenus"]["mois_epargne_precaution"] == 6


# --- Le loyer d'un bien se répartit entre ses détenteurs ------------------


def _bien_partage(**surcharges) -> dict:
    bien = {
        "type": "Investissement locatif", "description": "T2 Tours", "loyerAnnuel": "10 000", "attribution": "Commun",
        "detenteurs": [{"ref": "personne1", "part": "70"}, {"ref": "personne2", "part": "30"}],
    }
    bien.update(surcharges)
    return bien


def test_le_loyer_d_un_bien_partage_se_repartit_selon_les_quotes_parts() -> None:
    lignes = revenus.lignes_derivees({"biensImmobiliers": [_bien_partage()]})
    assert [(l["titulaire"], l["montant_brut"], l["source"]) for l in lignes] == [
        ("personne1", 7000.0, "bien:0:loyer:personne1"), ("personne2", 3000.0, "bien:0:loyer:personne2"),
    ]
    assert sum(l["montant_brut"] for l in lignes) == 10000.0
    assert all(l["origine"] == "bien_locatif" and l["libelle"] == "Loyers - T2 Tours" for l in lignes)


def test_une_indivision_50_50_se_repartit_au_centime_comme_a_l_ecran() -> None:
    """500,125 € chacun ne donne pas 500,12 ici (arrondi au
    pair) et 500,13 à l'écran. Plus fort reste au centime, mêmes chiffres que
    `calculs-bilan.test.ts` (front)."""
    bien = _bien_partage(
        loyerAnnuel="1000.25", regimeFiscalLoyers="reel", chargesDeductibles="100.01",
        detenteurs=[{"ref": "personne1", "part": "50"}, {"ref": "personne2", "part": "50"}],
    )
    lignes = revenus.lignes_derivees({"biensImmobiliers": [bien]})
    assert [l["montant_brut"] for l in lignes] == [500.13, 500.12]
    assert [l["frais_reels"] for l in lignes] == [50.01, 50.0]


def test_les_charges_au_reel_se_partagent_comme_les_loyers() -> None:
    bien = _bien_partage(regimeFiscalLoyers="reel", chargesDeductibles="2 000")
    lignes = revenus.lignes_derivees({"biensImmobiliers": [bien]})
    assert [l["frais_reels"] for l in lignes] == [1400.0, 600.0]
    assert all(l["abattement"] == "frais_reels" for l in lignes)


@pytest.mark.parametrize("detenteurs", [
    [{"ref": "personne1", "part": "100"}],
    [{"ref": "personne1", "part": "60"}, {"ref": "personne2", "part": "30"}],
    [{"ref": "personne1", "part": "50"}, {"ref": "personne2", "part": ""}],
    [{"ref": "personne1", "part": "50"}, {"ref": "personne1", "part": "50"}],
    [{"ref": "personne1", "part": "50", "droit": "usufruit"}, {"ref": "personne2", "part": "50"}],
    [{"ref": "personne1", "part": "50"}, {"ref": "societe:x", "part": "50"}],
    [{"ref": "", "part": "50"}, {"ref": "personne2", "part": "50"}],
])
def test_sans_repartition_exploitable_le_loyer_reste_sur_une_ligne(detenteurs) -> None:
    lignes = revenus.lignes_derivees({"biensImmobiliers": [_bien_partage(detenteurs=detenteurs)]})
    assert [l["source"] for l in lignes] == ["bien:0:loyer"]
    assert lignes[0]["montant_brut"] == 10000.0
