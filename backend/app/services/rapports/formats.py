"""Les formats du document, en français et aux règles de l'annexe validée.

Trois règles, reprises de `services/annexe_remuneration.py` parce que les deux
documents se lisent côte à côte et qu'un écart de format se voit :

- l'euro se sépare par une espace insécable, la décimale est une virgule ;
- **un tiret n'est pas un zéro** : ce qui n'est pas publié s'affiche en tiret,
  jamais en « 0,00 % » qui dirait au client que son support est gratuit ;
- les montants du corps du document s'arrondissent à l'euro, ceux de l'annexe
  de frais restent aux centimes (ils s'additionnent).
"""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal


TIRET = "<span class='nul'>-</span>"


def demi_superieur(valeur: Decimal | float | int, decimales: int) -> Decimal:
    """La valeur arrondie à `decimales`, **le demi au-dessus**, comme l'écran
    (`Intl.NumberFormat`) et l'annexe de frais.

    Le format natif d'un `Decimal` arrondit au pair (0,125 % s'imprimait
    « 0,12 % »), celui d'un `float` suit sa représentation binaire : tout
    nombre d'un document passe par ici avant d'être écrit. Un infini sort
    tel quel : `quantize` le refuserait et ferait tomber le document entier."""
    nombre = Decimal(str(valeur))
    if not nombre.is_finite():
        return nombre
    arrondi = nombre.quantize(
        Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP
    )
    # Jamais de zéro signé (même règle à l'écran) : -0,4 € s'imprimerait
    # « −0 € » sur le bilan.
    return abs(arrondi) if arrondi == 0 else arrondi


def pourcentages_entiers(valeurs: list[float]) -> list[int]:
    """Des pourcentages entiers qui somment toujours 100 (plus fort reste) : « 33 + 33 + 33 »
    sous un anneau plein se verrait (11 + 2 + 86 = 99). La légende du bilan
    imprimé s'en sert."""
    total = sum(valeurs) or 1
    exacts = [v / total * 100 for v in valeurs]
    bas = [int(x) for x in exacts]
    reste = 100 - sum(bas)
    for i in sorted(range(len(exacts)), key=lambda k: exacts[k] - bas[k], reverse=True)[: max(reste, 0)]:
        bas[i] += 1
    return bas


#: Ce qui ne doit jamais se couper en fin de ligne : un nombre et le signe
#: qui le qualifie. Les formats d'ici posent l'insécable eux-mêmes ; cette
#: fonction est pour ce qui vient d'AILLEURS - une valeur tapée par le
#: conseiller, recopiée telle quelle dans le document. Le bilan imprimait
#: ainsi « Perte maximale acceptée 15 % » avec une espace ordinaire, à côté
#: de vingt chiffres qui en avaient une insécable.
SIGNES_LIES = ("%", "\u20ac")


def lier_au_signe(texte: str) -> str:
    """Le texte, avec une espace INSÉCABLE devant chaque signe qui suit un
    nombre. Sans effet sur un texte qui n'en porte pas."""
    for signe in SIGNES_LIES:
        texte = texte.replace(f" {signe}", f" {signe}")
    return texte


#: La ponctuation française à espacement, et l'espace qui lui revient : une
#: espace INSÉCABLE, de la largeur exacte de celle qu'elle remplace.
#:
#: **La fine (`\u202f`) a été essayée et rendue.** C'est la règle de
#: l'Imprimerie nationale devant « ; ! ? » et autour des guillemets, et le
#: document l'emploie déjà pour ses milliers - mais mesurée dans Inter au corps
#: du document, elle fait 1,53 px quand l'espace du texte en fait 3,05 : la
#: moitié : « «Bon pour mandat» » sortait quasi collé là où le texte
#: écrivait « « Bon pour mandat » ». Or ce qu'on corrige ici est un risque de
#: COUPURE, pas un aspect : l'insécable normale l'empêche sans rien déplacer.
#:
#: **Le mal est latent, pas visible** : des centaines de ces espaces peuvent
#: être sécables sans qu'AUCUNE ne tombe en fin de ligne. Rien à corriger à
#: l'oeil, donc, et un « : » ou un « » » qui ouvre une ligne au premier nom un
#: peu plus long. Une composition ne se juge
#: pas sur le jeu de données du jour.
PONCTUATION_LIEE = (
    (" :", " :"),
    (" ;", " ;"),
    (" !", " !"),
    (" ?", " ?"),
    (" »", " »"),
    ("« ", "« "),
)

