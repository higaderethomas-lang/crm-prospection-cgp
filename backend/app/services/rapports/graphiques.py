"""Les graphiques du bilan patrimonial (anneau, cascade, barres), en SVG généré.

**Pourquoi du SVG écrit à la main plutôt qu'une bibliothèque.** Le document est
imprimé par Chromium : un SVG inline reste vectoriel dans le PDF (net à
n'importe quel zoom, sélectionnable, quelques kilo-octets), là où une image
matplotlib serait un bitmap flou à l'impression et une bibliothèque JavaScript
imposerait d'attendre un rendu client avant d'imprimer. Aucune dépendance
ajoutée non plus.

Un graphique ne porte **que** ce que le tableau d'à côté porte déjà : un
graphique qui aurait sa propre source de chiffres finirait par contredire son
tableau.
"""

import math
from decimal import Decimal

from app.services.rapports import formats
from app.services.rapports.charte import (
    AMBRE,
    GRIS,
    GRIS_FILET,
    VERT,
    VERT_CLAIR,
)


def donut(
    parts: list[tuple[str, Decimal, str]],
    total: Decimal | None,
    libelle: str,
    valeur_centre: str | None = None,
) -> str:
    """Anneau de répartition, une part par poche.

    Les arcs sont posés en `stroke-dasharray` sur un cercle plutôt qu'en
    chemins calculés : une part à 0 % rend un arc vide au lieu d'un chemin
    dégénéré, et une part à 100 % rend l'anneau complet sans cas particulier.

    `valeur_centre` remplace le montant quand il n'y en a pas : une fiche
    d'allocation se lit en poids, le contrat n'étant pas choisi, et un « 0 € »
    au centre y serait faux.
    """
    rayon, epaisseur = 62, 26
    circonference = 2 * math.pi * rayon
    total_poids = sum(float(poids) for _, poids, _ in parts) or 1.0

    arcs, depart = [], 0.0
    for _, poids, couleur in parts:
        longueur = circonference * float(poids) / total_poids
        # 1,6 point de blanc entre deux parts : l'anneau se lit sans trait de
        # séparation dessiné par-dessus.
        arcs.append(
            f"<circle cx='90' cy='90' r='{rayon}' fill='none' stroke='{couleur}' "
            f"stroke-width='{epaisseur}' "
            f"stroke-dasharray='{max(longueur - 1.6, 0):.2f} "
            f"{circonference - longueur + 1.6:.2f}' "
            f"stroke-dashoffset='{-depart:.2f}' transform='rotate(-90 90 90)'/>"
        )
        depart += longueur

    centre = (
        f"<text x='90' y='84' text-anchor='middle' class='donut-montant'>"
        f"{valeur_centre if valeur_centre is not None else formats.euros(total)}</text>"
        f"<text x='90' y='101' text-anchor='middle' class='donut-legende'>"
        f"{libelle}</text>"
    )
    return (
        f"<svg viewBox='0 0 180 180' width='180' height='180' role='img'>"
        f"{''.join(arcs)}{centre}</svg>"
    )


#: Chasse moyenne d'un caractère d'étiquette, en fraction de sa taille. Les
#: chiffres d'Inter sont tabulaires, donc de chasse constante ; 0,62 la majore
#: pour que l'estimation ne sous-évalue jamais la place prise.
_CHASSE_ETIQUETTE = 0.62


def _x_etiquette(
    fin_barre: float,
    x_repere: float,
    textes: list[str],
    taille: float = 9.6,
    jeu: float = 10.0,
) -> float:
    """L'abscisse d'une étiquette de barre, poussée au-delà du repère quand
    elle le traverserait.

    Une barre qui s'arrête juste avant la verticale du montant investi
    poserait son chiffre par-dessus : « 223 493 € » traversé par les
    pointillés (mesuré dans Chromium). Un montant remis au client ne se lit
    pas à travers un trait.

    Le décalage ne joue QUE dans ce cas : une étiquette qui tient avant le
    repère, ou une barre qui le dépasse déjà, ne bougent pas - sans quoi le
    chiffre s'éloignerait de la barre qu'il nomme.
    """
    x = fin_barre + jeu
    largeur = max((len(texte) for texte in textes), default=0) * taille * _CHASSE_ETIQUETTE
    if x < x_repere < x + largeur:
        return x_repere + jeu * 0.8
    return x


# ==========================================================================
# Les visuels du bilan patrimonial. Même doctrine : chaque
# graphique porte les chiffres du tableau d'à côté, étiquetés directement,
# jamais la couleur seule.
# ==========================================================================

_POLICE_SVG = "font-family:'Inter',system-ui,sans-serif"


def _texte_svg(x: float, y: float, texte: str, taille: float, couleur: str,
               ancre: str = "start", graisse: int = 400) -> str:
    return (
        f"<text x='{x:.1f}' y='{y:.1f}' text-anchor='{ancre}' font-size='{taille}' "
        f"font-weight='{graisse}' fill='{couleur}' style=\"{_POLICE_SVG}\">{texte}</text>"
    )


