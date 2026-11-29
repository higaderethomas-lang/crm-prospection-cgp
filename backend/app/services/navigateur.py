"""Le Chromium du produit : un seul jeu d'options, pour mesurer et pour
imprimer.

## Le défaut que ce module corrige

La CI a refusé deux fois un document que
les postes de développement rendaient vert. Le DER en était l'exemple net :
cinq feuilles des deux côtés, rien qui déborde, **aucune garde ne le voyait**,
et pourtant un bloc de 107 mm tombait sur la feuille 4 sur macOS et sur la 5
sur le runner Linux. Marges par feuille, mesurées :

    macOS  [11,65 · 161,79 ·  43,21 ·  16,91 · 196,73]
    Linux  [11,65 · 153,11 ·  35,16 · 124,39 ·  86,43]

La cause n'est ni la feuille de style ni la police - les fontes sont
embarquées par `rapports/charte.py`, les deux moteurs lisent le même fichier.
C'est le **hinting** : sur Linux, FreeType ajuste les avances de chaque glyphe
à la grille de pixels, macOS (CoreText) les laisse linéaires. Mesuré sur les
mêmes phrases, à la largeur du corps de page :

    « Responsabilité civile professionnelle »   macOS 55,39 mm  Linux 58,47 mm
    une ligne d'en-tête du tableau des supports macOS 166,10   Linux 172,77

Trois millimètres sur un intitulé, sept sur une ligne de tableau : de quoi
renvoyer un mot à la ligne, donc changer la hauteur d'un bloc, donc déplacer
une section entière - `rapports/pagination.py` compose le document à la
mesure de son contenu, et il mesure dans Chromium.

## Ce que les options garantissent

`--font-render-hinting=none` rend les avances linéaires, celles de la fonte
elle-même. Le même écart, remesuré sous cette option, tombe de 6,67 mm à
0,14 : le texte occupe la même place sur les deux moteurs, et le document se
compose pareil partout. Vérifié sur les documents composés.

`--disable-font-subpixel-positioning` et `--disable-lcd-text`, essayés
aussi, ne changent **rien** à la mesure : ils ne sont pas ici.

## La règle

**Aucun lancement de Chromium dans le produit ne se fait sans ces options**,
et `tests/test_moteur_de_rendu.py` relit les sources pour s'en assurer. Mesurer
sous un moteur et imprimer sous un autre donnerait un document composé pour
une page qu'on n'imprime pas ; mesurer sur un poste et imprimer en production
donnerait deux documents différents pour le même client. Un seul jeu, ici.

Et ce Chromium n'exécute aucun script de page et ne joint aucune adresse
réseau : `data:` seul. Le blocage réseau tient
à deux gardes : un proxy mort au lancement (tout ce qui sort échoue, y compris
un préchargement `<link rel="prefetch">` que le routage de Playwright ne voit
pas) ET la route `_refuser` (ce qu'elle intercepte échoue sans attendre). Les
attentes de la page sont bornées à 15 s (`DELAI_PAGE_MS`) ; `file:` est
refusé par Chromium lui-même, épinglé par `tests/test_navigateur_isole.py`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Page

# Passées telles quelles à `playwright.chromium.launch(args=...)`.
OPTIONS = ["--font-render-hinting=none"]


def _refuser(route) -> None:
    """Toute requête réseau du document est refusée,
    avec le proxy mort de `PROXY_MORT` pour ce qui échappe au routage.

    Un document du produit se suffit : polices et images y sont embarquées
    en `data:`, qui ne passe jamais par le routage de Playwright (comme
    `about:`), donc n'a pas à être autorisé ici. Ce qui arrive ici est une
    ressource externe, que seul un contenu saisi à la main peut demander :
    `http://api:8000/...` ou une adresse du réseau de la box.

    Une ressource http(s) ajoutée à un gabarit sera refusée sans erreur :
    l'embarquer en `data:`.
    """
    route.abort()


# Proxy mort (port 9, discard, fermé) : ce qui sort du navigateur échoue au
# niveau réseau. `<-loopback>` retire l'exemption implicite de 127.0.0.1 et
# localhost. Argument de `launch`, pas d'`OPTIONS` : la mesure des polices ne
# change pas.
PROXY_MORT = {"server": "http://127.0.0.1:9", "bypass": "<-loopback>"}

# Borne des attentes de la page (`set_content`, sélecteurs) : 15 s, contre
# 30 s par défaut chez Playwright. Le plus lourd des documents s'imprime en
# moins de trois secondes sur la box (`reglementaire.DELAI_IMPRESSION`) ;
# au-delà, la page ne rend plus la main et le fil d'impression doit être
# libéré (cas d'un `<iframe src="file://">`).
DELAI_PAGE_MS = 15_000


@contextmanager
def page_imprimee_du_pilote(pilote, html: str) -> Iterator["Page"]:
    """Comme `page_imprimee`, mais sur un pilote Playwright DEJA demarre.

    L'atelier d'impression (`reglementaire`) garde un driver en reserve sur son
    fil - 172 des 302 ms d'un document - et ne peut donc pas ouvrir le sien a
    chaque fois. Il lui faut malgre tout le navigateur du produit : le
    lancement vit ici, avec ses options, parce que c'est la seule facon que
    `test_moteur_de_rendu` puisse garantir qu'aucun document n'est imprime par
    un moteur qui n'est pas celui qui l'a mesure.
    """
    navigateur = pilote.chromium.launch(args=OPTIONS, proxy=PROXY_MORT)
    try:
        # Sans JavaScript ni réseau : un document du produit n'a besoin
        # ni de l'un ni de l'autre, et un brouillon saisi à la main pourrait
        # s'en servir pour lire une cible interne et l'imprimer. `evaluate`
        # (mesure, gardes des tests) passe par DevTools et reste possible.
        contexte = navigateur.new_context(java_script_enabled=False)
        contexte.route("**/*", _refuser)
        contexte.set_default_timeout(DELAI_PAGE_MS)
        page = contexte.new_page()
        page.set_content(html)
        page.emulate_media(media="print")
        yield page
    finally:
        navigateur.close()


@contextmanager
def page_imprimee(html: str) -> Iterator["Page"]:
    """Une page Chromium chargée avec `html`, en média d'impression, dans le
    navigateur du produit.

    **Le seul endroit qui lance Chromium**, et c'est le fond du sujet : la
    mesure (`rapports/pagination.mesurer`), l'impression
    (`reglementaire.rendre_pdf`) et les gardes qui relisent un document rendu
    doivent voir le MÊME texte. Un rapport a
    débordé de 2,8 mm sur le runner pour cette seule raison : il était composé
    sous les options du produit et relu par un Chromium lancé nu dans le test.
    Un tour de plus du même défaut, à un étage au-dessus.

    `emulate_media(media="print")` : sans lui, on mesure la feuille d'écran.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pilote:
        with page_imprimee_du_pilote(pilote, html) as page:
            yield page
