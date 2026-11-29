"""Les REVENUS du foyer par catégorie fiscale .

Savoir si un revenu relève des traitements et salaires, des BNC ou des BIC
est essentiel. Le bilan ne portait qu'un montant global par
personne (`personne1.revenuAnnuel`), inexploitable : la catégorie fiscale
décide de la fiscalité, des leviers d'optimisation, des produits éligibles
et du discours du conseiller. Un profil à fort BNC est un candidat PER ; un
TNS sur-fiscalisé se voit d'un coup d'oeil sur la répartition.

**Ce module ne stocke rien.** Il lit le JSONB du bilan et rend des
totaux. Deux conséquences voulues :

- les lignes DÉRIVÉES (loyer d'un bien locatif) ne sont pas écrites dans
  les revenus : elles se recalculent à chaque lecture depuis leur source.
  Les stocker aurait donné deux vérités qui divergent à la première
  correction, et c'est exactement la double saisie qu'on refuse ;
- seuls les revenus du patrimoine
  remontent. Ni la rémunération ni les dividendes du bilan société, ni le
  `personne.revenuAnnuel` des fiches d'avant (plus de ligne « Revenu annuel
  déclaré ») : le CGP saisit chaque revenu professionnel.
"""

import math
import uuid
from collections.abc import Sequence
from typing import Any

from app.services import parametres_bilan
from app.services.montants import depuis_saisie, est_renseigne

# --- Le vocabulaire fermé -------------------------------------------------
#
# La catégorie est le PREMIER champ de la saisie et elle commande le reste :
# le régime possible, l'abattement, les champs affichés. Une liste ouverte
# aurait rendu tout ce qui suit indécidable.

TRAITEMENTS_SALAIRES = "traitements_salaires"
BNC = "bnc"
BIC = "bic"
BA = "ba"
FONCIERS = "fonciers"
RCM_DIVIDENDES = "rcm_dividendes"
RCM_INTERETS = "rcm_interets"
REMUNERATION_GERANCE = "remuneration_gerance"
PENSIONS_RETRAITES = "pensions_retraites"
PLUS_VALUES = "plus_values"
EXCEPTIONNELS = "exceptionnels"
# Catégories BUDGÉTAIRES ajoutées à la liste fiscale. Ce qui manquait n'était pas fiscal mais BUDGÉTAIRE : un
# conseiller qui note « + 400 € de pension alimentaire » ou « RSA » n'avait
# aucune case, et rangeait ça dans « Revenus exceptionnels » - une catégorie
# qui, elle, ne compte pas dans le revenu récurrent. Le revenu du ménage
# s'en trouvait sous-évalué, et avec lui la capacité d'épargne et le taux
# d'endettement.
PENSION_ALIMENTAIRE = "pension_alimentaire"
PRESTATIONS_SOCIALES = "prestations_sociales"
BOURSES = "bourses"
DROITS_AUTEUR = "droits_auteur"
RACHATS_ASSURANCE_VIE = "rachats_assurance_vie"
LOCATION_MEUBLES = "location_meubles"
DONS_RECUS = "dons_recus"
DIVERS = "divers"

CATEGORIES: dict[str, dict[str, Any]] = {
    TRAITEMENTS_SALAIRES: {
        "libelle": "Traitements et salaires",
        "regimes": (),
        # L'abattement de 10 % est de droit, les frais réels sont une option
        # du contribuable : les deux se proposent, le second se chiffre.
        "abattements": ("forfaitaire", "frais_reels", "aucun"),
    },
    BNC: {
        "libelle": "Bénéfices non commerciaux (BNC)",
        "regimes": (
            ("micro_bnc", "Micro-BNC"),
            ("declaration_controlee", "Déclaration contrôlée"),
        ),
        "abattements": ("micro", "aucun"),
    },
    BIC: {
        "libelle": "Bénéfices industriels et commerciaux (BIC)",
        "regimes": (("micro_bic", "Micro-BIC"), ("reel", "Réel")),
        # La nature du BIC change le taux d'abattement du micro : vente,
        # service, meublé de tourisme classé. La location meublée porte en
        # plus son statut, qui décide du reste de sa fiscalité.
        "sous_types": (
            ("vente", "Vente de marchandises et hébergement"),
            ("service", "Prestations de services"),
            ("tourisme_classe", "Meublé de tourisme classé"),
            ("lmnp", "Location meublée non professionnelle (LMNP)"),
            ("lmp", "Location meublée professionnelle (LMP)"),
        ),
        "abattements": ("micro", "aucun"),
    },
    BA: {
        "libelle": "Bénéfices agricoles (BA)",
        "regimes": (("micro_ba", "Micro-BA"), ("reel", "Réel")),
        "abattements": ("micro", "aucun"),
    },
    FONCIERS: {
        "libelle": "Revenus fonciers",
        "regimes": (("micro_foncier", "Micro-foncier"), ("reel", "Réel")),
        "abattements": ("micro", "aucun"),
    },
    RCM_DIVIDENDES: {
        "libelle": "Dividendes",
        # Le PFU est le régime par défaut ; l'option pour le barème est
        # GLOBALE au foyer et c'est elle qui ouvre l'abattement de 40 %.
        "regimes": (("pfu", "Prélèvement forfaitaire unique"), ("bareme", "Barème progressif")),
        "abattements": ("micro", "aucun"),
    },
    RCM_INTERETS: {
        "libelle": "Intérêts et produits de placement",
        "regimes": (("pfu", "Prélèvement forfaitaire unique"), ("bareme", "Barème progressif")),
        "abattements": ("aucun",),
    },
    REMUNERATION_GERANCE: {
        "libelle": "Rémunération de gérance (article 62)",
        "regimes": (),
        "abattements": ("forfaitaire", "frais_reels", "aucun"),
    },
    PENSIONS_RETRAITES: {
        "libelle": "Pensions, retraites et rentes",
        "regimes": (),
        "abattements": ("forfaitaire", "aucun"),
    },
    PLUS_VALUES: {
        "libelle": "Plus-values",
        "regimes": (),
        "abattements": ("aucun",),
    },
    EXCEPTIONNELS: {
        "libelle": "Revenus exceptionnels",
        "regimes": (),
        "abattements": ("aucun",),
    },
    # --- Les catégories budgétaires ------------------------------------------
    PENSION_ALIMENTAIRE: {
        # IMPOSABLE, et c'est le piège : une pension reçue s'ajoute au revenu
        # de celui qui la touche (et se déduit chez celui qui la verse, ce que
        # le bilan porte déjà en charge). Elle prend l'abattement de 10 % des
        # pensions.
        "libelle": "Pension alimentaire reçue",
        "regimes": (),
        "abattements": ("forfaitaire", "aucun"),
    },
    PRESTATIONS_SOCIALES: {
        "libelle": "Prestations sociales (allocations, RSA)",
        "regimes": (),
        "abattements": ("aucun",),
    },
    BOURSES: {
        "libelle": "Bourses et subventions",
        "regimes": (),
        "abattements": ("aucun",),
    },
    DROITS_AUTEUR: {
        # Des BNC particuliers : le régime spécial des droits d'auteur les
        # fait souvent déclarer en traitements et salaires. Les deux régimes
        # se proposent plutôt que d'en imposer un.
        "libelle": "Droits d'auteur, licences et brevets",
        "regimes": (
            ("micro_bnc", "Micro-BNC"),
            ("declaration_controlee", "Déclaration contrôlée"),
        ),
        "abattements": ("micro", "forfaitaire", "aucun"),
    },
    RACHATS_ASSURANCE_VIE: {
        # Seuls les PRODUITS du rachat sont imposables, jamais le capital
        # versé : le conseiller saisit donc l'imposable à la main la plupart
        # du temps, et la ligne le porte déjà (`montant_imposable`).
        "libelle": "Rachats d'assurance-vie",
        "regimes": (
            ("pfu", "Prélèvement forfaitaire unique"),
            ("bareme", "Barème progressif"),
        ),
        "abattements": ("aucun",),
    },
    LOCATION_MEUBLES: {
        # Louer sa voiture ou son matériel, ce sont des BIC de prestation de
        # services : même régime, catégorie à part parce que le conseiller ne
        # la cherche pas sous « BIC ».
        "libelle": "Location de biens meubles (véhicule, matériel)",
        "regimes": (("micro_bic", "Micro-BIC"), ("reel", "Réel")),
        "abattements": ("micro", "aucun"),
    },
    DONS_RECUS: {
        "libelle": "Dons et cadeaux monétaires reçus",
        "regimes": (),
        "abattements": ("aucun",),
    },
    DIVERS: {
        "libelle": "Revenus divers",
        "regimes": (),
        "abattements": ("aucun",),
    },
}

