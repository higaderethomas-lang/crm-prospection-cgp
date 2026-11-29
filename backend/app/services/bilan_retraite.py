"""La RETRAITE du foyer (bloc 9.2).

Un gros sujet : c'est le plus vendeur pour un CGP
et le plus absent des outils concurrents en saisie structurée.

**CE QUE CE MODULE NE FAIT PAS, ET C'EST DÉLIBÉRÉ : il ne recalcule pas les
droits.** L'âge du taux plein, le nombre de trimestres requis et la valeur
du point dépendent de la loi, de la caisse et de l'année de naissance ; ils
bougent à chaque réforme. Les recalculer donnerait un chiffre faux le jour
où la loi change, dans un document remis au client. Ils se SAISISENT depuis
le relevé de carrière et l'estimation indicative globale, qui font foi, et
`source` dit d'où vient chaque estimation - c'est ce champ qui conditionne
le niveau de prudence du discours dans le rapport d'adéquation.

**CE QU'IL FAIT** : l'arithmétique de projection, celle qui ne dépend
d'aucune loi. Taux de remplacement, écart à combler, capital nécessaire pour
le combler, effort d'épargne mensuel pour y arriver. Toutes les hypothèses
(rendement, durée de restitution, revenu cible) sont dans
`parametres_bilan`, s'affichent, se modifient, et se reprennent en pied de
page des documents.
"""

import re
from collections.abc import Sequence
from datetime import date
from typing import Any

from app.services import bilan_precaution, bilan_revenus, parametres_bilan
from app.services.horloge import aujourdhui_paris
from app.services.montants import depuis_saisie, est_renseigne

# --- Le vocabulaire fermé -------------------------------------------------

REGIMES: tuple[tuple[str, str], ...] = (
    ("regime_general", "Régime général (CNAV)"),
    ("agirc_arrco", "Agirc-Arrco"),
    ("fonction_publique", "Fonction publique"),
    ("ssi", "Sécurité sociale des indépendants"),
    ("cnavpl_carmf", "CARMF (médecins)"),
    ("cnavpl_carpimko", "CARPIMKO (auxiliaires médicaux)"),
    ("cnavpl_cipav", "CIPAV"),
    ("cnavpl_cavec", "CAVEC (experts-comptables)"),
    ("cnavpl_autre", "Autre section CNAVPL"),
    ("msa", "MSA (agricole)"),
    ("regime_special", "Régime spécial"),
    ("etranger", "Régime étranger"),
)

TYPES_PRODUIT: tuple[tuple[str, str], ...] = (
    ("per_individuel", "PER individuel"),
    ("per_collectif", "PER d'entreprise collectif"),
    ("per_obligatoire", "PER obligatoire"),
    ("perp", "PERP (ancien)"),
    ("madelin", "Madelin (ancien)"),
    ("article_83", "Article 83"),
    ("perco", "PERCO"),
    ("prefon", "Préfon"),
    ("corem", "Corem"),
    ("av_fleche", "Assurance vie fléchée retraite"),
)

# Les compartiments d'un PER : c'est EUX qui décident de la fiscalité à la
# sortie, donc ils sont indispensables et pas décoratifs.
COMPARTIMENTS: tuple[tuple[str, str], ...] = (
    ("volontaires_deductibles", "Versements volontaires déduits"),
    ("volontaires_non_deductibles", "Versements volontaires non déduits"),
    ("epargne_salariale", "Épargne salariale"),
    ("obligatoires", "Versements obligatoires"),
)

MODES_GESTION: tuple[tuple[str, str], ...] = (
    ("libre", "Gestion libre"),
    ("pilotee", "Gestion pilotée"),
    ("horizon_retraite", "Gestion à horizon retraite"),
)

SORTIES: tuple[tuple[str, str], ...] = (
    ("capital", "Capital"),
    ("rente", "Rente"),
    ("mixte", "Mixte"),
)

