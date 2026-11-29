"""Le moteur LCB-FT : couperets du mémo, score, trois issues.

SOURCE UNIQUE des questions du RLAB 1, des cas qui déclenchent le RLAB 2 et
du barème. Transcrit du mémo LCB-FT interne du cabinet (hors dépôt).

En code et pas en YAML, même choix que les trois autres questionnaires
et que le référentiel des pièces : un seul cabinet, une source versionnée
avec le moteur qui la lit.

**LE MÉMO EST BOOLÉEN, PAS SCORÉ.** Il ne connaît que deux niveaux et une
liste de cas : « RLAB 2 dès qu'un cas de la liste s'applique ». Le score est
un ajout de l'application. D'où
l'architecture en deux temps, qui est tout le module :

1. **LES COUPERETS D'ABORD.** Chaque cas du mémo bascule à lui seul, quel que
   soit le score. Un score additif où « PPE » vaudrait des points pourrait
   passer sous le seuil au premier réglage de barème, et personne ne verrait
   qu'une obligation réglementaire vient d'être désarmée.
2. **LE SCORE ENSUITE**, pour graduer ce que les couperets n'ont pas tranché :
   les points d'attention du mémo qui ne sont PAS des déclencheurs
   (relation à distance, secteur sensible, cohérence du patrimoine).

**LE BARÈME EST INDICATIF**, comme celui du questionnaire Risque : les
valeurs ci-dessous sont un premier jet, la validation par le responsable
LCB-FT du cabinet reste due.

**LE MOT « refus_propose » EST LE SUJET** : l'outil propose, un humain ferme
une relation. Renommer cette valeur en « refus » ferait de l'écran une
décision automatique de rupture commerciale.
"""

from dataclasses import dataclass, field


# --- Les trois issues -------------------------------------------------------

NIVEAUX: tuple[str, ...] = ("normale", "renforcee", "refus_propose")

LIBELLES_NIVEAU: dict[str, str] = {
    "normale": "Vigilance normale",
    "renforcee": "Vigilance renforcée",
    "refus_propose": "Refus d'accompagnement proposé",
}

# Gravité croissante : c'est cet ordre qui départage quand plusieurs couperets
# mordent en même temps. Le plus grave gagne, et tous les motifs restent
# écrits - en perdre un appauvrirait l'examen renforcé.
GRAVITE: dict[str, int] = {niveau: rang for rang, niveau in enumerate(NIVEAUX)}

# Seuil de bascule du SCORE seul. Indicatif (cf. en-tête).
SEUIL_RENFORCEE = 5


# --- Le référentiel des questions ------------------------------------------
#
# Les `cle` sont le contrat avec la base : elles atterrissent dans
# `questionnaire_envoi.reponses`, recopiées et figées. Les renommer
# réécrirait le sens des dossiers déjà validés.


def _q(
    cle: str,
    question: str,
    type: str,
    options=(),
    obligatoire=True,
    si: tuple[str, tuple] | None = None,
) -> dict:
    return {
        "cle": cle,
        "question": question,
        "type": type,
        "options": options,
        "obligatoire": obligatoire,
        # `si` : la question n'existe que quand une autre réponse vaut l'une
        # de ces valeurs, et elle est alors OBLIGATOIRE. Hors
        # condition, elle n'est ni posée ni exigée.
        "si": si,
    }


RESIDENCES: tuple[tuple[str, str], ...] = (
    ("france", "France"),
    ("ue_eee", "Union européenne ou EEE, hors France"),
    ("hors_ue", "Hors Union européenne"),
)

# Les deux listes du GAFI n'ont pas la même conséquence, et les confondre
# serait une faute : l'appel à l'action appelle des contre-mesures, la
# surveillance renforcée appelle de la vigilance.
#
# DÉCLARÉ, PAS DÉDUIT D'UNE LISTE EN DUR. Les listes GAFI et UE changent
# plusieurs fois par an ; une liste de pays figée ici serait fausse quelques
# mois plus tard sans que rien ne le dise, et c'est le mémo lui-même qui
# demande au conseiller de la connaître.
# raccourci: la question porte la charge de connaître la liste. Plafond : un
# conseiller qui l'ignore répond « aucun » de bonne foi. Upgrade : brancher la
# liste UE publiée (règlement délégué), et ne garder la question qu'en repli.
PAYS_LISTES: tuple[tuple[str, str], ...] = (
    ("aucun", "Aucun"),
    ("surveillance_renforcee", "Liste de surveillance renforcée (GAFI / UE)"),
    ("appel_action", "Liste d'appel à l'action (contre-mesures)"),
)