# CE QUI N'ENTRE PAS DANS LA BASE IMPOSABLE. Ces revenus
# comptent dans le BUDGET du ménage - le conseiller les voit, ils portent la
# capacité d'épargne - mais pas un euro d'impôt. Les laisser imposables par
# défaut aurait fait payer le RSA à un client, et l'écran l'aurait affirmé
# noir sur blanc.
#
# `montant_imposable` saisi à la main l'emporte toujours : une bourse
# imposable existe (doctorants financés sur contrat), et c'est au conseiller
# de le dire, pas à la liste.
CATEGORIES_NON_IMPOSABLES = (PRESTATIONS_SOCIALES, BOURSES, DONS_RECUS)

# --- Du BRUT au NET, quand le net n'est pas déclaré ------------------------
#
# Sans estimation, 45 000 EUR bruts annuels de salaires affichaient un net
# perçu égal au brut. Le net non saisi était recopié du brut faute de mieux ; un salaire
# brut lu comme un net gonfle le revenu du ménage de près d'un quart, et avec
# lui la capacité d'épargne et le taux d'endettement.
#
# LE TAUX N'EST PAS UN CALCUL DE PAIE, c'est un ordre de grandeur de place,
# paramétré et marqué « à valider » comme les abattements. Le net DÉCLARÉ
# fait toujours foi dès qu'il est saisi : l'estimation ne sert qu'à ne pas
# mentir en attendant.
#
# CE QUI N'EST PAS ESTIMÉ, ET C'EST DÉLIBÉRÉ : les revenus de TNS (BNC, BIC,
# BA, rémunération de gérance). Leurs cotisations varient du simple au double
# selon le statut, la caisse et l'assiette, et le « brut » qu'un client
# annonce est souvent DÉJÀ net de charges. Un taux unique y produirait un
# second chiffre faux, moins visible que l'égalité d'aujourd'hui. Ils restent
# donc à net = brut, marqués estimés, et le conseiller saisit le vrai.
TAUX_NET_PAR_CATEGORIE: dict[str, str] = {
    TRAITEMENTS_SALAIRES: "cotisations_salariales_pct",
    PENSIONS_RETRAITES: "prelevements_pensions_pct",
    PENSION_ALIMENTAIRE: "",  # ni cotisation ni prélèvement : net = brut
    # Les fonciers n'en ont plus : le net d'une ligne
    # foncière est le revenu avant impôt, comme le loyer remonté d'un
    # bien ; il ne retire plus les 17,2 % de prélèvements sociaux.
    RCM_DIVIDENDES: "prelevements_sociaux_pct",
    RCM_INTERETS: "prelevements_sociaux_pct",
    PLUS_VALUES: "prelevements_sociaux_pct",
    LOCATION_MEUBLES: "prelevements_sociaux_pct",
}


def net_estime(brut: float, categorie: str | None, parametres: dict) -> float:
    """Le net que ce brut laisse, à défaut de net déclaré. Seule la base de
    l'imposable estimé le lit
    (`base_de_depart`) : il ne compte plus comme revenu net (`net_du_revenu`).

    Rend le brut tel quel quand la catégorie n'a pas de taux : mieux vaut une
    égalité visible qu'un chiffre inventé.
    """
    cle = TAUX_NET_PAR_CATEGORIE.get(categorie or "")
    if not cle:
        return brut
    taux = float((parametres.get("revenus", {}) or {}).get(cle, 0) or 0)
    if taux <= 0 or taux >= 100:
        return brut
    return brut * (1 - taux / 100)

TITULAIRES = ("personne1", "personne2", "foyer")

PERIODICITES: tuple[tuple[str, str, float], ...] = (
    ("mensuelle_12", "Mensuelle sur 12 mois", 12.0),
    ("mensuelle_13", "Mensuelle sur 13 mois", 13.0),
    ("mensuelle_14", "Mensuelle sur 14 mois", 14.0),
    ("trimestrielle", "Trimestrielle", 4.0),
    ("annuelle", "Annuelle", 1.0),
)

# Les catégories qui sont des revenus LOCATIFS, au sens de la pondération
# bancaire du taux d'endettement.
CATEGORIES_LOCATIVES = (FONCIERS,)

# Les catégories qu'on ne compte PAS dans un revenu récurrent : elles ne se
# reproduisent pas l'an prochain et personne ne prête sur elles.
# `rachats_assurance_vie` et `dons_recus` en sont : un rachat ne se reproduit
# pas l'an prochain, un cadeau non plus, et aucune banque ne prête dessus.
# `divers` N'EN EST PAS : c'est le fourre-tout d'un revenu qui dure et qu'on
# ne sait pas nommer, pas d'un coup de chance.
CATEGORIES_NON_RECURRENTES = (
    PLUS_VALUES,
    EXCEPTIONNELS,
    RACHATS_ASSURANCE_VIE,
    DONS_RECUS,
)


def definition_formulaire() -> dict[str, Any]:
    """Le vocabulaire servi au front : catégories, régimes,
    sous-types, abattements possibles, périodicités. Le front pose les
    champs, il ne redéclare pas la liste."""
    return {
        "categories": [
            {
                "code": code,
                "libelle": bloc["libelle"],
                "regimes": [{"code": c, "libelle": l} for c, l in bloc["regimes"]],
                "sous_types": [
                    {"code": c, "libelle": l} for c, l in bloc.get("sous_types", ())
                ],
                "abattements": list(bloc["abattements"]),
                "locative": code in CATEGORIES_LOCATIVES,
                "recurrente": code not in CATEGORIES_NON_RECURRENTES,
                "imposable": code not in CATEGORIES_NON_IMPOSABLES,
            }
            for code, bloc in CATEGORIES.items()
        ],
        "titulaires": list(TITULAIRES),
        "periodicites": [
            {"code": c, "libelle": l, "occurrences": n} for c, l, n in PERIODICITES
        ],
    }