# D'où vient une estimation de pension. Ce champ conditionne le niveau de
# prudence du discours : un chiffre du relevé officiel et une estimation de
# l'outil ne s'annoncent pas de la même façon.
SOURCES: tuple[tuple[str, str], ...] = (
    ("releve_officiel", "Relevé officiel (RIS, EIG)"),
    ("estimation_outil", "Estimation de l'outil"),
    ("saisie_cgp", "Estimation du conseiller"),
)

TITULAIRES = ("personne1", "personne2")


def definition_formulaire() -> dict[str, Any]:
    """Le vocabulaire servi au front."""
    return {
        "regimes": [{"code": c, "libelle": l} for c, l in REGIMES],
        "types_produit": [{"code": c, "libelle": l} for c, l in TYPES_PRODUIT],
        "compartiments": [{"code": c, "libelle": l} for c, l in COMPARTIMENTS],
        "modes_gestion": [{"code": c, "libelle": l} for c, l in MODES_GESTION],
        "sorties": [{"code": c, "libelle": l} for c, l in SORTIES],
        "sources": [{"code": c, "libelle": l} for c, l in SOURCES],
    }


# --- L'arithmétique de projection -----------------------------------------
#
# Deux formules, toutes deux standard et vérifiables à la main :
#
#   capital nécessaire pour servir une rente R pendant n années, le capital
#   restant placé à r :        C = R x (1 - (1+r)^-n) / r
#
#   versement mensuel V pour constituer C en m mois à un taux mensuel i :
#                              V = C x i / ((1+i)^m - 1)


def capital_pour_une_rente(rente_annuelle: float, annees: int, rendement_pct: float) -> float:
    """Le capital à détenir au départ pour servir cette rente pendant
    `annees`, capital consommé, le solde restant placé.

    Rendement nul : c'est la simple multiplication, et la formule générale
    y diviserait par zéro."""
    if rente_annuelle <= 0 or annees <= 0:
        return 0.0
    taux = rendement_pct / 100.0
    if taux == 0:
        return rente_annuelle * annees
    return rente_annuelle * (1 - (1 + taux) ** -annees) / taux


def effort_mensuel_pour_un_capital(
    capital: float, annees: int, rendement_pct: float
) -> float:
    """Le versement mensuel qui constitue ce capital en `annees`, à
    rendement constant."""
    if capital <= 0 or annees <= 0:
        return 0.0
    mois = annees * 12
    taux_mensuel = rendement_pct / 100.0 / 12
    if taux_mensuel == 0:
        return capital / mois
    return capital * taux_mensuel / ((1 + taux_mensuel) ** mois - 1)


def capital_futur(present: float, versement_mensuel: float, annees: int,
                  rendement_pct: float) -> float:
    """Ce que l'épargne DÉJÀ constituée et les versements en cours vaudront
    au départ. Sans lui, l'effort à fournir serait surestimé de tout ce qui
    est déjà là, et le conseiller passerait pour un vendeur."""
    if annees <= 0:
        return present
    mois = annees * 12
    taux_mensuel = rendement_pct / 100.0 / 12
    if taux_mensuel == 0:
        return present + versement_mensuel * mois
    acquis = present * (1 + taux_mensuel) ** mois
    verses = versement_mensuel * ((1 + taux_mensuel) ** mois - 1) / taux_mensuel
    return acquis + verses


# --- Ce que la fiche porte ------------------------------------------------


def _pensions_du_titulaire(fiche: dict[str, Any], titulaire: str) -> dict[str, Any]:
    lignes = [
        p for p in (fiche.get("retraitePensions") or [])
        if isinstance(p, dict) and p.get("titulaire") == titulaire
    ]
    brut = sum(depuis_saisie(p.get("montant_brut_annuel")) for p in lignes)
    net = sum(
        depuis_saisie(p.get("montant_net_annuel"))
        if est_renseigne(p.get("montant_net_annuel"))
        else depuis_saisie(p.get("montant_brut_annuel"))
        for p in lignes
    )
    sources = {p.get("source") for p in lignes if p.get("source")}
    return {
        "lignes": lignes,
        "brut_annuel": brut,
        "net_annuel": net,
        # La source la MOINS sûre commande le discours : une pension
        # composée d'un relevé officiel et d'une estimation du conseiller
        # ne s'annonce pas comme un relevé.
        "source": (
            "saisie_cgp" if "saisie_cgp" in sources
            else "estimation_outil" if "estimation_outil" in sources
            else "releve_officiel" if sources else None
        ),
    }


