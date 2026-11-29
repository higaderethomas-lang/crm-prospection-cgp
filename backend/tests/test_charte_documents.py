"""La charte, mesurée sur TOUS les documents et non sur un seul.

Pourquoi ce fichier existe : une règle comme celle des chiffres en Inter,
verrouillée par `test_rapport_bilan.py` seul, ne mesurerait que le bilan ; un
autre document pourrait sortir ses chiffres en Playfair sans qu'un seul test
rougisse. Une règle transverse se vérifie sur tous ses sujets ou elle ne se
vérifie pas.

Tout est **mesuré dans Chromium**, jamais lu dans la feuille de style : une
règle plus spécifique posée ailleurs l'emporterait sans que le CSS le dise,
comme `.donnees.compacte td` qui écraserait le `padding-left` de
`.donnees td + td`.

**Le navigateur du produit, et lui seul** (`services/navigateur.page_imprimee`).
Un `sync_playwright()` ouvert ici lancerait un Chromium aux options par défaut,
qui ne voit pas le même texte que celui qui imprime - c'est ce que
`test_moteur_de_rendu` interdit. Une garde qui mesure sous un autre moteur que le document mesure
autre chose que le document.

Un navigateur par mesure, et non un partagé de portée module : le partagé vit
pendant que `pagination.mesurer` en ouvre un second pour les blocs du document
en construction, et l'API synchrone de Playwright ne supporte pas cette
imbrication (« Sync API inside the asyncio loop »).
"""

import pytest
from sqlalchemy.orm import Session as SessionSql

from tests import documents_de_reference as reference

# Les tirets d'un document : demi-cadratin et cadratin sont bannis du dépôt,
# y compris dans ce qui s'imprime. **Écrits par leur code point**, pour que ce
# fichier ne contienne pas lui-même le caractère qu'il interdit.
TIRETS_INTERDITS = ("\u2013", "\u2014")


@pytest.fixture
def mesurer():
    """`mesurer(html, script)` : le script évalué sur le document, en média
    d'impression. C'est le seul média qui a un sens ici - une règle
    `@media print` non appliquée mesurerait un autre document que celui qui
    part chez le client."""
    from app.services.navigateur import page_imprimee

    def _appliquer(html: str, script: str):
        with page_imprimee(html) as page:
            return page.evaluate(script)

    return _appliquer


#: Les documents, construits UNE fois par processus de test.
#:
#: **Sans ce cache, chaque document se reconstruirait pour chacune des
#: gardes** : autant de constructions que de gardes, et autant
#: de `UPDATE` sur l'unique ligne `cabinet` (les documents appellent
#: `completer_fiche_cabinet`). En local, séquentiel, cela ne se voit pas -
#: seulement du temps de préparation par garde. En CI, où pytest joue
#: sur deux processus (`-n 2 --dist loadfile`), un autre fichier touchait la
#: même ligne au même moment : `deadlock detected`, une erreur qui n'est pas
#: une assertion et qu'aucune relecture du document n'expliquerait.
#:
#: Un cache est sûr ici : ces fonctions rendent des CHAÎNES, déterministes à la
#: date près. Chaque worker xdist est un processus, donc a le sien.
_RENDUS: dict[str, str] = {}


@pytest.fixture
def documents(session: SessionSql, utilisateur_dev) -> dict[str, str]:
    """Un exemplaire nourri de chaque document, en HTML."""
    if not _RENDUS:
        _RENDUS.update(
            {nom: rendre(session) for nom, rendre in reference.SUR_SESSION.items()}
        )
        _RENDUS.update({
            nom: rendre(session, utilisateur_dev)
            for nom, rendre in reference.SUR_UTILISATEUR.items()
        })
        _RENDUS.update(
            {nom: rendre() for nom, rendre in reference.SANS_CONTEXTE.items()}
        )
    return _RENDUS


# **Un nombre, pas un texte qui contient un nombre.** La règle porte sur les
# chiffres du document - montants, taux, ratios, rangs - et non sur un nom
# qui contient un nombre (« Livret A 2026 »), qui reste en Playfair comme tous les titres. Un noeud compte comme nombre quand
# il ne porte, une fois les espaces retirés, que des chiffres, des séparateurs,
# un signe et au plus une unité courte.
_POLICES_DES_CHIFFRES = r"""() => {
    const UNITE = /^[+\-−]?[0-9][0-9\s  .,/]*\s*(%|€|M€|Md€|\$|£|ans?|pts?|x)?$/;
    const vus = {};
    const marche = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let noeud;
    while ((noeud = marche.nextNode())) {
        const texte = noeud.textContent.trim();
        if (!UNITE.test(texte)) continue;
        const style = getComputedStyle(noeud.parentElement);
        const cle = style.fontFamily + ' | ' + style.fontVariantNumeric;
        (vus[cle] = vus[cle] || []).push(texte.slice(0, 40));
    }
    return vus;
}"""