# --- Abattements ----------------------------------------------------------


def _plafonner(base: float, taux_pct: float, plancher: float, plafond: float | None) -> float:
    """L'abattement forfaitaire : un pourcentage, borné en bas et en haut,
    et jamais supérieur au revenu lui-même (on n'abat pas plus qu'on ne
    gagne)."""
    if base <= 0:
        return 0.0
    montant = base * taux_pct / 100.0
    if plancher:
        montant = max(montant, min(plancher, base))
    if plafond is not None:
        montant = min(montant, plafond)
    return min(montant, base)


def _cle_micro(ligne: dict[str, Any]) -> str | None:
    """Le barème micro qui s'applique à cette ligne, ou None si son régime
    n'est pas un micro (au réel, l'abattement n'existe pas : ce sont les
    frais réels qui se déduisent, et ils sont hors de ce bilan)."""
    categorie = ligne.get("categorie")
    regime = ligne.get("regime")
    # Droits d'auteur déclarés en BNC (CGI art. 92 et 102 ter) : micro-BNC,
    # 34 % ; location de biens meubles = BIC de prestation de services (CGI
    # art. 50-0) : micro-BIC, 50 %. Le référentiel leur propose ces régimes,
    # le calcul doit donc les appliquer.
    # Au forfait, les droits d'auteur suivent les salaires (base nette, 10 %).
    if categorie == DROITS_AUTEUR and ligne.get("abattement") == "forfaitaire":
        return None
    if categorie in (BNC, DROITS_AUTEUR) and regime == "micro_bnc":
        return "micro_bnc"
    if categorie == LOCATION_MEUBLES and regime == "micro_bic":
        return "micro_bic_service"
    if categorie == BA and regime == "micro_ba":
        return "micro_ba"
    if categorie == FONCIERS and regime == "micro_foncier":
        return "micro_foncier"
    if categorie == RCM_DIVIDENDES and regime == "bareme":
        return "dividendes_bareme"
    if categorie == BIC and regime == "micro_bic":
        sous_type = ligne.get("sous_type")
        if sous_type == "vente":
            return "micro_bic_vente"
        if sous_type == "tourisme_classe":
            return "micro_bic_tourisme_classe"
        # LMNP, LMP et prestations de services relèvent du même taux de
        # services : c'est le cas par défaut, et le plus fréquent.
        return "micro_bic_service"
    return None


#: Les catégories imposées APRÈS leurs charges : le salaire après
#: cotisations (l'abattement de 10 % porte sur le net imposable), la pension
#: après sa CSG déductible. Au réel, un bénéfice (BNC, BIC, BA) l'est après
#: ses frais. Les micros, eux, abattent les RECETTES.
CATEGORIES_APRES_CHARGES = (
    TRAITEMENTS_SALAIRES, REMUNERATION_GERANCE, PENSIONS_RETRAITES,
    PENSION_ALIMENTAIRE,
)
CATEGORIES_BENEFICE_AU_REEL = (BNC, BIC, BA, LOCATION_MEUBLES, DROITS_AUTEUR)


def base_de_depart(ligne: dict[str, Any], parametres: dict[str, Any]) -> float:
    """Le montant sur lequel porte l'abattement.

    Prendre TOUJOURS le brut serait faux : un salaire de 65 000 EUR brut et 50 700
    net sortirait 58 500 EUR imposables, un BNC à la déclaration contrôlée de
    180 000 EUR de recettes pour 125 000 de bénéfice sortirait 180 000, et le
    bilan signé imprimerait « Net imposable 238 500 EUR » sous « Net perçu
    175 700 EUR ». Le 10 % des salaires porte sur le net imposable (après
    cotisations), un bénéfice au réel est imposé après ses frais.

    - micro (et dividendes au barème) : les recettes, le BRUT ;
    - salaires, gérance, pensions : le NET déclaré, sinon le net estimé
      depuis le brut (`net_estime`) ; gardé pour l'imposable estimé, qui ne
      s'imprime pas, quand ce net ne compte plus ailleurs (`net_du_revenu`) ;
    - bénéfice au réel : le net déclaré (le bénéfice), sinon le brut ;
    - le reste (intérêts, plus-values, fonciers...) : le brut.

    raccourci: le net perçu tient lieu de net imposable pour un salaire.
    Plafond : il l'est de la CSG non déductible et de la CRDS (environ 2,8 %
    du brut), au bénéfice du client ; `montant_imposable` saisi l'emporte
    toujours. Évolution possible : un net imposable sur la ligne.

    Une ligne sans brut mais avec un net se calcule sur le net, faute de
    mieux, plutôt que de rendre zéro et de faire disparaître un revenu."""
    brut = depuis_saisie(ligne.get("montant_brut"))
    net_saisi = est_renseigne(ligne.get("montant_net"))
    net = depuis_saisie(ligne.get("montant_net"))
    categorie = ligne.get("categorie")
    if _cle_micro(ligne) is None:
        if categorie in CATEGORIES_APRES_CHARGES or (
            categorie == DROITS_AUTEUR and ligne.get("abattement") == "forfaitaire"
        ):
            return net if net_saisi else net_estime(brut, categorie, parametres)
        if (
            categorie in CATEGORIES_BENEFICE_AU_REEL
            and net_saisi
            and not str(ligne.get("regime") or "").startswith("micro")
        ):
            return net
    return brut or net