PPE_CAS: tuple[tuple[str, str], ...] = (
    ("non", "Non"),
    ("client", "Le client lui-même"),
    ("proche", "Un membre de sa famille ou un proche"),
    ("beneficiaire_effectif", "Un bénéficiaire effectif"),
)

SITUATIONS: tuple[tuple[str, str], ...] = (
    ("salarie", "Salarié"),
    ("independant", "Indépendant"),
    ("dirigeant", "Dirigeant"),
    ("retraite", "Retraité"),
    ("sans_activite", "Sans revenu d'activité"),
    ("etudiant", "Étudiant"),
)

ORIGINES_FONDS: tuple[tuple[str, str], ...] = (
    ("revenus_activite", "Revenus d'activité"),
    ("epargne", "Épargne constituée"),
    ("cession_actifs", "Cession d'actifs"),
    ("succession_donation", "Succession ou donation"),
    ("indemnite", "Indemnité"),
    ("autre", "Autre"),
)

JUSTIFICATION_ORIGINE: tuple[tuple[str, str], ...] = (
    ("oui", "Justifiée, pièce au dossier"),
    ("non", "Pas encore justifiée"),
    ("refus", "Le client refuse de justifier"),
)

ENTREES_RELATION: tuple[tuple[str, str], ...] = (
    ("face_a_face", "En face à face"),
    ("distance", "À distance"),
)

COHERENCES: tuple[tuple[str, str], ...] = (
    ("coherent", "Cohérent avec les revenus et le patrimoine déclarés"),
    ("a_expliquer", "À expliquer"),
    ("incoherent", "Incohérent"),
)

# L'état du criblage au moment du contrôle, RECOPIÉ dans les réponses par
# l'écran plutôt que relu à la lecture : la ligne figée doit dire ce que le
# registre disait CE JOUR-LÀ.
CRIBLAGE: tuple[tuple[str, str], ...] = (
    ("aucune_correspondance", "Aucune correspondance"),
    ("correspondance_a_lever", "Correspondance à lever"),
    ("correspondance_retenue", "Correspondance retenue"),
    ("indisponible", "Registre indisponible ou périmé"),
)

# La gravité de chaque état de criblage, celle que le scorer lui donne plus bas
# et pas une autre : « aucune correspondance » ne pose aucun couperet, une
# correspondance ouverte comme un registre indisponible posent une vigilance
# renforcée, une correspondance retenue propose le refus. Un test la confronte
# au scorer, pour qu'elle ne dérive pas de lui.
#
# À QUOI ELLE SERT : `lcbft_controle` refuse une réponse `gel_avoirs` MOINS
# sévère que le criblage en cours de validité. L'écran
# préremplit la question puis la rend éditable ; sans cette comparaison, une
# correspondance retenue se figeait en « aucune correspondance » et un refus
# proposé redevenait une vigilance normale, sans trace.
GRAVITE_CRIBLAGE: dict[str, int] = {
    "aucune_correspondance": 0,
    "correspondance_a_lever": 1,
    "indisponible": 1,
    "correspondance_retenue": 2,
}