def test_les_chiffres_sont_en_inter_tabulaire_partout(documents, mesurer) -> None:
    """Les chiffres des documents prennent la police des montants de
    l'écran : Inter tabulaire.

    Playfair reste aux titres et aux noms. Ses chiffres à l'ancienne - le 6 qui
    descend, le 4 qui monte - détonnaient à côté des tableaux en chasse fixe.
    Un seul chiffre en Playfair, dans n'importe lequel des documents, fait
    échouer ce test.
    """
    fautifs = {}
    for nom, html in documents.items():
        for combinaison, textes in mesurer(html, _POLICES_DES_CHIFFRES).items():
            police, variante = combinaison.split(" | ")
            if not police.startswith("Inter") or variante != "tabular-nums":
                fautifs[f"{nom} : {combinaison}"] = textes[:6]
    assert not fautifs, f"chiffres hors Inter tabulaire : {fautifs}"


_DEBORDEMENTS = """() => {
    const sortie = [];
    document.querySelectorAll('.page').forEach((feuille, rang) => {
      const corps = feuille.querySelector('.corps');
      const pied = feuille.querySelector('.pied');
      if (!corps || !pied) return;
      const hautPied = pied.getBoundingClientRect().top;
      let pire = -1, coupable = '';
      corps.querySelectorAll('*').forEach((n) => {
        const r = n.getBoundingClientRect();
        if (r.height && r.bottom > pire) {
          pire = r.bottom;
          coupable = (n.className || n.tagName) + ' :: '
            + (n.textContent || '').trim().slice(0, 50);
        }
      });
      // 96 px CSS par pouce : deux millimètres de tolérance sous le pied.
      const debord = (pire - hautPied) / (96 / 25.4);
      if (debord > 2) sortie.push({ feuille: rang + 1, debord, coupable });
    });
    return sortie;
}"""


def test_aucun_document_ne_deborde_sous_son_pied(documents, mesurer) -> None:
    """Un débordement ne se voit ni au HTML ni au PDF : le contenu passe sous
    le pied de page et l'impression le coupe, sans que rien ne le signale.

    Une page câblée en dur, hors de la répartition mesurée, peut sortir sa
    mention légale sous le haut du pied, sur un document remis au client.
    """
    fautifs = {}
    for nom, html in documents.items():
        for cas in mesurer(html, _DEBORDEMENTS):
            fautifs[f"{nom} feuille {cas['feuille']}"] = (
                f"{cas['debord']:.1f} mm sous le pied · {cas['coupable']}"
            )
    assert not fautifs, f"contenu sous le pied de page : {fautifs}"


_GOUTTIERES = """() => {
    const PX = 96 / 25.4;
    let pire = 1e9, ou = '';
    document.querySelectorAll('table tbody tr').forEach((tr) => {
      const tds = [...tr.children];
      for (let i = 1; i < tds.length; i++) {
        const rg = document.createRange(); rg.selectNodeContents(tds[i - 1]);
        const rd = document.createRange(); rd.selectNodeContents(tds[i]);
        const bg = rg.getBoundingClientRect(), bd = rd.getBoundingClientRect();
        if (!bg.width || !bd.width) continue;
        if (Math.abs(bg.top - bd.top) > bg.height) continue;  // pas la même ligne
        const vide = (bd.left - bg.right) / PX;
        if (vide < pire) {
          pire = vide;
          ou = `« ${tds[i-1].textContent.trim().slice(0,18)} » | `
             + `« ${tds[i].textContent.trim().slice(0,18)} »`;
        }
      }
    });
    return { pire: pire === 1e9 ? null : pire, ou };
}"""

#: Le vide minimal entre deux valeurs voisines d'un tableau. **Ce seuil attrape
#: le ZÉRO, pas un confort de lecture**, et la nuance est tout le test :
#: `.donnees.compacte td` qui remettrait le `padding-left` à zéro ferait
#: toucher sa barre au chiffre d'une ventilation (0,00 mm).
#:
#: Il ne peut pas exiger davantage, et ce n'est pas un renoncement : les
#: tableaux les plus larges composent beaucoup de colonnes sur 174 mm de tache
#: de texte, et leur gouttière vaut 0,4 mm - une valeur mesurée dans le
#: Chromium du conteneur, pas choisie (`charte.py`). Un seuil
#: plus haut ne dirait pas « c'est trop serré », il dirait « la charte a tort ».
#:
#: Ce qui protège la LISIBILITÉ à cette chasse est ailleurs : le tiret d'absence
#: se centre au lieu de s'aligner à droite, donc il ne se lit plus comme le
#: signe moins de la colonne voisine. C'est le vrai correctif ;
#: celui-ci garde la porte fermée derrière lui.
GOUTTIERE_MINIMALE_MM = 0.2


