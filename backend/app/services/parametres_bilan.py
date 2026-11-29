"""Les HYPOTHÈSES de calcul du bilan patrimonial, en un seul endroit.

Trois règles, et ce fichier n'existe que pour elles :

1. **Aucune règle métier inventée en dur dans un calcul.** Chaque taux,
   plafond et seuil vit ici, porte sa source et son statut (`ACTÉ` ou
   `À VALIDER`), et se surcharge par cabinet.
2. **Les hypothèses s'affichent.** L'écran les montre et les modifie, les
   documents générés les reprennent en pied de page. Une projection dont
   personne ne voit les hypothèses n'est pas opposable.
3. **Une seule source pour les deux côtés.** Le front les LIT par
   `GET /referentiel/parametres-bilan`, il ne les recopie pas : deux jeux
   de taux qui divergent, c'est un bilan qui dit deux choses.

Les valeurs de fiscalité changent chaque année (loi de finances). Elles sont
DATÉES : `millesime` dit sur quelle année elles portent, et un bilan figé
dans un document garde les siennes.
"""

from copy import deepcopy
from typing import Any

# Millésime des valeurs fiscales par défaut ci-dessous : la loi de finances
# pour 2026, qui porte sur les revenus 2025 déclarés en 2026.
MILLESIME = 2026

