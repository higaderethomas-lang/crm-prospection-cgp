"""La charte des documents, telle que le papier la porte.

Les couleurs sont déclarées **en HSL, avec les valeurs de
`frontend/src/index.css`** et converties ici : un hexadécimal recopié à la main
diverge au premier ajustement de la charte, une valeur HSL se compare à l'oeil
avec le fichier du front.

## Ce qu'on refuse d'imprimer

Un document de rendez-vous ne se reconnaît pas à ce qu'il montre mais à ce
qu'il ne montre pas. Pas de dégradé décoratif, pas d'ombre portée, pas de coin
très arrondi, aucune icône, aucun fond alterné dans les tableaux, aucun
« Généré le ... par ... ». Un seul aplat de couleur dans tout le document, le
bandeau de la première page. Les tableaux tiennent par des filets horizontaux
fins, les chiffres sont en chasse fixe et alignés à droite.

## L'échelle d'espacement

**Il n'y a qu'une échelle de blancs verticaux, elle est ici, et les feuilles
locales n'en inventent pas.** Six valeurs (`ESPACEMENT`), posées sur une grille
de 1,2 mm, du plus serré au plus large : liaison, paragraphe, séparation,
intertitre, partie. Un document qui espace ses paragraphes de 2 mm quand le
voisin les espace de 0 n'a pas d'échelle, il a des accidents.

**Toute marge est portée par l'élément lui-même** (`margin-top`), **jamais par
un sélecteur d'adjacence** (`p + table`). Deux raisons, toutes deux mesurées :
la feuille de mesure de `pagination.mesurer` intercale un repère de hauteur
nulle entre deux blocs, et un `+` n'y matche pas ; et l'atelier enveloppe les
blocs de texte dans un `div.module`, ce qui désarme silencieusement une règle
comme `.corps p + table` (le paragraphe toucherait l'en-tête de son tableau).

Conséquence assumée : **la liaison d'un titre à ce qu'il annonce n'est plus
réglable depuis le titre.** Deux marges adjacentes fusionnent sur la plus
grande, donc l'air sous un `h2` vaut celui que le bloc suivant porte, 3,6 mm.
On ne le rattrape pas par une marge basse négative : elle rendrait bien
2,4 mm sous les blocs qui portent une marge, et ferait chevaucher de 1,2 mm
tous ceux qui n'en portent pas.

## La police des chiffres

**Un chiffre s'imprime en Inter, chiffres tabulaires, jamais en Playfair.**
C'est la police des montants de l'écran (`text-sm tabular-nums`, Inter).
Playfair reste aux titres et aux noms ; ses chiffres à l'ancienne (hauteurs
inégales, le 1 et le 7 qui descendent) détonnent à côté des tableaux, sur les
chiffres clés, le sommaire et le centre de l'anneau. La règle est
verrouillée par `test_rapport_bilan` : chaque noeud de texte qui porte un
chiffre est mesuré dans Chromium, police et variante numérique comprises.
"""

import base64
import colorsys
import functools
import pathlib
import re

# `app/services/rapports/charte.py` -> `app/statiques`.
_STATIQUES = pathlib.Path(__file__).resolve().parents[2] / "statiques"
_POLICES = _STATIQUES / "polices"


def _hsl(teinte: float, saturation: float, luminosite: float) -> str:
    rouge, vert, bleu = colorsys.hls_to_rgb(
        teinte / 360, luminosite / 100, saturation / 100
    )
    return "#%02x%02x%02x" % (
        round(rouge * 255),
        round(vert * 255),
        round(bleu * 255),
    )


# --marque-green, --marque-gold, --marque-beige et leurs dérivés d'impression.
VERT = _hsl(169, 41, 15)
VERT_MOYEN = _hsl(169, 32, 34)
VERT_CLAIR = _hsl(169, 24, 58)
OR = _hsl(35, 51, 64)
OR_TEXTE = _hsl(35, 51, 34)
BEIGE = _hsl(41, 32, 86)
CREME = _hsl(41, 30, 97)
GRIS = _hsl(0, 0, 40)
GRIS_FILET = _hsl(41, 18, 85)
ROUGE = _hsl(0, 72, 40)
# `--marque-warning-texte` du front : ce qui appelle l'attention sans
# dire la faute - la dette d'une cascade patrimoniale, une barre au-delà
# de son seuil. Les graphiques qui en ont besoin posaient
# `#b45309`, l'ambre de Tailwind : teinte 31 et saturation 91 % au milieu
# d'une palette qui ne connaît que la teinte 35 à 51-60 %, et il se voyait.
# Une couleur de plus dans un document ne se décide pas dans un graphique.
AMBRE = _hsl(35, 60, 34)
ENCRE = "#1a1a1a"
# L'encre du TEXTE SUIVI, un cran plus claire que celle des titres et des
# tableaux : un noir pur fatigue sur un paragraphe de dix lignes, c'est un
# usage de composition et non un accident. Déclarée une fois ici plutôt
# qu'écrite en littéral à cinq endroits (`.texte`, `.corps p`, `.intro`,
# `.avertissement`, et deux fois dans `questionnaires_pdf`) : sinon la charte
# déclare une encre que la moitié du texte imprimé n'utilise pas, et
# personne ne peut la changer d'un seul geste.
ENCRE_TEXTE = "#2a2a2a"

# Les trois teintes de la répartition, dans l'ordre où les poches se lisent.
COULEURS_POCHES = (VERT, VERT_MOYEN, OR)

# L'échelle SRI, **recopiée de `frontend/src/lib/sri.ts`**, source unique du
# produit et verrouillée par `invariants-perimetre-financier.test.ts`. Ce sont
# les couleurs que les CGP voient à l'écran depuis le premier jour : un
# document qui en inventerait d'autres apprendrait un second langage de risque
# au client. Toute retouche de l'échelle touche les deux fichiers.
SRI_COULEURS = {
    # Le niveau 1 se distingue du 2 : deux niveaux réglementaires pour une
    # seule couleur ne se lisent pas, à l'écran comme sur le document. Le test
    # `test_les_couleurs_sri_du_document_sont_celles_de_l_ecran` garde les deux
    # côtés alignés.
    1: "#86efac",
    2: "#22c55e",
    3: "#84cc16",
    4: "#eab308",
    5: "#f97316",
    6: "#ef4444",
    7: "#7f1d1d",
}
SRI_LIBELLES = {
    1: "Très faible",
    2: "Faible",
    3: "Modéré faible",
    4: "Modéré",
    5: "Modéré élevé",
    6: "Élevé",
    7: "Très élevé",
}
SRI_GRIS = "#9ca3af"


