"""Nettoyage du HTML saisi dans l'éditeur riche.

`contenu_html` d'un document réglementaire en brouillon est le seul champ où
un CGP écrit du HTML (`PATCH /documents-reglementaires/{id}`).
Il part ensuite au rendu PDF et dans les aperçus du front : il est nettoyé à
l'entrée, avant stockage.

La liste blanche est celle de l'éditeur TipTap StarterKit
(`frontend/src/components/crm/EditeurTexteRiche.tsx`), seul producteur
légitime : rien de ce qu'il sort n'est perdu. Balises hors liste retirées,
contenus de `<script>` et `<style>` effacés, attributs d'événement et `style`
retirés, liens bornés à http, https et mailto (nh3 : bibliothèque ammonia).
"""

import nh3

BALISES = {
    "p", "br", "strong", "em", "u", "s", "code", "pre", "blockquote",
    "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "a",
}
ATTRIBUTS = {"a": {"href", "target"}, "ol": {"start"}}
SCHEMAS_URL = {"http", "https", "mailto"}


def nettoyer(html: str) -> str:
    """Le HTML réduit à la liste blanche de l'éditeur."""
    return nh3.clean(html, tags=BALISES, attributes=ATTRIBUTS, url_schemes=SCHEMAS_URL)
