"""L'ÉPARGNE DE PRÉCAUTION du foyer, et ce qui reste mobilisable.

Elle sert aussi dans la base client, pour filtrer les personnes qui ont trop
peu d'épargne de précaution.

**Le montant qui compte n'est pas le total des liquidités.** Un client qui a
450 000 euros de côté et veut en garder 25 000 en précaution n'a pas 450 000
à investir : il en a 425 000. C'est ce montant MOBILISABLE qui doit alimenter
une proposition d'investissement, et une recommandation qui entame la
précaution est un point de contrôle réglementaire (adéquation à la situation
financière, capacité à subir des pertes).

**L'affectation est PARTIELLE par nature.** Sur un livret de 40 000 euros, le
client peut n'en affecter que 20 000 : le reste est mobilisable. Un booléen
par support aurait forcé le tout ou rien et faussé les deux totaux.

Ce module ne stocke rien : il lit le JSONB du bilan. La seule chose
qui se dénormalise, ce sont les MONTANTS, jamais le verdict : le
seuil est paramétrable par cabinet, un statut figé en base deviendrait faux
le jour où un cabinet change son nombre de mois.
"""

import math
from typing import Any

from app.services import bilan_revenus, parametres_bilan
from app.services.bilan_foyer import cases_du_montant
from app.services.horloge import aujourdhui_paris
from app.services.montants import depuis_saisie, est_renseigne

# Les charges COURANTES : ce que le foyer décaisse pour vivre, HORS crédit.
#
# LE CRÉDIT N'EST PAS UNE CHARGE COURANTE :
# ses mensualités font une ligne à part, « charge d'emprunt »
# (`charge_emprunt_annuelle`), jamais additionnée aux charges courantes. Le
# champ `chargesEmprunt` d'avant le bloc crédits en sort donc ici : il reste
# lu, mais comme repli de la charge d'emprunt, pas comme une charge de plus.
# Le taux d'endettement, lui, rapporte la mensualité aux revenus
# (`bilan_credits.synthese`) et n'a jamais lu cette liste.
#
# LE LOYER DE LA RÉSIDENCE PRINCIPALE en fait partie, sans figurer ici :
# il se saisit au patrimoine immobilier (`residencePrincipaleLocataire`,
# `loyerRP`, un montant MENSUEL) et remonte dans les charges par
# `loyer_residence_principale_annuel`, comme un loyer perçu remonte dans les
# revenus. Ni stocké deux fois, ni ressaisi.
#
# À VALIDER : l'impôt sur le revenu est compté. C'est un
# décaissement réel et récurrent, mais certaines écoles le sortent de la
# « charge courante ». Le retirer se fait ici, en une ligne.
#
# `taxeFonciere` est la ligne « Taxes foncières »
# du foyer, saisie une seule fois ; elle se lit par `taxes_foncieres_annuelles`
# (reprise des biens tant qu'elle est vide), jamais case par case.
CHARGES_COURANTES: tuple[str, ...] = (
    "impotRevenu",
    "taxeFonciere",
    "loyerCharges",
    "pensionsAlimentaires",
    "autresCharges",
    # Deux charges utiles à la préconisation.
    # Les dons aux associations d'avant
    # ne sont plus une charge du foyer ; ils restent lus par Fiscalité
    # (réduction d'impôt), jamais comptés ici. Jumelle de `CHARGES_COURANTES`.
    "salariesDomicile",
    # La prévoyance est une charge récurrente.
    "prevoyanceCharges",
)


# Les supports de liquidités, dans l'ordre où le conseiller les cite.
TYPES_SUPPORT: tuple[tuple[str, str], ...] = (
    ("compte_courant", "Compte courant"),
    ("livret_a", "Livret A"),
    ("ldds", "LDDS"),
    ("lep", "LEP"),
    ("livret_jeune", "Livret jeune"),
    ("cel", "CEL"),
    ("livret_fiscalise", "Livret bancaire fiscalisé"),
    ("compte_a_terme", "Compte à terme"),
    ("compte_titres", "Compte titres"),
    ("pea", "PEA"),
    ("especes", "Espèces"),
)

DISPONIBILITES: tuple[tuple[str, str], ...] = (
    ("immediate", "Immédiate"),
    ("preavis", "Sous préavis"),
    ("bloquee", "Bloquée jusqu'à une date"),
)