# --- Ce qui se paramètre, avec les valeurs par défaut ----------------------
#
# `À VALIDER` = valeur plausible posée pour que l'outil calcule, à confirmer
# par le cabinet ou son responsable conformité.
#
# RETIRÉS parce qu'aucun calcul ne les lisait : `revenus.pfu_pct`,
# `revenus.pfu_rachat_assurance_vie_pct`,
# `revenus.plafonnement_quotient_familial_demi_part_euros` et
# `retraite.inflation_annuelle_pct` (affichée et imprimée au pied de la
# projection retraite, qui ne l'appliquait pas). Une valeur déjà stockée pour
# l'une d'elles (cabinet ou réglage central) est ignorée par `fusionner` et
# `valider_surcharges`, comme toute clé inconnue.
DEFAUTS: dict[str, Any] = {
    "millesime": MILLESIME,
    # --- Épargne de précaution ---
    "precaution": {
        # « Nombre de mois de charges courantes », 3 à 6 selon les écoles.
        # NE FAIT PLUS LA CIBLE : la cible suit l'écran
        # (souhaitée saisie, sinon `revenus.mois_epargne_precaution` mois de
        # revenus). La clé reste lue par le front (`ParametresBilan`),
        # et n'est plus affichée sur l'écran Master.
        "mois_de_charges": 3,
        # Au-delà, la précaution est EXCÉDENTAIRE : c'est du cash qui dort et
        # c'est le signal commercial inverse. À VALIDER.
        "seuil_excedent_pct": 150,
    },
    # --- Endettement ---
    "endettement": {
        # Seuil HCSF usuel des banques. ACTÉ (norme de place).
        "seuil_max_pct": 35,
        # Pondération des revenus locatifs dans le calcul bancaire. ACTÉ
        # (méthode de place), mais la METHODE de pondération reste à valider
        # (brut ou net, 70 ou 80 %).
        "ponderation_locative_pct": 70,
        # Écart toléré entre le CRD saisi et le CRD reconstitué avant alerte.
        "ecart_crd_alerte_pct": 5,
        # Taux de référence des projections
        # de capacité d'emprunt, à 20 et 25 ans. Valeurs du jour, à ajuster au
        # contexte de marché depuis les réglages, sans déploiement.
        "taux_reference_20_ans_pct": 3.5,
        "taux_reference_25_ans_pct": 4.0,
    },
    # --- Retraite ---
    "retraite": {
        # Rendement net annuel de l'épargne pendant la phase de constitution.
        # À VALIDER : détermine tout le capital à constituer.
        "rendement_annuel_pct": 3.0,
        # Rendement pendant la phase de restitution (capital consommé).
        "rendement_restitution_pct": 2.0,
        # Nombre d'années de rente à financer. À VALIDER : c'est une
        # espérance de vie, elle ne se devine pas dans un outil.
        "duree_restitution_annees": 25,
        # Revenu cible par défaut, en part du revenu net actuel du foyer.
        "taux_remplacement_cible_pct": 70,
        # Âge de départ par défaut quand le client n'a rien dit.
        "age_depart_par_defaut": 64,
    },
    # --- Abattements et fiscalité des revenus ---
    #
    # Valeurs de loi de finances : elles bougent chaque année et un bilan
    # faux ici sort dans un document signé. Planchers, plafonds et barème
    # sont ceux des REVENUS 2025, déclarés en 2026 (loi de finances pour
    # 2026, d'où `MILLESIME`).
    "revenus": {
        "traitements_salaires": {
            "abattement_pct": 10,
            # Plancher et plafond PAR TITULAIRE, sur la somme de ses salaires
            # (`bilan_revenus.abattements_du_foyer`).
            "plancher_euros": 509,
            "plafond_euros": 14555,
        },
        "pensions_retraites": {
            "abattement_pct": 10,
            # Plancher PAR PENSIONNÉ, plafond par FOYER (art. 158, 5-a),
            # contrairement au plafond des salaires.
            "plancher_euros": 454,
            "plafond_euros": 4439,
        },
        "micro_bnc": {"abattement_pct": 34, "plancher_euros": 305},
        "micro_bic_vente": {"abattement_pct": 71, "plancher_euros": 305},
        "micro_bic_service": {"abattement_pct": 50, "plancher_euros": 305},
        # Meublé de tourisme CLASSÉ : la loi a bougé récemment et les deux
        # chiffres circulent. À VALIDER en priorité, c'est le cas le plus
        # fréquent en clientèle CGP.
        "micro_bic_tourisme_classe": {"abattement_pct": 50, "plancher_euros": 305},
        "micro_foncier": {"abattement_pct": 30, "plancher_euros": 0},
        # CGI art. 64 bis, BOI-BA-BASE-15-10 : l'abattement de 87 % « ne peut
        # être inférieur à 305 € ».
        "micro_ba": {"abattement_pct": 87, "plancher_euros": 305},
        # Dividendes soumis au barème (option globale). Sans option, c'est
        # le PFU et l'abattement ne s'applique pas.
        "dividendes_bareme": {"abattement_pct": 40, "plancher_euros": 0},
        # --- DU BRUT AU NET : les trois taux de passage ------------------
        #
        # Sans ces taux, 45 000 bruts annuels en traitements et salaires
        # donnaient un net perçu égal au brut : le net non saisi était recopié
        # du brut faute de mieux. Un salaire brut lu comme un net gonfle le revenu
        # du ménage de près d'un quart, et avec lui la capacité d'épargne et
        # le taux d'endettement.
        #
        # TOUS À VALIDER pour le millésime, comme les abattements au-dessus.
        # Ce sont des ordres de grandeur de place, pas un calcul de paie : le
        # net déclaré fait toujours foi dès qu'il est saisi.

        # Prélèvements sociaux, pour passer du brut au net des revenus du
        # PATRIMOINE. LFSS 2026 (loi 2025-1403, art. 12) : 18,6 %
        # en cas général (dividendes, intérêts, plus-values mobilières,
        # location meublée), 17,2 % maintenus sur l'assurance-vie, le PEL,
        # le CEL, les revenus fonciers et les plus-values immobilières.
        # Taux des faits générateurs 2026 : le net estimé est celui d'un
        # revenu perçu aujourd'hui. ACTÉ (texte de loi).
        #
        # raccourci: la catégorie `plus_values` ne distingue pas le mobilier
        # de l'immobilier ; elle prend le cas général (18,6 %), une
        # plus-value immobilière estimée y perd 1,4 point de net. Les
        # dividendes et intérêts perçus en 2025 restaient à 17,2 % : pas de
        # millésime par revenu ici. Upgrade :
        # un sous-type mobilier/immobilier sur la ligne de plus-value.
        "prelevements_sociaux_pct": 18.6,
        "prelevements_sociaux_derogatoires_pct": 17.2,
        # L'épargne de précaution
        # convenue se propose en grisé à 6 mois de REVENUS (et non de
        # charges), ajustable par le CGP.
        "mois_epargne_precaution": 6,
        # Cotisations salariales du privé : un brut de 45 000 € rend environ
        # 35 100 € de net à payer. À VALIDER (le taux du public et celui d'un
        # cadre au-dessus du plafond diffèrent).
        "cotisations_salariales_pct": 22.0,
        # CSG, CRDS et CASA sur une pension au taux plein. À VALIDER : les
        # taux réduits et l'exonération existent selon le revenu fiscal de
        # référence.
        "prelevements_pensions_pct": 9.1,
        # --- BARÈME PROGRESSIF DE L'IMPÔT SUR LE REVENU -----------------
        #
        # C'est une loi de finances votée chaque fin d'année, pas un taux de
        # place qui bouge peu. Tranches des revenus 2025 (déclaration 2026,
        # loi de finances pour 2026, `MILLESIME`). Le barème est exprimé À
        # 1 PART (célibataire, sans enfant) ; les parts fiscales s'appliquent
        # par-dessus (voir le plafonnement plus bas). C'est une estimation
        # affichée comme telle, jamais une valeur qui remplace la case sans
        # qu'on l'ait relue (même doctrine que le net perçu au-dessus - le
        # déclaré fait toujours foi dès qu'il est saisi).
        "bareme_ir_1_part": [
            {"jusqu_a_euros": 11600, "taux_pct": 0},
            {"jusqu_a_euros": 29579, "taux_pct": 11},
            {"jusqu_a_euros": 84577, "taux_pct": 30},
            {"jusqu_a_euros": 181917, "taux_pct": 41},
            {"jusqu_a_euros": None, "taux_pct": 45},
        ],
        # L'année du barème, dite sous
        # l'escalier fiscal de la fiche (« Estimation indicative · barème
        # 2026 »). Barème et année se règlent au niveau de la plateforme
        # seulement (`CHEMINS_PLATEFORME`), chaque année, par le Master.
        "bareme_ir_annee": MILLESIME,
        # PLAFONNEMENT DU QUOTIENT FAMILIAL (CGI art. 197-2), lu par la TMI
        # calculée (`bilan_fiscalite.tmi_calculee`, `tmiCalculee` à l'écran) :
        # quand l'avantage des parts au-delà des parts de base (2 pour un
        # couple, 1 sinon) dépasse ce plafond, le
        # dernier euro est taxé à la tranche du quotient SANS ces parts. Sans
        # lui, une famille aisée lisait 30 % quand elle est à 41 %.
        # Revenus 2025 : 1 807 EUR par
        # demi-part, 4 262 EUR pour la part du premier enfant d'un parent
        # isolé. À mettre à jour chaque année après la loi de finances, comme
        # le barème. Clé neuve, distincte de l'ancienne
        # `plafonnement_quotient_familial_demi_part_euros`, retirée : une
        # valeur stockée sous l'ancienne clé reste ignorée.
        # Base : 2 parts pour le seul couple, 1 pour un veuf même avec enfant
        # (CGI art. 197 I 2). Réductions complémentaires quand le plafond
        # joue (brochure IR 2026, revenus 2025) : 2 011 EUR pour la part
        # supplémentaire d'un veuf avec enfant, 1 801 EUR par demi-part
        # d'invalidité.
        "plafonnement_quotient_familial": {
            "demi_part_euros": 1807,
            "parent_isole_euros": 4262,
            "veuf_euros": 2011,
            "invalidite_euros": 1801,
        },
        # DÉCOTE (CGI art. 197-I-4), lue par l'impôt estimé de l'écran
        # (`estimation-impot.impotEstime`) : quand
        # l'impôt brut (quotient plafonné) est sous le seuil, il baisse du
        # montant moins 45,25 % de lui-même. Revenus 2025, imposition 2026 :
        # aide-mémoire DGFiP de la brochure IR 2026, note 69 (« La décote
        # s'applique lorsque l'impôt brut est inférieur à 1 982 € pour une
        # personne seule et à 3 277 € pour un couple soumis à imposition
        # commune. La décote est égale à la différence entre 897 € ou 1 483 €
        # et 45,25 % de l'impôt brut. »). Réglée au niveau de la plateforme
        # seulement, avec le barème (`CHEMINS_PLATEFORME`), chaque année.
        "decote": {
            "seuil_celibataire_euros": 1982,
            "seuil_couple_euros": 3277,
            "montant_celibataire_euros": 897,
            "montant_couple_euros": 1483,
            "taux_pct": 45.25,
        },
    },
    # --- Projection des supports R1 / R2 ----------------------------------
    "projection": {
        # Rendement annuel retenu par profil : prudent 3 à 4 %, équilibré 5 à
        # 6 %, dynamique 8 à 10 % ; le milieu de chaque fourchette. Inflation
        # 3 %, alignée sur le contexte actuel. Réglables par l'administrateur
        # de la plateforme, pour tous les cabinets.
        "rendement_prudent_pct": 3.5,
        "rendement_equilibre_pct": 5.5,
        "rendement_dynamique_pct": 9.0,
        "inflation_pct": 3.0,
    },
    # --- Les constats du R1 : valeurs par défaut, modifiables par
    # l'administrateur de la plateforme.
    # Le seuil d'endettement est celui de `endettement.seuil_max_pct`, moins la marge.
    "constats": {
        "seuil_tmi_pct": 30,
        "seuil_concentration_pct": 60,
        "inflation_reference_pct": 3.0,
        "taux_remplacement_retraite_pct": 70,
        "marge_endettement_points": 10,
        "seuil_tresorerie_societe_euros": 50000,
    },
}

