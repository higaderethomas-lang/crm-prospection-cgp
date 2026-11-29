"""Répartir un document sur des feuilles A4, à la mesure de son contenu.

## Le défaut que ce module corrige

Une coupure câblée (« sur deux pages », les trois premiers blocs sur la
première et les autres sur la seconde) ignore la hauteur réelle du contenu :
selon le nombre de lignes, une première feuille reste à moitié vide et une
seconde déborde, et **un tableau qui sort sous le pied de page disparaît du
PDF**. Un document de conformité remis au client perdrait une partie de son
contenu sans que rien ne le signale.

La cause n'était pas la valeur de la coupure mais son existence : la hauteur
d'un tableau dépend de son contenu, et aucune constante ne la connaît. Les
blocs sont donc mesurés dans Chromium, puis empilés jusqu'à la hauteur utile
de la feuille.

## Ce qu'une feuille garantit

- **Un bloc ne se coupe jamais.** C'est ce que le mot désigne : un titre de
  section avec son tableau, un paragraphe, un graphique avec sa légende.
  Découper plus fin est possible (une ligne de tableau est un bloc) mais se
  décide au cas par cas, dans le document.
- **Une section ouvre toujours une feuille**, par défaut, et cette règle
survit à la répartition.
- **Sauf si le document ENCHAÎNE ses sections** (`repartir(enchainer=True)`,
le bilan patrimonial) : trop d'espaces vides nuisent, plus c'est condensé,
plus c'est lu. Une section ouvre
alors sur la feuille de la précédente quand son amorce y tient - ses deux
premiers blocs, parce qu'un titre seul en bas de feuille est l'orphelin
classique - et continue en feuille de suite. L'espace d'enchaînement la
sépare de la section d'avant. Et la dernière section ne ferme pas seule une
feuille presque vide : la fin de la précédente la rejoint, en suite.
- **Une section qui déborde continue en feuille de suite**, titrée « (suite) »,
  et le sommaire annonce sa plage plutôt qu'une page unique qui mentirait.

## Pourquoi mesurer plutôt qu'estimer

Une estimation en Python (nombre de lignes × hauteur de ligne) tient tant que
personne ne touche à la feuille de style, puis dérive en silence - et la
dérive se voit sur le papier, pas dans les tests. Chromium sait déjà le faire,
il est déjà là pour imprimer, et le surcoût est d'un lancement par document.
"""

from dataclasses import dataclass, field

from app.services.rapports import formats

# 96 px CSS par pouce, la règle du média d'impression.
PX_PAR_MM = 96 / 25.4

# Mesuré sur le document rendu (`.pied` haut moins `.corps` contenu haut) :
# 262,5 mm sur une feuille de suite, 225,4 mm sous le bandeau de la garde -
# **les mêmes valeurs sur macOS et sur Linux**, vérifiées dans les deux
# environnements (le gabarit d'une feuille vide ne dépend que de
# la feuille de style), avec 18 mm de marge latérale et 11 mm de tête ;
# la mesure se refait sous `charte.styles()`, jamais à la main.
#
# On en retient deux de moins : la dernière ligne d'un tableau ne doit pas
# frôler le filet du pied.
HAUTEUR_UTILE_MM = 260.5
HAUTEUR_UTILE_GARDE_MM = 223.0
# Le titre « (suite) » et son filet, posés en tête de feuille de continuation.
# Mesuré à 6,6 mm depuis que le filet court se resserre sur son titre (il en
# valait 15,8 avec 3,5 et 4,5 mm de marge) : la valeur SUIT la charte, elle ne
# se conserve pas par habitude - sept millimètres réservés pour rien sur
# chaque feuille de suite, c'est une feuille de plus tous les quatre documents.
HAUTEUR_TITRE_SUITE_MM = 6.0
# L'espace entre deux sections enchaînées sur la même feuille : la hauteur de
# `.enchainement` dans la charte (`--e6`), posée entre les deux à la
# répartition. C'est AUSSI l'air au-dessus d'un titre de partie en cours de
# feuille : le titre n'en porte pas lui-même, sinon la mesure la compterait
# pour les parties qui ouvrent une feuille, où elle ne s'imprime pas.
ESPACE_ENCHAINEMENT_MM = 12.0