def _luminance(hexa: str) -> float:
    """Luminance relative WCAG 2.1, comme `lib/sri.ts`."""

    def canal(index: int) -> float:
        valeur = int(hexa[1 + index * 2 : 3 + index * 2], 16) / 255
        return valeur / 12.92 if valeur <= 0.03928 else ((valeur + 0.055) / 1.055) ** 2.4

    return 0.2126 * canal(0) + 0.7152 * canal(1) + 0.0722 * canal(2)


def couleur_sri(valeur: int | None) -> str:
    return SRI_COULEURS.get(valeur or 0, SRI_GRIS)


SRI_ENCRE = "#1c1917"

# --- L'échelle d'espacement, une seule pour tous les documents --------------
#
# Base : la hauteur d'une ligne du corps, 4,34 mm (8,2 pt x 1,5), arrondie sur
# une grille de 1,2 mm. Les valeurs sont exposées en variables CSS (`--e1` à
# `--e6`) : une feuille locale qui a besoin d'un blanc pioche un jeton, elle
# n'écrit pas un millimétrage à elle.
ESPACEMENT = {
    # un intitulé et sa liste immédiate ; un titre et son sous-titre
    "e1": 1.2,
    # LIAISON : un titre et le bloc qu'il annonce ; un tableau et sa note
    "e2": 2.4,
    # un paragraphe et le suivant ; un bloc et un bloc de même nature
    "e3": 3.6,
    # SÉPARATION : un bloc et un bloc d'une autre nature (tableau -> encadré)
    "e4": 6.0,
    # un contenu et l'intertitre qui ouvre le sujet suivant (`h2.section`)
    "e5": 9.0,
    # un contenu et le titre de PARTIE qui suit (`.enchainement`)
    "e6": 12.0,
}


def _jetons_espacement() -> str:
    return ":root{" + "".join(
        f"--{nom}:{valeur}mm;" for nom, valeur in ESPACEMENT.items()
    ) + "}"


def couleur_texte_sri(valeur: int | None) -> str:
    """Noir ou blanc, celui qui se lit sur la couleur du niveau.

    L'échelle passe par un lime, un jaune et un orange clairs : le blanc y
    ressortait à 1,98:1 quand la règle en demande 4,5 (mesuré au navigateur).
    Le noir l'emporte donc partout sauf sur le rouge sombre du
    niveau 7.

    **Les deux ratios sont comparés, pas un seuil de luminance** : c'est la
    règle exacte de `lib/sri.ts`. Un seuil approché à 0,4 rendait du blanc sur
    l'orange du niveau 5, là où l'écran met du noir - deux documents pour le
    même risque.
    """
    luminance = _luminance(couleur_sri(valeur))
    sur_blanc = 1.05 / (luminance + 0.05)
    sur_noir = (luminance + 0.05) / 0.0614
    return SRI_ENCRE if sur_noir >= sur_blanc else "#ffffff"


@functools.cache
def _face(fichier: str, famille: str, graisse: int) -> str:
    """Une police embarquée en base64.

    Inlinée et non servie par URL : Chromium imprime sans accès réseau en
    production, et un `file://` dépendrait du répertoire de travail du
    processus. Mise en cache par le module : trois lectures disque au premier
    rendu, zéro ensuite.
    """
    donnees = base64.b64encode((_POLICES / fichier).read_bytes()).decode()
    return (
        f"@font-face{{font-family:'{famille}';font-style:normal;"
        f"font-weight:{graisse};font-display:block;"
        f"src:url(data:font/woff2;base64,{donnees}) format('woff2');}}"
    )


def polices() -> str:
    return "".join(
        (
            _face("Inter-400.woff2", "Inter", 400),
            _face("Inter-600.woff2", "Inter", 600),
            _face("PlayfairDisplay-600.woff2", "Playfair Display", 600),
        )
    )


def styles() -> str:
    """L'en-tête de style d'un document, **fontes comprises**.

    Les documents le recopiaient à l'identique (`<style>polices</style>`
    puis `<style>charte</style>`) et la **feuille de mesure de la pagination ne
    posait que la charte** : elle mesurait donc la hauteur des blocs dans la
    police de repli du système, pas dans Inter.

    Ce que ça coûtait : sur macOS le repli tombe sur Helvetica,
    proche d'Inter, et l'écart de mesure restait sous le millimètre ; sur Linux
    il tombe sur DejaVu Sans, plus large, et une fiche pouvait être
    mesurée 250 mm pour 266 rendus. La répartition la croyait sur une
    feuille, l'impression la coupait sous le pied, et **la CI comme la
    production impriment sur Linux**.

    D'où cette fonction, et la règle qu'elle porte : **il n'y a qu'un jeu de
    styles, et ce qui mesure lit le même que ce qui imprime.** Deux endroits
    qui composent leur en-tête chacun de leur côté finissent toujours par
    diverger sur celui qu'on oublie.

    **La doctrine reste ici, elle ne part pas avec le document** : ce module se
    commente abondamment, et ces commentaires partiraient tels quels dans chaque
    HTML produit (23 Ko par document, avec le détail des choix de mise en
    page). Le HTML est stocké en base et sert le portail : ce qu'on écrit pour
    les développeurs n'a pas à voyager avec ce qu'on remet au client. Les
    retirer ne touche à aucune règle, seulement à ce qui les explique.
    """
    return (
        f"<style>{polices()}</style>"
        f"<style>{_sans_commentaires(FEUILLE_DE_STYLE)}</style>"
    )


def _sans_commentaires(feuille: str) -> str:
    """La feuille sans ses commentaires, et sans les lignes vides qu'ils
    laissent. Le rendu est identique au caractère près : un commentaire CSS
    n'a jamais rien dessiné."""
    nue = re.sub(r"/\*.*?\*/", "", feuille, flags=re.DOTALL)
    return re.sub(r"\n{2,}", "\n", nue)


def feuille(*morceaux: str) -> str:
    """L'en-tête de style complet d'un document : la charte, puis les feuilles
    locales que le document ajoute.

    Passer par ici plutôt que par `styles() + "<style>..."` : les feuilles
    locales se commentent autant que la charte, et c'est ce point unique qui
    garantit que leur doctrine ne parte pas non plus dans le document remis.
    """
    local = _sans_commentaires("".join(morceaux))
    return styles() + (f"<style>{local}</style>" if local.strip() else "")