# Ce qu'un écran doit AFFICHER comme hypothèse, et ce qu'un document reprend
# en pied de page. Le reste (abattements) est de la fiscalité, pas une
# hypothèse de projection : il se lit dans le détail des revenus.
#
# `precaution.mois_de_charges` n'y est plus : deux réglages de
# précaution côte à côte (mois de charges, mois de revenus) disaient deux
# choses ; seul celui des mois de revenus fait la cible.
HYPOTHESES_AFFICHEES: tuple[tuple[str, str], ...] = (
    ("endettement.seuil_max_pct", "Seuil d'endettement retenu (%)"),
    ("endettement.ponderation_locative_pct", "Pondération des revenus locatifs (%)"),
    ("endettement.taux_reference_20_ans_pct", "Taux de référence, emprunt sur 20 ans (%)"),
    ("endettement.taux_reference_25_ans_pct", "Taux de référence, emprunt sur 25 ans (%)"),
    ("retraite.rendement_annuel_pct", "Rendement annuel pendant la constitution (%)"),
    ("retraite.rendement_restitution_pct", "Rendement annuel pendant la retraite (%)"),
    ("retraite.duree_restitution_annees", "Durée de restitution (années)"),
    ("retraite.taux_remplacement_cible_pct", "Revenu cible à la retraite (% du revenu actuel)"),
    # Toutes les hypothèses de l'application sur un écran.
    ("revenus.prelevements_sociaux_pct", "Prélèvements sociaux, cas général (%)"),
    ("revenus.prelevements_sociaux_derogatoires_pct", "Prélèvements sociaux, revenus fonciers (%)"),
    ("revenus.mois_epargne_precaution", "Épargne de précaution : mois de revenus proposés"),
    # Les hypothèses déjà lues par un calcul mais
    # réglables par l'API seule passent à l'écran, même mécanisme.
    ("precaution.seuil_excedent_pct", "Épargne de précaution : excédentaire au-delà de (% de la cible)"),
    ("retraite.age_depart_par_defaut", "Âge de départ à la retraite, sans âge saisi (années)"),
    ("revenus.cotisations_salariales_pct", "Cotisations salariales, net estimé depuis un salaire brut (%)"),
    ("revenus.prelevements_pensions_pct", "Prélèvements sur les pensions, net estimé depuis le brut (%)"),
    ("projection.rendement_prudent_pct", "Projection : rendement du profil prudent (%)"),
    ("projection.rendement_equilibre_pct", "Projection : rendement du profil équilibré (%)"),
    ("projection.rendement_dynamique_pct", "Projection : rendement du profil dynamique (%)"),
    ("projection.inflation_pct", "Projection : inflation (%)"),
    ("constats.seuil_tmi_pct", "Constats R1 : TMI à partir de laquelle la fiscalité est non optimisée (%)"),
    ("constats.seuil_concentration_pct", "Constats R1 : part d'une classe d'actifs au-delà de laquelle la diversification est faible (%)"),
    ("constats.inflation_reference_pct", "Constats R1 : inflation de référence, sous laquelle un placement est peu rentable (%)"),
    ("constats.taux_remplacement_retraite_pct", "Constats R1 : pension estimée minimale, en part des revenus nets actuels (%)"),
    ("constats.marge_endettement_points", "Constats R1 : marge sous le seuil d'endettement qui signale un levier inutilisé (points)"),
    ("constats.seuil_tresorerie_societe_euros", "Constats R1 : trésorerie de société au-delà de laquelle elle est inemployée (€)"),
)