@dataclass(frozen=True)
class Bloc:
    """Un morceau insécable du document."""

    html: str
    # Hauteur mesurée, en millimètres. Renseignée par `mesurer`.
    hauteur_mm: float = 0.0
    # « Si la section doit déborder, qu'elle coupe ici. » Une section qui ne
    # tient pas sur une feuille se coupait au dernier bloc qui rentrait, ce qui
    # laissait une seconde feuille au quart pleine et séparait un graphique de
    # son tableau. La coupure préférée est une décision éditoriale, prise là où
    # le document change de sujet.
    coupure_preferee: bool = False


@dataclass(frozen=True)
class Section:
    """Une section du document : ce que le sommaire annonce sur une ligne."""

    titre: str
    detail: str
    blocs: list[Bloc] = field(default_factory=list)


@dataclass(frozen=True)
class Feuille:
    """Une feuille A4 rendue : son en-tête courant et son contenu."""

    titre: str
    html: str
    suite: bool
    # Facteur de composition, entre 0,94 et 1. Voir `COMPRESSION_MAXIMALE`.
    compression: float = 1.0
    # Les sections présentes sur la feuille, dans l'ordre. La première est
    # `titre`, celle de l'en-tête courant ; les suivantes y ont commencé.
    titres: tuple[str, ...] = ()
    # Ce que les blocs occupent, en millimètres, tel que mesuré. C'est ce qui
    # dit s'il reste de la place pour enchaîner la section suivante.
    hauteur_mm: float = 0.0
    # Les blocs de la DERNIÈRE section de la feuille, et ce qui les précède
    # (la feuille d'entame et son espace, ou rien). C'est ce qui permet à la
    # dernière section du document de reprendre la fin de la précédente
    # (`_accompagner_la_derniere`) sans rien remesurer.
    blocs: tuple[Bloc, ...] = ()
    html_avant: str = ""


# Une section qui dépasse la feuille de moins de six pour cent se resserre au
# lieu de partir en deux. C'est la copyfitting des typographes, et le cas est
# fréquent : une fiche de 267 mm pour 262,5 de place verrait sa seconde
# feuille ne porter qu'un tableau de quatre lignes suivi
# feuille à l'autre ; en dessous de 94 % elle se verrait, et on préfère alors
# la feuille supplémentaire.
COMPRESSION_MAXIMALE = 0.94