_BALISE = re.compile(r"(<[^>]*>)")
#: Ce dont le contenu n'est PAS du texte : une déclaration CSS est pleine de
#: deux-points précédés d'une espace (`margin-top: 3mm`), et une insécable
#: posée là casserait la feuille de style. La fonction ne voit pourtant que
#: du texte entre deux balises : sans cette garde, l'appliquer au document
#: entier plutôt qu'à ses blocs le déshabillerait.
_OPAQUES = re.compile(
    r"(<(?:style|script)\b[^>]*>.*?</(?:style|script)>)", re.DOTALL | re.IGNORECASE
)


def lier_ponctuation(html: str) -> str:
    """Le HTML, ponctuation liée à ce qu'elle accompagne.

    **Le texte seulement, jamais les balises** : un `style='zoom: 0.95'` ou un
    `href` portent des deux-points qui n'ont rien de typographique, et une
    insécable posée là casserait l'attribut. Le découpage sur `<...>` est sûr
    ici parce que ces documents n'ont ni script ni style en ligne dans leurs
    blocs - tout le CSS vit dans l'en-tête (`charte.feuille`).
    """
    def _texte_seul(fragment: str) -> str:
        morceaux = _BALISE.split(fragment)
        for rang in range(0, len(morceaux), 2):  # les index pairs sont du texte
            texte = morceaux[rang]
            if not texte:
                continue
            for secable, liee in PONCTUATION_LIEE:
                texte = texte.replace(secable, liee)
            morceaux[rang] = texte
        return "".join(morceaux)

    # Un seul groupe capturant : `split` alterne texte, bloc opaque, texte...
    return "".join(
        part if rang % 2 else _texte_seul(part)
        for rang, part in enumerate(_OPAQUES.split(html))
    )


def euros(valeur: Decimal | float | int | None, centimes: bool = False) -> str:
    """**Le moins est typographique (U+2212)**, comme celui de `pourcent` et
    de `decimal`.

    Un trait d'union ASCII est plus court et posé plus haut, quand les taux
    de la même feuille portent le vrai signe moins. Sur le bilan
    patrimonial, la cascade affiche « −404 813 € » de dettes trois
    centimètres au-dessus d'un « −19,5 % » : un tiret détaché se lirait
    comme une puce. Trois formateurs d'un même module, une seule convention
    du signe.
    """
    if valeur is None:
        return TIRET
    motif = "{:,.2f}" if centimes else "{:,.0f}"
    # **Le demi s'arrondit au-dessus, comme à l'écran** : le format d'un
    # `Decimal` arrondit au pair, 12,50 € s'imprimerait « 12 € » dans un
    # document et s'afficherait « 13 € » dans la base client
    # (`Intl.NumberFormat`, demi supérieur).
    arrondi = demi_superieur(valeur, 2 if centimes else 0)
    texte = (
        motif.format(arrondi)
        .replace(",", " ")
        .replace(".", ",")
        .replace("-", "−")
    )
    return f"{texte} €"


def pourcent(
    valeur: Decimal | float | int | None,
    decimales: int = 2,
    signe: bool = False,
) -> str:
    if valeur is None:
        return TIRET
    nombre = demi_superieur(valeur, decimales)
    texte = f"{nombre:+.{decimales}f}" if signe else f"{nombre:.{decimales}f}"
    return texte.replace(".", ",").replace("-", "−") + " %"


def decimal(valeur: Decimal | float | int | None, decimales: int = 2) -> str:
    if valeur is None:
        return TIRET
    return f"{demi_superieur(valeur, decimales):.{decimales}f}".replace(".", ",").replace("-", "−")


def entier(valeur: int | None) -> str:
    return TIRET if valeur is None else str(valeur)


def _grouper(valeur: str, groupes: tuple[int, ...]) -> str:
    """Les chiffres d'une immatriculation, par groupes séparés d'une espace.
    Une valeur qui n'a pas exactement le compte de chiffres sort telle
    quelle : c'est du texte libre saisi avant le contrôle de format,
    on ne réécrit pas ce qu'on ne reconnaît pas."""
    chiffres = re.sub(r"\s", "", valeur)
    if not (chiffres.isascii() and chiffres.isdigit()) or len(chiffres) != sum(groupes):
        return valeur
    morceaux, debut = [], 0
    for taille in groupes:
        morceaux.append(chiffres[debut:debut + taille])
        debut += taille
    return " ".join(morceaux)