def abattement(ligne: dict[str, Any], parametres: dict[str, Any]) -> dict[str, Any]:
    """L'abattement applicable à une ligne, et la base imposable qui en
    découle. Rend `methode`, `taux_pct`, `montant`, `base_imposable`.

    La base de départ est `base_de_depart` : le brut pour un micro, le net
    pour un salaire ou un bénéfice au réel.
    """
    reference = base_de_depart(ligne, parametres)
    revenus = parametres.get("revenus", {})
    mode = ligne.get("abattement") or "auto"
    categorie = ligne.get("categorie")

    if mode == "frais_reels":
        # Des frais négatifs saisis ne grossissent pas l'imposable.
        frais = max(min(depuis_saisie(ligne.get("frais_reels")), reference), 0.0)
        return {
            "methode": "frais_reels",
            "taux_pct": None,
            "montant": frais,
            "base_imposable": max(reference - frais, 0.0),
        }

    if mode == "aucun":
        return {
            "methode": "aucun",
            "taux_pct": None,
            "montant": 0.0,
            "base_imposable": reference,
        }

    # `auto` et `forfaitaire` : la catégorie décide.
    #
    # LES DEUX CATÉGORIES BUDGÉTAIRES rejoignent le bloc dont ils relèvent
    # vraiment : une pension alimentaire REÇUE est imposée dans la catégorie
    # des pensions (abattement de 10 %, mêmes plancher et plafond), et des
    # droits d'auteur déclarés au régime spécial le sont en traitements et
    # salaires. Sans cette ligne, ils tombaient dans le repli « aucun bloc »
    # et sortaient imposables à 100 % - le contraire de ce que dit la loi.
    if categorie in (TRAITEMENTS_SALAIRES, REMUNERATION_GERANCE):
        bloc = revenus.get("traitements_salaires", {})
    elif categorie == DROITS_AUTEUR and mode == "forfaitaire":
        bloc = revenus.get("traitements_salaires", {})
    elif categorie in (PENSIONS_RETRAITES, PENSION_ALIMENTAIRE):
        bloc = revenus.get("pensions_retraites", {})
    else:
        cle = _cle_micro(ligne)
        bloc = revenus.get(cle, {}) if cle else {}
    if not bloc:
        return {
            "methode": "aucun",
            "taux_pct": None,
            "montant": 0.0,
            "base_imposable": reference,
        }
    montant = _plafonner(
        reference,
        float(bloc.get("abattement_pct", 0)),
        float(bloc.get("plancher_euros", 0) or 0),
        (float(bloc["plafond_euros"]) if bloc.get("plafond_euros") else None),
    )
    methode = "forfaitaire" if categorie in (
        TRAITEMENTS_SALAIRES,
        REMUNERATION_GERANCE,
        PENSIONS_RETRAITES,
        PENSION_ALIMENTAIRE,
    ) or (categorie == DROITS_AUTEUR and mode == "forfaitaire") else "micro"
    return {
        "methode": methode,
        "taux_pct": float(bloc.get("abattement_pct", 0)),
        "montant": montant,
        "base_imposable": max(reference - montant, 0.0),
    }


# --- Les abattements de 10 %, bornés sur le FOYER --------------------------
#
# La déduction de 10 % des salaires se borne par personne ; celle des
# pensions (CGI art. 158, 5-a) a un plancher par pensionné et un plafond par
# FOYER. Borner CHAQUE LIGNE donnerait deux plafonds à un retraité qui touche
# deux pensions, ou à un salarié à deux employeurs.


def _forfait_de_dix_pour_cent(ligne: dict[str, Any]) -> str | None:
    """Le bloc de paramètres du forfait de 10 % que porte la ligne
    (`traitements_salaires` ou `pensions_retraites`), mêmes règles que
    `abattement` ; None pour les frais réels, « aucun » et le reste."""
    mode = ligne.get("abattement") or "auto"
    if mode in ("frais_reels", "aucun"):
        return None
    categorie = ligne.get("categorie")
    if categorie in (TRAITEMENTS_SALAIRES, REMUNERATION_GERANCE) or (
        categorie == DROITS_AUTEUR and mode == "forfaitaire"
    ):
        return "traitements_salaires"
    if categorie in (PENSIONS_RETRAITES, PENSION_ALIMENTAIRE):
        return "pensions_retraites"
    return None


# Jumelle de `SITUATIONS_DEUX_PARTS` (`lib/parts-fiscales.ts`) : le foyer
# fiscal commun, deux parts de base (relue par `bilan_fiscalite`).
SITUATIONS_DEUX_PARTS = ("Marié(e)", "Pacsé(e)", "Remarié(e)", "Union civile")


def abattements_du_foyer(
    lignes: list[dict[str, Any]], parametres: dict[str, Any], couple: bool = False
) -> list[dict[str, Any]]:
    """L'abattement de chaque ligne (`abattement`), les forfaits de 10 %
    bornés sur le foyer : salaires, plancher et plafond sur la somme des
    salaires de chaque titulaire ; pensions, plancher par pensionné puis
    plafond sur le foyer entier. Le montant de chaque groupe se répartit
    entre ses lignes au prorata de leur base, pour l'affichage."""
    calculs = [abattement(ligne, parametres) for ligne in lignes]
    revenus = parametres.get("revenus", {})
    for cle in ("traitements_salaires", "pensions_retraites"):
        bloc = revenus.get(cle) or {}
        rangs = [i for i, ligne in enumerate(lignes) if _forfait_de_dix_pour_cent(ligne) == cle]
        if not bloc or not rangs:
            continue
        taux = float(bloc.get("abattement_pct", 0))
        plancher = float(bloc.get("plancher_euros", 0) or 0)
        plafond = float(bloc["plafond_euros"]) if bloc.get("plafond_euros") else None
        bases = {i: base_de_depart(lignes[i], parametres) for i in rangs}
        par_titulaire: dict[str, list[int]] = {}
        for i in rangs:
            titulaire = lignes[i].get("titulaire")
            par_titulaire.setdefault(
                titulaire if titulaire in TITULAIRES else "foyer", []
            ).append(i)
        # Le plafond des pensions se pose APRÈS le plancher de chacun.
        plafond_titulaire = plafond if cle == "traitements_salaires" else None
        groupes = []
        for titulaire, membres in par_titulaire.items():
            base = sum(bases[i] for i in membres)
            # Des salaires rattachés au « foyer »
            # (fiche d'avant, attribution non résolue) sont ceux de deux
            # déclarants : deux plafonds, plus un seul. Seulement pour un couple soumis à imposition
            # commune ; une personne seule, ou une situation non saisie,
            # garde un seul plafond. Jumelle de `abattementsDuFoyer`.
            borne = (
                2 * plafond_titulaire
                if couple and titulaire == "foyer" and plafond_titulaire is not None
                else plafond_titulaire
            )
            groupes.append((membres, base, _plafonner(base, taux, plancher, borne)))
        facteur = 1.0
        total = sum(montant for _, _, montant in groupes)
        if cle == "pensions_retraites" and plafond is not None and total > plafond:
            facteur = plafond / total
        for membres, base, montant in groupes:
            for i in membres:
                part = montant * facteur * bases[i] / base if base > 0 else 0.0
                calculs[i] = {
                    **calculs[i],
                    "montant": part,
                    "base_imposable": max(bases[i] - part, 0.0),
                }
    return calculs


# --- Lignes dérivées ------------------------------------------------------
#
# ELLES NE SONT PAS STOCKÉES. Elles se recalculent depuis leur source à
# chaque lecture : c'est ce qui garantit qu'une correction faite dans le
# patrimoine professionnel se voit ici sans ressaisie, et qu'aucune des deux
# vues ne peut mentir sur l'autre.


PREFIXE_MEMBRE = "personne:"