def mesurer(sections: list[Section], styles: str) -> list[Section]:
    """Les mêmes sections, chaque bloc portant sa hauteur en millimètres.

    `styles` est l'en-tête de style **du document**, balises comprises
    (`charte.styles()`) : fontes et charte, dans cet ordre. Mesurer sous une
    autre feuille que celle qui imprimera n'a pas de sens : une feuille de
    mesure qui ne poserait que la charte mesurerait dans la police de repli du
    système, et des pages sortiraient tronquées.

    Tous les blocs du document sont posés dans une seule feuille de mesure, à
    la largeur exacte du corps de page : un tableau mesuré à une autre largeur
    ne s'enroule pas de la même façon et rend une hauteur fausse.

    **Mesuré par repères, et non bloc par bloc.** Un conteneur autour de chaque
    bloc empêcherait ses marges de fusionner avec celles de son voisin, et la
    somme des mesures dépasserait la hauteur réelle de la pile de plusieurs
    centimètres - assez pour qu'une feuille parte à la ligne pour rien. Des
    repères de hauteur nulle laissent la pile se composer exactement comme dans
    le document, et la hauteur d'un bloc est la distance jusqu'au repère
    suivant : la somme est alors la hauteur réelle, à la fusion près.

    **Mesuré dans le navigateur du produit** (`services/navigateur.py`), le
    même qui imprimera : mesurer sous un moteur et imprimer sous un autre
    composerait la page pour un rendu qu'on n'imprime pas, et ferait diverger
    les documents d'une plateforme à l'autre.
    """
    from app.services.navigateur import page_imprimee

    # **La ponctuation se lie ICI, avant la mesure.** Poser une
    # insécable devant un deux-points ne change pas la largeur du texte, mais
    # elle déplace les retours à la ligne - donc parfois la hauteur d'un bloc.
    # Le faire après la mesure ferait mesurer un document et en imprimer un
    # autre, la faute même que l'en-tête de cette fonction raconte. Le faire
    # ici, c'est le garantir pour tous les documents à la fois : ils
    # passent tous par la mesure, aucun n'a à y penser.
    sections = [
        Section(
            titre=section.titre,
            detail=section.detail,
            blocs=[
                Bloc(
                    html=formats.lier_ponctuation(bloc.html),
                    hauteur_mm=bloc.hauteur_mm,
                    coupure_preferee=bloc.coupure_preferee,
                )
                for bloc in section.blocs
            ],
        )
        for section in sections
    ]

    plats = [bloc for section in sections for bloc in section.blocs]
    if not plats:
        return sections

    corps = "".join(
        f"<div class='repere' data-rang='{rang}'></div>{bloc.html}"
        for rang, bloc in enumerate(plats)
    ) + f"<div class='repere' data-rang='{len(plats)}'></div>"
    document = (
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"{styles}"
        # La feuille de mesure grandit, contrairement à celle du document.
        "<style>.page{height:auto;overflow:visible}"
        ".repere{height:0;margin:0;padding:0;border:0;font-size:0;line-height:0}"
        "</style>"
        f"</head><body><article class='page'>"
        # `mesure` : la classe qui dit « ceci n'est pas la feuille imprimée ».
        # Une règle qui n'a de sens qu'à l'impression - recoller deux tranches
        # d'un même tableau quand elles se suivent, et effacer l'en-tête de la
        # seconde - s'en exclut, sinon TOUS les blocs se mesureraient recollés
        # (ils se suivent tous, ici) et la feuille imprimée serait plus haute
        # que mesurée. Voir `rapports/bilan.py`, `_tableau_secable`.
        f"<div class='corps corps-suite mesure'>{corps}</div>"
        "</article></body></html>"
    )

    with page_imprimee(document) as page:
        sommets = page.evaluate(
            """() => [...document.querySelectorAll('.repere')].map(
                noeud => noeud.getBoundingClientRect().top)"""
        )

    hauteurs = [
        (sommets[rang + 1] - sommets[rang]) / PX_PAR_MM for rang in range(len(plats))
    ]

    rang = 0
    mesurees = []
    for section in sections:
        blocs = []
        for bloc in section.blocs:
            blocs.append(
                Bloc(
                    html=bloc.html,
                    hauteur_mm=hauteurs[rang],
                    coupure_preferee=bloc.coupure_preferee,
                )
            )
            rang += 1
        mesurees.append(Section(titre=section.titre, detail=section.detail, blocs=blocs))
    return mesurees