def siren(valeur: str) -> str:
    """« 812 345 676 » : le PATCH range les chiffres seuls, les documents les
    impriment groupés, comme le registre."""
    return _grouper(valeur, (3, 3, 3))


def orias(valeur: str) -> str:
    """« 19 000 042 », même règle que `siren`."""
    return _grouper(valeur, (2, 3, 3))


_MOIS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def telephone(valeur: str | None) -> str:
    """Un numéro français regroupé par paires (« 06 11 22 33 44 »,
    « +33 6 11 22 33 44 ») ; tout autre numéro reste tel que saisi.
    Jumeau de `telephoneAffiche` (frontend/src/lib/telephone.ts) : le bilan
    imprimé l'écrit groupé comme les listes. Affichage seul, le stockage
    reste verbatim."""
    if not valeur:
        return ""
    brut = valeur.strip()
    international = f"+{brut[2:]}" if brut.startswith("00") else brut
    if not re.fullmatch(r"\+?[0-9\s.\-()]+", international):
        return brut
    chiffres = re.sub(r"[^0-9]", "", international)

    def paires(neuf: str) -> str:
        reste = neuf[1:]
        return " ".join(reste[i:i + 2] for i in range(0, len(reste), 2))

    if not international.startswith("+") and re.fullmatch(r"0[1-9][0-9]{8}", chiffres):
        return f"{chiffres[:2]} {paires(chiffres[1:])}"
    if international.startswith("+") and re.fullmatch(r"33[1-9][0-9]{8}", chiffres):
        return f"+33 {chiffres[2]} {paires(chiffres[2:])}"
    return brut


def date_courte(valeur) -> str:
    """« 14/02/2024 » : une date lue par un humain, jamais « 2024-02-14 ».
    Vide sans date. Une écriture pour tout le back."""
    return valeur.strftime("%d/%m/%Y") if valeur else ""


def entier_groupe(valeur: int) -> str:
    """« 1 351 » : une espace fine insécable aux milliers, comme les montants."""
    return f"{valeur:,}".replace(",", "\u202f")


def nombre_lisible(valeur: Decimal) -> str:
    """« 2,5 » et non « 2.500 » : décimales inutiles retirées, virgule française.
    Pas de `Decimal.normalize`, qui rend une notation scientifique dès que la
    valeur se termine par un zéro entier."""
    texte = f"{valeur:f}"
    if "." in texte:
        texte = texte.rstrip("0").rstrip(".")
    return (texte or "0").replace(".", ",")


def date_longue(valeur) -> str:
    """« 25 août 2026 ». Le 1er du mois prend son ordinal."""
    if valeur is None:
        return TIRET
    jour = "1er" if valeur.day == 1 else str(valeur.day)
    return f"{jour} {_MOIS[valeur.month - 1]} {valeur.year}"


_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def jour_et_mois(valeur) -> str:
    """« 16 novembre », « 1er décembre » : `date_longue` sans l'année."""
    jour = "1er" if valeur.day == 1 else str(valeur.day)
    return f"{jour} {_MOIS[valeur.month - 1]}"


def jour_nomme(valeur) -> str:
    """« mercredi 18 novembre » (période « Jour »)."""
    return f"{_JOURS[valeur.weekday()]} {jour_et_mois(valeur)}"


def jour_abrege(valeur) -> str:
    """« lun. 16 » : l'abscisse d'un graphe par jour."""
    return f"{_JOURS[valeur.weekday()][:3]}. {valeur.day}"


def mois_annee(valeur) -> str:
    """« Novembre 2026 »."""
    return f"{_MOIS[valeur.month - 1].capitalize()} {valeur.year}"


def mois_seul(valeur) -> str:
    """« Novembre » : la ligne d'un mois de la synthèse annuelle."""
    return _MOIS[valeur.month - 1].capitalize()


_MOIS_ABREGES = (
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
)


def plage_de_jours(debut, fin_incluse) -> str:
    """« 3-9 nov. », « 1er nov. » : une semaine bornée à son mois (synthèse
    par mois). Les deux jours sont du même mois."""
    mois = _MOIS_ABREGES[debut.month - 1]
    if debut == fin_incluse:
        return f"{'1er' if debut.day == 1 else debut.day} {mois}"
    return f"{debut.day}-{fin_incluse.day} {mois}"


