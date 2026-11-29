"""Ce que la base rend pour imprimer le bilan patrimonial.

Aucune mise en page ici : on éprouve la RÉSOLUTION. La règle tient en
une phrase - un chiffre du document qui ne serait pas celui de
l'écran est un bug, pas une variante - et ces tests la tiennent en comparant
au retour des services, jamais à des constantes recopiées.
"""

import uuid
from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV
from app.services import (
    bilan_credits,
    bilan_foyer,
    bilan_precaution,
    bilan_retraite,
    bilan_revenus,
    parametres_bilan,
)
from app.services.rapports import donnees_bilan
from tests.factories import (
    make_fiche_patrimoniale, make_foyer, make_personne,
)

AU = date(2026, 8, 26)


def _bilan_complet() -> dict:
    """Un foyer qui remplit tous les blocs : deux biens dont un locatif, un
    placement, une société, deux revenus, un crédit rattaché à son bien."""
    return {
        "personne1": {"nom": "Vasseur", "prenom": "Géraldine", "revenuAnnuel": "",
                      "dateNaissance": "04/03/1972", "nationalite": "Française"},
        "personne2": {"nom": "Vasseur", "prenom": "Pierre", "revenuAnnuel": "",
                      "dateNaissance": "18/09/1969", "nationalite": "Française"},
        "situationMatrimoniale": "Marié(e)",
        "objectifs": ["Préparer la retraite", "Optimiser la fiscalité"],
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "RP Lyon",
             "valeur": "650 000", "creditRestant": "218 000",
             "loyerMensuel": "", "attribution": "Commun"},
            {"type": "Locatif", "description": "T3 Villeurbanne",
             "valeur": "295 000", "creditRestant": "", "loyerMensuel": "950",
             "attribution": "Commun"},
        ],
        "placementsFinanciers": [
            {"type": "Assurance-vie", "etablissement": "Haubert AM",
             "encours": "268 000", "dateOuverture": "2011", "attribution": "Commun"},
        ],
        "liquidites": "62 000",
        "societes": [
            {"id": "s1", "nom": "Pharmacie du Parc", "valorisation": "340 000",
             "parts": "100", "statutSocialDirigeant": "TNS (gérant majoritaire)",
             "remunerationDirigeant": "48 000", "attribution": "Commun"},
        ],
        "revenus": [
            {"id": "r1", "titulaire": "personne1",
             "categorie": "traitements_salaires", "libelle": "Salaire",
             "montant_brut": "96 000", "montant_net": "74 880"},
        ],
        "credits": [
            {"id": "c1", "type": "immo_rp", "libelle": "RP", "preteur": "Banque",
             "titulaire": "foyer", "bien_id": "bien:0", "nature": "amortissable",
             "periodicite": "mensuelle", "capital_initial": "300 000",
             "taux_nominal_pct": "1,15", "duree_mois": "240",
             "date_deblocage": "2018-06-01"},
        ],
        "impotRevenu": "31 480",
        "chargesEmprunt": "21 360",
    }


def _personne_avec_bilan(session: SessionSql, donnees: dict):
    personne = make_personne(
        session, nom="Vasseur", prenom="Géraldine", statut="client"
    )
    session.flush()
    make_fiche_patrimoniale(session, personne, donnees)
    return personne


# --- Les chiffres sont ceux des services ----------------------------------