QUESTIONS: tuple[dict, ...] = (
    _q("identite_verifiee", "Pièce d'identité en cours de validité vérifiée", "bool"),
    _q("residence_fiscale", "Résidence fiscale", "single", RESIDENCES),
    _q(
        "pays_liste",
        "Pays à haut risque : résidence, nationalité ou origine des fonds",
        "single",
        PAYS_LISTES,
    ),
    _q("ppe", "Personne politiquement exposée", "single", PPE_CAS),
    # Ce que l'article R.561-18 du CMF fait connaître d'une personne exposée,
    # et que le seul « oui » tairait : la fonction exercée, et pour un proche le lien qui
    # l'unit au client. Texte libre, posé seulement quand il y a lieu.
    _q(
        "ppe_fonction",
        "Fonction exercée par la personne exposée",
        "texte",
        obligatoire=False,
        si=("ppe", ("client", "proche", "beneficiaire_effectif")),
    ),
    _q(
        "ppe_lien",
        "Lien de la personne exposée avec le client",
        "texte",
        obligatoire=False,
        si=("ppe", ("proche",)),
    ),
    _q("situation_professionnelle", "Situation professionnelle", "single", SITUATIONS),
    _q("origine_fonds", "Origine des fonds et du patrimoine", "single", ORIGINES_FONDS),
    _q(
        "origine_fonds_justifiee",
        "Justification de l'origine des fonds",
        "single",
        JUSTIFICATION_ORIGINE,
    ),
    _q("entree_en_relation", "Entrée en relation", "single", ENTREES_RELATION),
    _q(
        "coherence_patrimoine",
        "Cohérence de l'opération avec les revenus et le patrimoine",
        "single",
        COHERENCES,
    ),
    _q("secteur_activite_sensible", "Secteur d'activité sensible", "bool"),
    _q(
        "tiers_payeur",
        "Paiement ou virement par un tiers, ou tiers bénéficiaire",
        "bool",
    ),
    # Un tiers qui paie ou reçoit se nomme : le « oui » seul relèverait la
    # vigilance sans dire qui.
    _q(
        "tiers_identite",
        "Identité du tiers (nom, prénom, date de naissance ou raison sociale)",
        "texte",
        obligatoire=False,
        si=("tiers_payeur", (True,)),
    ),
    _q(
        "operation_complexe",
        "Opération complexe, atypique ou sans justification économique",
        "bool",
    ),
    _q("gel_avoirs", "Criblage du registre national des gels", "single", CRIBLAGE),
)

_PAR_CLE: dict[str, dict] = {q["cle"]: q for q in QUESTIONS}


def question(cle: str) -> dict:
    """La question du référentiel de cette clé. Une clé inconnue lève `KeyError`
    avec son nom, au lieu d'un `StopIteration` muet à l'impression d'un rapport."""
    return _PAR_CLE[cle]


_OBLIGATOIRES: tuple[str, ...] = tuple(
    q["cle"] for q in QUESTIONS if q["obligatoire"]
)


@dataclass(frozen=True)
class Couperet:
    """Un cas du mémo qui a mordu. `motif` est la clé stable, écrite dans la
    ligne figée ; `libelle` est ce que l'écran montre au conseiller."""

    motif: str
    libelle: str
    niveau: str
    #: Le formulaire RLAB 2 marque ce cas d'un astérisque : un justificatif est
    #: à joindre. Le cas le porte, avec son libellé : rien à tenir synchrone.
    justificatif: bool = False


@dataclass(frozen=True)
class ResultatLcbft:
    """Ce que le CRM reçoit, et qui se fige dans `questionnaire_envoi.score`."""

    niveau: str
    couperets: list[Couperet] = field(default_factory=list)
    score: int = 0
    seuil_renforcee: int = SEUIL_RENFORCEE
    detail_score: list[str] = field(default_factory=list)
    justificatifs_requis: list[str] = field(default_factory=list)
    visio_requise: bool = False
    manquants: list[str] = field(default_factory=list)


def definition_formulaire() -> dict:
    """La définition servie au front : les questions, leurs options, ce qui
    est obligatoire. **Jamais le barème ni le seuil** : le front pose
    les questions, il ne sait pas ce qu'elles pèsent. Sinon le barème se lit
    dans l'onglet réseau, et un client averti compose ses réponses."""
    return {
        "questions": [
            {
                "cle": q["cle"],
                "question": q["question"],
                "type": q["type"],
                "options": [
                    {"code": code, "libelle": libelle} for code, libelle in q["options"]
                ],
                # Une question conditionnelle est obligatoire quand elle est
                # posée : l'écran ne la montre que dans ce cas.
                "obligatoire": q["obligatoire"] or q["si"] is not None,
                "si": (
                    {"cle": q["si"][0], "valeurs": list(q["si"][1])}
                    if q["si"] else None
                ),
            }
            for q in QUESTIONS
        ]
    }


#: Une réponse libre tient en une ligne de dossier, pas en un récit.
LONGUEUR_MAX_TEXTE = 300


def libelles_des_erreurs(cles: list[str]) -> str:
    """Les erreurs de validation dans les MOTS DU FORMULAIRE, jamais les
    clés techniques (« coherence_patrimoine ; entree_en_relation » ne
    s'affichent pas tels quels au CGP). Une clé inconnue du
    référentiel reste telle quelle : mieux vaut un slug qu'un silence."""
    return " ; ".join(
        _PAR_CLE.get(cle, {}).get("question", cle) for cle in sorted(cles)
    )