_EPICENE = re.compile(r"(\w+)\((e|ve)\)")


def accorder(texte: str, civilite: str | None) -> str:
    """Les formes épicènes du texte (« Né(e) », « Veuf(ve) ») accordées sur
    une civilité CONNUE : « Né » pour « M. », « Née » pour « Mme », telles
    quelles sinon (le DER, le bilan et les attestations n'écrivent pas
    « soussigné(e) » ou « Divorcé(e) » à une cliente que le même dossier
    appelle « Madame »)."""
    if civilite == "M.":
        return _EPICENE.sub(lambda m: m.group(1), texte)
    if civilite == "Mme":
        return _EPICENE.sub(
            lambda m: m.group(1) + "e" if m.group(2) == "e" else m.group(1)[:-1] + m.group(2),
            texte,
        )
    return texte


def accorder_foyer(texte: str, civilites: list[str | None]) -> str:
    """Une situation du FOYER (« Pacsé(e) ») accordée sur ses membres : une
    personne seule comme `accorder`, un couple au pluriel quand les deux
    civilités sont connues (« Pacsés », « Pacsées » entre deux femmes),
    épicène sinon."""
    if len(civilites) == 1:
        return accorder(texte, civilites[0])
    if len(civilites) == 2 and all(c in ("M.", "Mme") for c in civilites):
        genre = "M." if "M." in civilites else "Mme"
        return _EPICENE.sub(lambda m: accorder(m.group(0), genre) + "s", texte)
    return texte


def soussigne(
    signataire: str, client: str, qualite: str = "", civilite: str | None = None
) -> str:
    """« Je soussigné(e) Denis TEXIER, représentant légal de Manufacture
    Vercors, » : le début de toute attestation signée, en texte brut.

    Une personne qui signe pour elle-même n'a pas d'apposition. Celle qui
    signe pour une société la nomme : « Je soussigné(e) Denis TEXIER,
    Représentant légal atteste » ne dirait ni pour qui il signe, ni où
    finit l'incise. La qualité prend la
    minuscule d'un nom commun au milieu d'une phrase, et l'incise se ferme
    par une virgule avant le verbe que l'appelant ajoute.

    `civilite` : celle de QUI SIGNE. Connue (« M. », « Mme »), elle accorde
    (pas de « soussigné(e) » face à un client connu comme M.)."""
    qui = (signataire or client or "").strip()
    qualite = (qualite or "").strip()
    je = {"M.": "Je soussigné", "Mme": "Je soussignée"}.get(civilite or "", "Je soussigné(e)")
    if not qualite:
        return f"{je} {qui}"
    qualite = minuscule_initiale(qualite)
    if client and client != qui:
        # Pas de « h » : muet ou aspiré, le texte ne le dit pas, et « de
        # Holding » se lit mieux qu'« d'Holding ».
        liaison = "d'" if client[:1].lower() in "aeiouyàâéèêëîïôûü" else "de "
        qualite += f" {liaison}{client}"
    return f"{je} {qui}, {qualite},"


def nom_dans_la_case(signataire: str, client: str) -> str:
    """Le nom sous « Le client » d'une case de signature : la personne, ou
    « Denis TEXIER, pour Manufacture Vercors » quand elle signe pour une
    société. Sous le seul nom de la société, un DER ne dirait pas qui
    signe."""
    qui = (signataire or "").strip()
    if not qui or qui == client:
        return client
    return f"{qui}, pour {client}"


_VOYELLES = "aàâäeéèêëiîïoôöuùûüœæ"
# Le h ASPIRÉ, par liste explicite : le h est muet par défaut (« d'Hélène »,
# « d'Hugo »). Même liste que `H_ASPIRES` de `frontend/src/lib/noms.ts`.
_H_ASPIRES = frozenset({"harry", "howard", "hans", "hugues"})


def elide(nom: str) -> bool:
    """« d' » devant ce nom plutôt que « de » ? Devant une voyelle, œ ou æ ;
    devant un y suivi d'une consonne (« d'Yves », mais « de Yannick ») ;
    devant un h muet, c'est-à-dire hors de `_H_ASPIRES`. Cas partagés avec
    le front : `tools/cas-elisions.json`."""
    nom = (nom or "").strip()
    if not nom:
        return False
    initiale = nom[0].casefold()
    if initiale in _VOYELLES:
        return True
    if initiale == "y":
        return len(nom) > 1 and nom[1].casefold() not in _VOYELLES + "y"
    if initiale == "h":
        return nom.replace("-", " ").split()[0].casefold() not in _H_ASPIRES
    return False


