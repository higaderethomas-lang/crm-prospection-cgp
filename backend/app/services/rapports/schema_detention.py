"""Le schéma de détention des sociétés, dessiné pour le bilan patrimonial.

Le schéma que l'écran montre dans l'onglet Patrimoine professionnel entre
dans le document.

MÊME LECTURE QUE L'ÉCRAN, de haut en bas depuis la personne physique :
la flèche part de qui détient et pointe ce qui est détenu, avec son
pourcentage ; une société tenue par deux liens (la holding à 95 %, la
personne physique à 5 % en direct) reçoit deux flèches. La géométrie est
celle de `frontend/src/components/crm/SchemaGroupeSocietes.tsx`, constantes
comprises : un client qui a vu le schéma à l'écran doit retrouver le même
sur le papier.

SVG écrit à la main et non une librairie de graphe : quelques boîtes et
quelques traits, et le rendu doit passer par Chromium comme le reste du
document, sans dépendance de plus. Le flux « remontées » (pointillé de
l'écran) n'y figure pas : il n'est pas chiffré, et un document signé ne
porte que ce qui est dit.
"""

from html import escape
from typing import Any

from app.services import societes_fiche
from app.services.rapports import charte

LARGEUR_BOITE = 168
HAUTEUR_BOITE = 52
ESPACE_H = 28
ESPACE_V = 128
MARGE = 12
ECART_ETIQUETTE = 13
# Ce qui doit rester libre entre un trait qui saute une rangée et les boîtes
# de cette rangée, et combien de fois on décale avant d'abandonner. Mêmes
# valeurs qu'à l'écran.
ECART_TRAIT_BOITE = 16
PASSES_DE_DECALAGE = 8
CLE_DIRIGEANT = "dirigeant"


def _tronquer(valeur: str, limite: int) -> str:
    propre = (valeur or "").strip()
    if len(propre) <= limite:
        return propre
    return propre[: limite - 1] + "…"


def _abscisse_a(trait: dict[str, float], y: float) -> float:
    """L'abscisse d'un trait à une ordonnée donnée : où il passe quand il
    traverse la bande d'une rangée."""
    return trait["x1"] + (trait["x2"] - trait["x1"]) * (
        (y - trait["y1"]) / (trait["y2"] - trait["y1"])
    )


def _pourcentage(valeur: str) -> str:
    propre = (valeur or "").strip()
    if not propre:
        return ""
    return propre if propre.endswith("%") else f"{propre} %"


def profondeurs(societes: list[dict[str, Any]]) -> list[int]:
    """La rangée de chaque société : 0 sous la personne physique, 1 sous une
    holding, et ainsi de suite ; sous son détenteur le plus PROFOND quand
    elle en a plusieurs. Même règle que `profondeurDe` du front. Un cycle
    déjà écrit dans une fiche ne fait pas boucler : on ne remonte jamais
    deux fois par le même noeud."""
    par_id = {s.get("id"): rang for rang, s in enumerate(societes) if s.get("id")}

    def detenteurs(rang: int) -> list[int]:
        trouves: list[int] = []
        for lien in societes_fiche.detentions(societes[rang]):
            cible = par_id.get(lien["detenuPar"]) if lien["detenuPar"] else None
            if cible is not None and cible != rang and cible not in trouves:
                trouves.append(cible)
        return trouves

    def mesurer(rang: int, vus: frozenset[int]) -> int:
        if rang in vus:
            return 0
        suivants = vus | {rang}
        amont = detenteurs(rang)
        if not amont:
            return 0
        return 1 + max(mesurer(d, suivants) for d in amont)

    return [mesurer(rang, frozenset()) for rang in range(len(societes))]


