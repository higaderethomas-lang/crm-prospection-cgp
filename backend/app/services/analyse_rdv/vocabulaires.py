"""Vocabulaires fermés et registre des champs FicheData.

Le front fait cahier des charges : chaque valeur ci-dessous reprend MOT
POUR MOT (accents compris) les unions TS et listes d'options de
`frontend/src/pages/FicheClient.tsx`. Le prompt impose ces valeurs
exactes, et le code REJETTE toute valeur hors vocabulaire (champ ignoré) :
l'extraction ne corrompt jamais le bilan.
"""

# --- Vocabulaires du front (FicheClient.tsx) -------------------------------

CIVILITES = ("M.", "Mme")
# Dans l'ordre et aux libellés du front. Le registre REJETTE toute valeur hors liste : sans
# cette reprise, l'analyse d'un rendez-vous qui entend « on vit ensemble depuis dix ans »
# jetterait la réponse en silence.
SITUATIONS_MATRIMONIALES = (
    "Aucune relation",
    "Célibataire",
    "Cohabitation",
    "Décédé(e)",
    "Divorce en cours",
    "Divorcé(e)",
    "En couple",
    "Marié(e)",
    "Pacsé(e)",
    "Partenariat domestique",
    "Remarié(e)",
    "Séparé(e)",
    "Union civile",
    "Union libre",
    "Veuf(ve)",
)
# La liste de `frontend/src/lib/regimes-matrimoniaux.ts`, fermée comme le
# code civil (onze régimes).
REGIMES_MATRIMONIAUX = (
    "Communauté réduite aux acquêts",
    "Séparation de biens",
    "Séparation de biens avec société d'acquêts",
    "Participation aux acquêts",
    "Participation aux acquêts franco-allemande",
    "Communauté universelle",
    "Communauté universelle avec attribution intégrale au survivant",
    "Communauté de meubles et acquêts",
    "Régime étranger",
    "PACS - séparation des patrimoines",
    "PACS - indivision",
)
STATUTS_PRO = (
    "Salarié(e)",
    "TNS",
    "Fonctionnaire",
    "Dirigeant(e) de société",
    "Profession libérale",
    "Demandeur d'emploi",
    "Retraité(e)",
    "Sans activité",
)
# Les objectifs de l'onglet
# Objectifs d'une PERSONNE PHYSIQUE, mot pour mot. Jumelle de
# `OBJECTIFS_PERSONNE_PHYSIQUE` (frontend/src/lib/objectifs.ts), gardée par
# `test_le_vocabulaire_est_celui_de_l_onglet_objectifs` : une liste
# divergente laisserait l'onglet vide alors que le client a dit ses objectifs.
OBJECTIFS = (
    "Préparer sa retraite",
    "Réduire sa fiscalité",
    "Faire fructifier un capital",
    "Percevoir des revenus complémentaires",
    "Acquérir sa résidence principale ou secondaire",
    "Investir dans l'immobilier locatif",
    "Protéger sa famille",
    "Préparer la transmission de son patrimoine",
    "Financer un projet",
    "Diversifier son patrimoine",
)

# Les anciens libellés : encore produits par habitude, et portés par
# des fiches déjà remplies. « Optimiser la trésorerie
# d'entreprise » n'a pas d'équivalent pour une personne physique.
OBJECTIFS_ANCIENS = {
    "Préparer la retraite": "Préparer sa retraite",
    "Réduire la fiscalité": "Réduire sa fiscalité",
    "Protéger la famille / Prévoyance": "Protéger sa famille",
    "Constituer un capital": "Faire fructifier un capital",
    "Constituer un capital pour les enfants": "Préparer la transmission de son patrimoine",
    "Générer des revenus complémentaires": "Percevoir des revenus complémentaires",
    "Transmettre le patrimoine": "Préparer la transmission de son patrimoine",
    "Diversifier les placements": "Diversifier son patrimoine",
    "Financer un projet immobilier": "Financer un projet",
}