FEUILLE_DE_STYLE = f"""
@page {{ size: A4; margin: 0; }}
{_jetons_espacement()}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: 'Inter', system-ui, sans-serif; color: {ENCRE};
        font-size: 9.2pt; -webkit-print-color-adjust: exact;
        print-color-adjust: exact; font-variant-numeric: tabular-nums; }}

.page {{ width: 210mm; height: 297mm; position: relative; overflow: hidden;
         background: #fff; page-break-after: always; }}
.page:last-child {{ page-break-after: auto; }}
/* A L'ECRAN SEULEMENT : la feuille se centre dans son cadre. Un apercu vit
   dans une fenetre plus large que 210 mm, et la feuille s'y calait a gauche
   avec 600 px de blanc a droite, du blanc que le document imprime n'a
   jamais. Le rendu Chromium du PDF ne voit pas cette regle : la boite de
   page EST la feuille, il n'y a rien a centrer. */
@media screen {{
  .page {{ margin-left: auto; margin-right: auto; }}
}}
/* GÉOMÉTRIE DE LA FEUILLE. 16 mm de marge latérale et 9 mm de tête, c'était la
   marge d'un formulaire : mesuré sur le PDF, la tache de texte faisait 178 mm
   et le titre courant commençait à 9,2 mm du bord. 18 et 11 posent le document
   dans la feuille.
   18 ET NON 20, ET C'EST MESURÉ : à échelle d'espacement identique, les
   documents de la base de dev sortent en DEUX FEUILLES DE PLUS à 20 mm qu'à
   18 (94 contre 92). Deux feuilles de papier pour deux millimètres de blanc,
   c'est trop : plus c'est condensé, plus c'est lu. */
.corps {{ padding: 11mm 18mm 0; }}
.corps-suite {{ padding-top: 6mm; }}

.entete {{ display: flex; justify-content: space-between; align-items: baseline;
           padding: 11mm 18mm 0; font-size: 7pt; letter-spacing: 0.06em;
           text-transform: uppercase; color: {GRIS}; }}
.entete-titre {{ color: {OR_TEXTE}; }}
.pied {{ position: absolute; bottom: 9mm; left: 18mm; right: 18mm; display: flex;
         justify-content: space-between; font-size: 7pt; color: {GRIS};
         border-top: 0.4pt solid {GRIS_FILET}; padding-top: 2.4mm; }}

/* Le seul aplat de couleur du document. */
.bandeau {{ background: {VERT}; height: 46mm; padding: 12mm 18mm 0;
            display: flex; justify-content: space-between; align-items: flex-start; }}
.logo {{ height: 9mm; filter: brightness(0) invert(1); opacity: 0.94; }}
.bandeau-client {{ display: flex; flex-direction: column; align-items: flex-end;
                   gap: 1mm; text-align: right; }}
/* Le pied des documents signés porte les mentions du cabinet sous le nom du
   document. Déclarée ici une fois : les documents qui l'utilisent (bilan,
   DER) la recopiaient chacun dans leur feuille locale, au caractère près.
   C'est le cas que l'en-tête de ce module dit vouloir éviter : deux endroits
   qui composent la même chose finissent par diverger sur celui qu'on oublie. */
.pied-mentions {{ max-width: 164mm; line-height: 1.35; font-size: 6.2pt; }}
.bandeau-label {{ font-size: 7pt; letter-spacing: 0.1em; text-transform: uppercase;
                  color: {OR}; }}
.bandeau-nom {{ font-family: 'Playfair Display', serif; font-size: 15pt; color: #fff; }}
.bandeau-date {{ font-size: 8pt; color: {BEIGE}; }}

.titre {{ font-family: 'Playfair Display', serif; font-size: 22pt; font-weight: 600;
          color: {VERT}; line-height: 1.15; }}
.titre-suite {{ font-family: 'Playfair Display', serif; font-size: 16pt;
                font-weight: 600; color: {VERT}; }}
.sous-titre {{ font-size: 9.4pt; color: {GRIS}; margin-top: var(--e1); }}
.filet-or {{ height: 1.2pt; background: {OR}; width: 100%;
             margin: var(--e3) 0 var(--e4); }}
/* Le filet court appartient au titre de partie qu'il souligne : il reste collé
   au-dessus (`--e1`), et sa marge basse NÉGATIVE retranche `--e3` à celle du
   bloc qui suit - l'intertitre qui ouvre une partie n'a rien à séparer de ce
   qui le précède, le titre de partie vient de le dire. Sans elle, un `h2` en
   ouverture de partie posait ses 9 mm sous le filet : 11,8 mm d'air sous un
   titre qui n'en a que 12 au-dessus, et deux sections du bilan cessaient de
      s'enchaîner faute de place.
   Sûre parce que bornée : ce qui peut suivre un titre de partie porte au
   moins `--e2`, donc rien ne chevauche. */
.filet-or.court {{ width: 22mm;
                   margin: var(--e1) 0 calc(var(--e1) - var(--e3)); }}

/* =========================================================================
   L'ÉCHELLE D'ESPACEMENT, appliquée. Voir l'en-tête du module.
   Chaque bloc porte SA marge haute ; aucun sélecteur d'adjacence.
   ========================================================================= */
.corps p, .corps table, .corps ul, .corps ol,
.corps .repartition, .corps .graphe, .corps .chiffres, .corps .chiffres-cles,
.corps .signatures, .corps .completude, .corps .module, .corps .manques,
.corps .hypotheses, .corps .schema-detention {{ margin-top: var(--e3); }}
/* Un titre de partie ne porte pas sa marge : elle est dans `.enchainement`,
   que la répartition pose ET compte (`ESPACE_ENCHAINEMENT_MM`). Lui en donner
   une seconde la ferait payer deux fois, ou paraître en tête de feuille. */
.corps h1 {{ margin-top: 0; }}
/* EN TÊTE DE FEUILLE, IL N'Y A RIEN À SÉPARER. Sans cette règle, une page
   composée à la main ouvrirait sur neuf millimètres de blanc sous l'en-tête
   courant et déborderait sous son pied : la répartition mesurée ne la
   rattrape pas.
   Sans effet sur les documents paginés, et sûre pour eux : la feuille de
   mesure ouvre sur un repère, donc elle COMPTE cette marge que la feuille
   imprimée n'aura pas - elle sur-estime, elle ne tronque jamais. */
.corps > *:first-child {{ margin-top: 0; }}
/* Une liste suit l'intitulé qui l'annonce : liaison, pas séparation. */
.corps ul, .corps ol {{ margin-top: var(--e2); }}
/* Le sous-titre appartient au titre qu'il précise. */
.corps .sous-titre {{ margin-top: var(--e1); }}
/* Un graphique est un bloc, pas un mot dans une phrase : `inline` par défaut,
   un `<svg>` s'assoit sur la ligne de base et traîne sous lui le talon de sa
   ligne. Posé en bloc, il prend sa marge comme les autres - sans elle il
      touchait l'intertitre qui l'annonce (bilan, « Du patrimoine brut au
      patrimoine net »). */
.corps svg {{ display: block; }}
.corps > svg, .corps .sous-bloc > svg,
.corps .schema-detention {{ margin-top: var(--e3); }}
.corps .deux-colonnes {{ margin-top: var(--e3); }}
/* L'AIR D'UN INTERTITRE EN TÊTE DE COLONNE SE COMPTAIT DEUX FOIS. Quand les
   colonnes s'ouvrent chacune sur leur `h2.section`, le bloc posait son `--e3`
   et chaque colonne y ajoutait le `--e5` de son titre : 12,6 mm au-dessus
      d'un intertitre dont l'échelle dit 9,0. Mesuré au Chromium du conteneur,
      ces 3,6 mm de trop pèsent quatre fois dans le bilan et
   décidaient qu'une section s'y enchaîne ou non.
   L'air passe donc sur le BLOC (`--e5`, mesurable et visible d'un bloc à
   l'autre) et sort de la colonne, qui s'ouvre au bord du bloc : les deux
   colonnes s'ouvrent toujours sur la même ligne, et l'air vaut 9,0 une fois.
   Sous un titre de partie il rend 6,6 mm, la marge basse négative du filet
   court retranchée, comme un `h2` de pleine largeur au même endroit.
   `:has()` et non une classe posée par les documents : la règle suit la
   forme du bloc, elle ne se recopie pas dans huit appels. Un bloc à deux
   colonnes ANNONCÉ par un intertitre (la ventilation des poches, dont les
   colonnes s'ouvrent sur un tableau) garde `--e3` : c'est une liaison, son
   titre vient de le dire. */
.corps .deux-colonnes:has(> div > .section:first-child) {{ margin-top: var(--e5); }}
.corps .deux-colonnes:has(> div > .section:first-child)
       > div > .section:first-child {{ margin-top: 0; }}
/* La note appartient au tableau qu'elle commente, la légende à son
   graphique : liaison. */
.corps .note, .corps .legende-graphe {{ margin-top: var(--e2); }}
/* Séparation : le bloc change de nature. */
.corps .avertissement, .corps .mention-legale, .corps .lieu-signature,
.corps .sous-bloc, .corps .intitule-tableau {{ margin-top: var(--e4); }}
/* La mention porte déjà son filet et sa réserve : `--e3` suffit, et trois
   mentions à la suite ne creusent pas un trou. */
.corps .mention {{ margin-top: var(--e3); }}
/* L'intitulé qui annonce un tableau sans ouvrir de section. Même liaison
   qu'un `h2`. */
.corps .intitule-tableau {{ margin-bottom: var(--e2); }}

/* `h2` nu autant que `.section` : des blocs composés ailleurs entrent dans
   la page avec leurs propres balises, sans être réécrits. */
/* L'AIR AU-DESSUS D'UN INTERTITRE. Avec la même marge des deux côtés
   (3,80 mm au-dessus, 3,66 mm en dessous, soit un rapport de 1,04), un titre
   collé à la section du haut ne sépare rien, et 3,80 mm est plus court
   qu'une ligne de corps (4,34 mm) : changer de sujet coûtait moins d'espace
   que revenir à la ligne.
   `--e5` au-dessus, `--e2` en dessous. Comme la marge du bloc SUIVANT vaut
   `--e3` et que deux marges adjacentes fusionnent sur la plus grande, la
   liaison imprimée vaut 3,6 mm : 1,4 de plus qu'avant, pour 5,2 de plus
   au-dessus. Le rapport passe de 1,04 à 2,5. C'est l'arbitrage d'une charte
   sans sélecteur d'adjacence - une marge basse négative rendrait bien 2,4 mm,
   mais elle ferait chevaucher tout bloc qui n'en porte pas (les lignes du
   sommaire du bilan, mesurées à -1,2 mm). */
.section, .corps h2 {{ font-size: 8pt; font-weight: 600; letter-spacing: 0.1em;
            text-transform: uppercase; color: {VERT};
            border-bottom: 0.8pt solid {GRIS_FILET}; padding-bottom: 1.2mm;
            margin: var(--e5) 0 var(--e2);
            display: flex; justify-content: space-between;
            align-items: baseline; }}
.section-complement {{ font-weight: 400; letter-spacing: 0; text-transform: none;
                       color: {GRIS}; font-size: 7.6pt; }}
/* En colonne, un intitulé et son complément ne tiennent pas toujours sur la
   même ligne : chacun s'enroulerait sur deux lignes et ils se
   chevaucheraient en escalier. Ils passent alors l'un sous l'autre, le
   complément restant calé à droite. */
.deux-colonnes .section {{ flex-wrap: wrap; }}
.deux-colonnes .section-complement {{ margin-left: auto; }}

.repartition {{ display: flex; gap: 12mm; align-items: center; }}
/* En Inter et non en Playfair : c'est un chiffre (règle de l'en-tête). */
.donut-montant {{ font-family: 'Inter', system-ui, sans-serif; font-size: 12px;
                  fill: {VERT}; font-weight: 600; }}
/* Même correction, autre échelle : le donut se rend sur un `viewBox` de 180
   pour 48 mm, donc 0,75 px par unité, et 7,5 u s'imprimaient à 5,63 pt. 9,4 u
   les portent à 7,05 pt. Le mot tient dans l'anneau : il est mesuré après. */
.donut-legende {{ font-size: 9.4px; fill: {GRIS}; letter-spacing: 0.08em;
                  text-transform: uppercase; }}
.legende {{ flex: 1; }}
.legende-ligne {{ display: flex; align-items: center; gap: 3mm; padding: 2.2mm 0;
                  border-bottom: 0.4pt solid {GRIS_FILET}; }}
.pastille {{ width: 2.6mm; height: 2.6mm; border-radius: 50%; flex: none; }}
.legende-nom {{ flex: 1; }}
.legende-poids {{ width: 14mm; text-align: right; color: {GRIS}; }}
.legende-montant {{ width: 28mm; text-align: right; font-weight: 600; }}

/* **`.corps .note` ET `.note`**, pour la raison écrite six lignes plus bas à
   propos de `.mention-legale` : `.corps p` (0,1,1) l'emporte sur une classe
   nue (0,1,0), et la règle serait donc MUETTE sur tout `<p class='note'>`
   (la note sortirait à 8,2 pt en encre au lieu de 7,6 en gris). Le même
   objet éditorial se lirait comme du texte courant ici et comme une note là.
   La couleur se perdrait même sur `.note.compacte`, dont seule la taille
   passerait (0,2,0) sans que le gris suive. */
/* **Pleine mesure, comme tout le reste du document.** Une borne à 110 mm
   (148 signes par ligne quand l'oeil en suit 45 à 75) coûte plus cher que le
   mal : sous un tableau qui tient 174 mm, un pavé gris de 110 mm ferré à
   gauche ouvre 64 mm de blanc à droite, et le filet de `.mention`
   s'arrêterait avec lui, en plein milieu de la feuille. L'oeil n'y lirait
   plus des notes mais un désalignement, de grandes zones de vide.
   Un document n'a qu'une tache de texte, et le petit corps n'y fait pas
   exception. Les deux colonnes ont été essayées et rendues : elles coupent des
   phrases de trois lignes en six fragments et ajoutent un second axe de
   lecture à un document qui n'en a qu'un. Ce qui borne vraiment la fatigue de
   lecture, c'est la LONGUEUR du bloc, pas sa largeur : aucun de ces pavés ne
   dépasse quatre lignes. */
.note, .corps .note {{ font-size: 7.6pt; color: {GRIS}; line-height: 1.5; }}
.note.compacte, .corps .note.compacte {{ font-size: 7pt; line-height: 1.4; }}
.texte, .corps p {{ font-size: 8.2pt; line-height: 1.5; color: {ENCRE_TEXTE}; }}

/* **Pas de mot seul en fin de paragraphe.** `text-wrap: pretty`
   demande au moteur de remonter un mot quand la dernière ligne serait trop
   courte ; il n'en coupe aucun et n'ajoute aucune ligne. Mesuré sur les
   documents avant de le poser : moins de paragraphes finissent sur un mot
   seul, à hauteur de texte RIGOUREUSEMENT identique. Zéro coût de
   pagination, donc, et c'est ce qui permet de le poser sans rien remesurer.
   Déclaré ici et non dans une feuille locale : une veuve n'est pas un défaut
   d'un document, c'en est un de la composition. */
.corps p, .corps .note, .corps .mention, .corps li,
.corps .intro, .corps .texte {{ text-wrap: pretty; }}
/* Une seule taille pour la mention légale : sans elle, un document la
   composerait à 8,2 pt (héritée du corps) et le DER à 8, remis ensemble.
   Écrite `.corps p.mention-legale` et non `.mention-legale` : `.corps p` est
   plus spécifique qu'une classe nue, et la règle serait muette sur un `<p>`. */
.corps p.mention-legale {{ font-size: 8pt; color: {ENCRE}; }}
/* **Pas de `.corps table + p` ici**, et c'est délibéré. Une telle règle
   décollerait la phrase qui commente un tableau de son dernier filet ; mais
   aucune marge ne passe par un sélecteur d'adjacence - la feuille de mesure
   intercale un repère de hauteur nulle entre deux blocs, et un `+` n'y matche
   pas. La règle serait donc inopérante là où elle prétend corriger. Ce
   que porte la grille `--e1..--e6` le fait pour tous les blocs à la fois. */
/* Liée au corps pour la même raison que `.note` : muette sur un `<p>`, elle
   rendrait 8,2 pt au lieu de 8,4 sur le DER - le paragraphe d'ouverture
   aurait exactement la taille des paragraphes qu'il annonce. */
.intro, .corps .intro {{ font-size: 8.4pt; line-height: 1.5; color: {ENCRE_TEXTE}; }}

.deux-colonnes {{ display: flex; gap: 10mm; }}
.deux-colonnes > div {{ flex: 1; min-width: 0; }}

/* L'espace entre deux sections enchaînées sur une même feuille, et l'air
   au-dessus de tout titre de PARTIE en cours de feuille. Sa hauteur est
   `pagination.ESPACE_ENCHAINEMENT_MM` : la répartition la compte, la feuille
   la dessine, et les deux doivent dire le même chiffre.
   Portée ici et non sur `h1.titre-suite` : une marge sur le titre serait
   comptée à la mesure pour CHAQUE section, y compris celles qui ouvrent une
   feuille et où elle ne s'imprime pas - la répartition croirait le document
   plus haut qu'il n'est et lui donnerait des feuilles pour rien. */
.enchainement {{ height: var(--e6); }}

/* **CE QUI OUVRE UNE FEUILLE NE PORTE PAS SA MARGE HAUTE.**
   L'échelle veut que chaque bloc porte sa marge ; en tête de feuille, cette
   marge ne sépare plus rien - elle creuse. Le DER pose `--e6` sur tout
   `h2.section` (plus d'air entre les blocs), ce qui est juste ENTRE deux
   blocs et faux au-dessus du premier : sans cette règle il ouvrirait ses
   feuilles 18 mm sous le haut du corps quand les autres documents ouvrent
   à 6.
   **La seconde ligne vaut pour les blocs enveloppés dans `div.module`** :
   annuler la marge du module sans annuler celle de son premier enfant ne
   servirait à rien, les deux fusionnent sur la plus grande.
   **`:not(.mesure)` est de précaution** : la feuille de mesure ouvre sur un
   repère de hauteur nulle, jamais sur un bloc, donc les hauteurs mesurées ne
   bougent pas - une feuille se remplit d'un poil moins que ce que la
   répartition lui accorde, jamais davantage. */
.corps:not(.mesure) > :first-child,
.corps:not(.mesure) > :first-child > :first-child {{ margin-top: 0; }}
/* En tête de feuille il n'y a rien à séparer. */
.corps > .enchainement:first-child {{ height: 0; }}

/* Tableaux : filets horizontaux seulement, jamais de fond alterné. Stylés par
   balise pour que les tableaux composés ailleurs en héritent sans porter de classe. */
table {{ width: 100%; border-collapse: collapse; }}
.paires td {{ padding: 1.3mm 0; border-bottom: 0.4pt solid {GRIS_FILET};
              font-size: 8.6pt; }}
.paires td.valeur {{ text-align: right; font-weight: 600; }}
/* **Une valeur longue se replie à gauche.** La cellule ferre à droite, et une
   valeur sur trois lignes l'était ligne par ligne : une longue raison sociale
   sortait en drapeau au bord gauche déchiqueté. Le `span` en `inline-block`
   prend la largeur de son texte : une valeur courte reste au bord droit, comme
   les montants voisins ; une valeur qui passe à la ligne occupe toute la
   cellule, et ses lignes partent toutes du même bord gauche - une seule tache
   de texte. Ferrer à gauche TOUTES les valeurs textuelles ferait un damier
   avec les montants. */
.paires td.valeur > span {{ display: inline-block; text-align: left; }}
/* **L'intitulé garde sa place ; c'est la valeur qui s'enroule.** Sans plancher,
   une valeur longue mange la colonne de gauche et c'est l'INTITULÉ qui
   part sur deux lignes, pendant que la valeur qui l'a poussé tient, elle,
   sur une ligne. Un intitulé sur deux lignes désaligne aussi le
   filet de sa ligne avec celui de la colonne d'à côté. */
.paires td:first-child {{ min-width: 34mm; }}
/* La pastille de risque et son mot ne se séparent pas : dans une colonne
   étroite, « Modéré » passerait sous le « 4 ». C'est un couple, pas deux
   valeurs. */
.paires td.valeur:has(.sri) {{ white-space: nowrap; }}

.donnees, .corps table {{ font-size: 8.4pt; }}
.donnees th, .corps table th {{ font-size: 7.4pt; font-weight: 500;
               letter-spacing: 0.04em; color: {GRIS}; text-transform: uppercase;
               text-align: right; padding: 0 0 1.8mm;
               border-bottom: 0.8pt solid {VERT}; }}
.donnees td, .corps table td {{ text-align: right; padding: 1.5mm 0;
               border-bottom: 0.4pt solid {GRIS_FILET}; }}
.donnees .gauche, .corps table .gauche {{ text-align: left; }}
.donnees th:first-child, .corps table th:first-child,
.donnees td:first-child, .corps table td:first-child {{ text-align: left; }}
.donnees tfoot td, .corps table tfoot td {{ font-weight: 600;
               border-top: 0.8pt solid {VERT}; border-bottom: none; color: {VERT}; }}
/* `padding-block` et non `padding` : la forme courte remettait `padding-left`
   à zéro, et comme `.donnees.compacte td` (0,2,1) l'emporte en spécificité sur
   `.donnees td + td` (0,1,2), TOUS les tableaux compacts perdaient leur
      gouttière quel que soit l'ordre des règles : le chiffre touchait la
      barre de ventilation qui l'illustre. */
.donnees.compacte td {{ padding-block: 1.3mm; }}
.donnees th + th, .donnees td + td,
.corps table th + th, .corps table td + td {{ padding-left: 4mm; }}
/* Le tableau des crédits du bilan porte dix colonnes (titulaire, début et
   durée saisis compris) : à 4 mm de gouttière,
   des capitaux à sept chiffres poussaient « Par mois » 1,5 mm hors de la
   feuille (`test_le_tableau_des_credits_tient_dans_la_largeur_de_la_feuille`).
   Gouttière serrée à 2,2 mm, chasse inchangée. */
.corps table.credits th + th, .corps table.credits td + td {{ padding-left: 2.2mm; }}

/* Un tableau large (treize colonnes réglementaires, comme celles de
   l'annexe 1 de l'arrêté du 24 février 2022) : à la chasse du reste du
   document, ses nombres se cassaient sur trois lignes (« 99 / 000,00 / € »)
   et la dernière colonne sortait de la feuille. Chasse réduite, colonnes
   serrées, et seule la première s'enroule : un nom long tient sur deux
   lignes, un montant jamais. */
/* La chasse et les gouttières sont mesurées, pas choisies : à treize colonnes
   et à des montants de 980 k€, la largeur minimale du tableau vaut 171,8 mm
   pour 174 de tache de texte. À 6,2 pt elle en demandait 180,6 et la
   dernière colonne s'imprimait à 0,8 mm du bord de la feuille. */
/* 5,4 pt et non 5,8, et une gouttiere de 0,4 mm : la CI refuse 5,8 (1,74 mm
   d'encre hors marge sur la dernière colonne).
   Le rendu FAIT FOI DANS LE CHROMIUM DU CONTENEUR (Linux), pas sur un Mac,
   ou la meme feuille tient : la metrique des polices n'y est pas la meme, et
   treize colonnes reglementaires sur un A4 portrait ne laissent aucune marge
   d'erreur. Regle a 4 mm de jeu pour que l'ecart de plateforme ne bascule
   plus le tableau. */
/* --- L'EN-TÊTE DES COLONNES : des intitulés lisibles, coupés là où le
   document le décide.

   Trois défauts se cumulaient sur la feuille remise au client :

   1. **Les intitulés se touchaient.** La gouttière de 0,4 mm avait été réglée
      pour les CHIFFRES, qui sont courts ; sur des intitulés qui remplissent
      leur colonne, elle donnait « RÉPARTITIONMONTANT ANNÉE » et
      « COMMISSIONCOMMISSION » d'un seul tenant. Deux colonnes distinctes se
      lisaient comme un seul mot.
   2. **Ils se cassaient au hasard**, chacun sur une à trois lignes selon la
      largeur que le navigateur lui laissait, et le résultat montait et
      descendait en escalier (« TOTAL / DES / FRAIS / (B + / C) » à côté d'un
      « ANNÉE » sur une ligne). C'est le document qui décide de ces coupures
      maintenant, pas la place restante.
   3. **Ils étaient centrés sur la hauteur de la bande**, donc aucun ne
      partageait de ligne de base avec ses voisins.

   Le remède tient en trois règles : une vraie gouttière (1,4 mm), une coupure
   écrite dans le document (`<br>` posés par `_entete_support`), et tout ce
   monde assis sur le filet (`vertical-align: bottom`). La place que cela
   demande est reprise sur la colonne du nom, qui en avait de reste.

   **ET LA PLACE VIENT DES INTITULÉS EUX-MÊMES.** Ce tableau composait ses
   chiffres en 5,4 pt et ses intitulés en 7,4 pt, la règle générale des `th`
   n'ayant jamais été rattrapée ici. Les en-têtes étaient donc un tiers plus
   gros que les données - lisibles, eux - et ce sont eux qui imposaient la
   largeur de neuf colonnes sur douze : le client peinait sur les nombres pour
      qu'on lui écrive « RÉPARTITION » en grand. Renversé : les
   intitulés passent à 5,4 pt, les chiffres montent à 6,4 (+ 19 %), et il
   reste de quoi payer les gouttières.

   Mesuré à treize colonnes (la garde en exige une de plus que le document) :
   ce réglage tient jusqu'à 2,0 mm de gouttière sur macOS, on en pose 1,2, soit
      9,6 mm de jeu. Le Chromium du conteneur (Linux) reste le juge : il rendait
      1,74 mm hors marge là où le Mac tenait. */
.corps table.supports {{ font-size: 6.4pt; }}
.corps table.supports td {{ white-space: nowrap; }}
.corps table.supports th + th,
.corps table.supports td + td {{ padding-left: 1.2mm; }}
/* Les intitulés s'enroulent, les chiffres jamais : « Total des frais » sur
   deux lignes ne coûte rien, « 247 500,00 € » coupé en trois est illisible.
   Ce sont les intitulés qui imposaient la largeur, et le tableau sortait de
   la feuille par la droite - invisible sur le HTML, invisible sur le PDF. */
.corps table.supports th {{ font-size: 5.4pt; white-space: normal;
               letter-spacing: 0; vertical-align: bottom; line-height: 1.15;
               padding-bottom: 1.2mm; }}
/* Le nom de la colonne, et sous lui sa formule. Les séparer, c'est ce qui
   permet de couper l'un sans couper l'autre : « (A-B-C) » cassé entre deux
   lignes ne veut plus rien dire, et c'est ce qui arrivait. La formule se lit
   comme une légende - même corps, casse d'origine, gris du texte courant -
   pour qu'elle ne se confonde pas avec un second mot de l'intitulé. */
.corps table.supports th .t {{ display: block; }}
.corps table.supports th .f {{ display: block; text-transform: none;
               font-weight: 400; color: {GRIS}; }}
/* Un quart de la largeur pour le nom du support : à sa largeur naturelle,
   un nom long s'enroulait sur six lignes et faisait à lui seul un
   centimètre et demi de hauteur de tableau.
   L'ISIN se lit sous le nom au lieu de tenir une colonne :
   la place ainsi rendue va à celle-ci, et le pourcentage la lui garantit face
   à onze colonnes de chiffres qui ne s'enroulent pas. */
.corps table.supports th:first-child,
/* 24 % : les onze gouttières d'intitulés qui ne se touchent plus coûtent
   11 mm, et cette colonne est la seule qui en a à rendre - à 30 % les noms
   tenaient sur une ligne avec 18 mm de blanc derrière eux. */
.corps table.supports td:first-child {{ white-space: normal; width: 24%; }}
/* L'ISIN sous le nom se lit plus petit que lui. La règle générale `.isin` le
   pose à 7 pt, ce qui le rendrait PLUS GROS que le nom dans ce tableau-ci. */
.corps table.supports .isin {{ font-size: 5.4pt; }}
/* --- Un tableau coupé entre deux lignes (`.tranche`) ---------------------
   Deux tranches VOISINES sont deux `<table>` adjacents : elles ont atterri
   sur la même feuille, il n'y a rien à recommencer. On efface alors l'air
   entre les deux et l'en-tête de la seconde, et le lecteur voit un tableau
   d'une pièce. Séparées par la répartition, la seconde ouvre sa feuille :
   elle n'a plus de voisine, la règle ne s'applique pas, et elle reprend son
   en-tête - six colonnes de chiffres sans en-tête ne se lisent pas.
   `:not(.mesure)` : la feuille de mesure de `pagination` pose toutes les
   tranches à la suite, donc TOUTES seraient recollées et se mesureraient
   sans leur en-tête. Elle les mesure à leur pire cas ; une tranche recollée
   occupe un peu moins que mesuré, jamais plus.

      **Porté par la charte** pour servir tout tableau qui se coupe. Trois
      règles de cascade recollent les tranches sans jamais relire ce qu'on vient
      d'écrire. `table-layout: fixed` avec elles : en disposition automatique,
   deux tranches se dimensionnent chacune sur SON contenu et le recollage se
   voit au premier filet. */
.tranche {{ table-layout: fixed; }}
.corps:not(.mesure) .tranche + .tranche {{ margin-top: 0; }}
.corps:not(.mesure) .tranche + .tranche > thead {{ display: none; }}
.ligne-forte td, tr.total td {{ font-weight: 600; }}
.fort {{ font-weight: 600; }}
.discret, .nul {{ color: {GRIS}; }}
/* **Un tiret d'absence ne s'aligne pas comme un nombre.**
   Ferré à droite dans un tableau à gouttière serrée (onze colonnes,
   1,60 mm), un tiret de colonne vide se collait au « 10,84 % » de la colonne
   suivante : « - 10,84 % » se lit « -10,84 % », une performance nette
   positive présentée en perte, sur un document remis au client.
   Centré, il ne touche plus ni son voisin de gauche ni celui de droite, et
   ne coûte pas la largeur qu'une gouttière plus grande aurait prise - le
   tableau occupe déjà les 174 mm du corps de page.

   **DANS CE TABLEAU-LÀ, ET NULLE PART AILLEURS.** La règle ne corrige qu'un
   chevauchement de gouttière serrée : celle de `.supports` vaut 1,2 mm,
   celle de tous les autres 4 mm - à 4 mm, un tiret ferré à droite ne touche
   pas le nombre de la colonne suivante, il n'y a rien à écarter. Ailleurs
   elle ne ferait que sortir le tiret de l'alignement de sa colonne (jusqu'à
   30 mm sur « Horizon de placement » dans le bilan). C'est le raisonnement
   qui sort déjà `.paires` de la règle, tenu jusqu'au bout : là où il n'y a
   pas de chevauchement à corriger, il n'y a qu'un alignement à casser. */
.corps table.supports td:has(> .nul:only-child) {{ text-align: center; }}
.perf {{ font-weight: 600; color: {OR_TEXTE}; }}
.negatif {{ font-weight: 600; color: {ROUGE}; }}
.isin {{ display: block; font-size: 7pt; color: {GRIS}; letter-spacing: 0.04em; }}

/* Même pastille qu'à l'écran (`PastilleSri`) : ronde, la couleur du niveau,
   le chiffre en noir ou en blanc selon ce qui s'y lit. */
.sri-libelle {{ margin-left: 2mm; font-weight: 400; color: {GRIS};
                font-size: 8pt; }}
.sri {{ display: inline-block; width: 4.4mm; height: 4.4mm; line-height: 4.4mm;
        text-align: center; border-radius: 50%; font-size: 7pt;
        font-weight: 700; }}

.graphe {{ margin-top: var(--e3); }}
/* **9,8 et non 7,4.** Un SVG posé en `width='100%'` sur un
   `viewBox` de 690 se rend sur 657,6 px : ses unités valent 0,953 px, et
   7,4 u s'imprimeraient donc à **5,29 pt**, le plus petit texte de tout le
   système. Ce sont les années sous les courbes et le repère « investi » de
   la projection, sur un document remis au client. Le bilan
   compose ses graphiques sur un `viewBox` de 520, où les mêmes étiquettes
   sortent entre 6,64 et 8,06 pt : deux documents du même dossier n'auraient
   pas la même typographie de graphique. 9,8 u ramène celles-ci à 7,0 pt, le
   corps d'une note compacte. */
.axe {{ font-size: 9.8px; fill: {GRIS}; }}
.barre-titre {{ font-size: 9.4px; fill: {ENCRE}; font-weight: 600; }}
.barre-sous {{ font-size: 8px; fill: {GRIS}; }}
.barre-valeur {{ font-size: 9.6px; font-weight: 600; fill: {ENCRE}; }}
.barre-gain {{ font-size: 8.4px; font-weight: 600; }}
/* La légende appartient au graphique qu'elle décrit ; ce qui suit porte sa
   propre marge, et n'a plus besoin d'une marge basse ici. */
.legende-graphe {{ display: flex; gap: 8mm; font-size: 7.6pt; color: {GRIS};
                   margin-top: var(--e2); }}
.legende-graphe .trait {{ display: inline-block; width: 7mm; height: 0;
                          vertical-align: middle; margin-right: 2mm; }}
.legende-graphe .plein {{ border-top: 1.6pt solid {VERT}; }}
.legende-graphe .pointille {{ border-top: 1.2pt dashed {VERT_CLAIR}; }}
.legende-graphe .or {{ border-top: 1.6pt solid {OR}; }}
.legende-graphe .carre {{ display: inline-block; width: 2.4mm; height: 2.4mm;
                          margin-right: 2mm; vertical-align: middle; }}
.legende-graphe .carre.fonds {{ background: {VERT}; }}
.legende-graphe .carre.euro {{ background: {VERT_CLAIR}; }}
.legende-graphe .carre.structure {{ background: {OR}; }}

/* La ventilation : le chiffre, puis sa silhouette. La barre est la dernière
   colonne et prend ce qui reste, les deux premières étant serrées sur leur
   contenu. */
.ventilation td, .ventilation th {{ vertical-align: middle; }}
.ventilation .colonne-barre {{ width: 40%; }}
.barre {{ display: block; height: 2.2mm; background: {GRIS_FILET};
          width: 100%; }}
.barre-pleine {{ display: block; height: 100%; background: {VERT_MOYEN}; }}

/* Les issues : une ligne par issue, la pastille
   rappelant la couleur de sa barre dans le graphique juste au-dessus. */
.issues td {{ vertical-align: top; padding: 1.5mm 0; }}
.issue-puce {{ display: inline-block; width: 2.2mm; height: 2.2mm;
               border-radius: 50%; margin-right: 2mm; vertical-align: middle; }}
.issue-titre {{ font-weight: 600; color: {VERT}; }}
.issue-hypothese {{ display: block; font-size: 7.2pt; color: {GRIS};
                    line-height: 1.35; margin-top: 0.7mm; padding-right: 6mm; }}
.issues td + td {{ white-space: nowrap; }}

.sommaire {{ list-style: none; }}
/* 1,2 mm et non 2,4 : la même réserve qu'une ligne de `.paires` (1,3 mm), et
   le filet fait déjà la séparation. C'est ce qui rend à une page composée à
   la main les six millimètres que l'échelle d'espacement lui prend : la
   répartition mesurée ne la rattrape pas, et elle déborderait sous son pied. */
.sommaire li {{ display: flex; align-items: baseline; gap: 4mm; padding: 1.2mm 0;
                border-bottom: 0.4pt solid {GRIS_FILET}; }}
/* 10 mm et non 5 : une section à cheval sur deux feuilles s'annonce « 6-8 »,
   qui repassait à la ligne et cassait l'alignement de toute la liste.
   `OR_TEXTE` et non `OR` : l'or de la charte contraste à 2,14:1 sur blanc,
   sous le plancher de 3:1 même pour du grand texte, et ce sont des numéros
   de page - ils doivent se lire d'un coup d'oeil. L'or reste aux filets et
      aux aplats, où il ne porte pas de texte. */
.sommaire-num {{ font-size: 10pt; font-weight: 600;
                 color: {OR_TEXTE}; width: 10mm; white-space: nowrap; }}
.sommaire-titre {{ font-weight: 600; width: 46mm; }}
.sommaire-detail {{ color: {GRIS}; font-size: 8.4pt; }}

/* L'avertissement de couverture partielle : le même bandeau que l'onglet
   Analyse, filet or à gauche et fond crème très clair. Pas un encadré rouge -
   ce n'est pas une erreur, c'est le périmètre de ce qui est mesuré. */
.avertissement, .corps .avertissement {{
                  font-size: 7.8pt; line-height: 1.5; color: {ENCRE_TEXTE};
                  background: {CREME}; border-left: 1.6pt solid {OR};
                  padding: 2.6mm 3.5mm; }}

/* Les hypothèses de la projection : une par ligne, son nom en tête. */
.hypotheses {{ list-style: none; font-size: 7.8pt; color: {GRIS};
               line-height: 1.45; }}
.hypotheses li {{ padding: 1.8mm 0; border-bottom: 0.4pt solid {GRIS_FILET}; }}
.hypotheses li:last-child {{ border-bottom: none; }}
/* **DEUX COLONNES, pas un mot en gras suivi de son texte.** En
   flux, `min-width` ne fait qu'un plancher : « Capital à l'échéance » le
   dépasse et pousse sa clause plus loin que les autres, si bien que les
   définitions commenceraient à des
   abscisses différentes. Et la deuxième ligne de chacune revenait à la marge,
   sous l'intitulé : le texte n'avait pas de colonne, il coulait autour d'un
   mot. Deux boîtes côte à côte donnent une seule abscisse de départ et un
   pavé qui reste aligné sur toute sa hauteur.

   `padding-right` autant que la base : un intitulé plus long que la gouttière
   touchait le premier mot de sa clause, et les deux se lisaient comme une
   seule phrase.

   **32 mm et non 24** : à 24, la colonne fixée rendait sur DEUX lignes ce que
   le flux poussait plus loin - « Capital à » puis « l'échéance », 26,3 mm de
   texte pour 21 d'utile. Mesuré : 30 mm ne suffisait pas non plus (27 mm
   utiles contre 27,5 nécessaires, il cassait d'un demi-millimètre), 32 les
   tient tous sur une ligne et laisse 126 mm à la clause. */
.hypotheses li:has(.hypothese-titre) {{ display: flex; align-items: baseline; }}
.hypothese-titre {{ flex: 0 0 32mm; font-weight: 600;
                    color: {VERT}; padding-right: 3mm; }}
.hypotheses.simples li {{ padding-left: 4mm; border-bottom: none;
                          border-left: 1pt solid {GRIS_FILET}; margin-bottom: 1.2mm; }}

/* Le taux annuel sous un montant projeté. */
.sous-valeur {{ display: block; font-size: 6.8pt; color: {GRIS};
                font-weight: 400; margin-top: 0.4mm; }}
tfoot tr.sans-filet td {{ border-top: none; font-weight: 400; padding-top: 0.6mm; }}

.manques {{ list-style: none; font-size: 8pt; color: {GRIS}; }}
.manques li {{ padding: 1.4mm 0 1.4mm 4mm; border-left: 1pt solid {OR};
               margin-bottom: 1.4mm; line-height: 1.45; }}

/* **Pleine mesure, comme `.note`**, et pour la raison écrite là-bas : bornée à
   110 mm, elle traînait derrière elle un filet qui s'arrêtait au milieu de la
   feuille, sous des tableaux qui en tiennent 174. Le corps monte en revanche de
      6,6 à 7 pt : c'est la mention que le client relit quand il
   conteste, et 6,6 pt était illisible sur un tirage papier. */
.mention, p.mention, .corps .mention {{
            font-size: 7pt; line-height: 1.45; color: {GRIS};
            padding-top: 2mm; border-top: 0.4pt solid {GRIS_FILET}; }}
"""
