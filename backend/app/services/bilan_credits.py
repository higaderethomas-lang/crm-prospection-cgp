"""Les CRÉDITS du foyer, et ce qu'on en déduit.

Un capital restant dû approximatif et une mensualité ne suffisent pas :
de quoi afficher une ligne, pas de quoi
produire un bilan crédible, calculer un endettement, ni raisonner sur un
rachat ou une renégociation.

**LE CGP SAISIT CE QU'IL A, L'OUTIL CALCULE LE RESTE.** C'est la règle du
bloc et elle décide de tout ce fichier : avec capital initial, taux, date de
début et durée, la mensualité et le capital restant dû se DÉDUISENT. On ne
les redemande pas. Le conseiller peut malgré tout les forcer, et l'outil dit
alors que la valeur est forcée plutôt que de faire semblant de l'avoir
calculée.

**RIEN N'EST BLOQUANT.** Un crédit saisi avec trois champs (type, capital
restant dû, mensualité) est un crédit valide, simplement incomplet : il
compte dans le passif et dans l'endettement, et l'écran dit ce qui manque
pour aller plus loin. C'est le cas de reprise le plus fréquent, et le
refuser viderait le bloc.
"""

import calendar
import re
from datetime import date
from typing import Any

from app.services import parametres_bilan
from app.services.horloge import aujourdhui_paris
from app.services.montants import depuis_saisie, est_renseigne

# --- Le vocabulaire fermé -------------------------------------------------

TYPES_CREDIT: tuple[tuple[str, str], ...] = (
    ("immo_rp", "Immobilier - résidence principale"),
    ("immo_rs", "Immobilier - résidence secondaire"),
    ("immo_locatif", "Immobilier locatif"),
    ("consommation", "Crédit à la consommation"),
    ("auto", "Crédit auto"),
    ("travaux", "Prêt travaux"),
    # Un prêt étudiant se saisit comme un
    # crédit, pour un enfant à charge. Le débiteur reste personne1/personne2
    # (un mineur n'est pas juridiquement titulaire d'un prêt) : seul le type
    # change, pas le titulaire.
    ("pret_etudiant", "Prêt étudiant"),
    ("professionnel", "Prêt professionnel"),
    ("in_fine", "Prêt in fine"),
    ("relais", "Prêt relais"),
    ("autre", "Autre"),
)

# Les types qui EXIGENT un bien financé : un crédit immobilier sans bien
# rattaché laisse un passif en face de rien, et l'actif net ment.
TYPES_IMMOBILIERS = ("immo_rp", "immo_rs", "immo_locatif", "relais")

# Les types qui disent d'eux-mêmes qu'un crédit n'est pas immobilier, même
# rattaché à un bien : des travaux sur la maison restent des travaux.
TYPES_NON_IMMOBILIERS = ("consommation", "auto", "travaux", "pret_etudiant", "professionnel")

NATURES: tuple[tuple[str, str], ...] = (
    ("amortissable", "Amortissable"),
    ("in_fine", "In fine"),
    ("relais", "Prêt relais"),
    ("ptz", "PTZ"),
    ("differe_partiel", "Différé partiel"),
    ("differe_total", "Différé total"),
    # Le « Type de prêt » de la fenêtre propose
    # Amortissable, PTZ, In fine, Autre. « Autre » ne se calcule pas.
    ("autre", "Autre"),
)

TYPES_TAUX: tuple[tuple[str, str], ...] = (
    ("fixe", "Fixe"),
    ("variable", "Variable"),
    ("variable_cape", "Variable capé"),
)

PERIODICITES: tuple[tuple[str, str, int], ...] = (
    ("mensuelle", "Mensuelle", 12),
    ("trimestrielle", "Trimestrielle", 4),
    ("annuelle", "Annuelle", 1),
)

GARANTIES: tuple[tuple[str, str], ...] = (
    ("hypotheque", "Hypothèque"),
    ("ppd", "Privilège de prêteur de deniers"),
    ("caution", "Caution (organisme)"),
    ("nantissement", "Nantissement"),
    ("aucune", "Aucune"),
)

GARANTIES_ASSURANCE: tuple[tuple[str, str], ...] = (
    ("deces", "Décès"),
    ("ptia", "PTIA"),
    ("itt", "ITT"),
    ("ipt", "IPT"),
    ("perte_emploi", "Perte d'emploi"),
)

TITULAIRES: tuple[tuple[str, str], ...] = (
    ("personne1", "Monsieur"),
    ("personne2", "Madame"),
    # « Commun », le mot des actifs ; la clé stockée reste `foyer`.
    ("foyer", "Commun"),
    ("indivision", "Indivision"),
)

ECHEANCES_PAR_AN = dict((code, n) for code, _, n in PERIODICITES)

# Le préfixe qui désigne un bien de la fiche dans `credit.bien_id` (même
# convention que `rapports/donnees_bilan.PREFIXE_BIEN` et le front).
_PREFIXE_BIEN = "bien:"

# Le libellé d'un crédit immobilier se génère
# selon le bien, il ne se saisit plus. Le type du BIEN décide (il peut
# changer après la création du crédit), le type du crédit à défaut ; un
# relais reste un relais. Jumelle de `lib/bilan-credits.libelleDuCredit`.
_PRET_PAR_TYPE_DE_BIEN = {
    "Résidence principale": "Prêt résidence principale",
    "Résidence secondaire": "Prêt résidence secondaire",
    "Investissement locatif": "Prêt investissement locatif",
    "SCPI": "Prêt investissement locatif",
}
_PRET_PAR_TYPE_DE_CREDIT = {
    "immo_rp": "Prêt résidence principale",
    "immo_rs": "Prêt résidence secondaire",
    "immo_locatif": "Prêt investissement locatif",
    "relais": "Prêt relais",
}