def repartir(
    sections: list[Section],
    hauteur_utile_mm: float = HAUTEUR_UTILE_MM,
    enchainer: bool = False,
) -> list[Feuille]:
    """Les feuilles du document, dans l'ordre, et la plage de chaque section.

    Un bloc plus haut qu'une feuille entière n'est pas coupé : il occupe sa
    feuille seul et déborde. Le document ne peut rien en faire de mieux, et le
    contrôle de débordement des tests le signalera à celui qui l'a écrit -
    c'est un bloc à découper plus fin, pas une répartition à corriger.

    `enchainer` : une section commence sur la feuille de la précédente quand
    son amorce y tient (voir l'en-tête du module). Une section enchaînée n'est
    jamais resserrée ni équilibrée : elle prend ce qui reste, puis continue.
    Et dans un tel document AUCUNE section ne s'équilibre : la dernière feuille
    d'une section est la porte d'entrée de la suivante, l'équilibrage la
    remplit et la ferme.
    """
    feuilles: list[Feuille] = []
    for section in sections:
        if enchainer and feuilles:
            enchainee = _enchainer(feuilles[-1], section, hauteur_utile_mm)
            if enchainee is None:
                # La section ne s'amorce pas dans le reste ; elle y tiendrait
                # peut-être ENTIÈRE en resserrant, et c'est une feuille de
                # gagnée.
                enchainee = _enchainer_serre(feuilles[-1], section, hauteur_utile_mm)
            if enchainee is not None:
                feuilles[-1:] = enchainee
                continue
        # Trois tentatives, dans cet ordre de préférence.
        #
        # 1. L'empilement franc, qui ne dépasse jamais.
        retenu = _empiler(section, hauteur_utile_mm, serrable=False, enchaine=enchainer)
        if len(retenu) > 1:
            # 2. Le même en resserrant, s'il économise une feuille entière.
            #    On ne compose pas plus serré pour le plaisir.
            serre = _empiler(section, hauteur_utile_mm, serrable=True, enchaine=enchainer)
            if len(serre) < len(retenu):
                retenu = serre
        if not enchainer and len(retenu) > 1 and all(f.compression == 1.0 for f in retenu):
            # 3. À nombre de feuilles égal, les remplir également. Sans ça, la
            #    section se vide dans la première feuille et la dernière porte
            #    un tableau suivi de quinze centimètres de blanc.
            #
            #    JAMAIS DANS UN DOCUMENT QUI ENCHAÎNE, et c'est la même raison
            #    que la coupure forcée plus bas : la DERNIÈRE feuille d'une
            #    section est celle où la suivante doit commencer. L'équilibrage
            #    la remplit autant que les autres, donc il ferme la porte.
            #    Mesuré sur un bilan dense au Chromium du conteneur : la section
            #    Patrimoine sortait 131,60 mm puis 245,01 sur 247, soit 121 mm de
            #    blanc en tête de section et 2 mm de reste à la fin - la section
            #    des revenus ne pouvait plus s'y enchaîner, et le document tombait
            #    à un seul enchaînement. Sans équilibrage : 202,81 puis 173,80, et
            #    les revenus s'enchaînent avec 54,57 mm de jeu.
            equilibre = _empiler(
                section, hauteur_utile_mm, serrable=False,
                feuilles_visees=len(retenu), enchaine=enchainer,
            )
            # **Et seulement s'il ne fait pas pire.** Viser une part égale ne
            # l'atteint que si les blocs s'y prêtent : sur une composition
            # (115 mm de tableau, puis 60, 35 et 60), la
            # cible écartait tout ce qui suivait le tableau et laissait des
            # feuilles plus creuses que l'empilement franc. Le blanc de la
            # feuille la plus vide arbitre : c'est celui-là qu'on voit.
            if len(equilibre) == len(retenu) and _pire_blanc(
                equilibre, hauteur_utile_mm
            ) <= _pire_blanc(retenu, hauteur_utile_mm):
                retenu = equilibre
        feuilles += retenu
    if enchainer:
        feuilles = _accompagner_la_derniere(feuilles, hauteur_utile_mm)
    return feuilles


def _remplissage(feuille: Feuille, hauteur_utile_mm: float) -> float:
    utile = hauteur_utile_mm - (HAUTEUR_TITRE_SUITE_MM if feuille.suite else 0.0)
    return feuille.hauteur_mm / utile