def test_deux_valeurs_voisines_ne_se_touchent_pas(documents, mesurer) -> None:
    fautifs = {}
    for nom, html in documents.items():
        mesure = mesurer(html, _GOUTTIERES)
        if mesure["pire"] is not None and mesure["pire"] < GOUTTIERE_MINIMALE_MM:
            fautifs[nom] = f"{mesure['pire']:.2f} mm entre {mesure['ou']}"
    assert not fautifs, f"colonnes qui se touchent : {fautifs}"


def test_aucun_cadratin_dans_ce_qui_s_imprime(documents) -> None:
    """La règle typographique du repo vaut pour les documents signés autant
    que pour le code : ni cadratin, ni demi-cadratin."""
    fautifs = {}
    for nom, html in documents.items():
        presents = [tiret for tiret in TIRETS_INTERDITS if tiret in html]
        if presents:
            fautifs[nom] = presents
    assert not fautifs, f"tirets longs dans un document : {fautifs}"


#: Ce qui trahit le dépôt dans un document remis au client : un chemin de
#: fichier interne cité dans une note, ou les commentaires de `charte.py`
#: partis dans chaque HTML avec le détail des arbitrages de l'équipe. Un document
#: signé ne parle jamais de la façon dont il est fabriqué.
REFERENCES_INTERNES = (
    "Brain/",
    "docs/",
    "backend/",
    "frontend/",
    "app/services",
    "tests/",
    ".md",
    ".py",
    "TODO",
    "raccourci:",
)


def test_aucun_document_ne_parle_du_depot(documents) -> None:
    """Ni chemin de fichier, ni nom de module, ni note de travail : ce qu'on
    écrit pour nous ne voyage pas avec ce qu'on remet au client.

    Mesuré sur le HTML ENTIER, feuilles de style comprises : un commentaire CSS
    ne s'imprime pas, mais il part avec le fichier, et le HTML est stocké en
    base autant qu'il sert le portail.
    """
    fautifs = {}
    for nom, html in documents.items():
        trouves = [marque for marque in REFERENCES_INTERNES if marque in html]
        if trouves:
            fautifs[nom] = trouves
    assert not fautifs, f"référence interne dans un document : {fautifs}"


#: Un nombre et le signe qui le qualifie ne se séparent pas en fin de ligne.
#: Les formats du document posent l'insécable ; ce qui vient d'ailleurs - une
#: valeur tapée par le conseiller, une phrase écrite en dur - peut l'oublier, et
#: le document imprimerait « ramenée à 85 » puis « %. » à la ligne suivante.
_SIGNE_DETACHABLE = r"""() => {
    const trouves = [];
    const marche = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let noeud;
    while ((noeud = marche.nextNode())) {
        const m = noeud.textContent.match(/.{0,30}[0-9] [%€].{0,10}/);
        if (m) trouves.push(m[0].trim());
    }
    return trouves;
}"""


#: L'espacement de la ponctuation française : une espace devant « : » « ; »
#: « ! » « ? » et autour des guillemets, mais une espace qui NE SE COUPE PAS.
#: Une espace sécable qui ne tombe pas en fin de ligne est un défaut latent, à
#: un nom plus long près. La liaison se pose à la mesure
#: (`pagination.mesurer`) et une seconde fois sur le document entier, pour la
#: couverture et les en-têtes courants qui ne passent pas par elle.
_PONCTUATION_DETACHEE = r"""() => {
    const trouves = [];
    const marche = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let noeud;
    while ((noeud = marche.nextNode())) {
        const m = noeud.textContent.match(/.{0,28}(\S [:;!?\u00bb]|\u00ab \S).{0,10}/);
        if (m) trouves.push(m[0].trim());
    }
    return trouves;
}"""


def test_aucune_ponctuation_ne_se_detache(documents, mesurer) -> None:
    """Un « : » ou un « » » qui ouvre une ligne est la faute que le lecteur
    voit sans savoir la nommer. La garde lit le texte RENDU : peu importe que
    la chaîne vienne d'une constante, d'une saisie ou d'un en-tête courant.
    """
    fautifs = {}
    for nom, html in documents.items():
        trouves = mesurer(html, _PONCTUATION_DETACHEE)
        if trouves:
            fautifs[nom] = trouves[:5]
    assert not fautifs, f"ponctuation détachable de son mot : {fautifs}"