def svg(societes: list[dict[str, Any]], detenteurs: societes_fiche.Detenteurs) -> str:
    """Le schéma, en SVG prêt à poser dans le document. Vide sans société.

    UNE RACINE PAR MEMBRE DU FOYER qui détient quelque chose, côte à côte sur
    la rangée du haut, et une racine « Commun » pour les sociétés communes :
    partir du seul premier membre imprimerait la société du conjoint comme la
    sienne. C'est l'`attribution` de la société qui désigne sa racine,
    `Detenteurs.racine_de`.
    """
    societes = [s for s in societes if isinstance(s, dict)]
    if not societes:
        return ""

    racines: list[societes_fiche.Detenteur] = []
    for societe in societes:
        racine = detenteurs.racine_de(societe)
        if racine not in racines:
            racines.append(racine)
    racines.sort(key=detenteurs.rang_de)

    # Les rangées se numérotent par leur RANG parmi les profondeurs
    # occupées, jamais par la profondeur elle-même : un cycle déjà écrit
    # dans une fiche donne [2, 2] sans rangée 1, et le dessin, haut de deux
    # rangées, poserait ses boîtes à la troisième, sous son propre bord.
    # Même compaction que l'écran.
    par_profondeur: dict[int, list[int]] = {}
    for rang, profondeur in enumerate(profondeurs(societes)):
        par_profondeur.setdefault(profondeur, []).append(rang)
    rangees = {
        numero: par_profondeur[profondeur]
        for numero, profondeur in enumerate(sorted(par_profondeur), start=1)
    }
    numeros = sorted(rangees)
    par_ligne = max(len(racines), *(len(rangees[r]) for r in numeros))
    largeur_base = MARGE * 2 + par_ligne * LARGEUR_BOITE + (par_ligne - 1) * ESPACE_H
    hauteur = (
        MARGE * 2 + (len(numeros) + 1) * HAUTEUR_BOITE
        + len(numeros) * (ESPACE_V - HAUTEUR_BOITE)
    )

    # La rangée du haut : les racines, côte à côte. Le foyer se nomme
    # « Commun », et dit qui il est en sous-titre ; une personne porte son nom.
    # Chaque boîte connaît sa rangée et son rang dans la rangée ; son abscisse
    # se calcule ensuite, décalage de la rangée compris.
    poses: dict[str, dict[str, Any]] = {
        f"{CLE_DIRIGEANT}:{racine.cle}": {
            "nom": "Commun" if racine.est_foyer else _tronquer(racine.libelle or "Le dirigeant", 22),
            "sous_titre": _tronquer(racine.libelle, 26) if racine.est_foyer else "Personne physique",
            "rangee": 0, "indice": indice, "total": len(racines),
        }
        for indice, racine in enumerate(racines)
    }
    for rangee in numeros:
        rangs = rangees[rangee]
        for indice, rang in enumerate(rangs):
            societe = societes[rang]
            sous_titre = " · ".join(
                v for v in ((societe.get("forme") or "").strip(), (societe.get("activite") or "").strip()) if v
            )
            poses[str(rang)] = {
                "nom": _tronquer(societe.get("nom") or "Société sans nom", 22),
                "sous_titre": _tronquer(sous_titre or "-", 26),
                "rangee": rangee, "indice": indice, "total": len(rangs),
            }

    def positionner(decalages: dict[int, float]) -> dict[str, dict[str, Any]]:
        posees = {}
        for cle, pose in poses.items():
            largeur_rangee = pose["total"] * LARGEUR_BOITE + (pose["total"] - 1) * ESPACE_H
            x = (
                (largeur_base - largeur_rangee) / 2
                + pose["indice"] * (LARGEUR_BOITE + ESPACE_H)
                + decalages.get(pose["rangee"], 0.0)
            )
            posees[cle] = {**pose, "xy": (x, MARGE + pose["rangee"] * ESPACE_V)}
        return posees

    # Un trait par lien de détention, comme à l'écran.
    par_id = {s.get("id"): rang for rang, s in enumerate(societes) if s.get("id")}
    liens: list[tuple[str, str, str]] = []
    for rang, societe in enumerate(societes):
        racine = f"{CLE_DIRIGEANT}:{detenteurs.racine_de(societe).cle}"
        for lien in societes_fiche.detentions(societe):
            detenteur = par_id.get(lien["detenuPar"]) if lien["detenuPar"] else None
            cle_vers = str(detenteur) if detenteur is not None and detenteur != rang else racine
            liens.append((cle_vers, str(rang), _pourcentage(lien["parts"])))

    # Les départs d'une même boîte se répartissent sur son arête basse :
    # deux filles d'une holding ne superposent pas leurs traits.
    departs: dict[str, list[int]] = {}
    for indice, (cle_vers, _, _) in enumerate(liens):
        departs.setdefault(cle_vers, []).append(indice)

    def tracer(boites: dict[str, dict[str, Any]]) -> list[dict[str, float]]:
        traces = []
        for indice, (cle_vers, cle_depuis, _) in enumerate(liens):
            vers, depuis = boites[cle_vers], boites[cle_depuis]
            fratrie = departs[cle_vers]
            traces.append({
                "x1": vers["xy"][0] + LARGEUR_BOITE * (fratrie.index(indice) + 1) / (len(fratrie) + 1),
                "y1": vers["xy"][1] + HAUTEUR_BOITE,
                "x2": depuis["xy"][0] + LARGEUR_BOITE / 2,
                "y2": depuis["xy"][1],
                "rangee_vers": vers["rangee"],
                "rangee_depuis": depuis["rangee"],
            })
        return traces

    # AUCUNE FLÈCHE NE TRAVERSE UNE BOÎTE (le document a la même géométrie
    # que l'écran, donc la même règle). Seul un
    # trait qui SAUTE une rangée peut traverser quelque chose : entre deux
    # rangées voisines, il n'y a aucune boîte à traverser. On décale donc la
    # rangée sautée, entière, du côté le plus proche ; décaler une rangée
    # déplace les traits qui en partent, d'où les passes. Même règle qu'à
    # l'écran (`SchemaGroupeSocietes.tsx`), aux mêmes constantes.
    decalages: dict[int, float] = {}
    boites = positionner(decalages)
    for _ in range(PASSES_DE_DECALAGE):
        decalee = False
        for rangee in numeros:
            sauteurs = [
                t for t in tracer(boites)
                if t["rangee_vers"] < rangee < t["rangee_depuis"]
            ]
            if not sauteurs:
                continue
            haut = MARGE + rangee * ESPACE_V
            passages = [
                _abscisse_a(t, y) for t in sauteurs for y in (haut, haut + HAUTEUR_BOITE)
            ]
            couloir_gauche = min(passages) - ECART_TRAIT_BOITE
            couloir_droit = max(passages) + ECART_TRAIT_BOITE
            sur_la_rangee = [b for b in boites.values() if b["rangee"] == rangee]
            bord_gauche = min(b["xy"][0] for b in sur_la_rangee)
            bord_droit = max(b["xy"][0] + LARGEUR_BOITE for b in sur_la_rangee)
            if bord_droit <= couloir_gauche or bord_gauche >= couloir_droit:
                continue
            vers_la_gauche = couloir_gauche - bord_droit
            vers_la_droite = couloir_droit - bord_gauche
            decalages[rangee] = decalages.get(rangee, 0.0) + (
                vers_la_gauche if -vers_la_gauche <= vers_la_droite else vers_la_droite
            )
            boites = positionner(decalages)
            decalee = True
            break
        if not decalee:
            break

    # Le dessin se recadre sur ce qu'il contient : une rangée poussée à gauche
    # sortirait du `viewBox`, et la place prise à droite doit être comptée.
    bord_gauche = min(b["xy"][0] for b in boites.values())
    if bord_gauche != MARGE:
        boites = {
            cle: {**b, "xy": (b["xy"][0] + MARGE - bord_gauche, b["xy"][1])}
            for cle, b in boites.items()
        }
    largeur = max(
        largeur_base,
        max(b["xy"][0] + LARGEUR_BOITE for b in boites.values()) + MARGE,
    )

    traits = []
    for (_, _, etiquette), trace in zip(liens, tracer(boites)):
        x1, y1, x2, y2 = trace["x1"], trace["y1"], trace["x2"], trace["y2"]
        longueur = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 or 1
        # L'étiquette se pose sur la normale au trait, du même côté et à la
        # même distance quelle que soit la pente ; et dans le PREMIER
        # entre-rangées, jamais au milieu du trait : une flèche qui saute
        # une rangée (la personne physique vers une SCI tenue sous la
        # holding) a son milieu derrière une boîte intermédiaire, et le
        # « 5 % » y disparaîtrait sur le PDF.
        normale_x, normale_y = -(y2 - y1) / longueur, (x2 - x1) / longueur
        t = min(0.5, ((ESPACE_V - HAUTEUR_BOITE) / 2) / max(1.0, y2 - y1))
        ex = x1 + (x2 - x1) * t - normale_x * ECART_ETIQUETTE
        ey = y1 + (y2 - y1) * t - normale_y * ECART_ETIQUETTE
        traits.append(
            f"<line class='schema-trait' x1='{x1:.1f}' y1='{y1:.1f}' x2='{x2:.1f}' y2='{y2:.1f}'"
            " marker-end='url(#schema-fleche)'/>"
        )
        if etiquette:
            traits.append(
                f"<text class='schema-part' x='{ex:.1f}' y='{ey:.1f}'"
                " text-anchor='middle' dominant-baseline='middle'>"
                f"{escape(etiquette)}</text>"
            )

    rectangles = []
    for cle, boite in boites.items():
        x, y = boite["xy"]
        classe = "schema-dirigeant" if cle.startswith(CLE_DIRIGEANT) else "schema-societe"
        rectangles.append(
            f"<g class='{classe}'>"
            f"<rect x='{x:.1f}' y='{y:.1f}' width='{LARGEUR_BOITE}' height='{HAUTEUR_BOITE}' rx='8'/>"
            f"<text class='schema-nom' x='{x + LARGEUR_BOITE / 2:.1f}' y='{y + 21:.1f}' text-anchor='middle'>"
            f"{escape(boite['nom'])}</text>"
            f"<text class='schema-sous-titre' x='{x + LARGEUR_BOITE / 2:.1f}' y='{y + 37:.1f}' text-anchor='middle'>"
            f"{escape(boite['sous_titre'])}</text>"
            "</g>"
        )

    return (
        f"<svg class='schema-detention' viewBox='0 0 {largeur:.1f} {hauteur}'"
        f" style='width:min(100%,{largeur:.0f}px);height:auto;display:block;margin:2mm auto 0'"
        " role='img' aria-label='Schéma de détention du groupe'>"
        "<defs><marker id='schema-fleche' markerWidth='8' markerHeight='8' refX='7' refY='4' orient='auto'>"
        f"<path d='M0,0 L8,4 L0,8 z' fill='{charte.GRIS}'/></marker></defs>"
        + "".join(traits)
        + "".join(rectangles)
        + "</svg>"
    )


FEUILLE_DU_SCHEMA = f"""
/* --- Le schéma de détention ----------------------------------------------- */
.schema-detention {{ font-family: 'Inter', system-ui, sans-serif; }}
.schema-trait {{ stroke: {charte.GRIS}; stroke-width: 1.5; }}
.schema-part {{ font-size: 11px; fill: {charte.ENCRE}; paint-order: stroke;
                stroke: #fff; stroke-width: 3px; }}
.schema-dirigeant rect {{ fill: {charte.CREME}; stroke: {charte.VERT}; stroke-width: 1.2; }}
.schema-societe rect {{ fill: #fff; stroke: {charte.GRIS_FILET}; stroke-width: 1; }}
.schema-nom {{ font-size: 12px; font-weight: 500; fill: {charte.ENCRE}; }}
.schema-sous-titre {{ font-size: 10px; fill: {charte.GRIS}; }}
"""