# LE DOMAINE DE CHAQUE HYPOTHÈSE AFFICHÉE, bornes comprises, `None` = sans
# plafond (sans elles, un seuil d'endettement à -5 %
# s'enregistrait pour tout le cabinet). Servi au champ par
# `hypotheses_de_rendu`.
# Seul le plancher est certain partout : aucune loi de finances ne donne un
# taux, un nombre de mois ou une durée négatifs. Le plafond ne se pose que là
# où la valeur est une part du revenu par définition.
BORNES: dict[str, tuple[float, float | None]] = {
    "precaution.mois_de_charges": (0, None),
    "precaution.seuil_excedent_pct": (0, None),
    "retraite.age_depart_par_defaut": (0, 100),
    "endettement.seuil_max_pct": (0, 100),
    "endettement.ponderation_locative_pct": (0, 100),
    "endettement.taux_reference_20_ans_pct": (0, 100),
    "endettement.taux_reference_25_ans_pct": (0, 100),
    "retraite.rendement_annuel_pct": (0, None),
    "retraite.rendement_restitution_pct": (0, None),
    "retraite.duree_restitution_annees": (0, None),
    "retraite.taux_remplacement_cible_pct": (0, None),
    "revenus.prelevements_sociaux_pct": (0, 100),
    "revenus.prelevements_sociaux_derogatoires_pct": (0, 100),
    "revenus.mois_epargne_precaution": (0, 120),
    "projection.rendement_prudent_pct": (0, 100),
    "projection.rendement_equilibre_pct": (0, 100),
    "projection.rendement_dynamique_pct": (0, 100),
    "projection.inflation_pct": (0, 100),
    "constats.seuil_tmi_pct": (0, 100),
    "constats.seuil_concentration_pct": (0, 100),
    "constats.inflation_reference_pct": (0, 100),
    "constats.taux_remplacement_retraite_pct": (0, 100),
    "constats.marge_endettement_points": (0, 100),
    "constats.seuil_tresorerie_societe_euros": (0, None),
    "revenus.bareme_ir_annee": (2000, 2100),
}