INSUFFISANTE = "insuffisante"
CONFORME = "conforme"
EXCEDENTAIRE = "excedentaire"
NON_RENSEIGNEE = "non_renseignee"

LIBELLES_STATUT: dict[str, str] = {
    INSUFFISANTE: "Épargne de précaution insuffisante",
    CONFORME: "Épargne de précaution conforme",
    EXCEDENTAIRE: "Épargne de précaution excédentaire",
    NON_RENSEIGNEE: "Épargne de précaution non renseignée",
}


def definition_formulaire() -> dict[str, Any]:
    """Le vocabulaire fermé des liquidités, servi au front."""
    return {
        "types_support": [{"code": c, "libelle": l} for c, l in TYPES_SUPPORT],
        "disponibilites": [{"code": c, "libelle": l} for c, l in DISPONIBILITES],
        "statuts": [
            {"code": c, "libelle": LIBELLES_STATUT[c]}
            for c in (INSUFFISANTE, CONFORME, EXCEDENTAIRE, NON_RENSEIGNEE)
        ],
    }


def _supports_stockes(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in (fiche.get("liquiditesSupports") or []) if isinstance(s, dict)]


# LES DISPONIBILITÉS EN LIGNES : comptes courants et
# livrets se saisissent avec leur établissement, dans `placementsFinanciers`.
# Jumelle de `TYPES_PAR_BLOC.disponibilites` (`lib/bilan-patrimoine`).
TYPES_DISPONIBILITES = frozenset({
    "Compte courant", "Compte de dépôt / courant", "Livret A", "LDDS", "LEP",
    "Compte sur livret", "PEL", "CEL", "Livret jeune", "CAT (compte à terme)",
})


TYPES_RETRAITE = frozenset({
    "PER", "PER individuel", "PERCO", "PERP", "Madelin", "Article 82", "Article 83 (PERO)",
})
TYPES_ALTERNATIFS = frozenset({
    "Matières premières", "Crypto-actifs", "Objets d'art et de collection", "Autre actif",
})


def bloc_du_placement(placement: dict[str, Any]) -> str:
    """Le bloc du patrimoine d'une ligne : celui qu'elle dit, sinon son type.
    Jumelle de `blocDuPlacement` (`lib/bilan-patrimoine`)."""
    bloc = placement.get("bloc")
    if bloc:
        return str(bloc)
    type_ = placement.get("type")
    if type_ in TYPES_DISPONIBILITES:
        return "disponibilites"
    if type_ in TYPES_RETRAITE:
        return "retraite"
    return "alternatifs" if type_ in TYPES_ALTERNATIFS else "investie"


def _est_disponibilite(placement: dict[str, Any]) -> bool:
    return bloc_du_placement(placement) == "disponibilites"


def lignes_disponibilites(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        placement for placement in (fiche.get("placementsFinanciers") or [])
        if isinstance(placement, dict) and _est_disponibilite(placement)
    ]


# UNE définition du patrimoine financier : tout le patrimoine hors immobilier,
# placements alternatifs compris (un Bitcoin oublié faussait le total) ; les titres de
# sociétés restent au patrimoine
# professionnel. Disponibilités + supports financiers + épargne retraite +
# placements alternatifs.
BLOCS_FINANCIERS = ("disponibilites", "investie", "retraite", "alternatifs")


def valeur_d_actif(montant: Any) -> float:
    """La valeur d'un actif
    (valeur d'un bien, encours, valeur d'un titre) telle qu'elle compte dans un
    total. Un montant d'actif négatif n'a pas de sens (faute de frappe, donnée
    d'avant) : la ligne imprime un tiret (`rapports.bilan._montant`), le total
    ne le retranche pas, il vaut 0. Jumelle de `valeurDActif`
    (`lib/bilan-patrimoine.ts`)."""
    return max(depuis_saisie(montant), 0.0)


def encours_du_placement(placement: dict[str, Any]) -> float:
    """L'encours d'un placement tel qu'il compte : `valeur_d_actif`, sauf en
    disponibilités bancaires, où un négatif est un découvert : il se lit sur sa ligne et
    se déduit du total. Jumelle de
    `encoursDuPlacement` (`lib/bilan-patrimoine.ts`)."""
    if bloc_du_placement(placement) == "disponibilites":
        return depuis_saisie(placement.get("encours"))
    return valeur_d_actif(placement.get("encours"))