def est_credit_immobilier(credit: dict[str, Any]) -> bool:
    """D'un type immobilier, ou rattaché à un bien sans type qui dise le
    contraire (sinon un crédit travaux rattaché à la maison deviendrait
    « Prêt résidence principale · Maison » et perdrait son libellé libre).
    Jumelle de `lib/bilan-credits.estCreditImmobilier`."""
    if credit.get("type") in TYPES_IMMOBILIERS:
        return True
    return bool(credit.get("bien_id")) and credit.get("type") not in TYPES_NON_IMMOBILIERS


def _bien_du_credit(credit: dict[str, Any], biens: list[Any]) -> dict[str, Any] | None:
    rang = str(credit.get("bien_id") or "").removeprefix(_PREFIXE_BIEN)
    if not str(credit.get("bien_id") or "").startswith(_PREFIXE_BIEN) or not rang.isdigit():
        return None
    bien = biens[int(rang)] if int(rang) < len(biens) else None
    return bien if isinstance(bien, dict) else None


def libelle_du_credit(credit: dict[str, Any], biens: list[Any]) -> str:
    """Le nom d'un crédit, partout où il s'affiche ou s'imprime : généré pour
    l'immobilier (« Prêt résidence principale · Maison »), le libellé libre
    sinon, à défaut le libellé de son type, à défaut « Crédit ». Le libellé
    stocké d'un crédit immobilier reste en base, il n'est plus lu. Un PTZ
    s'appelle « PTZ · nom du bien », pour le distinguer du prêt principal du
    même bien."""
    if not est_credit_immobilier(credit):
        return (
            str(credit.get("libelle") or "").strip()
            or dict(TYPES_CREDIT).get(str(credit.get("type") or ""))
            or "Crédit"
        )
    bien = _bien_du_credit(credit, biens) or {}
    if credit.get("type") == "relais":
        pret = "Prêt relais"
    elif credit.get("nature") == "ptz":
        pret = "PTZ"
    else:
        pret = (
            _PRET_PAR_TYPE_DE_BIEN.get(str(bien.get("type") or ""))
            or _PRET_PAR_TYPE_DE_CREDIT.get(str(credit.get("type") or ""))
            or "Prêt immobilier"
        )
    nom = str(bien.get("description") or "").strip()
    return f"{pret} · {nom}" if nom else pret


# La nature qui départage deux prêts du même bien (« (PTZ) »).
_NATURE_EN_SUFFIXE = {
    "in_fine": "in fine", "ptz": "PTZ", "relais": "relais",
    "differe_partiel": "différé partiel", "differe_total": "différé total",
}


def libelles_des_credits(credits: list[dict[str, Any]], biens: list[Any]) -> list[str]:
    """Le nom de chaque crédit, dans l'ordre de la liste. Deux crédits
    immobiliers au même libellé généré (prêt principal et PTZ d'un même bien,
    deux tranches, ou deux biens de même type et de même nom) portaient
    le même libellé : la nature les départage (« (PTZ) »), à défaut un
    numéro dans l'ordre de la liste (« (2) »). Un libellé libre ne change
    jamais : c'est le CGP qui l'a écrit. Jumelle de
    `lib/bilan-credits.libellesDesCredits`."""
    immobiliers = [est_credit_immobilier(c) for c in credits]

    def doublon(noms: list[str], rang: int) -> bool:
        return immobiliers[rang] and sum(
            1 for k, nom in enumerate(noms) if immobiliers[k] and nom == noms[rang]
        ) > 1

    noms = [libelle_du_credit(c, biens) for c in credits]
    par_nature = []
    for rang, nom in enumerate(noms):
        suffixe = _NATURE_EN_SUFFIXE.get(str(credits[rang].get("nature") or ""))
        # « Prêt relais · X » ne prend pas « (relais) » : le nom le dit déjà.
        utile = suffixe and suffixe.lower() not in nom.lower()
        par_nature.append(f"{nom} ({suffixe})" if utile and doublon(noms, rang) else nom)
    vus: dict[str, int] = {}
    resultat = []
    for rang, nom in enumerate(par_nature):
        if not doublon(par_nature, rang):
            resultat.append(nom)
            continue
        vus[nom] = vus.get(nom, 0) + 1
        resultat.append(f"{nom} ({vus[nom]})")
    return resultat


def definition_formulaire() -> dict[str, Any]:
    """Le vocabulaire servi au front."""
    return {
        "types": [{"code": c, "libelle": l, "immobilier": c in TYPES_IMMOBILIERS}
                  for c, l in TYPES_CREDIT],
        "natures": [{"code": c, "libelle": l} for c, l in NATURES],
        "types_taux": [{"code": c, "libelle": l} for c, l in TYPES_TAUX],
        "periodicites": [{"code": c, "libelle": l, "echeances_par_an": n}
                         for c, l, n in PERIODICITES],
        "garanties": [{"code": c, "libelle": l} for c, l in GARANTIES],
        "garanties_assurance": [{"code": c, "libelle": l} for c, l in GARANTIES_ASSURANCE],
        "titulaires": [{"code": c, "libelle": l} for c, l in TITULAIRES],
    }


# --- Les calculs d'amortissement ------------------------------------------
#
# Formules standard, vérifiables à la main :
#   annuité constante   M = K x i / (1 - (1+i)^-n)
#   service d'intérêts  M = K x i                     (in fine, différé)
#   capital restant dû  CRD(p) = K x ((1+i)^n - (1+i)^p) / ((1+i)^n - 1)
# où `i` est le taux de PÉRIODE (taux nominal annuel / nombre d'échéances par
# an) et `n` le nombre d'échéances.


def taux_de_periode(taux_annuel_pct: float, periodicite: str) -> float:
    return taux_annuel_pct / 100.0 / ECHEANCES_PAR_AN.get(periodicite, 12)


def mensualite_amortissable(capital: float, taux_periode: float, echeances: int) -> float:
    """L'échéance d'un prêt amortissable à annuité constante.

    Taux nul : le capital se rembourse en parts égales. Le cas existe (prêt
    à taux zéro, prêt familial) et la formule générale y divise par zéro."""
    if capital <= 0 or echeances <= 0:
        return 0.0
    if taux_periode == 0:
        return capital / echeances
    return capital * taux_periode / (1 - (1 + taux_periode) ** -echeances)