# Réglés par l'administrateur de la plateforme
# (le Master), jamais par un cabinet. Le PUT d'un cabinet les refuse (422) ;
# une valeur qu'un cabinet aurait stockée avant est ignorée par `fusionner`.
CHEMINS_PLATEFORME: tuple[str, ...] = (
    "revenus.bareme_ir_1_part", "revenus.bareme_ir_annee", "revenus.decote",
)
MOTIF_PLATEFORME = "réglé par l'administrateur de la plateforme"
# Une année s'écrit sans décimale (« barème 2026 », jamais « 2026.5 »).
ENTIERS: frozenset[str] = frozenset({"revenus.bareme_ir_annee"})
# Toute autre valeur numérique : positive ou nulle, sans plafond. Les taux
# de la fiscalité des revenus (abattements, prélèvements, cotisations, taux
# du barème) sont des parts du revenu : plafond 100 (un abattement à
# 150 % rendait un revenu imposable négatif).
_BORNES_PAR_DEFAUT: tuple[float, float | None] = (0, None)
_BORNES_TAUX_REVENUS: tuple[float, float | None] = (0, 100)


def _bornes(chemin: str) -> tuple[float, float | None]:
    if chemin in BORNES:
        return BORNES[chemin]
    if chemin.startswith("revenus.") and chemin.endswith("_pct"):
        return _BORNES_TAUX_REVENUS
    return _BORNES_PAR_DEFAUT


def _hors_bornes(chemin: str, valeur: float) -> str | None:
    basse, haute = _bornes(chemin)
    if valeur < basse or (haute is not None and valeur > haute):
        return f"entre {basse} et {haute}" if haute is not None else f"au moins {basse}"
    return None


def defauts() -> dict[str, Any]:
    """Une COPIE des valeurs par défaut : l'appelant les fusionne et les
    modifie sans toucher au dictionnaire du module."""
    return deepcopy(DEFAUTS)