def titulaire_depuis_attribution(
    attribution: Any, membres: Sequence[str] = ()
) -> str:
    """Le titulaire que désigne une attribution du bilan.

    Deux formes coexistent, et les deux se lisent :

    - `personne:<uuid>`, la forme écrite aujourd'hui : elle ancre
      l'attribution sur l'IDENTITÉ du membre, pas sur son rang, et c'est
      elle qui rend le même euro attribué à la même personne des deux portes
      du foyer. `membres` donne l'ordre du foyer, le porteur du bilan en
      tête ;
    - `personne1` / `personne2`, la forme héritée, lue contre la ligne qui
      PORTE le document - donc telle quelle ici, puisque c'est cette
      ligne-là que le serveur charge.

    Tout le reste vaut « foyer » : « Commun », un héritage genré que les
    civilités ne tranchent pas, un membre qui a quitté le foyer. On ne
    devine pas un titulaire ; un revenu qu'on ne sait pas rattacher se compte
    au foyer plutôt que chez le mauvais conjoint.

    Les positions se lisent contre le PORTEUR du bilan, en tête de `membres`
    (`bilan_foyer.membres_porteur_en_tete`), quelle que soit la fiche d'où
    l'on tire le document. L'écran nomme `personne1` la personne ouverte et
    permute les titulaires sur la fiche du conjoint (`permuterTitulaires`,
    `FicheClient.tsx`) : sans quoi le bilan tiré depuis le conjoint
    inverserait tous les titulaires.
    """
    if attribution in ("personne1", "personne2"):
        return attribution
    if isinstance(attribution, str) and attribution.startswith(PREFIXE_MEMBRE):
        identifiant = attribution[len(PREFIXE_MEMBRE):]
        rangs = [str(membre) for membre in membres]
        if identifiant in rangs and rangs.index(identifiant) < 2:
            return ("personne1", "personne2")[rangs.index(identifiant)]
    return "foyer"


def sans_revenu_de_dirigeant(statut_social: str | None) -> bool:
    """Sous le statut « Aucun », le dirigeant ne
    tire ni rémunération ni facturation de la société : un montant resté
    dans la case ne compte pas (tableau des sociétés, bilan imprimé). Les
    dividendes ne dépendent pas du statut.
    Lu par son début, comme les autres statuts : les valeurs courtes
    d'aujourd'hui et les libellés longs d'avant se reconnaissent pareil."""
    return (statut_social or "").strip().startswith("Aucun")


def loyer_annuel_du_bien(bien: dict[str, Any]) -> float:
    """Saisi à l'année, au mois sur une fiche d'avant.
    Jumelle de `loyerAnnuelDuBien` (`lib/bilan-patrimoine`)."""
    annuel = depuis_saisie(bien.get("loyerAnnuel"))
    return annuel if annuel > 0 else depuis_saisie(bien.get("loyerMensuel")) * 12


def _repartir_au_centime(montant: float, parts: list[float]) -> list[float]:
    """Un montant réparti selon des parts (en %), au
    centime, au plus fort reste : les parts somment le montant (1 000,25 € en
    50 / 50 : 500,13 + 500,12). `round` arrondirait au pair (500,12 deux
    fois). Égalité de reste : la première part. Jumelle de
    `repartirAuCentime` (`lib/bilan-revenus`)."""
    centimes = math.floor(montant * 100 + 0.5)
    bruts = [centimes * part / 100 for part in parts]
    bas = [math.floor(b) for b in bruts]
    reste = math.floor(sum(bruts) + 0.5) - sum(bas)
    for i in sorted(range(len(bruts)), key=lambda i: (-(bruts[i] - bas[i]), i)):
        if reste <= 0:
            break
        bas[i] += 1
        reste -= 1
    return [c / 100 for c in bas]


def lignes_derivees(
    fiche: dict[str, Any], membres: Sequence[str] = ()
) -> list[dict[str, Any]]:
    """Les revenus que le bilan connaît DÉJÀ ailleurs : les loyers des biens
    immobiliers locatifs. Chacune porte `source` : c'est par elle que l'écran
    renvoie au bien où on la corrige, et que le doublon se détecte.

    Seuls les revenus du patrimoine remontent
    des actifs, jamais les revenus professionnels. La rémunération et les
    dividendes saisis au bilan société ne remontent pas : le CGP les saisit
    dans Revenus. Jumelle de `lignesDerivees` (`lib/bilan-revenus`)."""
    lignes: list[dict[str, Any]] = []
    biens = fiche.get("biensImmobiliers") or []
    fonciers_du_foyer = _fonciers_du_foyer(biens, fiche.get("revenus") or [])
    meubles_du_foyer = _meubles_du_foyer(biens)
    for rang, bien in enumerate(biens):
        if not isinstance(bien, dict):
            continue
        annuel = loyer_annuel_du_bien(bien)
        if annuel <= 0:
            continue
        description = (bien.get("description") or bien.get("type") or "Bien locatif").strip()
        regime = _regime_du_bien(bien, fonciers_du_foyer, meubles_du_foyer)
        frais = _frais_du_bien(bien, regime)
        # Un bien détenu à parts connues répartit son loyer
        # ENTRE SES DÉTENTEURS (70 / 30), une ligne chacun. Jumelle de `lignesDerivees`.
        parts = repartition_des_detenteurs(bien, membres)
        if parts is not None:
            loyers = _repartir_au_centime(annuel, [part for _, part in parts])
            frais_reparti = _repartir_au_centime(
                float(frais.get("frais_reels") or 0), [part for _, part in parts]
            )
            for rang_part, (titulaire, _part) in enumerate(parts):
                ligne = {
                    "id": f"bien:{rang}:loyer:{titulaire}",
                    "source": f"bien:{rang}:loyer:{titulaire}",
                    "origine": "bien_locatif",
                    "titulaire": titulaire,
                    "categorie": BIC if bien.get("regimeLocatif") == "bic" else FONCIERS,
                    "regime": regime,
                    "libelle": f"Loyers - {description}",
                    "montant_brut": loyers[rang_part],
                    "montant_net": "",
                    "montant_imposable": "",
                    "periodicite": "annuelle",
                    "recurrent": True,
                    **frais,
                }
                if "frais_reels" in frais:
                    ligne["frais_reels"] = frais_reparti[rang_part]
                lignes.append(ligne)
            continue
        lignes.append(
            {
                "id": f"bien:{rang}:loyer",
                "source": f"bien:{rang}:loyer",
                "origine": "bien_locatif",
                # La SCI choisie verse au détenteur de la SCI.
                "titulaire": titulaire_depuis_attribution(
                    attribution_effective_du_bien(bien, fiche), membres
                ),
                # La bonne catégorie, dite à l'actif :
                # revenus fonciers, ou BIC pour la location meublée.
                "categorie": BIC if bien.get("regimeLocatif") == "bic" else FONCIERS,
                # Le régime CHOISI sur le bien (micro ou réel) prime.
                # Sans choix : le régime de droit (`_regime_du_bien`).
                "regime": regime,
                "libelle": f"Loyers - {description}",
                "montant_brut": annuel,
                "montant_net": "",
                "montant_imposable": "",
                "periodicite": "annuelle",
                "recurrent": True,
                **frais,
            }
        )
    return lignes


# Seuils des régimes de droit (revenus 2025, aide-mémoire DGFiP, brochure IR
# 2026) : micro-foncier (CGI art. 32), micro-BIC des services, celui d'une
# location meublée (CGI art. 50-0). Jumelles de `SEUIL_MICRO_FONCIER` et
# `SEUIL_MICRO_BIC_SERVICES` (`lib/bilan-revenus`).
SEUIL_MICRO_FONCIER = 15000
SEUIL_MICRO_BIC_SERVICES = 77700