# Une formulation proche d'un objectif proposé (« préparer ma retraite »,
# « payer moins d'impôts ») : mots-clés lus dans l'ORDRE, le premier qui
# répond gagne. La protection passe avant la transmission (« protéger mes
# enfants » n'est pas transmettre) ; le locatif et la résidence avant le
# projet générique.
_OBJECTIF_PAR_MOTS = (
    (("retraite",), "Préparer sa retraite"),
    (("fiscal", "impot", "impots", "defiscalis"), "Réduire sa fiscalité"),
    (("proteger", "protection", "prevoyance"), "Protéger sa famille"),
    (("transmettre", "transmission", "succession", "heritage", "donation"),
     "Préparer la transmission de son patrimoine"),
    (("locatif", "locative", "investissement immobilier", "investir dans l immobilier"),
     "Investir dans l'immobilier locatif"),
    (("residence principale", "residence secondaire", "residence"),
     "Acquérir sa résidence principale ou secondaire"),
    (("revenus complementaires", "complement de revenu", "revenu complementaire", "rente",
      "revenus supplementaires", "revenus reguliers"),
     "Percevoir des revenus complémentaires"),
    (("diversifi",), "Diversifier son patrimoine"),
    (("fructifier", "valoriser", "capitaliser", "constituer un capital", "faire travailler",
      "faire grossir"), "Faire fructifier un capital"),
    (("financer", "projet"), "Financer un projet"),
)


def _plat(texte: str) -> str:
    """Minuscules, sans accent, apostrophes et ponctuation en espaces."""
    import unicodedata

    sans_accent = unicodedata.normalize("NFD", texte).encode("ascii", "ignore").decode("ascii")
    return " ".join("".join(c if c.isalnum() else " " for c in sans_accent.lower()).split())


def objectif_de_l_ecran(texte: object) -> str | None:
    """L'objectif de l'onglet Objectifs le plus proche de ce que l'analyse a
    compris, ou None si aucun ne l'est (le client parle d'autre chose : ça
    va dans `objectifsPrecisions`, pas dans une ligne au hasard).

    Exact (accents et casse indifférents), puis ancien libellé, puis
    mots-clés."""
    if not isinstance(texte, str) or not texte.strip():
        return None
    plat = _plat(texte)
    for libelle in OBJECTIFS:
        if _plat(libelle) == plat:
            return libelle
    for ancien, nouveau in OBJECTIFS_ANCIENS.items():
        if _plat(ancien) == plat:
            return nouveau
    mots = f" {plat} "
    for cles, libelle in _OBJECTIF_PAR_MOTS:
        if any(f" {cle}" in mots for cle in cles):
            return libelle
    return None
HORIZONS = (
    "Court terme (< 3 ans)",
    "Moyen terme (3-8 ans)",
    "Long terme (> 8 ans)",
)
# Vocabulaires de l'ancienne carte ESG, plus PROPOSÉS : ils restent ici parce que des fiches
# déjà remplies portent ces valeurs et que le jour où l'on voudra les relire, c'est cette
# liste qui dit ce qu'elles voulaient dire. Le questionnaire de durabilité a son propre
# référentiel, fermé et différent (`services/questionnaire_esg.py`).
ESG_IMPORTANCES = ("Pas important", "Secondaire", "Important", "Prioritaire")
ESG_EXCLUSIONS = (
    "Énergies fossiles",
    "Armement",
    "Tabac",
    "Jeux d'argent",
    "Nucléaire",
    "Tests sur animaux",
)
TYPES_IMMOBILIER = (
    "Résidence principale",
    "Résidence secondaire",
    "Investissement locatif",
    "SCPI",
    "Autre",
)
# Les mêmes que les blocs de la fiche (`lib/bilan-patrimoine`). Un type hors de
# cette liste devient « Autre »
# (`_normaliser_types`) : une catégorie ajoutée à l'écran et pas ici serait
# silencieusement écrasée à chaque analyse de rendez-vous.
TYPES_PLACEMENT = (
    # Les blocs de `lib/bilan-patrimoine`, dont le CAT et les supports financiers.
    "CAT (compte à terme)",
    "Compte-titres ordinaire (CTO)",
    "PEA-PME",
    "PEE (plan d'épargne entreprise)",
    "Actions",
    "Obligations",
    "Compte courant",
    "LEP",
    "Compte sur livret",
    "CEL",
    "Livret jeune",
    "PEE",
    "PER individuel",
    "PERCO",
    "PERP",
    "Madelin",
    "Article 82",
    "Article 83 (PERO)",
    "Matières premières",
    "Objets d'art et de collection",
    "Autre actif",
    # Les types d'avant restent reconnus.
    "Compte de dépôt / courant",
    "Livret A",
    "LDDS",
    "PEL",
    "Assurance-vie",
    "Contrat de capitalisation",
    "Prévoyance",
    "PER",
    "Épargne salariale (PEE, PERCO)",
    "Compte-titres",
    "PEA",
    "Compte en nominatif",
    "Private Equity",
    "Crowdfunding",
    "Crypto-actifs",
    "Pierre-papier (SCPI, OPCI)",
    "Produits agricoles et forestiers",
    "Défiscalisation immobilière",
    "Défiscalisation financière",
    "Exotique",
    "Autre",
)
# Les options exactes du Select TMI du front (FicheClient, Fiscalité).
TMI = ("0%", "11%", "30%", "41%", "45%")
TYPES_CREDIT = (
    "Immobilier RP",
    "Immobilier locatif",
    "Consommation",
    "Professionnel",
    "Autre",
)