def test_aucun_nombre_ne_se_detache_de_son_signe(documents, mesurer) -> None:
    """Une espace ORDINAIRE entre un chiffre et son « % » ou son « € » autorise
    la coupure ; l'insécable l'interdit. La garde lit le texte rendu, pas le
    code : peu importe d'où vient la chaîne, c'est le document qui doit tenir.
    """
    fautifs = {}
    for nom, html in documents.items():
        trouves = mesurer(html, _SIGNE_DETACHABLE)
        if trouves:
            fautifs[nom] = trouves[:5]
    assert not fautifs, f"nombre détachable de son signe : {fautifs}"


#: Un tiret d'absence s'aligne comme la valeur qu'il remplace : c'est le bord
#: ferré de sa colonne - droit pour un nombre, gauche pour un ISIN - qui doit
#: tomber au même millimètre. Seul le tableau des supports de l'annexe y
#: échappe, et pour un motif écrit dans `charte.py` : sa gouttière de 1,2 mm
#: laissait « - 10,84 % » se lire « −10,84 % », une performance positive
#: présentée en perte.
_TIRETS_ALIGNES = r"""() => {
    const mm = px => px / (96 / 25.4);
    const ecarts = [];
    document.querySelectorAll('table').forEach(t => {
        if (t.classList.contains('supports')) return;
        const tete = [...(t.querySelector('thead tr')?.children || [])]
            .map(c => c.textContent.trim());
        const colonnes = {};
        t.querySelectorAll('tbody tr').forEach(tr =>
            [...tr.children].forEach((c, i) => {
                const r = document.createRange();
                r.selectNodeContents(c);
                const rects = [...r.getClientRects()];
                if (!rects.length) return;
                const gauche = getComputedStyle(c).textAlign === 'left';
                (colonnes[i] = colonnes[i] || []).push({
                    nul: !!c.querySelector('.nul'),
                    bord: mm(gauche ? Math.min(...rects.map(x => x.left))
                                    : Math.max(...rects.map(x => x.right))),
                });
            }));
        Object.entries(colonnes).forEach(([i, cellules]) => {
            const nuls = cellules.filter(c => c.nul);
            const pleins = cellules.filter(c => !c.nul);
            if (!nuls.length || !pleins.length) return;
            const ecart = Math.abs(nuls[0].bord - pleins[0].bord);
            if (ecart > 0.6) {
                ecarts.push([tete[i] || ('colonne ' + i), Math.round(ecart * 100) / 100]);
            }
        });
    });
    return ecarts;
}"""


def test_un_tiret_s_aligne_comme_la_valeur_qu_il_remplace(documents, mesurer) -> None:
    """Le centrage du tiret valait pour TOUS les tableaux, alors qu'il ne
    corrige qu'un chevauchement de gouttière serrée.

    Partout ailleurs - 4 mm de gouttière, aucun voisin à toucher - il ne
    ferait que sortir le tiret de l'alignement de sa colonne, de plusieurs
    millimètres sur « Horizon de placement », « Montant envisagé » ou
    « Capital dû » du bilan patrimonial. Une colonne dont les valeurs manquantes flottent au milieu
    ne se lit plus en colonne.
    """
    fautifs = {}
    for nom, html in documents.items():
        ecarts = mesurer(html, _TIRETS_ALIGNES)
        if ecarts:
            fautifs[nom] = ecarts
    assert not fautifs, f"tirets hors de l'alignement de leur colonne : {fautifs}"


#: Un chiffre de graphique traversé par un trait. Une verticale de repère
#: passe entre les barres ; une barre qui s'arrête juste avant elle poserait
#: son étiquette par-dessus.
_ETIQUETTES_SUR_UN_TRAIT = r"""() => {
    const collisions = [];
    document.querySelectorAll('svg').forEach(svg => {
        const traits = [...svg.querySelectorAll('line, path')].filter(e => {
            const b = e.getBBox ? e.getBBox() : null;
            return b && b.width < 2 && b.height > 10;
        });
        [...svg.querySelectorAll('text')].forEach(t => {
            const b = t.getBBox();
            traits.forEach(tr => {
                const r = tr.getBBox();
                if (b.x < r.x + r.width && b.x + b.width > r.x
                    && b.y < r.y + r.height && b.y + b.height > r.y) {
                    collisions.push(t.textContent.trim());
                }
            });
        });
    });
    return collisions;
}"""


def test_aucun_chiffre_de_graphique_traverse_par_un_trait(documents, mesurer) -> None:
    """Une étiquette de montant ne croise pas un trait de repère. Un montant remis au client ne se lit pas à
    travers les pointillés du repère."""
    fautifs = {}
    for nom, html in documents.items():
        collisions = mesurer(html, _ETIQUETTES_SUR_UN_TRAIT)
        if collisions:
            fautifs[nom] = collisions
    assert not fautifs, f"étiquettes posées sur un trait : {fautifs}"