def _regime_du_bien(
    bien: dict[str, Any], fonciers_du_foyer: float, meubles_du_foyer: float = 0.0
) -> str:
    """Le régime CHOISI sur le bien prime ; sans choix, le régime de droit : le
    micro-foncier jusqu'à 15 000 EUR de loyers fonciers bruts du FOYER (CGI art.
    32), le micro-BIC (50 %) jusqu'à
    77 700 EUR de loyers meublés du foyer, le réel au-dessus. Jumelle de
    `regimeDuBien` (`lib/bilan-revenus`)."""
    meuble = bien.get("regimeLocatif") == "bic"
    choix = bien.get("regimeFiscalLoyers")
    if choix == "micro":
        return "micro_bic" if meuble else "micro_foncier"
    if choix == "reel":
        return "reel"
    if meuble:
        return "reel" if meubles_du_foyer > SEUIL_MICRO_BIC_SERVICES else "micro_bic"
    return "reel" if fonciers_du_foyer > SEUIL_MICRO_FONCIER else "micro_foncier"


def _meubles_du_foyer(biens: list[Any]) -> float:
    """Les loyers meublés bruts du foyer, pour le seuil du micro-BIC. Jumelle
    de `meublesBrutsDuFoyer` (`lib/bilan-revenus`)."""
    return sum(
        max(loyer_annuel_du_bien(b), 0)
        for b in biens
        if isinstance(b, dict) and b.get("regimeLocatif") == "bic"
    )


def _regime_foncier_du_foyer(regime: Any, fonciers_du_foyer: float) -> str:
    """Le régime d'une ligne de revenus fonciers
    SAISIE (parts de SCPI, fiche d'avant), revu sur le foyer : au-dessus de
    15 000 EUR de loyers fonciers bruts du foyer, le réel ; en dessous, le
    micro-foncier, sauf un réel déjà porté par la ligne. Jumelle de
    `regimeFoncierDuFoyer` (`lib/bilan-revenus`)."""
    if fonciers_du_foyer > SEUIL_MICRO_FONCIER:
        return "reel"
    return "reel" if regime == "reel" else "micro_foncier"


def _fonciers_du_foyer(biens: list[Any], saisies: list[Any] = ()) -> float:
    """Les revenus fonciers bruts du foyer : les biens loués nus, et les
    lignes saisies en revenus fonciers (parts de SCPI). Une ligne qui `remplace` le loyer d'un bien en est la
    copie détachée : le bien compte déjà. Jumelle de `fonciersBrutsDuFoyer`
    (`lib/bilan-revenus`)."""
    loyers = sum(
        max(loyer_annuel_du_bien(b), 0)
        for b in biens
        if isinstance(b, dict) and b.get("regimeLocatif") != "bic"
    )
    return loyers + sum(
        max(depuis_saisie(l.get("montant_brut")) or depuis_saisie(l.get("montant_net")), 0)
        for l in saisies
        if isinstance(l, dict)
        and l.get("categorie") == FONCIERS
        and not l.get("remplace")
        and l.get("origine") in (None, "", "saisie")
    )


def _ligne_vide(detenteur: dict[str, Any]) -> bool:
    return not detenteur.get("ref") and not str(detenteur.get("nom") or "").strip() and not str(
        detenteur.get("part") or ""
    ).strip()


def sci_du_bien(bien: dict[str, Any], fiche: dict[str, Any]) -> dict[str, Any] | None:
    """La société qui porte un bien « Via une SCI », quand elle est choisie et
    existe encore dans la fiche ; sinon `None` : le bien se lit comme sa ligne.
    Jumelle de `sciDuBien` (`lib/patrimoine-par-detenteur`)."""
    if bien.get("modeDetention") != "sci" or not bien.get("sciDetentrice"):
        return None
    for societe in fiche.get("societes") or []:
        if (
            isinstance(societe, dict) and societe.get("id")
            and f"societe:{societe['id']}" == bien.get("sciDetentrice")
        ):
            return societe
    return None


def attribution_effective_du_bien(bien: dict[str, Any], fiche: dict[str, Any]) -> Any:
    """L'attribution qui porte un bien sans parts exploitables :
    celle de sa SCI choisie, sinon la sienne. Une SCI pas encore
    choisie ne fait pas « Non attribué » : le bien suit sa ligne. Une seule
    règle pour la ligne, les barres, les loyers et l'imprimé.
    Jumelle de `attributionEffectiveDuBien` (`lib/patrimoine-par-detenteur`)."""
    sci = sci_du_bien(bien, fiche)
    return sci.get("attribution") if sci is not None else bien.get("attribution")


def repartition_des_detenteurs(
    bien: dict[str, Any], membres: Sequence[str] = ()
) -> list[tuple[str, float]] | None:
    """La répartition des détenteurs d'un bien parmi les deux personnes du foyer, ou
    `None` quand elle n'est pas exploitable : moins de deux personnes distinctes, une
    part absente ou nulle, une somme qui n'est pas 100 %, un démembrement, une société.
    En communauté, le bien est commun, parts saisies ou non ;
    son loyer reste au foyer, comme ses barres.
    Jumelle de `repartitionExploitable` (`lib/bilan-revenus`), l'écran ne lui passant
    aucune répartition en communauté."""
    if bien.get("modeDetention") == "communaute":
        return None
    detenteurs = bien.get("detenteurs")
    if not isinstance(detenteurs, list):
        return None
    # La ligne posée vide par « Ajouter un détenteur » (ni
    # détenteur, ni nom, ni part) ne compte pas, comme à l'écran
    # (`lignesRemplies`, `lib/detenteurs-bien.ts`).
    detenteurs = [d for d in detenteurs if not (isinstance(d, dict) and _ligne_vide(d))]
    if len(detenteurs) < 2:
        return None
    cumul: dict[str, float] = {}
    for detenteur in detenteurs:
        if not isinstance(detenteur, dict) or detenteur.get("droit") or not detenteur.get("ref"):
            return None
        part = depuis_saisie(detenteur.get("part"))
        titulaire = titulaire_depuis_attribution(detenteur.get("ref"), membres)
        if part <= 0 or titulaire not in ("personne1", "personne2"):
            return None
        cumul[titulaire] = cumul.get(titulaire, 0.0) + part
    if abs(sum(cumul.values()) - 100) > 0.5 or len(cumul) < 2:
        return None
    return list(cumul.items())


# Les charges d'un bien ne se détaillent plus par
# nature. Ces clés d'avant restent stockées, lues seulement en reprise des
# charges déductibles. La taxe foncière n'en est pas : elle part sur la ligne
# « Taxes foncières » du foyer (`bilan_precaution.taxes_foncieres_annuelles`),
# la compter ici aussi la doublerait dans les charges annuelles du foyer.
CHARGES_DETAILLEES_D_AVANT = ("chargesCopropriete", "fraisGestion", "autresChargesBien")