def _accompagner_la_derniere(
    feuilles: list[Feuille], hauteur_utile_mm: float
) -> list[Feuille]:
    """La dernière section ne ferme pas seule une feuille presque vide.

    Sans cela, les signatures du bilan (67 mm) partiraient seules sur une
    feuille au quart, quand la section d'avant remplit la sienne et que
    les deux ensemble n'y tiennent pas, même resserrées
    (`_enchainer_serre`). Les derniers blocs de la section d'avant passent
    alors sur la feuille des signatures, en suite, et l'espace
    d'enchaînement les sépare.

    Le nombre de blocs déplacés est celui qui rend la moins remplie des deux
    feuilles la plus remplie possible ; aucun, si rien n'y gagne. Jamais un
    titre seul derrière (deux blocs restent si la section commence sur la
    feuille d'avant), jamais une feuille resserrée, jamais plus que ce qui
    tient sans resserrer.
    """
    if len(feuilles) < 2:
        return feuilles
    precedente, derniere = feuilles[-2], feuilles[-1]
    if (
        derniere.suite
        or len(derniere.titres) != 1
        or derniere.compression < 1.0
        or precedente.compression < 1.0
        or not precedente.blocs
    ):
        return feuilles
    commence_ici = bool(precedente.html_avant) or not precedente.suite
    gardes_min = 2 if commence_ici else 1
    utile_derniere = hauteur_utile_mm - HAUTEUR_TITRE_SUITE_MM
    meilleur = (
        min(
            _remplissage(precedente, hauteur_utile_mm),
            _remplissage(derniere, hauteur_utile_mm),
        ),
        0,
    )
    for deplaces in range(1, len(precedente.blocs) - gardes_min + 1):
        haut = sum(b.hauteur_mm for b in precedente.blocs[-deplaces:])
        if haut + ESPACE_ENCHAINEMENT_MM + derniere.hauteur_mm > utile_derniere:
            break
        reste = precedente.hauteur_mm - haut
        plancher = min(
            reste / (hauteur_utile_mm - (HAUTEUR_TITRE_SUITE_MM if precedente.suite else 0.0)),
            (haut + ESPACE_ENCHAINEMENT_MM + derniere.hauteur_mm) / utile_derniere,
        )
        if plancher > meilleur[0]:
            meilleur = (plancher, deplaces)
    deplaces = meilleur[1]
    if not deplaces:
        return feuilles
    restants, partants = precedente.blocs[:-deplaces], precedente.blocs[-deplaces:]
    haut = sum(b.hauteur_mm for b in partants)
    section = precedente.titres[-1]
    return [
        *feuilles[:-2],
        Feuille(
            precedente.titre,
            precedente.html_avant + "".join(b.html for b in restants),
            precedente.suite,
            precedente.compression,
            titres=precedente.titres,
            hauteur_mm=precedente.hauteur_mm - haut,
            blocs=restants,
            html_avant=precedente.html_avant,
        ),
        Feuille(
            section,
            "".join(b.html for b in partants)
            + "<div class='enchainement'></div>"
            + derniere.html,
            True,
            1.0,
            titres=(section, *derniere.titres),
            hauteur_mm=haut + ESPACE_ENCHAINEMENT_MM + derniere.hauteur_mm,
        ),
    ]


def _pire_blanc(feuilles: list[Feuille], hauteur_utile_mm: float) -> float:
    """Le blanc de la feuille la plus vide de la section."""
    return max(
        (
            hauteur_utile_mm
            - (HAUTEUR_TITRE_SUITE_MM if feuille.suite else 0.0)
            - feuille.hauteur_mm
            for feuille in feuilles
        ),
        default=0.0,
    )


def _reste_sur(feuille: Feuille, hauteur_utile_mm: float) -> float:
    """Ce qu'une feuille laisse encore, une fois posé l'espace d'enchaînement."""
    utile = hauteur_utile_mm - (HAUTEUR_TITRE_SUITE_MM if feuille.suite else 0.0)
    return utile - feuille.hauteur_mm - ESPACE_ENCHAINEMENT_MM


def _amorce_mm(section: Section) -> float:
    """Ce qui doit tenir sur la feuille partagée pour que la section y
    commence : ses deux premiers blocs, le titre et ce qu'il annonce. Un
    titre seul en bas de feuille est l'orphelin classique (« Revenus, charges
    et crédits » suivi de rien, la feuille presque vide, la suite en feuille de
    suite).

    JAMAIS JUSQU'À UNE COUPURE PRÉFÉRÉE LOINTAINE. Une amorce qui courrait
    jusqu'à la première coupure posée au-delà du premier bloc en ferait la
    moitié de la section : sur un bilan, « Revenus, charges et crédits »
    exigerait ses trois premiers blocs (151 mm) pour 148 de reste, et la
    feuille d'avant resterait au tiers. Or une fois commencée, une section
    enchaînée se coupe à n'importe quel bloc (`_empiler`, `enchaine`) : la
    coupure lointaine n'y est plus forcée, elle ne retiendrait que son départ.
    """
    return sum(b.hauteur_mm for b in section.blocs[:2])


