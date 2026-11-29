"""La partie HTML des mails envoyés.

La signature de mail peut porter des images. Une image ne voyage pas dans un mail en
texte brut : les mails partent donc en **multipart/alternative**, une partie
texte et une partie HTML (`gmail_auth.envoyer_message`).

LE TEXTE RESTE LA SOURCE, ET IL NE BOUGE PAS. Les corps sont rendus et figés
à la programmation ; ce module ne fabrique que la SECONDE
représentation du même message, au moment de l'envoi. Conséquences voulues :

- le repli `mailto:` du front et les clients qui n'affichent pas le
  HTML lisent exactement ce qu'ils lisaient hier ;
- aucune colonne `corps_html` à figer en base, donc aucun corps HTML à
  réécrire quand une URL de dépôt change ou qu'un rappel est
  reprogrammé après report : il n'existe qu'un corps à maintenir ;
- un vieux mail encore `en_attente` part en HTML sans migration de données.

Ce qui se gagne au passage : les URL du corps deviennent CLIQUABLES. Gmail
autolie les URL d'une partie `text/plain`, jamais celles d'une partie
`text/html` : sans l'autolien, le lien du portail de dépôt serait du
texte mort dans la moitié des boîtes, alors que c'est tout l'intérêt du
mail.

DOCTRINE D'ÉCRITURE DU HTML, imposée par les clients mail (elle vaut aussi
pour l'assemblage de la signature, `app/services/signature_html.py`) :
styles INLINE seulement (Gmail supprime les balises `<style>`), polices
web-safe avec repli, largeur bornée. Rien n'est jamais concaténé sans
échappement : tout texte qui entre ici est du texte, pas du balisage.
"""

import html
import re

# Une URL dans un corps rendu. Bornée aux caractères qui ne ferment pas une
# balise ni un attribut (`<>"'`) : ce qui entre dans un `href` est de toute
# façon échappé derrière, la borne évite seulement d'avaler la suite de la
# phrase. Même famille que `URL_DEPOT` (mails_rdv.py), plus large : ici on
# rend cliquable TOUTE URL du corps, pas seulement celle du portail.
_URL = re.compile(r"https?://[^\s<>\"']+")

# Ponctuation finale à ne pas avaler : « ...ici : https://x/y. » ne doit pas
# produire un lien qui se termine par le point de la phrase.
_PONCTUATION_FINALE = ".,;:!?)»"

# Police et corps du texte : web-safe avec repli, jamais de police
# téléchargée (aucun client mail ne la chargerait). La largeur est bornée
# pour que le texte ne s'étire pas sur un écran large.
STYLE_CORPS = (
    "font-family:Arial,Helvetica,sans-serif;font-size:14px;"
    "line-height:1.5;color:#1a1a1a;max-width:600px;"
)

_GABARIT = (
    '<!DOCTYPE html>\n<html lang="fr">\n'
    '<head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    "</head>\n"
    '<body style="margin:0;padding:0;">\n'
    '<div style="{style}">{contenu}</div>\n'
    "</body>\n</html>"
)


def _lien_html(url: str) -> str:
    """`<a>` d'une URL trouvée dans le texte, ponctuation finale rendue
    hors du lien. L'URL est échappée DEUX fois de suite pour deux usages
    distincts : dans l'attribut `href` et dans le texte visible."""
    fin = ""
    while url and url[-1] in _PONCTUATION_FINALE:
        fin = url[-1] + fin
        url = url[:-1]
    if not url:
        return html.escape(fin)
    echappee = html.escape(url, quote=True)
    return (
        f'<a href="{echappee}" style="color:#1a6ca8;">{echappee}</a>'
        + html.escape(fin)
    )


def _ligne_html(ligne: str) -> str:
    """Une ligne de texte en HTML : tout est échappé, les URL deviennent
    cliquables. Rien du texte d'origine ne peut se retrouver interprété
    comme du balisage."""
    morceaux: list[str] = []
    position = 0
    for trouve in _URL.finditer(ligne):
        morceaux.append(html.escape(ligne[position : trouve.start()]))
        morceaux.append(_lien_html(trouve.group(0)))
        position = trouve.end()
    morceaux.append(html.escape(ligne[position:]))
    return "".join(morceaux)


def texte_vers_html(texte: str) -> str:
    """Le corps du mail en HTML : échappé, URL cliquables, sauts de ligne
    conservés. Rend le CONTENU, pas le document (voir `document`)."""
    return "<br>".join(_ligne_html(ligne) for ligne in texte.split("\n"))


def document(contenu: str) -> str:
    """Le document HTML complet autour d'un contenu déjà en HTML."""
    return _GABARIT.format(style=STYLE_CORPS, contenu=contenu)


def corps_html(
    corps: str, signature_texte: str = "", signature_html: str = ""
) -> str:
    """La partie `text/html` d'un corps de mail rendu en texte.

    Quand le CGP a une signature RICHE, sa version texte est déjà
    dans le corps figé : on la RETROUVE et on lui substitue le HTML
    assemblé. La recherche porte sur la DERNIÈRE occurrence, la signature
    fermant le mail.

    Pourquoi retrouver plutôt que stocker deux corps : le corps texte est
    figé à la programmation et reste l'unique source. La substitution
    n'a lieu que si le texte du corps EST la signature texte courante du
    CGP - donc si les deux disent la même chose. Un CGP qui a changé sa
    signature depuis, ou qui a retouché la fin de son mail à la main, ne
    voit pas la substitution : le HTML redevient la simple conversion du
    texte. Jamais de HTML qui raconte autre chose que le texte qu'il
    accompagne.
    """
    texte = signature_texte.strip()
    if signature_html and texte and texte in corps:
        depart = corps.rindex(texte)
        contenu = (
            texte_vers_html(corps[:depart])
            + signature_html
            + texte_vers_html(corps[depart + len(texte) :])
        )
    else:
        contenu = texte_vers_html(corps)
    return document(contenu)