def _charges_saisies_du_bien(bien: dict[str, Any]) -> float:
    """Les charges annuelles saisies sur un bien, quel que soit le régime : la
    saisie fait foi (même « 0 ») ; vide, le détail d'avant hors taxe foncière
    est repris. Résidence principale : aucune. Jumelle de
    `chargesSaisiesDuBien` (`lib/bilan-patrimoine`)."""
    if bien.get("type") == "Résidence principale":
        return 0.0
    if est_renseigne(bien.get("chargesDeductibles")):
        return depuis_saisie(bien.get("chargesDeductibles"))
    return sum(depuis_saisie(bien.get(cle)) for cle in CHARGES_DETAILLEES_D_AVANT)


def charges_deductibles_du_bien(bien: dict[str, Any]) -> float:
    """Les charges d'un bien loué au réel CHOISI, un seul montant
    annuel. Micro, régime non choisi ou résidence principale : zéro. Jumelle
    de `chargesAnnuellesDuBien` (`lib/bilan-patrimoine`) et de la reprise de
    `moderniserFiche` (`lib/fiche-ancienne`)."""
    if bien.get("regimeFiscalLoyers") != "reel":
        return 0.0
    return _charges_saisies_du_bien(bien)


def charges_retenues_du_bien(
    bien: dict[str, Any], biens: list[Any], saisies: list[Any] = ()
) -> float:
    """Les charges d'un bien loué que le calcul des revenus retient : au réel
    choisi, ET au réel de droit (régime non choisi, loyers du foyer
    au-dessus du seuil). Sinon l'imprimé dirait « - » pour un bien au
    « réel retenu » dont les frais comptent pourtant."""
    # Sans loyer, le calcul des revenus ne retient aucun frais, réel choisi ou non.
    if loyer_annuel_du_bien(bien) <= 0:
        return 0.0
    if bien.get("regimeFiscalLoyers") == "reel":
        return _charges_saisies_du_bien(bien)
    if bien.get("regimeFiscalLoyers"):
        return 0.0
    regime = _regime_du_bien(bien, _fonciers_du_foyer(biens, saisies), _meubles_du_foyer(biens))
    return _charges_saisies_du_bien(bien) if regime == "reel" else 0.0


def _frais_du_bien(bien: dict[str, Any], regime: str) -> dict[str, Any]:
    """Au réel, les charges déductibles du bien se déduisent (reprise
    du détail d'avant comprise) ; au réel de droit
    aussi (régime non choisi, foyer au-dessus du seuil)."""
    frais = _charges_saisies_du_bien(bien) if regime == "reel" else 0.0
    if frais > 0:
        return {"abattement": "frais_reels", "frais_reels": frais}
    return {"abattement": "auto"}


def lignes_du_bilan(
    fiche: dict[str, Any], membres: Sequence[str] = ()
) -> list[dict[str, Any]]:
    """TOUTES les lignes de revenu du foyer : les saisies, et les loyers
    remontés des biens que le conseiller n'a pas détachés.

    Une ligne saisie qui porte `remplace: "<source>"` ÉTEINT la dérivée
    correspondante : c'est le geste « détacher pour corriger » des fiches
    d'avant.

    L'étiquette s'ouvre vierge. Le
    `revenuAnnuel` de l'état civil des fiches d'avant ne se projette plus en
    ligne « Revenu annuel déclaré » ; seules les lignes saisies comptent.
    Jumelle de `lignesDuBilan` (`lib/bilan-revenus`)."""
    saisies = [l for l in (fiche.get("revenus") or []) if isinstance(l, dict)]
    remplacees = {l.get("remplace") for l in saisies if l.get("remplace")}
    toutes = lignes_derivees(fiche, membres)
    derivees = [l for l in toutes if l["source"] not in remplacees]
    # Le régime des lignes foncières saisies se lit sur le foyer. Une ligne d'avant qui remplace le loyer
    # d'un bien suit le régime de ce bien ; au réel, son net (déjà net de
    # charges) ne reprend pas l'abattement de 30 % du micro. Bien disparu : la
    # règle du foyer. Jumelle de `lignesDuBilan` (`lib/bilan-revenus`).
    regime_remplace = {l["source"]: l["regime"] for l in toutes if l["categorie"] == FONCIERS}
    fonciers = _fonciers_du_foyer(fiche.get("biensImmobiliers") or [], saisies)
    revues = [
        {**l, "regime": regime_remplace.get(l.get("remplace") or "")
         or _regime_foncier_du_foyer(l.get("regime"), fonciers)}
        if l.get("categorie") == FONCIERS and l.get("origine") in (None, "", "saisie")
        else l
        for l in saisies
    ]
    return [*revues, *derivees]


