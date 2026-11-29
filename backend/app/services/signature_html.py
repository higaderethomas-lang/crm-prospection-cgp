"""Assemblage de la signature de mail d'un CGP.

Le CGP ne rédige PAS de HTML : il remplit des champs (nom, titres,
contacts, photo, logo, bloc distinction, mentions légales) et le serveur
assemble. C'est la seule façon d'obtenir une signature qui tient dans une
vraie boîte mail : un champ HTML libre serait inutilisable pour un CGP, et
le premier copier-coller depuis Word en casserait la mise en page.

TOUT CE QUI VIENT DU CGP EST DU TEXTE, ET IL EST ÉCHAPPÉ ICI. Aucun champ
n'est interprété comme du balisage. Les seules valeurs qui deviennent des
attributs (`href`, `src`) sont les URL, bornées au http(s) au schéma
(`app/schemas/reglages.py`) : un `javascript:` posé dans « site web »
partirait cliquable chez de vrais clients.

CONTRAINTES D'EMAILING, non négociables (une signature qui casse dans
Outlook est inutilisable) :

- **tableaux** pour la mise en page, jamais flex ni grid : Outlook desktop
  rend le HTML avec le moteur de Word, qui ne connaît ni l'un ni l'autre ;
- **styles inline** seulement : Gmail supprime les balises `<style>` et
  ignore les classes ;
- **largeur bornée** à 600 px, la largeur de lecture usuelle des mails ;
- **polices web-safe** avec repli : aucun client ne charge une police
  distante ;
- **images en URL absolue publique**, avec `alt` et une largeur : une image
  sans `alt` est un trou quand le client masque les images distantes, ce
  qu'ils font presque tous par défaut.

CE QUI SE DÉGRADE, ET QU'ON ASSUME : la photo ronde l'est par
`border-radius`, qu'Outlook desktop ignore - il l'affichera carrée.
L'écran des Réglages le dit au CGP plutôt que de le lui laisser découvrir.

PAS D'ICÔNES devant les lignes de contact : nous n'hébergeons aucune image
d'icône, et ni une police d'icônes ni un SVG inline ne survivent à Gmail.
Une ligne propre sans icône vaut mieux qu'une icône cassée. Le jour où des assets
d'icônes existent, ils s'ajoutent ici en `<img>` de 14 px.
"""

import html
import re
from typing import Any


# La charte : l'or de `--accent` du front (hsl(35 51% 64%)), en
# hexadécimal parce qu'aucun client mail ne comprend une variable CSS.
OR = "#D2AB74"
NOIR = "#1A1A1A"
GRIS = "#8A8A8A"

LARGEUR_MAX = 600
LARGEUR_PHOTO = 110
# MÊME largeur que la photo : le logo se pose sous la tête de profil, de même
# taille. Plus large (180), il déborderait de la colonne et casserait l'alignement
# de la barre verticale. C'est la LARGEUR qui s'aligne, pas la hauteur : le
# mot-symbole est deux fois plus large que haut, lui imposer un carré
# l'écraserait.
LARGEUR_LOGO = LARGEUR_PHOTO

POLICE = "Arial,Helvetica,sans-serif"

_STYLE_TABLE = (
    "border-collapse:collapse;max-width:{largeur}px;"
    "font-family:{police};font-size:13px;line-height:1.4;color:{noir};"
).format(largeur=LARGEUR_MAX, police=POLICE, noir=NOIR)

# La barre verticale fine entre deux colonnes. Une cellule de 1 px de large
# avec un fond : un `border-left` serait mangé par plusieurs clients.
_BARRE = (
    '<td style="width:1px;background-color:{or_};font-size:0;line-height:0;"'
    ">&nbsp;</td>"
).format(or_=OR)

# Espace de part et d'autre de la barre, en cellules plutôt qu'en marges :
# les marges CSS ne sont pas fiables dans Outlook.
_ESPACE = '<td style="width:14px;font-size:0;line-height:0;">&nbsp;</td>'

_ESPACES_MULTIPLES = re.compile(r"\s+")


def _e(valeur: Any) -> str:
    """Échappement de tout ce qui vient du CGP. Une seule porte d'entrée du
    texte dans le HTML : si elle est franchie sans passer par ici, c'est un
    bug de sécurité, pas un bug d'affichage."""
    return html.escape(str(valeur or ""), quote=True)