# L'attribution d'un placement à un enfant, comme `rapports/bilan`.
PREFIXE_ENFANT = "enfant:"


def epargne_retraite(
    fiche: dict[str, Any], membres: Sequence[str] = ()
) -> list[dict[str, Any]]:
    """L'épargne retraite du foyer, LA DÉFINITION DE L'ÉCRAN : les lignes du bloc « Épargne retraite » du
    Patrimoine personnel (`placementsFinanciers`, `bloc_du_placement`), chacune
    rendue à son titulaire (`personne1`, `personne2` ou `foyer`) et à ses
    versements programmés (`versementMensuel`, €/mois). L'imprimé disait « - »
    pour un PER saisi, parce qu'il ne lisait que `retraiteProduits`, l'ancienne
    liste du bloc 9.2 qu'aucun écran ne montre plus : elle reste stockée, elle
    n'entre plus dans l'épargne retraite. Le PER d'un enfant (`enfant:<id>`)
    n'est pas celui des parents : il n'y entre pas. Jumelle de
    `epargneRetraite` (`lib/bilan-retraite`)."""
    return [
        {
            "libelle": p.get("libelle") or p.get("type") or "",
            "titulaire": bilan_revenus.titulaire_depuis_attribution(p.get("attribution"), membres),
            "encours": p.get("encours"),
            "versement_mensuel": p.get("versementMensuel"),
            # « Non » efface le montant à l'écran (`BlocPlacements`) : une
            # réponse, qui s'imprime 0 ; ni l'un ni l'autre, rien de saisi.
            "versement_renseigne": est_renseigne(p.get("versementMensuel"))
            or p.get("versementsReguliers") == "non",
        }
        for p in (fiche.get("placementsFinanciers") or [])
        if isinstance(p, dict) and bilan_precaution.bloc_du_placement(p) == "retraite"
        and not str(p.get("attribution") or "").startswith(PREFIXE_ENFANT)
    ]


def produits_du_titulaire(
    fiche: dict[str, Any], titulaire: str, membres: Sequence[str] = ()
) -> list[dict[str, Any]]:
    """Ce que le titulaire détient seul, et ce que le foyer détient en commun."""
    return [
        p for p in epargne_retraite(fiche, membres)
        if p["titulaire"] in (titulaire, "foyer")
    ]


def age_depuis(saisie: Any, aujourdhui: date) -> int | None:
    """L'âge atteint à `aujourdhui`, d'après la date de naissance de l'état
    civil (JJ/MM/AAAA ou AAAA-MM-JJ). Même règle que `lib/age.ts` : une date
    illisible n'a pas d'âge plutôt qu'un âge faux. Une année seule donne l'âge
    atteint dans l'année."""
    valeur = str(saisie or "").strip()
    if not valeur:
        return None
    if re.fullmatch(r"\d{4}", valeur):
        age = aujourdhui.year - int(valeur)
        return age if 0 <= age <= 120 else None
    correspondance = (
        re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", valeur)
        # « 1986-5-12 » se lit aussi, comme dans `lib/age.ts`.
        or re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", valeur)
    )
    if not correspondance:
        return None
    a, b, c = (int(x) for x in correspondance.groups())
    jour, mois, annee = (a, b, c) if "/" in valeur else (c, b, a)
    try:
        naissance = date(annee, mois, jour)
    except ValueError:
        return None
    age = aujourdhui.year - naissance.year - (
        (aujourdhui.month, aujourdhui.day) < (naissance.month, naissance.day)
    )
    return age if 0 <= age <= 120 else None