# --- Registre des champs scalaires (clé FicheData en dot-path) --------------
#
# Les montants qui se saisissent en TROIS cases (liquidites, effortEpargneMensuel et cinq
# des six charges) restent proposés SOUS LEUR NOM HISTORIQUE, celui de la case COMMUNE.
# C'est la seule cible honnête : un transcript dit « ils ont 200 000 de liquidités », il ne
# dit pas de qui. Le conseiller répartit ensuite dans les trois cases s'il le veut, et le
# total ne bouge pas puisqu'il les somme. Même règle pour les pièces lues : un avis
# d'imposition ou une taxe foncière parle du foyer.
# Genre de champ : pilote la validation et l'application.
# - "texte"           : chaîne libre (les nombres dits sont recopiés en chaîne)
# - "vocabulaire"     : valeur EXACTE d'un vocabulaire fermé, sinon rejet
# - "booleen"         : bool JSON
# - "montant"         : nombre -> chaîne entière, sans conversion de période
# - "montant_annuel"  : champ ANNUEL ; un montant dit au mois est multiplié
#                       par 12 en code (jamais par le modèle)
# - "montant_mensuel" : champ MENSUEL ; un montant dit à l'année est divisé
#                       par 12, arrondi entier

_CHAMPS_PERSONNE: dict[str, tuple] = {
    "civilite": ("vocabulaire", CIVILITES),
    "nom": ("texte", None),
    "nomNaissance": ("texte", None),
    "prenom": ("texte", None),
    "dateNaissance": ("texte", None),
    "lieuNaissance": ("texte", None),
    "nationalite": ("texte", None),
    "telephone": ("texte", None),
    "email": ("texte", None),
    "statutPro": ("vocabulaire", STATUTS_PRO),
    "profession": ("texte", None),
    "employeur": ("texte", None),
    "secteurActivite": ("texte", None),
    "revenuAnnuel": ("montant_annuel", None),
}