def _enchainer(
    precedente: Feuille, section: Section, hauteur_utile_mm: float
) -> list[Feuille] | None:
    """La section posée à la suite de `precedente`, ou None si son amorce n'y
    tient pas. Une feuille resserrée est pleine par définition."""
    if precedente.compression < 1.0 or not section.blocs:
        return None
    if _amorce_mm(section) > _reste_sur(precedente, hauteur_utile_mm):
        return None
    return _empiler(
        section, hauteur_utile_mm, serrable=False, entame=precedente, enchaine=True
    )


def _enchainer_serre(
    precedente: Feuille, section: Section, hauteur_utile_mm: float
) -> list[Feuille] | None:
    """La DERNIÈRE tentative : la section entière remontée sur `precedente` au
    prix d'un resserrage, ou None.

    Le projet accepte déjà de composer 6 % plus serré pour épargner une feuille
    (`COMPRESSION_MAXIMALE`), mais seulement à l'intérieur d'une section qui
    déborde. Le même calcul manquait à la jointure de deux sections, et
    c'est là qu'il manque le plus : sur le rapport de vigilance LCB-FT, la
    conclusion et la signature pesaient 90,4 mm pour 92,4 de reste - elles
    tenaient - mais l'espace d'enchaînement de 12 mm les poussait de dix
    millimètres, et elles partaient seules sur une feuille remplie à 36 %.
    Un document qui finit sur les deux tiers d'une feuille blanche, c'est ce
    qui se voit le plus.

    **La section ENTIÈRE, jamais son amorce.** Resserrer pour n'en faire entrer
    qu'une partie ne gagnerait aucune feuille : le reste en ouvrirait une de
    toute façon, et on aurait payé le resserrage pour rien.

    La borne est celle de `COMPRESSION_MAXIMALE`, mesurée ailleurs et non
    rediscutée ici : en dessous, l'écart entre deux feuilles voisines se voit,
    et on préfère la feuille de plus.
    """
    if precedente.compression < 1.0 or not section.blocs:
        return None
    utile = hauteur_utile_mm - (HAUTEUR_TITRE_SUITE_MM if precedente.suite else 0.0)
    total = (
        precedente.hauteur_mm
        + ESPACE_ENCHAINEMENT_MM
        + sum(bloc.hauteur_mm for bloc in section.blocs)
    )
    if total <= utile or utile / total < COMPRESSION_MAXIMALE:
        return None
    # Le même point de marge que `_empiler` : un texte resserré ne suit pas
    # tout à fait la règle de trois, ses retours à la ligne ne tombant pas aux
    # mêmes mots.
    return [
        Feuille(
            precedente.titre,
            precedente.html
            + "<div class='enchainement'></div>"
            + "".join(bloc.html for bloc in section.blocs),
            precedente.suite,
            utile / total * 0.99,
            titres=(*precedente.titres, section.titre),
            hauteur_mm=total,
        )
    ]