def _lien(url: str, texte: str, style: str) -> str:
    return f'<a href="{_e(url)}" style="{style}">{_e(texte)}</a>'


def _tel_href(telephone: str) -> str:
    """`tel:` sans espaces ni ponctuation de lecture : « 06 12 34 56 78 »
    s'affiche tel quel mais s'appelle en « tel:0612345678 »."""
    return "tel:" + re.sub(r"[^\d+]", "", telephone)


def _image(url: str, alt: str, largeur: int, ronde: bool = False) -> str:
    """`<img>` d'une signature : URL absolue, `alt`, largeur fixée.

    La HAUTEUR n'est posée que sur la photo, dont le cadre est carré. Sur le
    logo elle ne l'est pas : nous ne connaissons pas son rapport hauteur /
    largeur, et une hauteur inventée l'écraserait dans tous les mails."""
    style = "display:block;border:0;"
    dimensions = f'width="{largeur}"'
    if ronde:
        style += f"border-radius:{largeur // 2}px;"
        dimensions += f' height="{largeur}"'
    return f'<img src="{_e(url)}" alt="{_e(alt)}" {dimensions} style="{style}">'


def _colonne_gauche(donnees: dict) -> str:
    """Photo du conseiller et, dessous, le logo téléversé. Colonne absente si
    les deux manquent : pas de cellule vide qui décale tout le reste. Aucun
    logo par défaut."""
    blocs: list[str] = []
    if donnees.get("photo_url"):
        blocs.append(
            _image(donnees["photo_url"], donnees.get("nom", ""), LARGEUR_PHOTO, True)
        )
    logo = donnees.get("logo_url")
    if logo:
        marge = ' style="padding-top:10px;"' if blocs else ""
        blocs.append(f"<div{marge}>{_image(logo, 'Logo', LARGEUR_LOGO)}</div>")
    if not blocs:
        return ""
    return (
        f'<td style="vertical-align:top;width:{LARGEUR_LOGO}px;">'
        + "".join(blocs)
        + "</td>"
    )


def _lignes_contact(donnees: dict) -> list[str]:
    lignes: list[str] = []
    if donnees.get("email"):
        lignes.append(
            _lien(f"mailto:{donnees['email']}", donnees["email"], f"color:{NOIR};")
        )
    if donnees.get("telephone"):
        lignes.append(
            _lien(
                _tel_href(donnees["telephone"]),
                donnees["telephone"],
                f"color:{NOIR};text-decoration:none;",
            )
        )
    if donnees.get("adresse"):
        lignes.append(_e(donnees["adresse"]))
    if donnees.get("site_web"):
        # Le site en gras or : c'est l'élément de marque de la signature.
        lignes.append(
            _lien(
                donnees["site_web"],
                donnees["site_web"],
                f"color:{OR};font-weight:bold;",
            )
        )
    return lignes


def _colonne_centrale(donnees: dict) -> str:
    """Nom, titres, contacts, réseaux. Toujours présente : le nom est le
    seul champ obligatoire de la signature."""
    parties = [
        f'<div style="font-size:16px;font-weight:bold;color:{NOIR};">'
        f"{_e(donnees['nom'])}</div>"
    ]
    titres = [t for t in donnees.get("titres") or [] if t]
    if titres:
        lignes = "<br>".join(_e(t) for t in titres)
        parties.append(f'<div style="padding-top:4px;color:{NOIR};">{lignes}</div>')
    contacts = _lignes_contact(donnees)
    if contacts:
        parties.append(
            '<div style="padding-top:8px;">' + "<br>".join(contacts) + "</div>"
        )
    reseaux = [
        lien
        for lien in donnees.get("liens_sociaux") or []
        if lien.get("url") and lien.get("libelle")
    ]
    if reseaux:
        # Séparateur en point médian : sobre, et lisible partout. Pas
        # d'icône, faute d'assets hébergés (doctrine du module).
        rendus = " &middot; ".join(
            _lien(lien["url"], lien["libelle"], f"color:{OR};") for lien in reseaux
        )
        parties.append(f'<div style="padding-top:8px;">{rendus}</div>')
    return (
        '<td style="vertical-align:top;">' + "".join(parties) + "</td>"
    )


