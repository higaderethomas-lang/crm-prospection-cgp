"""Un document composé ne dépend pas de la machine qui l'imprime.

## Le défaut que cette garde attrape

La CI peut refuser un document que les postes déclarent vert. Le DER en est
le cas net, et le défaut reste invisible parce qu'il ne casse rien : cinq
feuilles des deux côtés, aucun débordement, aucune assertion en défaut.
Simplement, **ce n'est pas le même document.** Marges par feuille, mesurées
sans la correction :

    macOS  [11,65 · 161,79 ·  43,21 ·  16,91 · 196,73]
    Linux  [11,65 · 153,11 ·  35,16 · 124,39 ·  86,43]

Un bloc de 107 mm sur la feuille 4 chez l'un, sur la 5 chez l'autre. La cause
est le **hinting** : FreeType (Linux, donc le runner et la production) accroche
les avances des glyphes à la grille de pixels, CoreText (macOS) les laisse
linéaires. « Responsabilité civile professionnelle » mesurait 55,39 mm sur un
poste et 58,47 sur le runner ; une ligne d'en-tête de tableau, 166,10 contre
172,77. Sept millimètres suffisent à renvoyer un mot à la ligne, donc à changer
la hauteur d'un bloc, donc à déplacer une section : `rapports/pagination.py`
compose le document à la mesure de son contenu, et il mesure dans Chromium.

## Ce que la garde mesure, et pourquoi comme ça

Elle ne compare pas deux machines - un test ne tourne que sur une. Elle mesure
la **signature** d'un moteur qui accroche : quand les avances sont accrochées,
elles ne s'échelonnent plus avec le corps de texte, parce que chacune est
arrondie à chaque taille. Le même texte à 40 pt ne fait alors plus exactement
cinq fois sa largeur à 8 pt. Mesuré :

    avances linéaires (ce qu'on veut)   écart au facteur 5 : +0,05 à +0,09 %
    avances accrochées (le défaut)      écart au facteur 5 : -6,5 à -9,4 %

Deux ordres de grandeur séparent les deux : le seuil ne se discute pas.

C'est une propriété du MOTEUR, pas d'un document : elle vaut donc pour tous,
y compris ceux qu'on écrira demain, et elle ne se périme pas quand une fixture
change. Elle est vraie d'emblée sur macOS, où CoreText n'a jamais accroché :
là-bas elle ne prouve rien, et c'est normal - le défaut n'y existait pas.
Elle se lit dans le conteneur Linux, celui de la CI et de la production, où
elle était rouge avant `services/navigateur.py` et verte après.
"""

import pytest

from app.services.navigateur import OPTIONS
from app.services.rapports import charte

# L'écart toléré au facteur d'échelle. Entre +0,09 % (linéaire) et 6,5 %
# (accroché), un demi pour cent : soixante-dix fois la marge d'un côté,
# treize fois de l'autre.
ECART_TOLERE = 0.005

PETIT_CORPS_PT = 8
GRAND_CORPS_PT = 40

# Des phrases du produit, pas des lorem ipsum : ce sont leurs glyphes et leurs
# paires cinétiques qui composent les documents.
PHRASES = (
    "Responsabilité civile professionnelle",
    "Les parties reconnaissent, conformément aux articles 1366 et 1367",
    "Contrats d'assurance détenus au 26 août 2026",
    "Capacité d'épargne annuelle, hors charge d'emprunt",
)

_SONDE = """
() => [...document.querySelectorAll('.sonde')].map((noeud) => {
    const plage = document.createRange();
    plage.selectNodeContents(noeud);
    return plage.getBoundingClientRect().width;
})
"""


def _largeurs(options: list[str]) -> list[float]:
    """La largeur de chaque phrase, aux deux corps, dans un Chromium lancé
    avec `options`. Les sondes sont posées dans le document initial : une
    balise insérée après coup se mesurerait avant que la fonte embarquée soit
    chargée, donc dans la police de repli du système."""
    from playwright.sync_api import sync_playwright

    corps = "".join(
        f"<div class='sonde' style='font-size:{taille}pt;white-space:nowrap'>"
        f"{phrase}</div>"
        for taille in (PETIT_CORPS_PT, GRAND_CORPS_PT)
        for phrase in PHRASES
    )
    document = (
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"{charte.styles()}</head><body><article class='page'>"
        f"<div class='corps corps-suite'>{corps}</div></article></body></html>"
    )
    with sync_playwright() as pilote:
        navigateur = pilote.chromium.launch(args=options)
        page = navigateur.new_page()
        page.set_content(document)
        page.emulate_media(media="print")
        largeurs = page.evaluate(_SONDE)
        navigateur.close()
    return largeurs