def capital_restant_du(
    capital: float, taux_periode: float, echeances: int, payees: int
) -> float:
    """Le capital restant dû après `payees` échéances d'un amortissable."""
    if capital <= 0 or echeances <= 0:
        return max(capital, 0.0)
    payees = max(0, min(payees, echeances))
    if taux_periode == 0:
        return capital * (1 - payees / echeances)
    facteur_n = (1 + taux_periode) ** echeances
    facteur_p = (1 + taux_periode) ** payees
    return capital * (facteur_n - facteur_p) / (facteur_n - 1)


def _mois_ecoules(debut: str | None, au: date) -> int | None:
    """Le nombre de mois pleins entre la date de déblocage et `au`."""
    if not debut:
        return None
    try:
        depart = date.fromisoformat(debut[:10])
    except ValueError:
        return None
    mois = (au.year - depart.year) * 12 + (au.month - depart.month)
    if au.day < depart.day:
        mois -= 1
    return max(mois, 0)


def _echeances_ecoulees(credit: dict[str, Any], au: date) -> int | None:
    mois = _mois_ecoules(credit.get("date_deblocage"), au)
    if mois is None:
        return None
    par_an = ECHEANCES_PAR_AN.get(credit.get("periodicite") or "mensuelle", 12)
    return int(mois * par_an / 12)


def _date_iso(valeur: Any) -> date | None:
    try:
        return date.fromisoformat(str(valeur or "")[:10])
    except ValueError:
        return None


# --- Le capital saisi vieillit depuis sa date -------------------------------
#
# Le capital restant dû saisi est celui du relevé, à la date du relevé : lu
# il y a un an, il gonflerait le passif de tout le capital remboursé depuis,
# et l'alerte d'écart comparerait ce chiffre ancien au calcul du jour.
# Convention : les échéances tombent au jour anniversaire de la date du
# relevé, au taux proportionnel.


def _mois_entre(debut: date, fin: date) -> int:
    """Mois ENTIERS écoulés de `debut` à `fin`. Le jour anniversaire d'un 31
    tombe le dernier jour d'un mois plus court : du 31/12 au 30/09, neuf
    mois, pas huit."""
    mois = (fin.year - debut.year) * 12 + (fin.month - debut.month)
    dernier_jour = calendar.monthrange(fin.year, fin.month)[1]
    if fin.day < debut.day and fin.day != dernier_jour:
        mois -= 1
    return mois


def _echeances_entre(debut: date, fin: date, par_an: int) -> int:
    """Échéances tombées APRÈS `debut` et jusqu'à `fin` inclus."""
    if fin <= debut:
        return 0
    return _mois_entre(debut, fin) // (12 // par_an)


def _plus_mois(jour: date, mois: int) -> date:
    """`jour` décalé de `mois` mois, borné au dernier jour du mois atteint."""
    rang = jour.month - 1 + mois
    annee, numero = jour.year + rang // 12, rang % 12 + 1
    return date(annee, numero, min(jour.day, calendar.monthrange(annee, numero)[1]))


def _derouler(capital: float, taux_periode: float, echeance: float, nombre: int) -> float:
    """Le capital après `nombre` échéances. Une échéance qui ne couvre pas
    l'intérêt ne fait ni baisser le capital ni le faire monter : la fiche ne
    dit rien d'un amortissement négatif."""
    for _ in range(nombre):
        if capital <= 0.005:
            break
        amorti = echeance - capital * taux_periode
        if amorti <= 0:
            continue
        capital = max(0.0, capital - amorti)
    return capital


_JOUR_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _jour_strict(valeur: Any) -> date | None:
    """Une date AAAA-MM-JJ, comme `jourValide` à l'écran : `fromisoformat`
    lit aussi « 20200315 », que l'écran refuse."""
    texte = str(valeur or "")
    return _date_iso(texte) if _JOUR_ISO.match(texte) else None


def _capital_debut_et_duree_saisis(credit: dict[str, Any]) -> bool:
    """Capital emprunté, date de début et durée (non nulle) SAISIS. Jumelle
    de `capitalDebutEtDureeSaisis` (`lib/bilan-credits`)."""
    return all(est_renseigne(credit.get(champ)) for champ in (
        "capital_initial", "date_deblocage", "duree_mois",
    )) and int(depuis_saisie(credit.get("duree_mois"))) > 0


def _taux_saisi(credit: dict[str, Any]) -> bool:
    """Un taux SAISI qui se lit et n'est pas négatif ; « 0 » en est un (PTZ),
    « Euribor+1 » non."""
    taux = _nombre_saisi(credit.get("taux_nominal_pct"))
    return taux is not None and taux >= 0


def mensualite_et_crd_calculables(credit: dict[str, Any]) -> bool:
    """La mensualité et le capital restant dû ne se calculent que quand le
    taux, la durée (non nulle), le capital emprunté ET la date de début sont
    tous SAISIS. Rien ne se déduit d'autre chose : pas de taux tiré d'une
    mensualité, pas de capital emprunté compté dû sans ces quatre données.
    Un type de prêt « Autre » ne se calcule pas : sa forme n'est pas connue.
    Mensualité et
    capital restant dû restent saisissables à la main. Jumelle de
    `mensualiteEtCrdCalculables` (`lib/bilan-credits`)."""
    if (credit.get("nature") or "") == "autre":
        return False
    return _capital_debut_et_duree_saisis(credit) and _taux_saisi(credit)