def de(nom: str) -> str:
    """« de Claire MERCIER », « d'Eliane ROCHER » (`elide`)."""
    nom = (nom or "").strip()
    return f"d'{nom}" if elide(nom) else f"de {nom}"


def minuscule_initiale(texte: str) -> str:
    """« Représentant légal » devient « représentant légal » au milieu d'une
    phrase ; un sigle (« PDG », « DG ») reste tel quel."""
    if len(texte) > 1 and texte[1].isupper():
        return texte
    return texte[:1].lower() + texte[1:]


def nom_de_fichier(base: str, client: str | None, jour, extension: str = "pdf") -> str:
    """« bilan-patrimonial-camille-roux-2026-08-25.pdf ».

    Un conseiller sort plusieurs documents par jour, pour plusieurs clients :
    quatre fichiers nommés `bilan.pdf` dans un dossier de téléchargement
    ne se distinguent plus, et `bilan (3).pdf` ne dit toujours pas de qui
    il parle. Le nom porte donc le client et la date.

    Sans accent ni espace : ces fichiers voyagent en pièce jointe et sur des
    partages Windows, où un `é` dans un nom se transforme encore.
    """
    morceaux = [base]
    if client:
        morceaux.append(_translitterer(client))
    morceaux.append(jour.isoformat())
    return "-".join(morceau for morceau in morceaux if morceau) + f".{extension}"


#: Les lettres que NFKD ne décompose pas en une base latine et un accent.
_LIGATURES_ET_BARREES = str.maketrans({
    "œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss",
    "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D",
})


def en_ascii(texte: str) -> str:
    """Le texte en ASCII seul : accents retirés (NFKD), ligatures et lettres
    barrées écrites en lettres latines, le reste abandonné.

    Une liste fixe d'accents laisserait passer « Łukasz », « Cœur »,
    « Ødegaard » : le nom de fichier porterait un caractère hors latin-1, et
    l'en-tête `Content-Disposition` lèverait `UnicodeEncodeError` au
    téléchargement (500)."""
    decompose = unicodedata.normalize("NFKD", texte.translate(_LIGATURES_ET_BARREES))
    return decompose.encode("ascii", "ignore").decode("ascii")


def _translitterer(texte: str) -> str:
    # Les accents tombent (marques combinantes de NFKD) ; une apostrophe
    # typographique ou toute autre ponctuation reste un séparateur
    # (« O’Neil » donne « o-neil », comme avant `en_ascii`).
    decompose = unicodedata.normalize("NFKD", texte.translate(_LIGATURES_ET_BARREES))
    retenu = [
        "" if unicodedata.combining(caractere)
        else caractere if caractere.isascii() and caractere.isalnum() else "-"
        for caractere in decompose.lower()
    ]
    return "-".join(filter(None, "".join(retenu).split("-")))


def duree(annees) -> str:
    """« 1 an », « 10 ans », « 7 ans et 6 mois » : une durée en toutes lettres.

    Jamais « 1,0 ans » ni « 6,0 ans ». Une seule écriture, partagée."""
    entier = int(annees)
    mois = int(round((float(annees) - entier) * 12))
    if mois == 12:
        entier, mois = entier + 1, 0
    if not entier:
        return f"{mois} mois"
    texte = f"{entier} an" + ("s" if entier > 1 else "")
    if mois:
        texte += f" et {mois} mois"
    return texte


def pourcent_court(valeur: Decimal | float | int | None) -> str:
    """Un taux contractuel sans zéro inutile : « 8 % », « 7,25 % », « 100 % ».

    Pour des valeurs lues une à une : « 100,00 % » et « 8,00 % » alourdiraient
    chaque ligne. Une colonne de chiffres garde ses décimales fixes
    (`pourcent`), pour l'alignement."""
    if valeur is None:
        return TIRET
    texte = f"{demi_superieur(valeur, 2):.2f}".rstrip("0").rstrip(".")
    return texte.replace(".", ",").replace("-", "−") + "\u00a0%"