def _empiler(
    section: Section,
    hauteur_utile_mm: float,
    serrable: bool,
    feuilles_visees: int = 0,
    entame: Feuille | None = None,
    enchaine: bool = False,
) -> list[Feuille]:
    """Les feuilles d'une section, à la hauteur donnée.

    `feuilles_visees` non nul, les blocs se répartissent également sur ce
    nombre de feuilles plutôt que de se tasser dans les premières.

    `entame` : la feuille sur laquelle la section commence, à la suite de ce
    qui s'y trouve déjà. La première pose la complète au lieu d'en ouvrir une.

    `enchaine` : le document enchaîne ses sections. La coupure préférée n'y
    est plus FORCÉE : elle ne sert qu'à l'amorce (`_amorce_mm`), et un bloc
    qui tient dans le reste de la feuille y reste. Sur un bilan, une coupure
    forcée laissait 118 mm de blanc sur la troisième feuille de la section
    Patrimoine alors que « Épargne financière » (55 mm) y tenait ; six
    feuilles là où cinq suffisaient. Dans un document qui enchaîne, le blanc
    ainsi laissé n'est jamais repris par la section suivante avant la
    feuille d'après : c'est du blanc perdu.
    Un document qui n'enchaîne pas garde la coupure forcée, décidée par le
    document entre deux sujets.
    """
    plafond = hauteur_utile_mm / COMPRESSION_MAXIMALE if serrable else hauteur_utile_mm
    reste = sum(bloc.hauteur_mm for bloc in section.blocs)
    disponible = (
        _reste_sur(entame, hauteur_utile_mm) if entame is not None else hauteur_utile_mm
    )
    # La coupure préférée ne sert que si la section déborde : sur une section
    # qui tient d'une pièce, elle ferait deux feuilles là où une suffit.
    entiere = reste <= (disponible if entame is not None else plafond)
    a_venir = feuilles_visees

    feuilles: list[Feuille] = []
    courants: list[Bloc] = []
    suite = False

    def poser() -> None:
        occupee = sum(bloc.hauteur_mm for bloc in courants)
        html = "".join(bloc.html for bloc in courants)
        if entame is not None and not feuilles:
            # La feuille partagée : ce qu'elle portait, l'espace, la section.
            avant = f"{entame.html}<div class='enchainement'></div>"
            feuilles.append(
                Feuille(
                    entame.titre,
                    f"{avant}{html}",
                    entame.suite,
                    1.0,
                    titres=(*entame.titres, section.titre),
                    hauteur_mm=entame.hauteur_mm + ESPACE_ENCHAINEMENT_MM + occupee,
                    blocs=tuple(courants),
                    html_avant=avant,
                )
            )
            return
        # Un point de marge sous le facteur exact : un texte resserré ne suit
        # pas tout à fait la règle de trois, ses retours à la ligne ne tombant
        # pas aux mêmes mots.
        compression = (
            disponible / occupee * 0.99 if occupee > disponible else 1.0
        )
        feuilles.append(
            Feuille(
                section.titre,
                html,
                suite,
                compression,
                titres=(section.titre,),
                hauteur_mm=occupee,
                blocs=tuple(courants),
            )
        )

    for bloc in section.blocs:
        forcee = bloc.coupure_preferee and not entiere and not enchaine
        occupee = sum(b.hauteur_mm for b in courants)
        limite = disponible / hauteur_utile_mm * plafond
        if a_venir > 1:
            # La part qui revient à cette feuille pour que les suivantes soient
            # aussi remplies qu'elle. Jamais au-delà de ce qui tient.
            limite = min(limite, reste / a_venir)
        if courants and (forcee or occupee + bloc.hauteur_mm > limite):
            poser()
            reste -= occupee
            a_venir -= 1
            courants, suite = [], True
            disponible = hauteur_utile_mm - HAUTEUR_TITRE_SUITE_MM
        courants.append(bloc)
    poser()
    return feuilles


