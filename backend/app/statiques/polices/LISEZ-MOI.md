# Polices du rapport de proposition

Trois faces latines, servies au rendu PDF par `services/rapports/charte.py`
(inlinées en base64 dans le document, aucun appel réseau au moment de
l'impression : Chromium tourne sans accès sortant en production).

| Fichier | Usage |
| --- | --- |
| `Inter-400.woff2` | corps de texte, tableaux |
| `Inter-600.woff2` | libellés forts, en-têtes de tableau |
| `PlayfairDisplay-600.woff2` | titres, montants mis en avant |

Ce sont les deux familles de la charte de l'application, celles que le front charge
depuis Google Fonts (`frontend/src/index.css`). Le document imprimé doit
ressembler à l'écran dont il sort.

**Trois faces et pas six** : chaque face embarquée pèse dans le PDF final,
Chromium n'en retirant pas les glyphes inutilisés. Les six faces du premier
essai donnaient un PDF de 546 Ko pour quatre pages. N'en ajouter une que si un
écran en a besoin.

Les deux familles sont sous SIL Open Font License 1.1, qui autorise la
redistribution embarquée : <https://openfontlicense.org>. Sources :
[Inter](https://fonts.google.com/specimen/Inter),
[Playfair Display](https://fonts.google.com/specimen/Playfair+Display).