CHAMPS_SCALAIRES: dict[str, tuple] = {
    **{f"personne1.{cle}": genre for cle, genre in _CHAMPS_PERSONNE.items()},
    **{f"personne2.{cle}": genre for cle, genre in _CHAMPS_PERSONNE.items()},
    "situationMatrimoniale": ("vocabulaire", SITUATIONS_MATRIMONIALES),
    "regimeMatrimonial": ("vocabulaire", REGIMES_MATRIMONIAUX),
    "personnesACharge": ("texte", None),
    "adresse": ("texte", None),
    "codePostal": ("texte", None),
    "ville": ("texte", None),
    "residencePrincipaleLocataire": ("booleen", None),
    "loyerRP": ("montant_mensuel", None),
    "liquidites": ("montant", None),
    # La société : trois champs entendus, UNE ligne écrite.
    # `application.appliquer_societe` les recompose en ligne de la liste
    # `societes` et les dédoublonne par le nom. Pas de `detientSociete` : la
    # liste dit ce que la case disait, un booléen seul ne décrit aucune
    # entreprise.
    #
    # LE TRANSCRIPT NE LES PROPOSE PAS : un client peut citer plusieurs
    # sociétés (sa SAS et sa SCI), et le prompt patrimoine les rend en
    # LISTE. Ces trois clés restent au registre pour la lecture d'un Kbis
    # (`routers/depot`), qui parle bien d'UNE
    # société, et pour qu'un modèle qui les rendrait encore ne soit pas perdu.
    "nomSociete": ("texte", None),
    "formeSociete": ("texte", None),
    "valorisationSociete": ("montant", None),
    "impotRevenu": ("montant_annuel", None),
    "taxeFonciere": ("montant_annuel", None),
    # Les deux suivants sont ANNUELS : le front les somme dans la carte
    # « Charges annuelles du foyer » (chargesEmprunt y est même étiqueté
    # « (annuel) »).
    "chargesEmprunt": ("montant_annuel", None),
    "loyerCharges": ("montant_annuel", None),
    "pensionsAlimentaires": ("montant_annuel", None),
    # Rendue par le modèle sous cette clé, mais ÉCRITE EN LIGNE de `autresChargesLignes` par
    # l'application : l'écran n'affiche l'ancienne clé scalaire que comme « Autre (ancienne
    # saisie) ».
    "autresCharges": ("montant_annuel", None),
    "tmi": ("vocabulaire", TMI),
    "revenuFiscalReference": ("montant", None),
    "nbParts": ("texte", None),
    # Cibles de l'avis d'imposition, au registre
    # pour que leur acceptation les type. Le prompt de l'analyse des RDV
    # demande `nbPartsSaisi` (les parts dites), pas `revenuImposable`.
    "revenuImposable": ("montant", None),
    "nbPartsSaisi": ("texte", None),
    "ifi": ("booleen", None),
    "ifiMontant": ("montant", None),
    "dispositifsFiscaux": ("texte", None),
    # Questionnaire investisseur (prompt 3). q2* : personne 2, SEULEMENT si
    # le conjoint parle explicitement au rendez-vous.
    # `horizonPlacement` N'EST PAS DANS CE REGISTRE : l'horizon vit par
    # LIGNE d'objectif, l'écran n'a pas de case pour un
    # horizon unique de fiche, et une proposition qui vise une case
    # inexistante est un cul-de-sac - le bandeau la propose, le conseiller
    # clique « corriger », et l'onglet Objectifs ne montre rien à corriger.
    # `HORIZONS` reste le vocabulaire des horizons, lu par l'écran.
    # **Point ouvert** : apprendre à l'analyse à poser l'horizon et le
    # montant sur chaque ligne, à trancher.
    "objectifsPrecisions": ("texte", None),
    # ABSENTS : q1Risque / q1Connaissances / q1PerteMax et leurs jumeaux
    # q2*. Ces champs relèvent du questionnaire investisseur, que le
    # conseiller remplit AVEC le client en rendez-vous.
    # Proposer un profil de risque déduit d'un transcript quand le vrai
    # questionnaire se remplit dans la même heure n'aurait rien apporté et
    # aurait proposé des valeurs vers des champs que l'écran n'affiche
    # pas. Le profil se calcule des réponses, côté serveur.
    # ABSENTS aussi, même raison : `esgImportance` et `esgPrecisions`
    # (l'ancienne carte ESG), qui relèvent du questionnaire de durabilité.
    # L'écran ne les montre pas, une proposition vers eux n'aurait donc plus d'endroit
    # où être corrigée. Et le questionnaire pose la question au client
    # plutôt que de la déduire d'un transcript : « pas de préférence » est
    # une réponse tracée, pas une absence de mention en rendez-vous.
}

# Choix multiples : l'analyse AJOUTE, elle ne retire jamais (un objectif
# établi à un rendez-vous précédent ne disparaît pas parce que le client
# n'en reparle pas).
CHAMPS_LISTES_MULTI: dict[str, tuple] = {
    "objectifs": OBJECTIFS,
    # Pas d'`esgExclusions` : les exclusions se
    # cochent dans le questionnaire de durabilité, sur un vocabulaire
    # fermé qui n'est pas celui-ci.
}

# Expériences d'investissement : VIDE, même raison que les champs de
# profil ci-dessus (elles relèvent du questionnaire investisseur). Le tuple reste pour que les
# appelants n'aient pas à traiter son absence : une analyse ne propose
# simplement plus rien sur ce terrain.
CHAMPS_EXPERIENCE: tuple[str, ...] = ()

MOIS_PAR_AN = 12


# --- La fiche PERSONNE MORALE (blocs 03 à 06) --------------------------------
#
# Second registre, disjoint du précédent : un extracteur propre à la
# personne morale. Les deux fiches ne
# stockent PAS la même chose : un bilan de particulier a un état civil, un
# foyer, des placements ; une fiche société a un objet social, un régime
# fiscal, une trésorerie et des dettes. Verser l'un dans l'autre écrirait
# un état civil dans une société, et son miroir d'identité la renommerait.
#
# Mêmes valeurs MOT POUR MOT que `frontend/src/components/societe/donnees.ts`,
# qui les tient de la fiche société prospect (PDF). Une valeur hors
# vocabulaire est rejetée, comme partout ici.