def _droits_avec_etat_civil(
    droits: dict[str, Any], personne: Any, aujourdhui: date,
) -> dict[str, Any]:
    """Les droits retraite complétés par l'état civil (l'âge de départ
    envisagé sert l'approche retraite et le PER). La section retraite, plus précise, prime : l'état civil ne
    comble que ce qu'elle laisse vide. Rien n'est inventé : sans date de
    naissance lisible, l'âge actuel reste inconnu."""
    personne = personne if isinstance(personne, dict) else {}
    complets = dict(droits)
    if not est_renseigne(complets.get("age_depart_souhaite")) and est_renseigne(
        personne.get("ageDepartRetraite")
    ):
        complets["age_depart_souhaite"] = str(personne["ageDepartRetraite"])
    if not est_renseigne(complets.get("age_actuel")):
        age = age_depuis(personne.get("dateNaissance"), aujourdhui)
        if age is not None:
            complets["age_actuel"] = str(age)
    return complets


def synthese(
    fiche: dict[str, Any],
    revenus: dict[str, Any] | None = None,
    parametres: dict[str, Any] | None = None,
    aujourdhui: date | None = None,
    membres: Sequence[str] = (),
) -> dict[str, Any]:
    """Le bloc retraite du foyer : par titulaire et consolidé. `membres` :
    l'ordre du foyer, porteur en tête, qui résout les attributions
    `personne:<uuid>` (`bilan_revenus.titulaire_depuis_attribution`).

    LE GRAPHIQUE QUE LE CONSEILLER MONTRE AU CLIENT tient dans trois
    chiffres : ce qu'il gagne aujourd'hui, ce qu'il touchera, et l'écart.
    Le reste (capital à constituer, effort mensuel) en découle.
    """
    parametres = parametres or parametres_bilan.defauts()
    hypotheses = parametres["retraite"]
    revenu_actuel = float((revenus or {}).get("net_recurrent") or 0.0)
    aujourdhui = aujourdhui or aujourdhui_paris()

    par_titulaire: dict[str, dict[str, Any]] = {}
    pensions_foyer = 0.0
    # Chaque support compte UNE fois au foyer, même commun : il figure chez
    # les deux titulaires de la vue par personne.
    epargne = epargne_retraite(fiche, membres)
    encours_foyer = sum(depuis_saisie(p["encours"]) for p in epargne)
    versements_foyer = sum(depuis_saisie(p["versement_mensuel"]) for p in epargne)
    for titulaire in TITULAIRES:
        droits = next(
            (d for d in (fiche.get("retraiteDroits") or [])
             if isinstance(d, dict) and d.get("titulaire") == titulaire),
            {},
        )
        droits = _droits_avec_etat_civil(droits, fiche.get(titulaire), aujourdhui)
        pensions = _pensions_du_titulaire(fiche, titulaire)
        produits = produits_du_titulaire(fiche, titulaire, membres)
        encours = sum(depuis_saisie(p.get("encours")) for p in produits)
        versements = sum(
            depuis_saisie(p.get("versement_mensuel")) for p in produits
        )
        annees = _annees_avant_depart(droits, hypotheses)
        par_titulaire[titulaire] = {
            "droits": droits,
            "trimestres_acquis": depuis_saisie(droits.get("trimestres_acquis")),
            "trimestres_requis": depuis_saisie(droits.get("trimestres_requis")),
            "age_depart_souhaite": depuis_saisie(droits.get("age_depart_souhaite"))
            or hypotheses["age_depart_par_defaut"],
            "annees_avant_depart": annees,
            "pensions": pensions,
            "produits": produits,
            "encours_retraite": encours,
            "versement_mensuel": versements,
        }
        pensions_foyer += pensions["net_annuel"]

    # --- L'analyse du besoin, au niveau du FOYER ---
    #
    # C'est le foyer qui vit, pas chacun de son côté : le revenu cible et
    # l'écart se raisonnent ensemble. Le détail par titulaire reste servi
    # pour la vue par personne.
    mode_cible = fiche.get("retraiteCibleMode") or "taux"
    if mode_cible == "montant" and est_renseigne(fiche.get("retraiteCibleMontant")):
        revenu_cible = depuis_saisie(fiche.get("retraiteCibleMontant"))
    else:
        taux_cible = (
            depuis_saisie(fiche.get("retraiteCibleTauxPct"))
            or float(hypotheses["taux_remplacement_cible_pct"])
        )
        revenu_cible = revenu_actuel * taux_cible / 100.0

    # Les revenus qui CONTINUENT à la retraite : fonciers, rentes,
    # dividendes de la holding. Les oublier surestimerait l'écart, et le
    # conseiller vendrait un besoin qui n'existe pas.
    complementaires = depuis_saisie(fiche.get("retraiteRevenusComplementaires"))
    ressources = pensions_foyer + complementaires
    ecart = max(revenu_cible - ressources, 0.0)

    annees_restantes = min(
        (par_titulaire[t]["annees_avant_depart"] for t in TITULAIRES
         if par_titulaire[t]["annees_avant_depart"] is not None),
        default=None,
    )
    duree_restitution = int(hypotheses["duree_restitution_annees"])
    capital_necessaire = capital_pour_une_rente(
        ecart, duree_restitution, float(hypotheses["rendement_restitution_pct"])
    )
    # Ce qui est DÉJÀ là ne se redemande pas au client.
    deja_constitue = (
        capital_futur(encours_foyer, versements_foyer, annees_restantes,
                      float(hypotheses["rendement_annuel_pct"]))
        if annees_restantes is not None else encours_foyer
    )
    capital_a_constituer = max(capital_necessaire - deja_constitue, 0.0)
    effort = (
        effort_mensuel_pour_un_capital(
            capital_a_constituer, annees_restantes,
            float(hypotheses["rendement_annuel_pct"]),
        )
        if annees_restantes else None
    )

    return {
        "par_titulaire": par_titulaire,
        "revenu_actuel": revenu_actuel,
        "revenu_cible": revenu_cible,
        "cible_mode": mode_cible,
        "pensions_estimees": pensions_foyer,
        "revenus_complementaires": complementaires,
        "ressources_retraite": ressources,
        "taux_remplacement_pct": (
            ressources / revenu_actuel * 100.0 if revenu_actuel > 0 else None
        ),
        "ecart_annuel": ecart,
        "annees_avant_depart": annees_restantes,
        "duree_restitution_annees": duree_restitution,
        "capital_necessaire": capital_necessaire,
        "capital_deja_constitue": deja_constitue,
        "capital_a_constituer": capital_a_constituer,
        "effort_epargne_mensuel": effort,
        "encours_retraite": encours_foyer,
        "versement_mensuel_actuel": versements_foyer,
        "versements_renseignes": any(p["versement_renseigne"] for p in epargne),
        # Les hypothèses VOYAGENT avec le résultat : elles s'affichent à
        # l'écran et se reprennent en pied de page des documents.
        "hypotheses": parametres_bilan.hypotheses_de_rendu(parametres),
    }