def _ecarts_au_facteur(options: list[str]) -> list[tuple[str, float]]:
    """Pour chaque phrase, l'écart relatif entre sa largeur au grand corps et
    ce que le facteur d'échelle en promet."""
    largeurs = _largeurs(options)
    facteur = GRAND_CORPS_PT / PETIT_CORPS_PT
    return [
        (phrase, largeurs[rang + len(PHRASES)] / largeurs[rang] / facteur - 1)
        for rang, phrase in enumerate(PHRASES)
    ]


def test_le_produit_mesure_le_texte_a_la_fonte_et_non_a_la_grille() -> None:
    """La garde. Un moteur qui accroche les glyphes compose un autre document
    que celui qu'on a mesuré sur le poste, et rien d'autre ne le voit."""
    derives = [
        (phrase, ecart)
        for phrase, ecart in _ecarts_au_facteur(OPTIONS)
        if abs(ecart) > ECART_TOLERE
    ]
    assert derives == [], (
        "le Chromium du produit accroche les avances à la grille de pixels : "
        "il ne composera pas le même document que la production. "
        + ", ".join(f"« {phrase} » {ecart:+.2%}" for phrase, ecart in derives)
    )


def test_la_garde_voit_vraiment_un_moteur_qui_accroche() -> None:
    """Sans quoi elle passerait sur n'importe quoi.

    Le même texte, mesuré sous le hinting FORCÉ. Sur un moteur qui sait
    accrocher - FreeType, donc le conteneur Linux, le runner de la CI et la
    production - la sonde dérive alors de plusieurs pour cent et la garde
    d'à côté serait rouge. Sur macOS, CoreText n'accroche jamais : les deux
    modes y rendent la même chose, il n'y a rien à témoigner, et le test se
    saute plutôt que de mentir dans un sens ou dans l'autre.
    """
    ecarts = _ecarts_au_facteur(["--font-render-hinting=full"])
    if all(abs(ecart) <= ECART_TOLERE for _, ecart in ecarts):
        pytest.skip(
            "moteur qui n'accroche pas (CoreText) : le défaut n'y existe pas"
        )
    assert any(abs(ecart) > ECART_TOLERE for _, ecart in ecarts)


def test_aucun_chromium_ne_se_lance_hors_du_navigateur_du_produit() -> None:
    """Un seul endroit lance Chromium : `services/navigateur.page_imprimee`.

    LE CODE DU PRODUIT ET LES TESTS. Équiper les seuls lancements du produit
    (`rapports/pagination.mesurer`, `reglementaire.rendre_pdf`) ne suffit
    pas : des lancements NUS dans les tests reliraient dans un autre moteur
    les documents composés dans celui-ci. Un document peut alors sortir
    rouge sur le runner avec 2,8 mm de contenu sous le filet du pied : le
    document est bon, c'est la garde qui le regarde de travers.

    La lecture de source est le seul endroit d'où on voit venir le
    quinzième."""
    from pathlib import Path

    racine = Path(__file__).resolve().parent.parent
    # Les deux qui ont le droit : le navigateur du produit, qui EST l'endroit,
    # et ce fichier, qui lance exprès un moteur qui accroche pour témoigner.
    permis = {racine / "app" / "services" / "navigateur.py", Path(__file__)}
    fautifs = [
        f"{chemin.relative_to(racine)}:{numero}"
        for dossier in ("app", "tests")
        for chemin in (racine / dossier).rglob("*.py")
        if chemin not in permis
        for numero, ligne in enumerate(chemin.read_text().splitlines(), start=1)
        if "chromium.launch(" in ligne
    ]
    assert fautifs == [], (
        "un Chromium se lance hors de `services/navigateur.page_imprimee` : "
        f"il ne verra pas le même texte que celui qui imprime. {fautifs}"
    )