def test_les_syntheses_sont_celles_des_services(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le document ne recalcule rien : il appelle les mêmes services que
    l'écran et range leur retour tel quel."""
    personne = _personne_avec_bilan(session, _bilan_complet())

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    fiche = bilan_foyer.lire_bilan(session, utilisateur_dev, personne)
    parametres = parametres_bilan.defauts()
    revenus = bilan_revenus.synthese(fiche, parametres, [str(personne.id)])
    assert donnees.revenus["net_recurrent"] == revenus["net_recurrent"]
    assert donnees.credits["passif_total"] == bilan_credits.synthese(
        fiche, revenus, parametres, au=AU
    )["passif_total"]
    assert donnees.precaution["cible"] == bilan_precaution.synthese(
        fiche, parametres
    )["cible"]
    assert donnees.retraite["ecart_annuel"] == bilan_retraite.synthese(
        fiche, revenus, parametres
    )["ecart_annuel"]


def test_le_net_estime_reste_marque_comme_tel(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un document signé ne peut pas présenter comme déclaré ce que le taux
    de passage a calculé. Le drapeau
    voyage jusqu'au document."""
    bilan = _bilan_complet()
    bilan["revenus"] = [
        {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
         "libelle": "Salaire", "montant_brut": "45 000"},
    ]
    personne = _personne_avec_bilan(session, bilan)

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    ligne = next(
        l for l in donnees.revenus["lignes"] if l["libelle"] == "Salaire"
    )
    assert ligne["net_estime"] is True
    assert ligne["net"] < ligne["brut"]


# --- Le patrimoine et son passif ------------------------------------------


def test_le_patrimoine_somme_les_trois_familles(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    personne = _personne_avec_bilan(session, _bilan_complet())

    patrimoine = donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).patrimoine

    assert patrimoine.immobilier == 945_000.0
    # Placements + les trois cases de liquidités.
    assert patrimoine.financier == 330_000.0
    assert patrimoine.professionnel == 340_000.0
    assert patrimoine.net == (
        patrimoine.immobilier
        + patrimoine.financier
        + patrimoine.professionnel
        - patrimoine.passif
    )


def test_la_dette_d_un_bien_finance_ne_compte_pas_deux_fois(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """`bien:0` porte 218 000 EUR de capital restant ET un crédit rattaché.
    C'est la même dette : le passif la compte une fois, celle du bloc
    crédits, qui est la seule tenue à jour."""
    personne = _personne_avec_bilan(session, _bilan_complet())

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.patrimoine.passif == donnees.credits["passif_total"]
    assert donnees.patrimoine.passif > 0


def test_la_dette_d_un_bien_qu_aucun_credit_ne_porte_entre_au_passif(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Sinon une fiche remplie à l'ancienne (dette portée par le bien, aucun
    crédit saisi) sortirait un patrimoine net gonflé de toute sa dette."""
    bilan = _bilan_complet()
    bilan["credits"] = []
    personne = _personne_avec_bilan(session, bilan)

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.patrimoine.passif == 218_000.0


def test_les_poches_ignorent_ce_qui_est_a_zero(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Une poche vide n'est pas une part de zéro pour cent dans l'anneau :
    elle ne se dessine pas."""
    bilan = _bilan_complet()
    bilan["societes"] = []
    personne = _personne_avec_bilan(session, bilan)

    poches = donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).patrimoine.poches

    assert all(poche.montant > 0 for poche in poches)
    assert "professionnel" not in " ".join(p.libelle.lower() for p in poches)


# --- Le foyer, l'identité, les paramètres ---------------------------------


def test_le_document_lit_le_bilan_du_foyer_pas_la_ligne_propre(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Sur un membre non référent, un document qui lirait la ligne propre
    imprimerait un bilan vide."""
    referent = _personne_avec_bilan(session, _bilan_complet())
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    make_foyer(session, referent, conjoint)
    session.flush()

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, conjoint, au=AU)

    assert donnees.patrimoine.immobilier == 945_000.0


def test_l_identite_nomme_le_foyer_le_conseiller_et_le_cabinet(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    referent = _personne_avec_bilan(session, _bilan_complet())
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    make_foyer(session, referent, conjoint)
    session.flush()

    identite = donnees_bilan.rassembler(
        session, utilisateur_dev, referent, au=AU
    ).identite

    assert "VASSEUR" in identite.foyer
    assert len(identite.membres) == 2
    assert identite.conseiller
    assert identite.cabinet
    assert identite.date_edition == AU


def test_les_membres_placent_le_porteur_du_bilan_en_tete(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """`personne1` et `personne:<uuid>` se lisent contre cet ordre
    (`bilan_revenus`) : un membre mal placé attribuerait le revenu au mauvais
    conjoint. Le porteur du BILAN, pas la personne d'où l'on tire le
    document : depuis le conjoint, l'ancien ordre inversait tous les
    titulaires."""
    referent = _personne_avec_bilan(session, _bilan_complet())
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    make_foyer(session, referent, conjoint)
    session.flush()

    for porte in (referent, conjoint):
        donnees = donnees_bilan.rassembler(session, utilisateur_dev, porte, au=AU)
        assert donnees.identite.membres[0].personne_id == referent.id


def test_les_parametres_du_cabinet_ecrasent_les_defauts(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Les hypothèses imprimées sont celles du cabinet, pas celles du
    produit."""
    personne = _personne_avec_bilan(session, _bilan_complet())
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    assert cabinet is not None
    cabinet.parametres_bilan = {"revenus": {"mois_epargne_precaution": 9}}
    session.flush()

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.parametres["revenus"]["mois_epargne_precaution"] == 9
    assert donnees.precaution["mois_de_revenus"] == 9


def test_les_objectifs_viennent_du_bilan(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    personne = _personne_avec_bilan(session, _bilan_complet())

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    # Objectifs EN LIGNES : une fiche d'avant, qui porte
    # des chaînes nues, se lit sans horizon ni montant.
    assert [o.libelle for o in donnees.objectifs] == [
        "Préparer la retraite", "Optimiser la fiscalité",
    ]
    assert donnees.objectifs[0] == bilan_foyer.LigneObjectif("Préparer la retraite")


def test_la_synthese_des_societes_est_celle_de_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le groupe du dirigeant, calculé une fois par `reglementaire` et repris
    tel quel."""
    personne = _personne_avec_bilan(session, _bilan_complet())

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.societes["nombre"] == 1


# --- Le cas vide ----------------------------------------------------------


def test_un_bilan_vide_se_rassemble_sans_lever(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un document se génère toujours, il signale ce qui manque.
    Une fiche jamais ouverte ne doit rien casser."""
    personne = make_personne(session, nom="Mercier", prenom="Claude")
    session.flush()

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.patrimoine.net == 0.0
    assert donnees.patrimoine.poches == ()
    assert donnees.objectifs == ()
    assert donnees.revenus["net_recurrent"] == 0.0


def test_le_bloc_de_completude_liste_ce_qui_manque(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Il ne sortira jamais dans le PDF signé, mais il se
    calcule ici : l'aperçu de travail le pose."""
    bilan = _bilan_complet()
    bilan["objectifs"] = []
    personne = _personne_avec_bilan(session, bilan)

    manques = donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).manques

    assert any(manque.cle == "objectifs" for manque in manques)


def test_un_bloc_d_actifs_vide_ne_manque_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un bloc d'actifs
    vide vaut « rien à déclarer » ; ni le patrimoine financier ni
    l'immobilier ne manquent plus (jumeau : `lib/completude-bilan.ts`)."""
    bilan = _bilan_complet()
    bilan["placementsFinanciers"] = []
    bilan["liquidites"] = ""
    bilan["biensImmobiliers"] = []
    personne = _personne_avec_bilan(session, bilan)

    manques = donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).manques

    cles = {manque.cle for manque in manques}
    assert "patrimoine_financier" not in cles
    assert "patrimoine_immobilier" not in cles


def test_un_bilan_complet_ne_manque_de_rien(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    personne = _personne_avec_bilan(session, _bilan_complet())

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.manques == ()


def test_le_rassemblement_ne_touche_pas_au_bilan_stocke(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """`lire_bilan` rend une copie profonde ; le document ne doit pas
    devenir un chemin d'écriture détourné."""
    personne = _personne_avec_bilan(session, _bilan_complet())

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)
    donnees.fiche["objectifs"] = ["écrasé"]

    relu = bilan_foyer.lire_bilan(session, utilisateur_dev, personne)
    assert relu["objectifs"] == ["Préparer la retraite", "Optimiser la fiscalité"]


def test_un_identifiant_de_membre_attribue_le_revenu_au_bon_conjoint(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La forme `personne:<uuid>` se résout contre l'ordre des
    membres que le rassemblement pose."""
    referent = _personne_avec_bilan(session, _bilan_complet())
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    make_foyer(session, referent, conjoint)
    session.flush()
    bilan = _bilan_complet()
    # Seuls les loyers remontent ; la règle se tient sur le bien loué.
    bilan["biensImmobiliers"][1]["attribution"] = f"personne:{referent.id}"
    make_fiche_patrimoniale(session, referent, bilan)

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, referent, au=AU)

    loyer = next(
        l for l in donnees.revenus["lignes"] if l.get("origine") == "bien_locatif"
    )
    assert loyer["titulaire"] == "personne1"


def test_deux_appels_rendent_les_memes_chiffres(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """`au` est passé partout : sans lui, un capital restant dû dépendrait
    de l'heure du rendu et deux exemplaires du même bilan différeraient."""
    personne = _personne_avec_bilan(session, _bilan_complet())

    premier = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)
    second = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert premier.credits["passif_total"] == second.credits["passif_total"]
    assert premier.patrimoine.net == second.patrimoine.net


def test_une_personne_sans_foyer_a_un_seul_membre(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    personne = _personne_avec_bilan(session, _bilan_complet())

    identite = donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).identite

    assert [membre.personne_id for membre in identite.membres] == [personne.id]
    assert isinstance(identite.membres[0].personne_id, uuid.UUID)


def test_la_capacite_d_epargne_est_celle_definie_avec_le_client(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """DÉFINIE AVEC LE CLIENT, pas calculée : douze
    fois les trois cases mensuelles, quels que soient revenus et charges.
    Une seule capacité par document."""
    bilan = _bilan_complet()
    bilan["effortEpargneMensuel"] = "800"
    bilan["effortEpargneMensuelPersonne2"] = "400"
    personne = _personne_avec_bilan(session, bilan)

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.capacite_epargne == 14_400


def test_sans_capacite_saisie_la_capacite_d_epargne_est_nulle(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Nul veut dire « pas dit » ; « 0 » est une réponse (B1-04)."""
    personne = _personne_avec_bilan(session, _bilan_complet())
    assert donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).capacite_epargne is None

    bilan = _bilan_complet()
    bilan["effortEpargneMensuel"] = "0"
    personne = _personne_avec_bilan(session, bilan)
    assert donnees_bilan.rassembler(
        session, utilisateur_dev, personne, au=AU
    ).capacite_epargne == 0


def test_une_filiale_detenue_via_la_holding_ne_s_ajoute_pas_a_la_holding(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Les valeurs détenues en chaîne ne s'additionnent pas. Sur le dossier
    de relecture, holding 2,4 M + filiale 1,9 M détenue par la holding +
    société 0,5 M détenue 80 % par la holding et 20 % en direct faisaient
    4,8 M de patrimoine professionnel. Le foyer possède la holding (qui vaut
    ses participations) et 20 % en direct de la seconde : 2,5 M."""
    bilan = _bilan_complet()
    bilan["societes"] = [
        {"id": "h1", "nom": "Bellerive Gestion", "nature": "holding",
         "valorisation": "2 400 000", "parts": "100", "detenuPar": ""},
        {"id": "f1", "nom": "Manufacture Vercors",
         "valorisation": "1 900 000", "parts": "100", "detenuPar": "h1"},
        {"id": "f2", "nom": "Banque Exemple", "valorisation": "500 000", "parts": "80",
         "detenuPar": "h1", "autresDetenteurs": [{"detenuPar": "", "parts": "20"}]},
    ]
    personne = _personne_avec_bilan(session, bilan)

    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU)

    assert donnees.patrimoine.professionnel == 2_500_000.0
    par_nom = {ligne["nom"]: ligne for ligne in donnees.societes["lignes"]}
    assert par_nom["Bellerive Gestion"]["part_directe"] == "100"
    assert par_nom["Manufacture Vercors"]["part_directe"] is None
    assert par_nom["Manufacture Vercors"]["part_detenue"] == "100"
    assert par_nom["Banque Exemple"]["part_directe"] == "20"
    assert par_nom["Banque Exemple"]["part_detenue"] == "100"


def test_un_livret_ajoute_compte_dans_les_disponibilites(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """50 000 EUR sur un compte courant + un Livret A de
    10 000 EUR = 60 000 EUR de disponibilités, au rapport comme à l'écran."""
    bilan = {
        "placementsFinanciers": [
            {"bloc": "disponibilites", "type": "Compte courant", "encours": "50 000"},
            {"bloc": "disponibilites", "type": "Livret A", "encours": "10 000"},
            {"bloc": "investie", "type": "PEA", "encours": "5 000"},
        ],
    }
    personne = _personne_avec_bilan(session, bilan)

    patrimoine = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU).patrimoine

    assert patrimoine.liquidites == 60_000.0
    assert patrimoine.financier == 65_000.0


# --- Disponibilités et patrimoine financier ----------------------------------

_PLACEMENTS_PP27 = [
    {"type": "Compte courant", "encours": "14 000"},
    {"type": "Assurance-vie", "encours": "70 000"},
    {"type": "PER", "encours": "30 000"},
    {"bloc": "alternatifs", "type": "Crypto-actifs", "encours": "9 000"},
]


def test_le_patrimoine_financier_est_la_jumelle_de_l_ecran() -> None:
    """Tout le patrimoine hors immobilier, placements alternatifs
    compris. Mêmes cas que
    `bilan-patrimoine.test.ts` : 14 000 + 70 000 + 30 000 + 9 000."""
    fiche = {"placementsFinanciers": _PLACEMENTS_PP27}
    assert bilan_precaution.patrimoine_financier(fiche) == 123_000.0
    # Les cases de liquidités d'avant comptent dans les disponibilités.
    assert bilan_precaution.patrimoine_financier({**fiche, "liquidites": "5 000"}) == 128_000.0
    # Un alternatif d'avant, reconnu par son type (sans `bloc`), compte aussi.
    assert bilan_precaution.patrimoine_financier(
        {"placementsFinanciers": [{"type": "Crypto-actifs", "encours": "15 000"}]}
    ) == 15_000.0


def test_le_bilan_imprime_lit_le_meme_patrimoine_financier(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le financier imprimé est celui de l'écran (alternatifs compris) ;
    ils ne font plus de poche à part, le net ne les compte qu'une fois."""
    personne = _personne_avec_bilan(session, {"placementsFinanciers": _PLACEMENTS_PP27})

    patrimoine = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU).patrimoine

    assert patrimoine.financier == 123_000.0
    assert patrimoine.net == 123_000.0
    assert [(p.libelle, p.montant) for p in patrimoine.poches] == [("Patrimoine financier", 123_000.0)]


def test_des_liquidites_reprises_en_lignes_gardent_les_memes_totaux_serveur(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """L'écran reprend les cases `liquidites` en lignes de disponibilités
    (`reprendreLiquiditesEnLignes`) et vide les cases. Le serveur lit la même
    chose avant et après : disponibilités, patrimoine financier, précaution."""
    avant = {
        "placementsFinanciers": [{"type": "Compte courant", "encours": "10 000"}],
        "liquidites": "35 000", "liquiditesPersonne1": "5 000",
    }
    apres = {
        "placementsFinanciers": [
            {"type": "Compte courant", "encours": "10 000"},
            {"type": "", "bloc": "disponibilites", "libelle": "Liquidités (ancienne saisie)",
             "encours": "5 000", "attribution": "personne1"},
            {"type": "", "bloc": "disponibilites", "libelle": "Liquidités (ancienne saisie)",
             "encours": "35 000", "attribution": "Commun"},
        ],
        "liquidites": "", "liquiditesPersonne1": "", "liquiditesPersonne2": "",
    }
    lus = []
    for donnees in (avant, apres):
        personne = _personne_avec_bilan(session, donnees)
        patrimoine = donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU).patrimoine
        lus.append((
            patrimoine.liquidites, patrimoine.financier,
            bilan_precaution.synthese(donnees)["liquidites_totales"],
        ))
    assert lus[0] == lus[1] == (50_000.0, 50_000.0, 50_000.0)
    libelles = [s["libelle"] for s in bilan_precaution.synthese(apres)["supports"]]
    assert libelles.count("Liquidités (ancienne saisie)") == 2
