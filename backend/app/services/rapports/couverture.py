"""La couverture pleine page et les cases de signature, partagees.

Nees dans `bilan.py`, promues ici pour que les autres documents partagent
le meme design : un module frere n'importe jamais un `_nom` d'un autre (regle de
`blocs.py`), et deux copies de la couverture auraient diverge au premier
ajustement. Les tests du bilan garantissent que la promotion ne change pas
un pixel.
"""

from html import escape

from app.services.rapports import charte

# La feuille de la couverture et des signatures : ce que la charte des
# rapports interieurs ne porte pas (elle interdit l'aplat partout ailleurs).
FEUILLE_COUVERTURE = f"""
/* --- La couverture ---------------------------------------------------- */
.page.couverture {{ background: {charte.VERT}; color: #fff; display: flex;
                    flex-direction: column; justify-content: space-between; }}
.couverture-haut {{ padding: 22mm 20mm 0; }}
.couverture-milieu {{ padding: 0 20mm; position: relative; z-index: 2; }}
.couverture-sur-titre {{ font-size: 8pt; letter-spacing: 0.22em;
                         text-transform: uppercase; color: {charte.OR}; }}
.couverture-titre {{ font-family: 'Playfair Display', serif; font-size: 38pt;
                     font-weight: 600; line-height: 1.05; margin-top: 5mm; }}
.couverture-titre em {{ font-style: normal; color: {charte.OR}; }}
.couverture-client {{ margin-top: 12mm; padding-top: 5mm; max-width: 105mm;
                      border-top: 0.8pt solid rgba(255, 255, 255, 0.25); }}
.couverture-nom {{ font-family: 'Playfair Display', serif; font-size: 17pt; }}
.couverture-meta {{ font-size: 8.4pt; color: {charte.BEIGE}; margin-top: 2mm;
                    line-height: 1.6; }}
/* Sans interlettrage : l'espacement écartait « L. 561-4-1 » en
   « 561 - 4 - 1 ». */
.couverture-bas {{ padding: 0 82mm 16mm 20mm; font-size: 7.4pt;
                   color: rgba(255, 255, 255, 0.55); position: relative; z-index: 2; }}

/* --- Les cases de signature -------------------------------------------- */
.signatures {{ display: flex; gap: 8mm; margin-top: 6mm; }}
.signature-case {{ flex: 1; }}
.signature-label {{ font-size: 7pt; letter-spacing: 0.1em; text-transform: uppercase;
                    color: {charte.OR_TEXTE}; }}
.signature-nom {{ font-family: 'Playfair Display', serif; font-size: 11pt;
                  color: {charte.VERT}; margin-top: 1.5mm; }}
.signature-ligne {{ border-bottom: 0.5pt solid {charte.VERT_CLAIR}; height: 24mm; }}
.signature-mention {{ font-size: 7pt; color: {charte.GRIS}; margin-top: 1.5mm; }}
"""


def _noms_insecables(nom: str) -> str:
    """« Karine FERRAND et Maxime VERDIER » : chaque nom tient à son dernier
    mot par une insécable, la ligne se coupe à « et » (sinon « VERDIER »
    passerait seul à la ligne). Seule la
    dernière espace de chaque nom se lie : une raison sociale longue garde
    ses autres coupures."""
    return " et ".join(
        " ".join(partie.rsplit(" ", 1)) for partie in (nom or "").split(" et ")
    )


def pleine_page(
    sur_titre: str,
    titre_html: str,
    nom: str,
    meta_html: str,
    pied: str,
) -> str:
    """La page qu'on tend au client, et rien d'autre dessus.

    Aucun chiffre : cette page se pose sur une table, parfois devant
    quelqu'un d'autre que son destinataire. `titre_html` et `meta_html`
    arrivent COMPOSES (balises `<em>`, `<br />`) : l'appelant est un module
    du produit, pas une saisie.
    """
    return f"""<article class="page couverture">
  <div class="couverture-haut"></div>
  <div class="couverture-milieu">
    <div class="couverture-sur-titre">{escape(sur_titre)}</div>
    <h1 class="couverture-titre">{titre_html}</h1>
    <div class="couverture-client">
      <div class="couverture-nom">{escape(_noms_insecables(nom))}</div>
      <div class="couverture-meta">{meta_html}</div>
    </div>
  </div>
  <div class="couverture-bas">{escape(pied)}</div>
</article>"""


def cases_signature(paires: list[tuple[str, str]]) -> str:
    """Les cases « Lu et approuve », une par signataire, dans l'ordre
    donne : c'est le cycle de signature qui decide qui signe d'abord, pas
    la mise en page."""
    return "<div class='signatures'>" + "".join(
        f"<div class='signature-case'>"
        f"<div class='signature-label'>{escape(role)}</div>"
        f"<div class='signature-nom'>{escape(nom)}</div>"
        f"<div class='signature-ligne'></div>"
        f"<div class='signature-mention'>Lu et approuvé, le ..... / ..... / .....</div>"
        f"</div>"
        for role, nom in paires
    ) + "</div>"