def _colonne_distinction(donnees: dict) -> str:
    """Le bloc trophée. Absent quand aucun de ses trois champs n'est
    renseigné : un CGP sans distinction n'a ni la colonne ni sa barre."""
    bloc = donnees.get("distinction") or {}
    surtitre, titre, sous_titre = (
        bloc.get("surtitre") or "",
        bloc.get("titre") or "",
        bloc.get("sous_titre") or "",
    )
    if not (surtitre or titre or sous_titre):
        return ""
    parties: list[str] = []
    if surtitre:
        parties.append(
            f'<div style="color:{OR};font-size:11px;font-weight:bold;'
            f'letter-spacing:1px;text-transform:uppercase;">{_e(surtitre)}</div>'
        )
    if titre:
        parties.append(
            f'<div style="padding-top:4px;color:{OR};font-size:13px;'
            f'font-weight:bold;">{_e(titre)}</div>'
        )
    if sous_titre:
        parties.append(
            f'<div style="padding-top:4px;color:{GRIS};font-size:11px;">'
            f"{_e(sous_titre)}</div>"
        )
    return (
        '<td style="vertical-align:top;width:170px;">' + "".join(parties) + "</td>"
    )


def _mentions(donnees: dict, colonnes: int) -> str:
    """Les mentions légales, sur toute la largeur, sous le reste. Texte
    libre du CGP : découpé en paragraphes sur les lignes vides, échappé
    comme le reste."""
    brut = (donnees.get("mentions_legales") or "").strip()
    if not brut:
        return ""
    paragraphes = [p.strip() for p in re.split(r"\n\s*\n", brut) if p.strip()]
    rendus = "".join(
        f'<div style="padding-top:6px;">{_e(_ESPACES_MULTIPLES.sub(" ", p))}</div>'
        for p in paragraphes
    )
    return (
        f'<tr><td colspan="{colonnes}" style="padding-top:12px;color:{GRIS};'
        f'font-size:10px;line-height:1.35;">{rendus}</td></tr>'
    )


def assembler(donnees: dict) -> str:
    """Le HTML de la signature, prêt à être posé dans la partie HTML d'un
    mail. Fonction PURE : elle ne lit ni base ni configuration.

    Les colonnes absentes ne laissent ni cellule vide ni barre orpheline :
    les séparateurs se posent ENTRE les colonnes réellement présentes."""
    colonnes = [
        c
        for c in (
            _colonne_gauche(donnees),
            _colonne_centrale(donnees),
            _colonne_distinction(donnees),
        )
        if c
    ]
    cellules: list[str] = []
    for index, colonne in enumerate(colonnes):
        if index:
            cellules.extend([_ESPACE, _BARRE, _ESPACE])
        cellules.append(colonne)
    nombre = len(cellules)
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
        f'style="{_STYLE_TABLE}">'
        "<tr>" + "".join(cellules) + "</tr>"
        + _mentions(donnees, nombre)
        + "</table>"
    )


def en_texte(donnees: dict) -> str:
    """Le repli TEXTE de la même signature, dérivé des mêmes champs.

    C'est ce que lisent les clients en texte seul et ce que recopie le
    `mailto:` du front : il n'est pas saisi à part, il se dérive, sinon les deux
    versions divergeraient au premier changement. Les mentions légales y
    descendent en fin, un paragraphe par ligne."""
    lignes: list[str] = [donnees["nom"]]
    lignes.extend(t for t in donnees.get("titres") or [] if t)
    for champ in ("email", "telephone", "adresse", "site_web"):
        if donnees.get(champ):
            lignes.append(donnees[champ])
    lignes.extend(
        lien["url"]
        for lien in donnees.get("liens_sociaux") or []
        if lien.get("url")
    )
    bloc = donnees.get("distinction") or {}
    distinction = " - ".join(
        v for v in (bloc.get("surtitre"), bloc.get("titre"), bloc.get("sous_titre")) if v
    )
    if distinction:
        lignes.append(distinction)
    mentions = (donnees.get("mentions_legales") or "").strip()
    if mentions:
        lignes.extend(
            _ESPACES_MULTIPLES.sub(" ", p.strip())
            for p in re.split(r"\n\s*\n", mentions)
            if p.strip()
        )
    return "\n".join(lignes)