def _encours(fiche: dict[str, Any], garde: Any) -> float:
    return sum(
        encours_du_placement(placement)
        for placement in (fiche.get("placementsFinanciers") or [])
        if isinstance(placement, dict) and garde(bloc_du_placement(placement))
    )


def patrimoine_financier(fiche: dict[str, Any]) -> float:
    """Le patrimoine financier du foyer, une seule définition. Les cases de
    liquidités d'avant les lignes de disponibilités comptent dans les disponibilités. Jumelle de
    `patrimoineFinancier` (`lib/bilan-patrimoine.ts`)."""
    cases = sum(depuis_saisie(fiche.get(cle)) for cle in cases_du_montant("liquidites"))
    return cases + _encours(fiche, lambda bloc: bloc in BLOCS_FINANCIERS)


def supports_projetes(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    """Les liquidités des fiches d'AVANT ce bloc, lues comme un support.

    Le bilan portait trois cases scalaires (`liquidites`,
    `liquiditesPersonne1`, `liquiditesPersonne2`). Elles restent
    écrites et lues : tant qu'aucun support n'est saisi, elles font un
    support « Liquidités déclarées » par case renseignée, avec un solde et
    aucune affectation. Rien n'est inventé, rien n'est perdu, et la
    précaution d'une fiche ancienne vaut donc zéro tant que personne ne l'a
    dite : c'est la vérité, pas un trou.
    """
    if _supports_stockes(fiche):
        return []
    commune, p1, p2 = cases_du_montant("liquidites")
    projetes = []
    for cle, titulaire, libelle in (
        (commune, "foyer", "Liquidités déclarées (commun)"),
        (p1, "personne1", "Liquidités déclarées"),
        (p2, "personne2", "Liquidités déclarées"),
    ):
        if not est_renseigne(fiche.get(cle)):
            continue
        projetes.append(
            {
                "id": f"historique:{cle}",
                "origine": "historique",
                "type": "compte_courant",
                "etablissement": "",
                "libelle": libelle,
                "titulaire": titulaire,
                "solde": depuis_saisie(fiche.get(cle)),
                "date_valorisation": "",
                "disponibilite": "immediate",
                "precaution": False,
                "montant_precaution": 0.0,
            }
        )
    for rang, placement in enumerate(lignes_disponibilites(fiche)):
        projetes.append(
            {
                "id": f"disponibilite:{rang}",
                "origine": "historique",
                "type": "compte_courant",
                "etablissement": str(placement.get("etablissement") or ""),
                # Une ligne reprise des cases d'avant n'a que son libellé.
                "libelle": str(placement.get("type") or placement.get("libelle") or "Disponibilités"),
                "titulaire": "foyer",
                "solde": depuis_saisie(placement.get("encours")),
                "date_valorisation": "",
                "disponibilite": "immediate",
                "precaution": False,
                "montant_precaution": 0.0,
            }
        )
    return projetes


def precaution_declaree(fiche: dict[str, Any]) -> float:
    """L'épargne de précaution SAISIE, aux trois cases. Le tableau des
    supports a quitté l'écran ; ce module ne lisait toujours que lui, et un
    foyer qui avait dit 34 000 EUR de précaution s'imprimait « Affectée :
    0 EUR » sur son bilan signé. Les supports d'avant
    restent lus : une fiche ne porte jamais les deux."""
    return sum(
        depuis_saisie(fiche.get(cle)) for cle in cases_du_montant("epargnePrecaution")
    )


def _detail_support(support: dict[str, Any]) -> dict[str, Any]:
    solde = depuis_saisie(support.get("solde"))
    affecte = (
        min(depuis_saisie(support.get("montant_precaution")), solde)
        if support.get("precaution")
        else 0.0
    )
    return {
        "id": support.get("id") or "",
        "origine": support.get("origine") or "saisie",
        "type": support.get("type") or "",
        "etablissement": (support.get("etablissement") or "").strip(),
        "libelle": (support.get("libelle") or "").strip(),
        "titulaire": support.get("titulaire") or "foyer",
        "solde": solde,
        "date_valorisation": support.get("date_valorisation") or "",
        "disponibilite": support.get("disponibilite") or "immediate",
        "precaution": bool(support.get("precaution")),
        # Jamais plus que le solde : une affectation supérieure au support
        # ferait une précaution qui n'existe pas.
        "montant_precaution": affecte,
        "mobilisable": max(solde - affecte, 0.0),
    }


def mensualites_de_credit_annuelles(fiche: dict[str, Any]) -> float | None:
    """Les mensualités du bloc crédits, ramenées à l'année.

    NUL quand le bloc n'est pas rempli : c'est alors `chargesEmprunt` (le
    champ d'avant) qui porte la charge d'emprunt. Compter les deux
    doublerait la charge d'un foyer en cours de reprise, et la cible de
    précaution avec elle.
    """
    from app.services import bilan_credits

    lignes = bilan_credits.credits_du_bilan(fiche)
    if not lignes:
        return None
    # La mensualité EFFECTIVE, calculée ou forcée, assurance comprise : le
    # foyer décaisse ce qu'il paie, pas ce qui a été tapé dans une case. Un
    # crédit dont la mensualité se déduit du capital et du taux (« le CGP
    # saisit ce qu'il a, l'outil calcule le reste ») ne porte AUCUN champ
    # `mensualite`, et le lire rendrait zéro.
    #
    # LA MENSUALITÉ ÉQUIVALENTE, celle du taux d'endettement, fois douze : sur
    # un prêt trimestriel l'échéance est trimestrielle mais la prime
    # d'assurance est MENSUELLE. Compter « échéance + prime » par échéance
    # oubliait deux primes sur trois (4 500 par trimestre et 50 par mois
    # faisaient 18 200 ici et 18 600 au bloc crédits). Un seul chiffre pour la
    # charge d'emprunt.
    #
    # UN CRÉDIT TERMINÉ NE SE REMBOURSE PLUS (`termine`).
    # Le bloc reste rempli : zéro, pas le repli sur `chargesEmprunt`.
    aujourdhui = aujourdhui_paris()
    defauts = parametres_bilan.defauts()
    details = [
        bilan_credits.detail_credit(credit, aujourdhui, defauts) for credit in lignes
    ]
    return sum(
        (
            detail["mensualite_avec_assurance_equivalente"] * 12
            for detail in details
            if not detail["termine"] and not detail["a_venir"]
        ),
        0.0,
    )


def charge_emprunt_annuelle(fiche: dict[str, Any]) -> float:
    """Ce que le foyer rembourse par an : la ligne « charge d'emprunt »,
    distincte des charges courantes.

    Les mensualités viennent du bloc crédits quand il est rempli, du champ
    `chargesEmprunt` (trois cases) sinon. Jamais des deux : la charge
    d'emprunt d'un foyer en cours de reprise serait comptée deux fois.
    """
    credits = mensualites_de_credit_annuelles(fiche)
    if credits is not None:
        return credits
    return sum(
        depuis_saisie(fiche.get(case)) for case in cases_du_montant("chargesEmprunt")
    )


def loyer_residence_principale_annuel(fiche: dict[str, Any]) -> float:
    """Le loyer du locataire de sa résidence principale, ramené à l'année.

    Saisi au patrimoine immobilier (case « Locataire de la résidence
    principale », loyer MENSUEL), il ne compte que si la case est cochée :
    un loyer resté dans le champ après qu'on a décoché ne s'imprime pas.
    """
    if not fiche.get("residencePrincipaleLocataire"):
        return 0.0
    return depuis_saisie(fiche.get("loyerRP")) * 12


#: Les trois cases d'une autre charge, comme
#: une ligne prédéfinie (personne 1, personne 2, commun). `montant` est la case
#: commune : une ligne d'avant, à montant unique, se lit commune.
CASES_AUTRE_CHARGE = ("montantPersonne1", "montantPersonne2", "montant")


def montant_autre_charge(ligne: dict[str, Any]) -> float:
    """Le montant annuel d'une autre charge, ses trois cases
    additionnées. Jumelle de `montantAutreCharge` (`lib/bilan-precaution`)."""
    return sum(depuis_saisie(ligne.get(cle)) for cle in CASES_AUTRE_CHARGE)


def autres_charges_lignes_annuelles(fiche: dict[str, Any]) -> float:
    """Les lignes « Autre » ajoutées au-delà de la première, chacune avec son
    libellé et son montant annuel (ses trois cases). Jumelle de
    `autresChargesLignesAnnuelles` (`lib/bilan-precaution`)."""
    lignes = fiche.get("autresChargesLignes")
    if not isinstance(lignes, list):
        return 0.0
    return sum(montant_autre_charge(ligne) for ligne in lignes if isinstance(ligne, dict))


def charges_fiscales_cochees(fiche: dict[str, Any]) -> float:
    """L'IFI et la contribution sur les hauts revenus, cases
    cochées seulement (décochée, le montant resté saisi est ignoré). Elles se décaissent
    chaque année comme l'impôt sur le revenu. Jumelle de `chargesFiscalesCochees`."""
    return sum(
        depuis_saisie(fiche.get(montant)) for case, montant in (("ifi", "ifiMontant"), ("cehr", "cehrMontant"))
        if fiche.get(case)
    )


def taxes_foncieres_annuelles(fiche: dict[str, Any]) -> float:
    """La ligne « Taxes foncières » des charges
    récurrentes, ses trois cases. Tant qu'aucune n'est saisie, elle reprend
    les taxes foncières d'avant, saisies sur chaque bien ; dès qu'une l'est,
    la saisie du foyer fait foi et les biens ne s'y ajoutent plus. Jumelle de
    `taxesFoncieresDuFoyer` (`lib/bilan-patrimoine`) et de la reprise de
    `moderniserFiche` (`lib/fiche-ancienne`)."""
    cases = cases_du_montant("taxeFonciere")
    if any(est_renseigne(fiche.get(case)) for case in cases):
        return sum(depuis_saisie(fiche.get(case)) for case in cases)
    return sum(
        depuis_saisie(bien.get("taxeFonciere"))
        for bien in fiche.get("biensImmobiliers") or [] if isinstance(bien, dict)
    )


def charges_courantes_annuelles(fiche: dict[str, Any]) -> float:
    """Ce que le foyer décaisse par an pour vivre, HORS CRÉDIT : les cinq
    charges saisies, le loyer de la résidence principale, l'IFI et la
    contribution sur les hauts revenus cochés : le total « Charges
    annuelles du foyer » de l'écran.

    La charge d'emprunt est à côté (`charge_emprunt_annuelle`), jamais
    dedans : 2 000 EUR de charges et 1 500 EUR de mensualité ne font pas
    3 500 EUR de charges courantes.
    """
    total = (loyer_residence_principale_annuel(fiche) + autres_charges_lignes_annuelles(fiche)
             + charges_fiscales_cochees(fiche))
    for champ in CHARGES_COURANTES:
        if champ in ("impotRevenu",):
            total += depuis_saisie(fiche.get(champ))
            continue
        if champ == "taxeFonciere":
            total += taxes_foncieres_annuelles(fiche)
            continue
        for case in cases_du_montant(champ):
            total += depuis_saisie(fiche.get(case))
    # Les charges déductibles des biens au réel n'y sont plus : non comptées
    # dans le budget. Le loyer est brut ; ces frais sont surtout la taxe foncière et les
    # intérêts, déjà dans Taxes foncières et Emprunts (15 700 EUR de charges au lieu de
    # 10 700 quand le bilan imprimé les comptait). Ils ne jouent que sur
    # l'imposable.
    return total


# Les charges récurrentes de l'écran (carte « Charges récurrentes »),
# dans l'ordre de l'écran, hors taxes foncières, que `charges_du_foyer` ajoute.
CHARGES_RECURRENTES: tuple[str, ...] = (
    "loyerCharges", "salariesDomicile", "prevoyanceCharges", "pensionsAlimentaires",
    "autresCharges",
)


def charges_du_foyer(fiche: dict[str, Any], charge_emprunt: float) -> dict[str, float]:
    """« Charges annuelles du foyer » en trois lignes, comme l'écran (`syntheseCharges`,
    `chargesDuFoyer`) :
    charges récurrentes (le total de la carte : loyer de la résidence
    principale, lignes « Autre » et taxes foncières comprises), emprunts
    (`charge_emprunt`, mensualités x 12 assurance comprise), fiscalité (impôt
    sur le revenu, IFI et CEHR cochés). Avant, la taxe foncière allait aux
    charges immobilières : la carte disait 1 000 EUR/an quand la ligne
    récurrente de la synthèse disait 0."""
    recurrentes = (
        loyer_residence_principale_annuel(fiche) + autres_charges_lignes_annuelles(fiche)
        + taxes_foncieres_annuelles(fiche)
        + sum(depuis_saisie(fiche.get(case)) for champ in CHARGES_RECURRENTES for case in cases_du_montant(champ))
    )
    fiscales = depuis_saisie(fiche.get("impotRevenu")) + charges_fiscales_cochees(fiche)
    return {
        "recurrentes": recurrentes, "emprunts": charge_emprunt, "fiscales": fiscales,
        "total": recurrentes + charge_emprunt + fiscales,
    }


def decaissements_annuels(fiche: dict[str, Any]) -> float:
    """Charges courantes ET charge d'emprunt : tout ce qui sort chaque
    année. C'est la base de la cible de précaution et de la capacité
    d'épargne - un foyer qui perd son revenu paie toujours son crédit."""
    return charges_courantes_annuelles(fiche) + charge_emprunt_annuelle(fiche)


def charges_renseignees(fiche: dict[str, Any], avec_credits: bool = True) -> bool:
    """Vrai dès qu'UNE charge est saisie, loyer de la résidence principale
    et charge d'emprunt compris. Sans aucune charge, la cible automatique
    vaudrait zéro et toute précaution serait « conforme » : ce serait dire
    d'un dossier vide qu'il va bien.

    `avec_credits=False` écarte les mensualités du bloc crédits, que l'outil
    peut avoir calculées : le bilan signé en juge sur ses saisies."""
    if avec_credits and mensualites_de_credit_annuelles(fiche):
        return True
    if (loyer_residence_principale_annuel(fiche) > 0 or autres_charges_lignes_annuelles(fiche) > 0
            or charges_fiscales_cochees(fiche) > 0):
        return True
    # Une taxe foncière d'avant sur un bien remplit la ligne du foyer.
    # Les charges d'un bien au réel ne sont pas des charges du foyer :
    # surtout taxe foncière et intérêts, déjà dans Taxes foncières et Emprunts.
    if taxes_foncieres_annuelles(fiche) > 0:
        return True
    for champ in (*CHARGES_COURANTES, "chargesEmprunt"):
        if champ in ("impotRevenu",):
            if est_renseigne(fiche.get(champ)):
                return True
            continue
        if any(est_renseigne(fiche.get(case)) for case in cases_du_montant(champ)):
            return True
    return False


def statut(
    affectee: float, cible: float, parametres: dict[str, Any]
) -> str:
    """Le verdict, aux bornes exactes des seuils.

    `cible` nulle ou négative : rien à comparer, on ne prononce pas. La
    borne haute est INCLUSIVE côté conforme (une précaution qui vaut
    exactement la cible est conforme), la borne d'excédent est stricte.
    """
    if cible <= 0:
        return NON_RENSEIGNEE
    if affectee < cible:
        return INSUFFISANTE
    plafond = cible * float(parametres["precaution"]["seuil_excedent_pct"]) / 100.0
    return EXCEDENTAIRE if affectee > plafond else CONFORME


def cible_proposee(net_annuel_recurrent: float, mois: float) -> float | None:
    """L'épargne de précaution proposée en grisé : `mois` de revenus nets annuels
    récurrents (6 par défaut,
    `revenus.mois_epargne_precaution`). Nulle sans revenu connu. Jumelle de
    `precautionProposee` (`lib/bilan-precaution`), arrondie comme
    `Math.round` (un .5 pile monte, `round()` de Python irait au pair)."""
    if net_annuel_recurrent <= 0 or mois <= 0:
        return None
    return float(math.floor(net_annuel_recurrent / 12.0 * mois + 0.5))


def synthese(
    fiche: dict[str, Any],
    parametres: dict[str, Any] | None = None,
    revenus: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Le bloc épargne de précaution tel que l'écran le montre et que les
    documents le reprennent.

    **La cible est celle de l'écran** : l'épargne de précaution SOUHAITÉE saisie
    (`epargnePrecaution`, trois cases) prime ; sinon `mois_epargne_precaution`
    mois de revenus nets récurrents, proposés en grisé. Les mois de charges
    (`precaution.mois_de_charges`) ne font plus la cible : le serveur
    comptait 3 mois de charges et imprimait « Insuffisante » quand l'écran
    montrait un excédent. L'excédent est ce que les disponibilités dépassent
    de la cible, et le verdict compare les disponibilités à la cible.

    `revenus` : la synthèse des revenus (`bilan_revenus.synthese`) déjà
    calculée par l'appelant, sinon elle se calcule ici.
    """
    parametres = parametres or parametres_bilan.defauts()
    supports = [
        _detail_support(s) for s in (_supports_stockes(fiche) + supports_projetes(fiche))
    ]
    liquidites_totales = sum(s["solde"] for s in supports)
    affectee = sum(s["montant_precaution"] for s in supports) + precaution_declaree(fiche)

    # Les charges restent servies à part (tableau des charges, capacité
    # d'épargne, base client) : le crédit n'est pas une charge courante.
    charges_courantes = charges_courantes_annuelles(fiche)
    charge_emprunt = charge_emprunt_annuelle(fiche)
    charges = charges_courantes + charge_emprunt

    mois = float(parametres["revenus"]["mois_epargne_precaution"])
    souhaitee = precaution_declaree(fiche)
    # Une précaution saisie à « 0 » est un choix
    # du client, pas un champ vide ; la proposée ne la remplace pas.
    souhaitee_saisie = any(
        est_renseigne(fiche.get(cle)) for cle in cases_du_montant("epargnePrecaution")
    )
    manuelle_d_avant = (
        fiche.get("precautionCibleMode") == "manuelle"
        and est_renseigne(fiche.get("precautionCibleManuelle"))
    )
    # La synthèse des revenus ne se recalcule ici que si elle manque ET que
    # rien n'est dit : elle coûte, et la dénormalisation repasse ici à chaque
    # enregistrement automatique. Fournie par
    # l'appelant (le document), la proposée est servie à côté dans tous les
    # cas : le conseiller voit ce que l'outil aurait dit.
    if revenus is None and not souhaitee_saisie and not manuelle_d_avant:
        revenus = bilan_revenus.synthese(fiche, parametres)
    proposee = (
        cible_proposee(float(revenus["net_recurrent"]), mois) if revenus is not None else None
    )
    if souhaitee_saisie:
        # Exemple : le client a 130 000 euros de côté et souhaite en laisser
        # 25 000 en précaution. Ce que le client a dit aux trois
        # cases prime ; une affectation sur un support d'avant reste une
        # affectation (`affectee`, mobilisable), pas un souhait, comme à
        # l'écran qui ne lit que les cases.
        cible, mode = souhaitee, "souhaitee"
    elif manuelle_d_avant:
        # `precautionCibleMode` a quitté l'écran : une fiche d'avant qui
        # porte sa cible la garde plutôt que la proposée.
        cible, mode = depuis_saisie(fiche.get("precautionCibleManuelle")), "manuelle"
    elif proposee is not None:
        cible, mode = proposee, "proposee"
    else:
        cible, mode = 0.0, ""
    # Une précaution saisie, même nulle, est renseignée.
    cible_renseignee = cible > 0 or mode in ("souhaitee", "manuelle")

    # NON RENSEIGNÉE n'est pas « insuffisante » : un dossier vide n'est pas
    # un client en danger, c'est une fiche à compléter. C'est la valeur de
    # filtre la plus utile au démarrage.
    aucune_liquidite_dite = not supports
    verdict = (
        NON_RENSEIGNEE
        if (aucune_liquidite_dite or not cible_renseignee)
        else statut(liquidites_totales, cible, parametres)
    )
    return {
        "supports": supports,
        "liquidites_totales": liquidites_totales,
        "affectee": affectee,
        "cible": cible,
        "cible_mode": mode,
        "cible_proposee": proposee,
        "cible_renseignee": cible_renseignee,
        "mois_de_revenus": mois,
        # HORS emprunt : la clé garde son nom
        # parce qu'elle dit enfin ce qu'il annonce. La charge d'emprunt est
        # à côté, et `decaissements_annuels` est leur somme, ce que la base
        # client dénormalise.
        "charges_courantes_annuelles": charges_courantes,
        "charge_emprunt_annuelle": charge_emprunt,
        "loyer_residence_principale_annuel": loyer_residence_principale_annuel(fiche),
        "decaissements_annuels": charges,
        "ecart": liquidites_totales - cible,
        "ecart_pct": (liquidites_totales / cible * 100.0) if cible > 0 else None,
        # Jamais négatif, et SEULEMENT sur une précaution dite par le client ;
        # la proposée en grisé n'a pas d'excédent à dire tant qu'elle n'est pas
        # validée. raccourci: plus lu ni à l'écran ni au document (le montant
        # à réorienter le remplace) ; gardé dans la synthèse servie par l'API.
        # Upgrade : le retirer de la synthèse.
        "excedent": (
            max(liquidites_totales - cible, 0.0)
            if cible_renseignee and mode in ("souhaitee", "manuelle") else None
        ),
        "statut": verdict,
        "libelle_statut": LIBELLES_STATUT[verdict],
        # CE QU'UNE PROPOSITION D'INVESTISSEMENT DOIT LIRE, jamais
        # `liquidites_totales` : investir la précaution est un défaut d'adéquation.
        "mobilisable": max(liquidites_totales - affectee, 0.0),
    }


def placements_financiers(fiche: dict[str, Any]) -> float:
    """Les encours des placements financiers du bilan (`placementsFinanciers`).
    La SEULE lecture : l'entame ci-dessous l'additionne aux liquidités, et
    deux sommes écrites à deux endroits finissent par ne pas compter la même
    chose. Lus comme le patrimoine financier (`encours_du_placement`)."""
    return sum(
        encours_du_placement(placement)
        for placement in (fiche.get("placementsFinanciers") or [])
        if isinstance(placement, dict)
    )


def entame_la_precaution(fiche: dict[str, Any], versement_initial_brut: float,
                         parametres: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """L'alerte d'entame : un investissement qui
    dépasse le mobilisable entame l'épargne de précaution. Rend le détail à
    afficher, ou None si tout va bien.

    On SIGNALE, on ne bloque pas : le client peut décider de puiser dans sa
    précaution en connaissance de cause, et c'est la trace de ce constat qui
    est opposable, pas l'interdiction.

    **Le paramètre porte son périmètre.** Il s'appelait `montant_investi` et
    reçoit le versement INITIAL, BRUT de droits d'entrée. Le mobilisable est un stock de
    liquidités d'aujourd'hui, et les versements programmés se financent sur
    la capacité d'épargne : c'est bien l'initial qu'on compare, et non les
    autres montants qu'on appelle aussi « investis ».

    **CE QUI RESTE HORS PRÉCAUTION, PLACEMENTS COMPRIS.** La comparaison se faisait aux
    seules liquidités hors
    précaution : un foyer à 35 000 EUR de liquidités, 30 000 affectés à sa
    précaution et 427 950 EUR de placements lisait « Cet investissement entame
    votre épargne de précaution » pour un versement de 300 000 EUR, alors que
    le conseiller justifiait l'écart par la précaution conservée. Un versement financé
    par un rachat ou un arbitrage ne touche
    pas la précaution : elle n'est entamée que si le versement dépasse tout
    le patrimoine financier qui n'y est pas affecté (`placements_financiers`
    plus les liquidités)."""
    resume = synthese(fiche, parametres)
    # Tout le financier moins l'affecté, et non le mobilisable (déjà ramené à
    # zéro) plus les placements : une précaution logée dans les placements
    # compterait deux fois, affectée et disponible.
    # Les lignes de disponibilités ne sont dans les liquidités que projetées :
    # sous des supports stockés, elles ne comptent qu'une fois, aux placements.
    deja_comptees = 0.0 if _supports_stockes(fiche) else sum(
        depuis_saisie(p.get("encours")) for p in lignes_disponibilites(fiche)
    )
    disponible = max(
        resume["liquidites_totales"] + placements_financiers(fiche)
        - deja_comptees - resume["affectee"],
        0.0,
    )
    # Rien d'affecté ou aucune liquidité dite : rien à entamer, et alerter
    # sur un dossier vide ferait crier au loup (la cible peut être proposée
    # sans que rien ne soit affecté).
    if (not resume["supports"] or resume["affectee"] <= 0
            or versement_initial_brut <= disponible):
        return None
    return {
        # Liquidités hors précaution ET placements : ce que le versement
        # peut mobiliser sans toucher à la précaution.
        "mobilisable": disponible,
        # **LA CLÉ AUSSI.** Elle s'appelait `montant_investi` alors qu'elle
        # porte « le versement initial » : le nom mentait deux fois, ce n'est ni un
        # investi ni un net. Quatre
        # grandeurs du dossier répondent au mot « investi », aucune n'est
        # celle-ci.
        "versement_initial_brut": versement_initial_brut,
        "entame": versement_initial_brut - disponible,
        "affectee": resume["affectee"],
        "cible": resume["cible"],
    }