def conditionnelles_manquantes(reponses: dict) -> list[str]:
    """Les questions conditionnelles dont la condition tient et qui n'ont pas
    de réponse : elles comptent comme des obligatoires manquantes, à la
    validation comme au calcul du niveau."""
    manquantes = []
    for question in QUESTIONS:
        condition = question["si"]
        if condition is None or (reponses or {}).get(condition[0]) not in condition[1]:
            continue
        valeur = (reponses or {}).get(question["cle"])
        if not (isinstance(valeur, str) and valeur.strip()):
            manquantes.append(question["cle"])
    return manquantes


def erreurs_de_validation(reponses: dict) -> list[str]:
    """Clés dont la valeur ne colle pas au référentiel, PLUS les obligatoires
    manquantes.

    **C'est la seule différence de doctrine avec les trois autres
    questionnaires**, où une réponse vide est ignorée. Ici l'absence de
    réponse EST le défaut : « Pas de RLAB = pas d'exécution » (mémo). Une
    ligne opposable ne doit jamais se figer sur un dossier à trous, et c'est
    `valider` qui refuse en 422 sur ce retour.
    """
    reponses = reponses or {}
    fautives: list[str] = []

    for cle in _OBLIGATOIRES:
        if reponses.get(cle) in (None, "", [], {}):
            fautives.append(cle)

    # Les questions conditionnelles (fonction d'une PPE, identité d'un tiers
    # payeur) : obligatoires quand leur condition tient, REFUSÉES
    # quand elle ne tient pas (même règle que les questions d'opération : une
    # réponse sans objet ne se fige pas en silence).
    fautives += conditionnelles_manquantes(reponses)
    for question in QUESTIONS:
        condition = question["si"]
        if condition is None or reponses.get(condition[0]) in condition[1]:
            continue
        if reponses.get(question["cle"]) not in (None, ""):
            fautives.append(question["cle"])

    for cle, valeur in reponses.items():
        question = _PAR_CLE.get(cle)
        if question is None or valeur in (None, "", [], {}):
            continue
        if cle in fautives:
            continue
        if question["type"] == "single":
            if valeur not in {code for code, _ in question["options"]}:
                fautives.append(cle)
        elif question["type"] == "bool":
            if not isinstance(valeur, bool):
                fautives.append(cle)
        elif question["type"] == "texte":
            if not isinstance(valeur, str) or len(valeur) > LONGUEUR_MAX_TEXTE:
                fautives.append(cle)

    return fautives


def cas_de_vigilance(reponses: dict) -> list[Couperet]:
    """Les cas du mémo, un par un. L'ordre est celui du mémo, pas celui de la
    gravité : c'est `GRAVITE` qui tranche le niveau, et garder l'ordre du
    document rend la relecture possible ligne à ligne."""
    trouves: list[Couperet] = []

    def poser(motif: str, libelle: str, niveau: str, justificatif: bool = False) -> None:
        trouves.append(Couperet(motif, libelle, niveau, justificatif))

    # --- Les trois cas qui proposent le refus.
    if reponses.get("pays_liste") == "appel_action":
        poser(
            "pays_appel_action",
            "Pays sur la liste d'appel à l'action du GAFI (contre-mesures)",
            "refus_propose",
        )
    if reponses.get("origine_fonds_justifiee") == "refus":
        poser(
            "origine_fonds_refusee",
            "Le client refuse de justifier l'origine des fonds",
            "refus_propose",
        )
    if reponses.get("gel_avoirs") == "correspondance_retenue":
        poser(
            "gel_avoirs_retenu",
            "Correspondance retenue au registre national des gels",
            "refus_propose",
        )

    # --- Les cas déclencheurs du mémo, souscription. Chacun déclenche SEUL.
    if reponses.get("ppe") not in (None, "", "non"):
        poser(
            "ppe", "Personne politiquement exposée, dès le 1er euro", "renforcee",
            justificatif=True,
        )
    if reponses.get("residence_fiscale") not in (None, "", "france"):
        poser("non_resident", "Opération par un non-résident", "renforcee", justificatif=True)
    if reponses.get("pays_liste") == "surveillance_renforcee":
        poser(
            "pays_haut_risque",
            "Pays tiers à haut risque (listes GAFI / UE)",
            "renforcee",
        )

    # --- Les points d'attention du mémo qui sont des faits, pas des appréciations.
    if reponses.get("tiers_payeur") is True:
        poser(
            "tiers_payeur", "Tiers payeur ou tiers bénéficiaire", "renforcee", justificatif=True
        )
    if reponses.get("operation_complexe") is True:
        poser(
            "operation_complexe",
            "Opération complexe, inhabituelle ou sans justification économique",
            "renforcee",
            justificatif=True,
        )

    # --- Le criblage. Une correspondance ouverte n'est pas un refus (les
    # homonymes sont garantis), mais elle interdit de dire « normale » ; un
    # registre indisponible aussi, sinon l'absence de réponse se lirait comme
    # un feu vert.
    if reponses.get("gel_avoirs") == "correspondance_a_lever":
        poser(
            "correspondance_gel_ouverte",
            "Correspondance au registre des gels, non levée",
            "renforcee",
        )
    if reponses.get("gel_avoirs") == "indisponible":
        poser(
            "criblage_indisponible",
            "Registre des gels indisponible ou périmé au moment du contrôle",
            "renforcee",
        )

    return trouves