def cascade(etapes: list[tuple[str, float]], total_libelle: str, total: float) -> str:
    """Du brut au net, en cascade : chaque famille d'actif monte, la dette
    descend, la dernière barre est le total.

    `etapes` : (libellé, montant signé), dans l'ordre de lecture. Une étape
    à zéro ne se dessine pas ; sans aucune étape, rien du tout."""
    etapes = [(libelle, float(montant)) for libelle, montant in etapes if float(montant) != 0.0]
    if not etapes:
        return ""
    largeur, hauteur = 520.0, 150.0
    haut, bas, marge = 22.0, 34.0, 6.0
    colonnes = len(etapes) + 1
    pas = (largeur - 2 * marge) / colonnes
    largeur_barre = pas * 0.6

    cumuls, courant = [], 0.0
    for _, montant in etapes:
        cumuls.append((courant, courant + montant))
        courant += montant
    bornes = [0.0, float(total)] + [b for paire in cumuls for b in paire]
    maxi, mini = max(bornes), min(bornes)
    plage = (maxi - mini) or 1.0

    def y(valeur: float) -> float:
        return haut + (maxi - valeur) / plage * (hauteur - haut - bas)

    def barre(index: int, depuis: float, vers: float, couleur: str, libelle: str, texte: str) -> str:
        x = marge + index * pas + (pas - largeur_barre) / 2
        y_haut, y_bas = y(max(depuis, vers)), y(min(depuis, vers))
        h = max(y_bas - y_haut, 1.0)
        return (
            f"<rect x='{x:.1f}' y='{y_haut:.1f}' width='{largeur_barre:.1f}' height='{h:.1f}' "
            f"fill='{couleur}'/>"
            + _texte_svg(x + largeur_barre / 2, y_haut - 4, texte, 8.5, VERT, "middle", 600)
            + _texte_svg(x + largeur_barre / 2, hauteur - bas + 12, libelle, 8, GRIS, "middle")
        )

    dessins = []
    for index, ((libelle, montant), (depuis, vers)) in enumerate(zip(etapes, cumuls)):
        couleur = VERT_CLAIR if montant > 0 else AMBRE
        # **Le montant signé, pas un signe recomposé.** La barre écrivait
        # `"- " + euros(abs(montant))` : un trait d'union ASCII SUIVI D'UNE
        # ESPACE, là où le reste du document pose le moins typographique collé
        # à son nombre. Sur la cascade du bilan, « - 404 813 € » de dettes se
        # lirait comme une puce de liste, trois centimètres au-dessus d'un
        # « −19,5 % » correctement composé. `euros` pose
        # le signe lui-même.
        dessins.append(
            barre(index, depuis, vers, couleur, libelle, formats.euros(montant))
        )
        # Le trait qui relie une barre à la suivante : la cascade se lit
        # comme une addition, pas comme des colonnes juxtaposées.
        x_fin = marge + index * pas + (pas + largeur_barre) / 2
        x_suivant = marge + (index + 1) * pas + (pas - largeur_barre) / 2
        dessins.append(
            f"<line x1='{x_fin:.1f}' x2='{x_suivant:.1f}' y1='{y(vers):.1f}' y2='{y(vers):.1f}' "
            f"stroke='{GRIS_FILET}' stroke-width='0.8'/>"
        )
    dessins.append(barre(len(etapes), 0.0, float(total), VERT, total_libelle, formats.euros(total)))
    ligne_zero = f"<line x1='{marge}' x2='{largeur - marge}' y1='{y(0):.1f}' y2='{y(0):.1f}' stroke='{GRIS}' stroke-width='0.6'/>"
    return (
        f"<svg viewBox='0 0 {largeur:.0f} {hauteur:.0f}' width='100%' role='img' "
        f"aria-label='Du patrimoine brut au patrimoine net'>{ligne_zero}{''.join(dessins)}</svg>"
    )


def barres_horizontales(
    lignes: list[tuple[str, float | None, str]], largeur: float = 520.0
) -> str:
    """Des grandeurs comparées côte à côte : libellé à gauche, barre, valeur
    à droite. Une valeur négative se dessine en brun, une valeur inconnue en
    tiret. `lignes` : (libellé, montant, couleur).

    `largeur` : celle du viewBox, 520 en pleine feuille, 260 dans une
    colonne ; le texte garde ainsi sa taille à l'impression."""
    if not lignes:
        return ""
    ligne_h = 20.0
    # Le libellé tient dans un tiers, la valeur dans 62 px à droite : la
    # barre ne passe jamais sous le chiffre (vérifié à l'impression).
    x_barre, x_fin, x_valeur = largeur * 0.34, largeur - 72, largeur - 8
    maxi = max((abs(float(m)) for _, m, _ in lignes if m is not None), default=0.0) or 1.0
    dessins = []
    for rang, (libelle, montant, couleur) in enumerate(lignes):
        y_ligne = rang * ligne_h
        dessins.append(_texte_svg(0, y_ligne + 13, libelle, 8.2, GRIS))
        dessins.append(
            f"<rect x='{x_barre}' y='{y_ligne + 4:.1f}' width='{x_fin - x_barre:.1f}' height='11' "
            f"fill='{GRIS_FILET}' opacity='0.5'/>"
        )
        if montant is None:
            # Un tiret NU : `formats.TIRET` est un `<span>`, et une balise
            # HTML dans un `<text>` SVG referme le dessin.
            dessins.append(_texte_svg(x_valeur, y_ligne + 13, "-", 8.5, GRIS, "end"))
            continue
        longueur = (x_fin - x_barre) * abs(float(montant)) / maxi
        teinte = AMBRE if float(montant) < 0 else couleur
        dessins.append(
            f"<rect x='{x_barre}' y='{y_ligne + 4:.1f}' width='{longueur:.1f}' height='11' fill='{teinte}'/>"
        )
        signe = "- " if float(montant) < 0 else ""
        dessins.append(_texte_svg(x_valeur, y_ligne + 13, f"{signe}{formats.euros(abs(float(montant)))}", 8.5, VERT, "end", 600))
    hauteur = ligne_h * len(lignes) + 2
    return (
        f"<svg viewBox='0 0 {largeur:.0f} {hauteur:.0f}' width='100%' role='img' "
        f"aria-label='Comparaison'>{''.join(dessins)}</svg>"
    )