def _annees_avant_depart(droits: dict[str, Any], hypotheses: dict[str, Any]) -> int | None:
    """Le nombre d'années avant le départ souhaité, d'après l'âge actuel.

    Nul quand l'âge n'est pas connu : sans lui, tout effort d'épargne
    calculé serait une invention."""
    age = depuis_saisie(droits.get("age_actuel"))
    if age <= 0:
        return None
    depart = (
        depuis_saisie(droits.get("age_depart_souhaite"))
        or float(hypotheses["age_depart_par_defaut"])
    )
    return max(int(depart - age), 0)


def plafond_per_disponible(produits: list[dict[str, Any]]) -> dict[str, float]:
    """Le plafond de déductibilité restant, reports des trois années
    antérieures compris. Saisi depuis l'avis d'imposition, jamais calculé :
    il dépend de revenus que le bilan ne porte pas tous."""
    plafond = sum(depuis_saisie(p.get("plafond_disponible")) for p in produits)
    utilise = sum(depuis_saisie(p.get("deductibilite_utilisee")) for p in produits)
    reports = sum(depuis_saisie(p.get("reports_anterieurs")) for p in produits)
    return {
        "plafond": plafond,
        "reports": reports,
        "utilise": utilise,
        "disponible": max(plafond + reports - utilise, 0.0),
    }