def detail_credit(
    credit: dict[str, Any], au: date, parametres: dict[str, Any]
) -> dict[str, Any]:
    """Un crédit, et ce qui se calcule de ses SAISIES.

    Ce que la fonction rend et que l'écran affiche : la mensualité (calculée
    ou forcée, et elle DIT laquelle), le capital restant dû à la date de
    valorisation, la durée restante, la date de fin, le coût total, et les
    champs qui manquent pour aller plus loin. Un champ vide reste vide,
    aucune valeur ne s'y déduit.
    """
    saisi = credit
    capital = depuis_saisie(credit.get("capital_initial"))
    taux_annuel = depuis_saisie(credit.get("taux_nominal_pct"))
    duree = int(depuis_saisie(credit.get("duree_mois")))
    periodicite = credit.get("periodicite") or "mensuelle"
    par_an = ECHEANCES_PAR_AN.get(periodicite, 12)
    echeances = int(duree * par_an / 12)
    taux = taux_de_periode(taux_annuel, periodicite)
    nature = credit.get("nature") or "amortissable"
    differe_mois = int(depuis_saisie(credit.get("differe_mois")))

    # Un prêt relais ne sert que ses intérêts, comme un in fine.
    # `nature` se normalise ici pour les calculs.
    if nature == "relais":
        nature = "in_fine"
    differe = int(differe_mois * par_an / 12) if nature != "in_fine" else 0
    # Les échéances qui amortissent, après le différé.
    amorties = echeances - differe
    # Mensualité et capital restant dû ne se
    # calculent qu'avec les quatre données SAISIES (capital, date de début,
    # durée, taux). Une durée nulle ou un différé qui la couvre ne donnent
    # rien (sinon la mensualité vaudrait le capital) ; un taux vide n'est
    # pas 0 % ; un taux négatif n'est pas un prêt. Un 0 % saisi reste un
    # prêt à taux zéro.
    reconstituable = (
        mensualite_et_crd_calculables(saisi) and capital > 0
        and echeances > 0 and (nature == "in_fine" or amorties > 0)
    )
    payees = _echeances_ecoulees(credit, au)

    # --- La mensualité : l'échéance de la période en cours ---
    # Pendant un différé PARTIEL, les intérêts
    # seuls ; pendant un différé TOTAL, rien (les intérêts se capitalisent) ;
    # après, le capital (capitalisé en différé total) s'amortit sur les
    # échéances qui restent.
    calculee = 0.0
    base_amortie = capital * (1 + taux) ** differe if nature == "differe_total" else capital
    if reconstituable:
        if nature == "in_fine":
            calculee = capital * taux
        elif differe and payees is not None and payees < differe:
            calculee = 0.0 if nature == "differe_total" else capital * taux
        else:
            calculee = mensualite_amortissable(base_amortie, taux, amorties)
    forcee = est_renseigne(credit.get("mensualite"))
    mensualite = depuis_saisie(credit.get("mensualite")) if forcee else calculee
    # Pendant le différé, l'échéance d'après et sa
    # date, pour l'écran et l'échéancier.
    debut_saisi = _jour_strict(credit.get("date_deblocage"))
    en_differe = (
        reconstituable and nature != "in_fine" and differe > 0
        and payees is not None and payees < differe
    )
    echeance_apres_differe = (
        mensualite_amortissable(base_amortie, taux, amorties)
        if en_differe and not forcee and debut_saisi is not None else None
    )

    # --- Le capital restant dû ---
    crd_calcule = None
    if reconstituable and payees is not None:
        if nature == "in_fine":
            # Rien ne s'amortit avant l'échéance finale.
            crd_calcule = capital if payees < echeances else 0.0
        elif payees < differe:
            crd_calcule = capital * (1 + taux) ** payees if nature == "differe_total" else capital
        else:
            crd_calcule = capital_restant_du(base_amortie, taux, amorties, payees - differe)
    # Sans les quatre données, rien ne se CALCULE (mensualité,
    # amortissement), pas même le capital d'une échéance saisie sans taux.
    # Le capital restant dû d'un in fine ou d'un relais
    # EST son capital emprunté saisi tant que le terme n'est pas passé (un terme
    # inconnu ne l'est pas) : une lecture, pas un calcul ; sa mensualité reste
    # vide sans taux. Jumelle de `detailCredit` (`lib/bilan-credits`).
    # Le terme se lit sur `termine` plus bas (date de fin, durée restante
    # saisies, puis fin prévisionnelle) : un prêt allongé n'est pas fini.
    capital_emprunte = depuis_saisie(saisi.get("capital_initial"))
    if (
        crd_calcule is None and nature == "in_fine" and capital_emprunte > 0
        and not est_renseigne(saisi.get("capital_restant_du"))
    ):
        crd_calcule = capital_emprunte
    # Un crédit qui n'a pas commencé ne doit rien encore (passif), et ne
    # pèse ni dans l'endettement ni dans les charges (`a_venir`).
    debut = _date_iso(credit.get("date_deblocage"))
    a_venir = debut is not None and debut > au
    # Seul un capital restant dû SAISI fait foi sans les quatre données.
    crd_saisi = est_renseigne(saisi.get("capital_restant_du"))
    crd = depuis_saisie(credit.get("capital_restant_du")) if crd_saisi else (crd_calcule or 0.0)
    if a_venir:
        crd = 0.0

    # --- Durée restante et fin prévisionnelle ---
    duree_restante = None
    # La date de fin saisie prime sur le calcul.
    fin_saisie = _date_iso(credit.get("date_fin"))
    if est_renseigne(credit.get("duree_restante_mois")):
        duree_restante = int(depuis_saisie(credit.get("duree_restante_mois")))
    elif fin_saisie is not None:
        duree_restante = max(
            (fin_saisie.year - au.year) * 12 + fin_saisie.month - au.month, 0
        )
    elif duree > 0 and payees is not None:
        duree_restante = max(duree - int(payees * 12 / par_an), 0)
    fin = _fin_previsionnelle(credit, duree, duree_restante, au)
    # UN CRÉDIT TERMINÉ NE PÈSE PLUS (un prêt auto remboursé dont le tableau
    # reste au dossier ferait 30 % d'endettement au lieu de 20 %). Terminé =
    # date de
    # fin saisie passée au jour du calcul ; sans elle, une durée restante
    # saisie à zéro ; sans l'une ni l'autre, la fin prévisionnelle (déblocage
    # + durée : toutes les échéances tombées) passée. Une durée restante
    # saisie prime sur déblocage + durée : un prêt allongé n'est pas fini.
    # Une date absente ou illisible ne dit pas qu'il est terminé.
    if fin_saisie is None and duree_restante is not None and est_renseigne(
        credit.get("duree_restante_mois")
    ):
        termine = duree_restante <= 0
    else:
        fin_date = _date_iso(fin)
        termine = fin_date is not None and fin_date < au
    # Un capital restant dû CALCULÉ vaut 0 dès que le crédit
    # est terminé (date de fin saisie passée, durée restante saisie à zéro,
    # fin prévisionnelle passée) :
    # sinon un in fine soldé ou un prêt remboursé par anticipation resterait
    # au passif pour son capital. Un capital SAISI est soldé plus bas.
    # Jumelle de `detailCredit` (`lib/bilan-credits`).
    if termine and crd_calcule is not None:
        crd_calcule = 0.0
    if termine and not crd_saisi:
        crd = 0.0

    # --- Le capital saisi, vieilli depuis sa date (voir `_derouler`) ---
    # Il faut sa date, le taux SAISI et l'échéance : sans taux, l'intérêt de
    # chaque échéance est inconnu et le chiffre lu reste tel quel. Un
    # in fine n'amortit rien avant le terme ; un différé, rien pendant le
    # différé (il amortit après) ; un crédit à venir ne doit rien encore.
    recalcule = False
    sous_interets = False
    lu_le = _date_iso(credit.get("date_valorisation"))
    vieillissable = (
        crd_saisi
        and not a_venir
        and lu_le is not None
        and est_renseigne(saisi.get("taux_nominal_pct"))
        # Un prêt « Autre » ne se calcule pas, son capital ne vieillit pas.
        and saisi.get("nature") != "autre"
    )
    # Limite connue : un différé partiel lu PENDANT son différé (ou sans date
    # de déblocage) ne vieillit pas : l'échéance n'y sert que l'intérêt, et
    # le déroulé ne coupe pas la période en deux. Plafond : le capital lu
    # reste celui du relevé jusqu'à une nouvelle saisie. Évolution possible :
    # dérouler les échéances d'intérêts puis les amortissables.
    if vieillissable and nature in ("differe_partiel", "differe_total"):
        debloque = _date_iso(credit.get("date_deblocage"))
        vieillissable = debloque is not None and lu_le >= _plus_mois(debloque, differe_mois)
    if vieillissable and mensualite > 0 and nature != "in_fine":
        # Signalé, jamais corrigé : une échéance qui ne sert pas l'intérêt
        # trahit une saisie fausse (taux, échéance ou périodicité).
        sous_interets = mensualite <= crd * taux
        tombees = _echeances_entre(lu_le, au, par_an)
        if tombees > 0:
            crd = _derouler(crd, taux, mensualite, tombees)
            recalcule = True
    # Un crédit terminé solde le prêt, in fine compris. Un capital restant dû
    # SAISI aussi, même sans taux ni date (remboursé par anticipation, relevé
    # d'avant la fin) : il quitte le passif et les totaux.
    # Jumelle de `detailCredit` (`lib/bilan-credits`).
    if termine and crd_saisi and crd > 0:
        crd = 0.0
        recalcule = True

    # --- L'écart entre les deux, signalé, jamais corrigé ---
    seuil = float(parametres["endettement"]["ecart_crd_alerte_pct"])
    ecart_pct = None
    if crd_saisi and not a_venir and crd_calcule and crd_calcule > 0:
        ecart_pct = abs(crd - crd_calcule) / crd_calcule * 100.0

    # --- Coût total ---
    cout_total = None
    if reconstituable:
        if nature == "in_fine":
            cout_total = capital * taux * echeances
        else:
            # Les intérêts du différé partiel (payés), puis l'amortissement.
            interets_differe = capital * taux * differe if nature != "differe_total" else 0.0
            cout_total = (
                interets_differe
                + mensualite_amortissable(base_amortie, taux, amorties) * amorties - capital
            )

    assurance = credit.get("assurance") or {}
    prime = depuis_saisie(assurance.get("prime_mensuelle"))
    capital_saisi = depuis_saisie(saisi.get("capital_initial"))
    if not prime and depuis_saisie(assurance.get("taux_pct")) and capital_saisi:
        # Le taux d'assurance porte sur le capital INITIAL en France, c'est
        # la convention des offres de prêt ; SAISI : un capital
        # déduit ne fait pas une prime, `saisies_du_credit` n'en compte pas.
        prime = capital_saisi * depuis_saisie(assurance.get("taux_pct")) / 100.0 / 12

    # --- Le coût total du crédit, décomposé
    #
    # `cout_total` (ci-dessus) ne portait que les intérêts : le nom prêtait
    # à confusion, un coût total incluant l'assurance. Il reste tel quel
    # (rien ne le consommait au-delà de l'affichage), et les trois valeurs
    # ci-dessous le complètent sans le changer.
    assurance_totale = prime * duree if duree > 0 else None
    cout_total_credit = (
        cout_total + (assurance_totale or 0.0) if cout_total is not None else None
    )
    montant_total_rembourse = (
        capital + cout_total_credit if cout_total_credit is not None else None
    )

    return {
        "id": credit.get("id") or "",
        "type": credit.get("type") or "autre",
        "libelle": (credit.get("libelle") or "").strip(),
        "preteur": (credit.get("preteur") or "").strip(),
        "titulaire": credit.get("titulaire") or "foyer",
        "bien_id": credit.get("bien_id"),
        "nature": nature,
        "periodicite": periodicite,
        "capital_initial": capital,
        "taux_nominal_pct": taux_annuel,
        "mensualite": mensualite,
        # L'ÉCHÉANCE RAMENÉE AU MOIS.
        # `mensualite` est l'échéance de la PÉRIODE : sur un prêt
        # trimestriel c'est un montant trimestriel, sur un annuel un montant
        # annuel. Les additionner comme des mensualités multiplierait le taux
        # d'endettement par trois ou par douze. Le taux, la capacité
        # résiduelle et l'échéancier se
        # calculent donc sur CETTE valeur, jamais sur l'échéance brute.
        #
        # L'échéance brute reste servie telle quelle : c'est elle que la
        # banque prélève, et l'écran doit pouvoir la montrer.
        "mensualite_equivalente": mensualite * par_an / 12.0,
        "mensualite_avec_assurance_equivalente": (
            mensualite * par_an / 12.0 + prime
        ),
        "echeances_par_an": par_an,
        "mensualite_calculee": calculee,
        # L'écran doit dire qu'une valeur est FORCÉE : sinon le conseiller
        # croit lire un calcul.
        "mensualite_forcee": forcee,
        "mensualite_assurance": prime,
        "mensualite_avec_assurance": mensualite + prime,
        "capital_restant_du": crd,
        "capital_restant_du_calcule": crd_calcule,
        "capital_restant_du_force": crd_saisi,
        # Le capital saisi a été déroulé jusqu'au jour du calcul.
        "capital_restant_du_recalcule": recalcule,
        "echeance_sous_interets": sous_interets,
        "ecart_crd_pct": ecart_pct,
        "ecart_crd_signale": ecart_pct is not None and ecart_pct > seuil,
        "duree_mois": duree,
        "duree_restante_mois": duree_restante,
        "date_fin": fin,
        # La ligne reste rendue ; ses échéances ne comptent plus nulle part.
        "termine": termine,
        # Pas encore débloqué au jour du calcul ; même effet que terminé.
        "a_venir": a_venir,
        # Pendant un différé (mensualité non saisie) : l'échéance d'après,
        # ramenée au mois assurance comprise, et la date où elle commence.
        "apres_differe": (
            {
                "mensualite_avec_assurance_equivalente": (
                    echeance_apres_differe * par_an / 12.0 + prime
                ),
                # Le différé se compte en échéances (trimestriel de 10 mois : 3).
                "a_partir_du": _plus_mois(debut_saisi, differe * 12 // par_an).isoformat(),
            }
            if echeance_apres_differe is not None and debut_saisi is not None else None
        ),
        "cout_total": cout_total,
        "assurance_totale": assurance_totale,
        "cout_total_credit": cout_total_credit,
        "montant_total_rembourse": montant_total_rembourse,
        "reconstituable": reconstituable,
        "champs_manquants": champs_manquants(credit),
    }


def saisies_du_credit(
    credit: dict[str, Any], au: date, termine: bool = False,
    calculee: float | None = None,
) -> dict[str, Any]:
    """Ce que le CGP a SAISI d'un crédit, seul
    à alimenter le bilan signé. Rien des replis de `detail_credit` : un
    capital, un taux ou une mensualité non saisis valent `None` (le document
    imprime un tiret).

    - `date_fin` : la fin saisie, sinon déblocage + durée quand les deux sont
      saisis (un calcul simple sur deux saisies, comme un âge) ; jamais une
      fin tirée d'une durée que l'outil a déduite.
    - `mensualite_par_mois` : l'échéance saisie ramenée au mois, plus la
      prime d'assurance saisie (montant mensuel, ou taux sur le capital
      emprunté saisi), comme la fenêtre du crédit la montre ; `None`
      sans échéance saisie ou pour un crédit terminé (`termine`, lu sur
      `detail_credit` par l'appelant). Sans échéance saisie, `calculee`, la
      mensualité que `detail_credit` tire des quatre données SAISIES
      (ramenée au mois, assurance comprise), un calcul simple sur des
      saisies, comme le capital restant dû ; jamais une mensualité proposée
      sur des
      données incomplètes (l'appelant passe `None`).
    """
    capital = _nombre_saisi(credit.get("capital_initial"))
    duree = int(_nombre_saisi(credit.get("duree_mois")) or 0)
    fin = (
        str(credit["date_fin"])[:10] if est_renseigne(credit.get("date_fin"))
        else _fin_previsionnelle(
            {"date_deblocage": credit.get("date_deblocage")}, duree, None, au
        ) if duree > 0 else None
    )
    echeance = _nombre_saisi(credit.get("mensualite"))
    mensualite = calculee if echeance is None and not termine else None
    if mensualite is None and echeance is None and not termine:
        # Une prime d'assurance saisie seule reste une saisie : elle se
        # paie, l'écran la compte.
        assurance = credit.get("assurance") or {}
        prime_seule = _nombre_saisi(assurance.get("prime_mensuelle")) or 0.0
        if not prime_seule and _nombre_saisi(assurance.get("taux_pct")) and capital:
            prime_seule = capital * (_nombre_saisi(assurance.get("taux_pct")) or 0.0) / 100.0 / 12
        mensualite = prime_seule or None
    if echeance is not None and not termine:
        par_an = ECHEANCES_PAR_AN.get(credit.get("periodicite") or "mensuelle", 12)
        assurance = credit.get("assurance") or {}
        # Même règle que `detail_credit` : une prime nulle laisse le taux
        # d'assurance faire la prime, sur le capital emprunté SAISI.
        prime = _nombre_saisi(assurance.get("prime_mensuelle")) or 0.0
        taux_assurance = _nombre_saisi(assurance.get("taux_pct"))
        if not prime and taux_assurance and capital:
            prime = capital * taux_assurance / 100.0 / 12
        mensualite = echeance * par_an / 12.0 + prime
    return {
        "capital_initial": capital,
        "taux_nominal_pct": _nombre_saisi(credit.get("taux_nominal_pct")),
        "date_fin": fin,
        "mensualite_par_mois": mensualite,
        # La date de début et la
        # durée telles que saisies dans la fenêtre, pour le tableau imprimé.
        "date_debut": (
            str(credit["date_deblocage"])[:10] if est_renseigne(credit.get("date_deblocage")) else None
        ),
        "duree_mois": duree or None,
    }


def _nombre_saisi(valeur: Any) -> float | None:
    """Un nombre saisi, zéro compris (le taux d'un PTZ) ; `None` pour un champ
    vide ou illisible (« Euribor+1 », « - »), que `depuis_saisie` lirait 0."""
    if not est_renseigne(valeur):
        return None
    nombre = depuis_saisie(valeur)
    if nombre == 0 and not re.fullmatch(r"[-+]?[0\s.,]*0[0\s.,]*%?", str(valeur).strip()):
        return None
    return nombre


def _fin_previsionnelle(
    credit: dict[str, Any], duree: int, duree_restante: int | None, au: date
) -> str | None:
    """La date de fin : celle saisie, sinon déblocage + durée, sinon la date
    de valorisation plus la durée restante."""
    if est_renseigne(credit.get("date_fin")):
        return str(credit["date_fin"])[:10]
    debut = credit.get("date_deblocage")
    if debut and duree > 0:
        try:
            depart = date.fromisoformat(str(debut)[:10])
        except ValueError:
            return None
        # Le jour du déblocage se garde (débloqué
        # le 15/03/2020 sur 240 mois : fin le 15/03/2040, pas le 01/03/2040).
        return _plus_mois(depart, duree).isoformat()
    if duree_restante:
        mois = au.month - 1 + duree_restante
        return date(au.year + mois // 12, mois % 12 + 1, 1).isoformat()
    return None


def champs_manquants(credit: dict[str, Any]) -> list[str]:
    """Ce qui manque pour que l'outil calcule au lieu de recopier.

    JAMAIS BLOQUANT : un crédit à trois champs est un crédit valide, et
    c'est la reprise la plus fréquente. L'écran ne le signale pas ; la
    liste reste servie
    (`credits_incomplets`). Une durée nulle, un taux négatif ou illisible
    manquent aussi. Jumelle de `champsManquants` (`lib/bilan-credits`)."""
    manquants = []
    if not est_renseigne(credit.get("capital_initial")):
        manquants.append("capital_initial")
    if not _taux_saisi(credit):
        manquants.append("taux_nominal_pct")
    if not est_renseigne(credit.get("duree_mois")) or int(depuis_saisie(credit.get("duree_mois"))) <= 0:
        manquants.append("duree_mois")
    if not est_renseigne(credit.get("date_deblocage")):
        manquants.append("date_deblocage")
    if est_renseigne(credit.get("capital_restant_du")) and not est_renseigne(
        credit.get("date_valorisation")
    ):
        # Un CRD SAISI sans date ne veut rien dire : il vieillit sans qu'on
        # sache de combien.
        manquants.append("date_valorisation")
    if credit.get("type") in TYPES_IMMOBILIERS and not credit.get("bien_id"):
        manquants.append("bien_id")
    return manquants


# --- Ce que le foyer en tire ---------------------------------------------


def projeter_credits_historiques(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    """Les crédits des fiches d'AVANT ce bloc, lus dans la forme du jour.

    `creditsEnCours` portait quatre champs : type, capital restant dû,
    mensualité, échéance de fin. Ils restent écrits et lus, et se projettent
    en crédits INCOMPLETS : rien n'est reconstitué (on ne devine ni le
    capital initial ni le taux), rien n'est perdu, et l'écran dit ce qui
    manque. C'est la migration demandée au bloc 9 : « les crédits existants
    doivent être conservés tels quels, marqués comme incomplets, sans perte
    ni valeur inventée »."""
    if fiche.get("credits"):
        return []
    projetes = []
    for rang, ancien in enumerate(fiche.get("creditsEnCours") or []):
        if not isinstance(ancien, dict):
            continue
        if not (
            est_renseigne(ancien.get("capitalRestant"))
            or est_renseigne(ancien.get("mensualite"))
        ):
            continue
        projetes.append(
            {
                "id": f"historique:{rang}",
                "origine": "historique",
                "type": _type_historique(ancien.get("type")),
                "libelle": (ancien.get("type") or "Crédit").strip() or "Crédit",
                "titulaire": (
                    ancien.get("attribution")
                    if ancien.get("attribution") in ("personne1", "personne2")
                    else "foyer"
                ),
                "capital_restant_du": ancien.get("capitalRestant") or "",
                "mensualite": ancien.get("mensualite") or "",
                "date_fin": ancien.get("echeanceFin") or "",
                "nature": "amortissable",
                "periodicite": "mensuelle",
            }
        )
    return projetes


# Les libellés libres de l'ancien bloc, rapprochés du vocabulaire fermé. Ce
# qui ne se reconnaît pas devient « autre » : on ne devine pas un type qui
# déciderait ensuite qu'un bien financé est obligatoire.
_TYPES_HISTORIQUES = {
    "immobilier": "immo_rp",
    "résidence principale": "immo_rp",
    "residence principale": "immo_rp",
    "locatif": "immo_locatif",
    "consommation": "consommation",
    "conso": "consommation",
    "auto": "auto",
    "travaux": "travaux",
    "professionnel": "professionnel",
}


def _type_historique(libelle: Any) -> str:
    return _TYPES_HISTORIQUES.get((libelle or "").strip().lower(), "autre")


def credits_du_bilan(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    """Les crédits saisis, ou ceux des fiches d'avant s'il n'y en a pas."""
    saisis = [c for c in (fiche.get("credits") or []) if isinstance(c, dict)]
    return saisis or projeter_credits_historiques(fiche)


def synthese(
    fiche: dict[str, Any],
    revenus: dict[str, Any] | None = None,
    parametres: dict[str, Any] | None = None,
    au: date | None = None,
) -> dict[str, Any]:
    """Le bandeau du bloc crédits : passif total, mensualités, taux
    d'endettement (les DEUX, distingués et légendés), capacité résiduelle,
    et l'échéancier des mensualités qui se libèrent."""
    parametres = parametres or parametres_bilan.defauts()
    au = au or aujourdhui_paris()
    biens = fiche.get("biensImmobiliers") or []
    lignes = []
    credits = credits_du_bilan(fiche)
    # Le libellé servi est celui de l'écran, généré pour l'immobilier
    # et distinct entre deux prêts du même bien ; le bilan imprimé et
    # l'échéancier le lisent.
    for credit, libelle in zip(credits, libelles_des_credits(credits, biens)):
        ligne = detail_credit(credit, au, parametres)
        ligne["libelle"] = libelle
        # Les seules saisies, pour le bilan signé.
        ligne["saisi"] = saisies_du_credit(
            credit, au, termine=ligne["termine"] or ligne["a_venir"],
            calculee=(
                ligne["mensualite_avec_assurance_equivalente"]
                if ligne["reconstituable"] and not ligne["mensualite_forcee"] else None
            ),
        )
        lignes.append(ligne)
    passif = sum(l["capital_restant_du"] for l in lignes)
    # RAMENÉES AU MOIS avant d'être additionnées : une échéance
    # trimestrielle n'est pas une mensualité. Voir `detail_credit`. Les
    # crédits TERMINÉS n'y entrent pas (`termine`).
    en_cours = [l for l in lignes if not l["termine"] and not l["a_venir"]]
    mensualites = sum(l["mensualite_equivalente"] for l in en_cours)
    mensualites_assurance = sum(
        l["mensualite_avec_assurance_equivalente"] for l in en_cours
    )
    # Le total « Mensualités » du bilan signé, sur les seules mensualités
    # saisies ; nul quand aucune ne l'est (rien de saisi n'est pas zéro).
    saisies = [l["saisi"]["mensualite_par_mois"] for l in en_cours
               if l["saisi"]["mensualite_par_mois"] is not None]

    net_recurrent = float((revenus or {}).get("net_recurrent") or 0.0)
    net_locatif = float((revenus or {}).get("net_locatif") or 0.0)
    # Revenus nets avant impôt, loyers à 70 %. Les loyers retenus sont les
    # loyers BRUTS à 70 % : pondérer leur
    # net après prélèvements sociaux (82,8 %) les comptait pour 58 %. Sans
    # `brut_locatif`, le net locatif tient lieu de loyers. Même formule à
    # l'écran (`syntheseCredits`).
    brut_locatif = (revenus or {}).get("brut_locatif")
    loyers = float(brut_locatif) if brut_locatif is not None else net_locatif
    ponderation = float(parametres["endettement"]["ponderation_locative_pct"]) / 100.0
    # LES DEUX TAUX, jamais confondus (9.1) : le brut rapporte les
    # mensualités aux revenus tels quels ; le bancaire pondère les revenus
    # locatifs, méthode de place. Les afficher sans les distinguer ferait
    # croire à un chiffre unique qui n'existe pas.
    revenus_mensuels = net_recurrent / 12.0
    revenus_bancaires = (net_recurrent - net_locatif + loyers * ponderation) / 12.0
    seuil = float(parametres["endettement"]["seuil_max_pct"])
    # LES PENSIONS VERSÉES S'AJOUTENT AUX CHARGES, méthode
    # bancaire : le taux bancaire et la capacité les comptent, le taux brut non.
    pensions = float((revenus or {}).get("pensions_versees") or 0.0) / 12.0
    charges_bancaires = mensualites_assurance + pensions
    return {
        "lignes": lignes,
        "passif_total": passif,
        "mensualites_totales": mensualites,
        "mensualites_avec_assurance": mensualites_assurance,
        "mensualites_saisies_par_mois": sum(saisies) if saisies else None,
        "taux_endettement_pct": (
            mensualites_assurance / revenus_mensuels * 100.0 if revenus_mensuels > 0 else None
        ),
        "taux_endettement_bancaire_pct": (
            charges_bancaires / revenus_bancaires * 100.0 if revenus_bancaires > 0 else None
        ),
        "ponderation_locative_pct": parametres["endettement"]["ponderation_locative_pct"],
        "seuil_endettement_pct": seuil,
        # Ce que le foyer pourrait encore emprunter par mois sans dépasser le
        # seuil. Négatif quand il est déjà au-dessus : le dire est le sujet.
        "capacite_residuelle_mensuelle": (
            revenus_bancaires * seuil / 100.0 - charges_bancaires
            if revenus_bancaires > 0 else None
        ),
        "echeancier": echeancier(lignes),
        "credits_incomplets": [l["id"] for l in lignes if l["champs_manquants"]],
    }


def _liberee(ligne: dict[str, Any]) -> float:
    """Ce qu'un crédit libère à sa fin : pendant un différé, l'échéance
    d'après (sinon un différé total sortirait de l'échéancier, un partiel
    n'y libérerait que ses intérêts). Jumelle de
    `liberee` (`syntheseCredits`)."""
    apres = ligne.get("apres_differe")
    return float(apres["mensualite_avec_assurance_equivalente"]) if apres else float(
        ligne["mensualite_avec_assurance_equivalente"]
    )


def echeancier(lignes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """À quelle date chaque crédit se termine, et quelle mensualité se
    libère alors. C'est un argument commercial direct : « dans dix-huit
    mois, 900 euros par mois se libèrent, on les place ». Un crédit déjà
    terminé ne libère plus rien."""
    etapes = [
        {
            "credit_id": l["id"],
            "libelle": l["libelle"] or l["type"],
            "date_fin": l["date_fin"],
            "mensualite_liberee": _liberee(l),
        }
        for l in lignes
        if l["date_fin"] and _liberee(l) > 0
        and not l.get("termine") and not l.get("a_venir")
    ]
    etapes.sort(key=lambda e: e["date_fin"])
    cumul = 0.0
    for etape in etapes:
        cumul += etape["mensualite_liberee"]
        etape["mensualite_liberee_cumulee"] = cumul
    return etapes