def fusionner(
    surcharges: dict[str, Any] | None, plateforme: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Les paramètres effectifs : les défauts, écrasés clé à clé par le
    réglage CENTRAL de la plateforme (l'administrateur de la plateforme,
    pour tous les cabinets), puis par les
    surcharges du cabinet, qui priment quand il en a posé. Fusion en profondeur sur trois niveaux
    (le troisième : les blocs d'abattement), ce qui
    suffit à la forme du dictionnaire et évite qu'un cabinet qui ne règle
    qu'un seul taux perde tous les autres.

    Une clé inconnue est IGNORÉE : un réglage périmé ne doit pas entrer dans
    un calcul sous un nom que plus personne ne lit. Les `CHEMINS_PLATEFORME`
    (barème de l'impôt et son année) ne se lisent jamais dans la
    couche d'un cabinet.
    """
    effectifs = defauts()
    for couche, du_cabinet in ((plateforme, False), (surcharges, True)):
        for cle, valeur in (couche or {}).items():
            if cle not in effectifs:
                continue
            if isinstance(effectifs[cle], dict) and isinstance(valeur, dict):
                for sous_cle, sous_valeur in valeur.items():
                    if sous_cle not in effectifs[cle]:
                        continue
                    if du_cabinet and f"{cle}.{sous_cle}" in CHEMINS_PLATEFORME:
                        continue
                    defaut = effectifs[cle][sous_cle]
                    if isinstance(defaut, dict) and isinstance(sous_valeur, dict):
                        # Un bloc d'abattement réglé en partie garde ses autres
                        # clés (`{"abattement_pct": 40}` seul perdait le
                        # plancher, et une clé manquante levait).
                        defaut.update({k: v for k, v in sous_valeur.items() if k in defaut})
                    else:
                        effectifs[cle][sous_cle] = sous_valeur
            elif not isinstance(effectifs[cle], dict) and not isinstance(valeur, dict):
                effectifs[cle] = valeur
    return effectifs


class ValeurInvalide(ValueError):
    """Les surcharges refusées, chemin pointé -> motif lisible."""

    def __init__(self, motifs: dict[str, str]) -> None:
        super().__init__("paramètres invalides")
        self.motifs = motifs


_REFUSE = object()


def valider_surcharges(surcharges: dict[str, Any], plateforme: bool = False) -> dict[str, Any]:
    """Les surcharges retenues, validées CONTRE LA FORME DES DÉFAUTS, ou
    `ValeurInvalide`.

    Deux contrôles. Le GENRE : un scalaire sous un chapitre écrasait le dict
    stocké puis était ignoré de `fusionner` (réglage perdu sans un mot), et
    une chaîne stockée levait dans chaque calcul à la lecture. Les BORNES :
    jamais négatif, plafond là où `BORNES` en pose un.

    `plateforme` faux (le PUT d'un cabinet) : les `CHEMINS_PLATEFORME`
    (barème et année du barème) sont refusés.

    **`None` garde son sens d'effacement aux deux premiers niveaux** (ceux
    que la fusion du PUT lit) ; plus profond, la fusion remplace le bloc
    entier, un `None` s'y serait STOCKÉ - refusé, le retour au défaut d'un
    bloc passe par `None` sur le bloc. Clé inconnue ignorée, comme partout.
    """
    retenues: dict[str, Any] = {}
    motifs: dict[str, str] = {}
    for cle, valeur in (surcharges or {}).items():
        if cle not in DEFAUTS:
            continue
        if not plateforme and isinstance(valeur, dict):
            # Le barème et son année ne se règlent qu'au niveau de la
            # plateforme (`CHEMINS_PLATEFORME`), même un `None` est refusé.
            reserves = {k for k in valeur if f"{cle}.{k}" in CHEMINS_PLATEFORME}
            motifs.update({f"{cle}.{k}": MOTIF_PLATEFORME for k in reserves})
            valeur = {k: v for k, v in valeur.items() if k not in reserves}
        if valeur is None:
            retenues[cle] = None
            continue
        retenue = _selon_le_defaut(DEFAUTS[cle], valeur, cle, motifs, niveau=1)
        if retenue is not _REFUSE:
            retenues[cle] = retenue
    if motifs:
        raise ValeurInvalide(motifs)
    return retenues


def _selon_le_defaut(
    defaut: Any, valeur: Any, chemin: str, motifs: dict[str, str], niveau: int
) -> Any:
    if isinstance(defaut, dict):
        if not isinstance(valeur, dict):
            motifs[chemin] = "objet attendu"
            return _REFUSE
        retenu: dict[str, Any] = {}
        for sous_cle, sous_valeur in valeur.items():
            if sous_cle not in defaut:
                continue
            sous_chemin = f"{chemin}.{sous_cle}"
            if sous_valeur is None:
                if niveau >= 2:
                    motifs[sous_chemin] = "nombre attendu"
                    continue
                retenu[sous_cle] = None
                continue
            sous_retenu = _selon_le_defaut(
                defaut[sous_cle], sous_valeur, sous_chemin, motifs, niveau + 1
            )
            if sous_retenu is not _REFUSE:
                retenu[sous_cle] = sous_retenu
        return retenu
    if isinstance(defaut, list):
        # Le barème : une liste de tranches {jusqu_a_euros, taux_pct}, la
        # dernière sans plafond (`jusqu_a_euros` nul).
        # Seuils strictement croissants et positifs, la
        # dernière tranche SEULE sans plafond ; l'escalier de la fiche les
        # multiplie par le nombre de parts.
        if not isinstance(valeur, list) or not valeur:
            motifs[chemin] = "liste de tranches attendue"
            return _REFUSE
        precedent: float | None = None
        for rang, tranche in enumerate(valeur):
            if not isinstance(tranche, dict):
                motifs[f"{chemin}[{rang}]"] = "objet attendu"
                continue
            plafond = tranche.get("jusqu_a_euros", _REFUSE)
            taux = tranche.get("taux_pct")
            derniere = rang == len(valeur) - 1
            cle_plafond = f"{chemin}[{rang}].jusqu_a_euros"
            if plafond is _REFUSE or (
                plafond is not None and not _nombre(plafond)
            ):
                motifs[cle_plafond] = "nombre ou null attendu"
            elif derniere and plafond is not None:
                motifs[cle_plafond] = "la dernière tranche est sans plafond (null)"
            elif not derniere and plafond is None:
                motifs[cle_plafond] = "nombre attendu"
            elif plafond is not None and plafond <= 0:
                motifs[cle_plafond] = "supérieur à 0"
            elif plafond is not None and precedent is not None and plafond <= precedent:
                motifs[cle_plafond] = "supérieur au seuil précédent"
            if _nombre(plafond):
                precedent = plafond
            if not _nombre(taux):
                motifs[f"{chemin}[{rang}].taux_pct"] = "nombre attendu"
            elif motif := _hors_bornes(f"{chemin}[{rang}].taux_pct", taux):
                motifs[f"{chemin}[{rang}].taux_pct"] = motif
        return valeur
    if not _nombre(valeur):
        motifs[chemin] = "nombre attendu"
        return _REFUSE
    if chemin in ENTIERS and valeur != int(valeur):
        motifs[chemin] = "entier attendu"
        return _REFUSE
    if motif := _hors_bornes(chemin, valeur):
        motifs[chemin] = motif
        return _REFUSE
    return valeur


def _nombre(valeur: Any) -> bool:
    # `True` est un entier en Python : sans ce test, un booléen entrerait
    # dans les calculs comme 1.
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def lire(parametres: dict[str, Any], chemin: str) -> Any:
    """La valeur d'un chemin pointé (`retraite.rendement_annuel_pct`)."""
    courant: Any = parametres
    for morceau in chemin.split("."):
        if not isinstance(courant, dict) or morceau not in courant:
            return None
        courant = courant[morceau]
    return courant


def hypotheses_de_rendu(parametres: dict[str, Any]) -> list[dict[str, Any]]:
    """Les hypothèses telles qu'un document les imprime en pied de page :
    libellé et valeur, dans l'ordre d'affichage.

    `defaut` voyage avec (pour l'écran de réglage) : sans lui, un
    champ vidé revenait à une valeur que rien n'annonçait, et le conseiller
    n'avait aucun moyen de savoir ce qu'il abandonnait. C'est la valeur du
    MODULE, jamais celle du cabinet - c'est là qu'on retombe en effaçant.
    Un pied de page qui n'en veut pas lit `libelle` et `valeur`, comme avant.
    """
    references = defauts()
    return [
        {
            "cle": chemin,
            "libelle": libelle,
            "valeur": lire(parametres, chemin),
            "defaut": lire(references, chemin),
            # Les bornes que le PUT applique ; `max` nul = sans plafond.
            "min": _bornes(chemin)[0],
            "max": _bornes(chemin)[1],
        }
        for chemin, libelle in HYPOTHESES_AFFICHEES
    ]