def doublons(lignes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les lignes saisies à la main qui font double emploi avec une ligne
    dérivée : même titulaire, même catégorie, montant à moins de 1 % près.
    On SIGNALE, on ne supprime pas : c'est peut-être deux revenus réels du
    même ordre, et personne d'autre que le conseiller ne peut trancher."""
    derivees = [l for l in lignes if l.get("origine") in ("patrimoine_pro", "bien_locatif")]
    signales: list[dict[str, Any]] = []
    for ligne in lignes:
        if ligne.get("origine") not in (None, "saisie"):
            continue
        # Le net saisi remplace le brut ; la détection lit l'un ou l'autre.
        montant = depuis_saisie(ligne.get("montant_brut")) or depuis_saisie(ligne.get("montant_net"))
        if montant <= 0:
            continue
        for derivee in derivees:
            reference = depuis_saisie(derivee.get("montant_brut"))
            if reference <= 0:
                continue
            if (
                ligne.get("titulaire") == derivee.get("titulaire")
                and ligne.get("categorie") == derivee.get("categorie")
                and abs(montant - reference) <= reference * 0.01
            ):
                signales.append(
                    {
                        "ligne_id": ligne.get("id"),
                        "source": derivee.get("source"),
                        "libelle": derivee.get("libelle"),
                        "montant": reference,
                    }
                )
                break
    return signales


# --- Totaux ---------------------------------------------------------------


def _vide() -> dict[str, float]:
    return {"brut": 0.0, "net": 0.0, "imposable": 0.0}


def _ajouter(cumul: dict[str, float], detail: dict[str, Any]) -> None:
    cumul["brut"] += detail["brut"]
    cumul["net"] += detail["net"]
    cumul["imposable"] += detail["imposable"]


def net_du_revenu(
    ligne: dict[str, Any], parametres: dict[str, Any], calcul: dict[str, Any]
) -> tuple[float, bool]:
    """(net avant impôt et avant abattement,
    estimé ?), la seule règle que lisent le total de Revenus, les « Revenus du
    foyer » et le bilan imprimé. Le net saisi fait foi. Un loyer
    remonté d'un bien : ses loyers BRUTS, au micro comme au réel (10 000 de
    loyers se lisent 10 000, pas 5 000 après charges). Les frais réels du
    bien, comme l'abattement du micro, ne jouent que sur l'imposable
    (`calcul["base_imposable"]`).

    Sinon : 0, marqué estimé. Le net qu'une
    ligne d'avant tirait de son seul brut (`net_estime`) ne compte plus nulle
    part : ni le total de Revenus, ni les « Revenus du foyer », ni le net
    récurrent (endettement, précaution, retraite), ni l'imprimé ; un
    tiret des deux côtés. Il comptait à l'écran (109 870 €) quand l'imprimé le
    remplaçait par un tiret (59 000 €). L'imposable estimé, lui, part encore du
    brut (`base_de_depart`). Jumelle de `netDuRevenu` (`lib/bilan-revenus`)."""
    if est_renseigne(ligne.get("montant_net")):
        return depuis_saisie(ligne.get("montant_net")), False
    if ligne.get("origine") == "bien_locatif":
        return depuis_saisie(ligne.get("montant_brut")), False
    return 0.0, True


def detail_ligne(
    ligne: dict[str, Any],
    parametres: dict[str, Any],
    calcul: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Une ligne, chiffrée : brut, net, imposable et son abattement.

    Le NET déclaré fait foi quand il est saisi ; sinon il vaut zéro, marqué
    estimé (`net_du_revenu`) : l'écran et
    l'imprimé en font un tiret. L'IMPOSABLE déclaré fait foi de la même façon ; sinon c'est la base
    calculée après abattement.

    `calcul` : l'abattement déjà borné sur le foyer (`abattements_du_foyer`),
    sinon celui de la ligne seule.
    """
    brut = depuis_saisie(ligne.get("montant_brut"))
    if calcul is None:
        calcul = abattement(ligne, parametres)
    net, estime = net_du_revenu(ligne, parametres, calcul)
    imposable_saisi = est_renseigne(ligne.get("montant_imposable"))
    if imposable_saisi:
        imposable = depuis_saisie(ligne.get("montant_imposable"))
    elif ligne.get("categorie") in CATEGORIES_NON_IMPOSABLES:
        # Pas un euro d'impôt sur le RSA, une allocation familiale ou une
        # bourse. Le montant saisi à la main l'emporte au-dessus : une bourse
        # imposable existe, et c'est au conseiller de le dire.
        imposable = 0.0
    else:
        imposable = calcul["base_imposable"]
    # Jamais négatif, saisi ou calculé (loyer saisi à
    # -37 147 sans régime, imposable saisi à la main négatif) : le total du foyer
    # et le détail ne descendent pas sous 0. Un déficit ne s'impute pas sur
    # les autres revenus, comme le déficit foncier (borné à 0). « + 0.0 » : -0.0
    # se lit 0. Jumelle de `detailLigne` (`lib/bilan-revenus`).
    imposable = max(imposable, 0.0) + 0.0
    return {
        "id": ligne.get("id") or str(uuid.uuid4()),
        "titulaire": ligne.get("titulaire") if ligne.get("titulaire") in TITULAIRES else "foyer",
        "categorie": ligne.get("categorie"),
        "regime": ligne.get("regime"),
        "libelle": ligne.get("libelle") or "",
        "origine": ligne.get("origine") or "saisie",
        "source": ligne.get("source"),
        "brut": brut,
        "net": net,
        "net_estime": estime,
        "imposable": imposable,
        "imposable_estime": not imposable_saisi,
        "abattement": calcul,
        # Les frais réels SAISIS (sur la ligne ou,
        # pour un loyer, les charges du bien), non bornés aux recettes : un
        # déficit foncier se lit (12 000 € de frais pour 10 000 € de loyers) ;
        # l'abattement, lui, s'arrête aux recettes. Nul hors frais réels.
        # Des frais négatifs saisis valent 0.
        "frais_reels": (
            max(depuis_saisie(ligne.get("frais_reels")), 0.0) if calcul["methode"] == "frais_reels" else None
        ),
        # `null` vaut récurrent, comme `?? true` à
        # l'écran ; seul un `false` écrit retire la ligne.
        "recurrent": ligne.get("recurrent") is not False
        and ligne.get("categorie") not in CATEGORIES_NON_RECURRENTES,
        # Un loyer meublé remonte en BIC : il reste un revenu locatif, retenu à
        # 70 % par la méthode bancaire.
        "locative": (
            ligne.get("categorie") in CATEGORIES_LOCATIVES
            or ligne.get("origine") == "bien_locatif"
        ),
        "part_variable": depuis_saisie(ligne.get("part_variable")),
    }


# Pas d'impôt estimé à 1 part dans la synthèse : ni
# l'écran ni le document ne le lisent, et un impôt recalculé risque d'être
# faux devant le client. L'impôt imprimé est celui saisi (`impotRevenu`).


def synthese(
    fiche: dict[str, Any],
    parametres: dict[str, Any] | None = None,
    membres: Sequence[str] = (),
) -> dict[str, Any]:
    """La synthèse des revenus du foyer : les lignes chiffrées, les totaux
    par catégorie et par titulaire, et ce que le reste du bilan vient y
    chercher (revenu net récurrent, revenus locatifs, part variable)."""
    parametres = parametres or parametres_bilan.defauts()
    brutes = lignes_du_bilan(fiche, membres)
    lignes = [
        detail_ligne(l, parametres, calcul)
        for l, calcul in zip(
            brutes,
            abattements_du_foyer(
                brutes, parametres,
                couple=str(fiche.get("situationMatrimoniale") or "").strip() in SITUATIONS_DEUX_PARTS,
            ),
            strict=True,
        )
    ]

    par_categorie: dict[str, dict[str, float]] = {}
    par_titulaire: dict[str, dict[str, float]] = {t: _vide() for t in TITULAIRES}
    foyer = _vide()
    net_recurrent = 0.0
    net_locatif = 0.0
    brut_locatif = 0.0
    for detail in lignes:
        categorie = detail["categorie"] or "autre"
        par_categorie.setdefault(categorie, _vide())
        _ajouter(par_categorie[categorie], detail)
        _ajouter(par_titulaire.setdefault(detail["titulaire"], _vide()), detail)
        _ajouter(foyer, detail)
        if detail["recurrent"]:
            net_recurrent += detail["net"]
            # Une ligne sans net saisi ne compte
            # nulle part, ses loyers bruts non plus (un loyer remonté d'un bien
            # n'est jamais estimé).
            if detail["locative"] and not detail["net_estime"]:
                net_locatif += detail["net"]
                # Le brut saisi, sinon le net.
                brut_locatif += detail["brut"] if detail["brut"] > 0 else detail["net"]
    return {
        "lignes": lignes,
        "par_categorie": par_categorie,
        "par_titulaire": par_titulaire,
        "foyer": foyer,
        # Ce que les autres blocs LISENT, nommé une fois ici :
        # - `net_recurrent` : la base de la capacité d'épargne et du
        #   taux d'endettement ;
        # - `net_locatif` : la part à pondérer dans le calcul bancaire ;
        # - `brut_locatif` : les loyers BRUTS, retenus à 70 % par la méthode
        #   bancaire ; le net affiché du foyer
        #   ne change pas ;
        # - `part_variable` : ce sur quoi on ne compte pas pour un
        #   engagement de long terme.
        "net_recurrent": net_recurrent,
        "net_locatif": net_locatif,
        "brut_locatif": brut_locatif,
        "part_variable": sum(d["part_variable"] for d in lignes),
        "doublons": doublons(lignes_du_bilan(fiche, membres)),
    }