# Le barème : ce que les couperets ne tranchent pas. Points d'attention du
# mémo qui ne figurent PAS dans la liste des déclencheurs : en faire
# des couperets mettrait par exemple tous les expatriés en renforcée d'office,
# ce que le mémo ne demande pas.
_POINTS: tuple[tuple[str, object, int, str], ...] = (
    ("entree_en_relation", "distance", 2, "Entrée en relation à distance"),
    ("secteur_activite_sensible", True, 2, "Secteur d'activité sensible"),
    ("coherence_patrimoine", "a_expliquer", 2, "Opération à expliquer"),
    ("coherence_patrimoine", "incoherent", 3, "Opération incohérente"),
    ("origine_fonds", "autre", 1, "Origine des fonds « autre »"),
    ("situation_professionnelle", "sans_activite", 1, "Sans revenu d'activité"),
    ("identite_verifiee", False, 2, "Pièce d'identité non vérifiée"),
)


def _scorer_points(reponses: dict) -> tuple[int, list[str]]:
    total = 0
    detail: list[str] = []
    for cle, attendu, points, libelle in _POINTS:
        if reponses.get(cle) == attendu:
            total += points
            detail.append(libelle)
    return total, detail


def justificatifs_exiges(cas: list[Couperet]) -> list[str]:
    """Les cas que le formulaire RLAB 2 marque d'un astérisque : un justificatif
    est à joindre. Chaque cas sait lui-même s'il en exige un (`poser(...,
    justificatif=...)`), dans l'ordre du mémo."""
    return [c.motif for c in cas if c.justificatif]


def scorer(reponses: dict) -> ResultatLcbft:
    """Couperets d'abord, score ensuite.

    UN QUESTIONNAIRE INCOMPLET NE REND JAMAIS « normale ». C'est le pire
    défaut possible de ce module : un feu vert sur un dossier vide. Tant qu'il
    manque une réponse obligatoire, le plancher est la vigilance renforcée, et
    `manquants` dit pourquoi. La ligne ne peut de toute façon pas se figer
    (`erreurs_de_validation` refuse), mais l'écran, lui, appelle `scorer` en
    cours de saisie : il doit dire « pas encore normale » plutôt que « rien à
    signaler ».
    """
    reponses = reponses or {}
    manquants = [
        cle for cle in _OBLIGATOIRES if reponses.get(cle) in (None, "", [], {})
    ] + conditionnelles_manquantes(reponses)
    couperets = cas_de_vigilance(reponses)
    score, detail = _scorer_points(reponses)

    niveau = "normale"
    if score >= SEUIL_RENFORCEE or manquants:
        niveau = "renforcee"
    for couperet in couperets:
        if GRAVITE[couperet.niveau] > GRAVITE[niveau]:
            niveau = couperet.niveau

    return ResultatLcbft(
        niveau=niveau,
        couperets=couperets,
        score=score,
        seuil_renforcee=SEUIL_RENFORCEE,
        detail_score=detail,
        justificatifs_requis=justificatifs_exiges(couperets),
        # Visio obligatoire à la
        # souscription en vigilance renforcée, QUAND L'ENTRÉE EN RELATION
        # S'EST FAITE À DISTANCE (doctrine de `conformite_etapes.CASE_VISIO`).
        # Un client vu en face à face ne se voit pas imposer de visio. Elle
        # ne vaut pas pour le refus proposé, où
        # il n'y aura pas de souscription.
        visio_requise=(
            niveau == "renforcee"
            and reponses.get("entree_en_relation") == "distance"
        ),
        manquants=manquants,
    )