REGIMES_FISCAUX = (
    "PM patrimoniale soumise à l'IS",
    "PM non patrimoniale soumise à l'IS",
    "Société de personne « translucide »",
    "PM sans but lucratif soumise à l'IS",
)
IMPOSITION_ASSOCIES = ("Associés imposés à l'IS", "Associés imposés à l'IR")

SUPPORTS_TRESORERIE = (
    "Compte courant bancaire",
    "Compte à terme / DAT",
    "Livret ou compte rémunéré",
    "OPCVM monétaires",
    "Compte-titres",
    "Contrat de capitalisation existant",
    "Autre",
)
HORIZONS_EXCEDENT = (
    "Moins d'1 an",
    "1 à 3 ans",
    "3 à 5 ans",
    "5 à 8 ans",
    "Plus de 8 ans",
    "Non défini",
)
CONCOURS_DETTE = (
    "Emprunt bancaire 1",
    "Emprunt bancaire 2",
    "Crédit-bail mobilier",
    "Crédit-bail immobilier",
    "Découvert autorisé",
    "Affacturage / Dailly",
    "Prêt garanti par l'État",
    "Dette d'acquisition (LBO)",
    "Autre",
)
OBJECTIFS_CONTRAT = (
    "Valoriser une trésorerie structurellement excédentaire",
    "Constituer une réserve de sécurité rémunérée",
    "Améliorer le résultat de l'entreprise",
    "Utiliser le contrat comme instrument de garantie",
    "Arbitrer entre distribuer et capitaliser",
    "Faire de la holding un véhicule d'investissement à part entière",
    "Se constituer des revenus complémentaires",
    "Se constituer un capital hors de l'entreprise opérationnelle",
    "Diversifier hors immobilier",
)

# Les scalaires de `DonneesSociete`, blocs 03 (identification et
# qualification fiscale), 04 (trésorerie, ses deux totaux et son horizon),
# 05 (dettes, son total et son commentaire) et 06 (objectifs de
# l'opération).
#
# LE BLOC 02 N'Y EST PAS, et c'est voulu : la qualification et les exercices
# se saisissent dans l'audit du DIRIGEANT (fiche physique) et se lisent ici.
# Les proposer sur la fiche société créerait une double saisie.
#
# `objetPlacementPresent` et `pouvoirsSuffisants` sont du TEXTE et non un
# booléen : le front les saisit en `Oui / Non` libres, et un booléen rendu
# là s'afficherait « true » dans une case qui attend un mot.
CHAMPS_SOCIETE_FICHE: dict[str, tuple] = {
    # 03 - compléments d'identification et qualification fiscale
    "codeApe": ("texte", None),
    "effectif": ("texte", None),
    "telephone": ("texte", None),
    "email": ("texte", None),
    "objetSocial": ("texte", None),
    "objetPlacementPresent": ("texte", None),
    "qualiteRepresentant": ("texte", None),
    "pouvoirsSuffisants": ("texte", None),
    "regimeFiscal": ("vocabulaire", REGIMES_FISCAUX),
    "impositionAssocies": ("vocabulaire", IMPOSITION_ASSOCIES),
    # 04 - trésorerie et capacité de placement
    "tresorerieTotale": ("montant", None),
    "excedentAReorienter": ("montant", None),
    "horizonExcedent": ("vocabulaire", HORIZONS_EXCEDENT),
    # 05 - dettes financières et engagements
    "totalDettes": ("montant", None),
    "commentaireDettes": ("texte", None),
    # 06 - objectifs de l'opération. L'OBJECTIF N° 1 RETENU, SON HORIZON ET SON MONTANT NE
    # SONT PAS DES SCALAIRES : ce sont les colonnes d'un tableau à N lignes, et la part de
    # trésorerie engagée a été retirée de l'écran avec eux. Une extraction ne propose que ce
    # qu'un écran sait montrer ; l'analyse ne les propose donc plus. Ce que le rendez-vous
    # dit des objectifs de la société se coche toujours dans `objectifsContrat`, juste en
    # dessous.
    "motsDuClient": ("texte", None),
}

# Choix multiples de la fiche société : même règle qu'ailleurs, l'analyse
# AJOUTE et ne retire jamais.
CHAMPS_SOCIETE_LISTES: dict[str, tuple] = {
    "objectifsContrat": OBJECTIFS_CONTRAT,
}