def couler_depuis_garde(
    sections: list[Section], styles_document: str, reserve_pied_mm: float = 0.0
) -> tuple[str, list[Feuille]]:
    """Le document coulé **à partir de la garde**, et non à côté d'elle.

    Ce que ça change : une garde qui porte le bandeau dispose de 224 mm et non
    de 262,5, mais elle en dispose vraiment. Un document qui la traiterait
    comme une feuille à part y poserait un contenu câblé puis ouvrirait une
    feuille neuve pour la suite, avec près de 100 mm de blanc sous la garde.
    Ici la garde prend tout ce qu'elle peut porter, et ce qui
    déborde seulement continue.

    Rend le HTML de la garde et les feuilles suivantes. L'appelant garde la
    main sur le bandeau, l'en-tête courant et le pied : ce sont les seules
    choses qui diffèrent d'un document à l'autre.

    **Une seule mesure pour tout le document**, puis deux hauteurs utiles : la
    garde, puis les feuilles de suite qui reprennent le titre en « (suite) » et
    en perdent d'autant.

    `reserve_pied_mm` : ce que le pied prend de plus quand il porte les
    mentions du cabinet sur une seconde ligne, retranché de chaque feuille.
    """
    mesurees = mesurer(sections, styles_document)
    tous = [bloc for section in mesurees for bloc in section.blocs]
    tete, reste = couper_sur_garde(tous, HAUTEUR_UTILE_GARDE_MM - reserve_pied_mm)
    if not reste:
        return "".join(bloc.html for bloc in tete), []

    # Ce qui déborde repart en sections, chacune amputée de ce que la garde lui
    # a déjà pris. Une section entièrement portée par la garde disparaît : elle
    # n'a plus de feuille à annoncer.
    poses = {id(bloc) for bloc in tete}
    suite = [
        Section(section.titre, section.detail,
                [bloc for bloc in section.blocs if id(bloc) not in poses])
        for section in mesurees
    ]
    # **Pleine hauteur, et non `HAUTEUR_UTILE_MM - HAUTEUR_TITRE_SUITE_MM`** :
    # une feuille qui ouvre une section porte le titre dans son propre bloc, et
    # `_empiler` retranche déjà le rappel « (suite) » aux feuilles qui en ont
    # un. Retrancher ici le ferait payer deux fois, et un document y perdrait
    # une feuille entière (147 mm de blanc en feuille 2).
    feuilles = repartir(
        [section for section in suite if section.blocs],
        hauteur_utile_mm=HAUTEUR_UTILE_MM - reserve_pied_mm,
        enchainer=True,
    )
    return "".join(bloc.html for bloc in tete), feuilles


def couper_sur_garde(
    blocs: list[Bloc], hauteur_mm: float
) -> tuple[list[Bloc], list[Bloc]]:
    """Ce qui tient sur la garde, et ce qui déborde.

    Le premier bloc y est posé quoi qu'il arrive : une garde vide n'existe pas,
    et un bloc plus haut qu'elle est un bloc à découper plus fin, pas une
    coupure à corriger.

    Publique pour qu'un autre document qui compose ses feuilles de suite
    autrement (une seule section, titre répété) puisse n'en prendre que la
    coupe : deux écritures de la même règle finissent par diverger sur celle
    qu'on oublie.
    """
    tenus: list[Bloc] = []
    restante = hauteur_mm
    for rang, bloc in enumerate(blocs):
        if tenus and bloc.hauteur_mm > restante:
            return tenus, blocs[rang:]
        tenus.append(bloc)
        restante -= bloc.hauteur_mm
    return tenus, []


def annonce(plage: str) -> str:
    """Le renvoi du sommaire en français : « page 5 », « pages 5 à 6 ».
    « page 5-6 » se lit comme une coquille."""
    debut, _, fin = plage.partition("-")
    return f"pages {debut} à {fin}" if fin else f"page {debut}"


def plages(feuilles: list[Feuille], premiere: int) -> list[tuple[str, str]]:
    """Le numéro ou la plage de chaque section, pour le sommaire.

    « 5 » quand la section tient sur une feuille, « 5-6 » quand elle en occupe
    deux : un sommaire qui saute de 5 à 7 sans rien dire fait chercher au
    lecteur une page qui n'existe pas. Deux sections enchaînées sur la même
    feuille annoncent le même numéro.
    """
    debut: dict[str, int] = {}
    fin: dict[str, int] = {}
    ordre: list[str] = []
    for numero, feuille in enumerate(feuilles, start=premiere):
        for titre in feuille.titres or (feuille.titre,):
            if titre not in debut:
                debut[titre] = numero
                ordre.append(titre)
            fin[titre] = numero
    return [
        (str(debut[titre]) if debut[titre] == fin[titre] else f"{debut[titre]}-{fin[titre]}", titre)
        for titre in ordre
    ]
