"""Pagination, tri et recherche des listes.

Trois helpers, les mêmes pour toutes les listes : une dépendance de pagination,
une enveloppe de réponse, un tri sur liste blanche, une recherche insensible à
la casse.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import Depends, Query
from sqlalchemy.sql import Select

from app.erreurs import ErreurApi

PAR_PAGE_DEFAUT = 25
PAR_PAGE_MAX = 200

# BORNE HAUTE DE `page`. `par_page` était borné, `page` ne
# l'était pas : `offset = (page - 1) * par_page` débordait alors le `bigint` de
# Postgres et rendait 500 sur NEUF routes de liste (`psycopg.errors.
# NumericValueOutOfRange`). Mesuré : `page=3689348814741910` passe encore,
# `page=9223372036854775807` casse.
#
# Un million de pages à 200 lignes, c'est 200 millions de lignes : aucune liste
# du produit n'en approche, et une page au-delà est forcément une URL bricolée
# ou un client en boucle. Elle se refuse en 400 comme `par_page`, plutôt que de
# laisser la base trancher par une erreur interne.
PAGE_MAX = 1_000_000


@dataclass(frozen=True)
class Pagination:
    page: int
    par_page: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.par_page


def pagination(
    page: Annotated[int, Query(ge=1, le=PAGE_MAX)] = 1,
    par_page: Annotated[int, Query(ge=1, le=PAR_PAGE_MAX)] = PAR_PAGE_DEFAUT,
) -> Pagination:
    """Hors bornes, FastAPI lève une erreur de validation sur un paramètre de
    requête, que `app/erreurs.py` rend en 400 `parametre_invalide`."""
    return Pagination(page=page, par_page=par_page)


PaginationDep = Annotated[Pagination, Depends(pagination)]


def appliquer_pagination(requete: Select, pages: Pagination) -> Select:
    return requete.offset(pages.offset).limit(pages.par_page)


def enveloppe_paginee(
    elements: list[Any], total: int, pages: Pagination
) -> dict[str, Any]:
    return {
        "elements": elements,
        "total": total,
        "page": pages.page,
        "par_page": pages.par_page,
    }


def compter(session: Any, requete: Select) -> int:
    """Total d'une requête de liste, avant pagination."""
    return session.execute(
        sa.select(sa.func.count()).select_from(requete.order_by(None).subquery())
    ).scalar_one()


def appliquer_tri(
    requete: Select,
    tri: str | None,
    ordre: str | None,
    colonnes: dict[str, Any],
    tri_defaut: str,
    ordre_defaut: str = "asc",
    departage: Any = None,
) -> Select:
    """Tri sur liste blanche. `colonnes` mappe le nom exposé par l'API vers
    l'expression SQL, l'appelant est seul à décider ce qui est triable.

    Les nuls vont en fin dans les deux sens, ce qui rend neutre
    le tri sur un champ encore toujours nul. Le tri des enums
    `statut_lead` et `etape` suit l'ordre métier sans rien de plus : Postgres
    ordonne un type énuméré dans son ordre de déclaration.

    `departage` (typiquement `Personne.id`) est ajouté en dernier critère,
    croissant : sans lui, deux lignes ex aequo sur le tri demandé (import en lot
    au même `created_at`, homonymes triés par nom) sortent dans un ordre libre
    et la pagination peut en répéter ou en sauter une.
    """
    champ = tri or tri_defaut
    if champ not in colonnes:
        raise ErreurApi(
            "parametre_invalide",
            f"Tri inconnu : {champ}.",
            400,
            {"tri": f"valeurs acceptées : {', '.join(sorted(colonnes))}"},
        )
    sens = ordre or ordre_defaut
    if sens not in ("asc", "desc"):
        raise ErreurApi(
            "parametre_invalide", "Ordre attendu : asc ou desc.", 400, {"ordre": sens}
        )
    expression = colonnes[champ]
    expression = expression.asc() if sens == "asc" else expression.desc()
    criteres = [sa.nulls_last(expression)]
    if departage is not None:
        criteres.append(departage.asc())
    return requete.order_by(*criteres)


# Les lettres qui portent un accent en français, et tout ce qui s'écrit à leur
# place. Le côté droit contient la lettre nue : c'est ce qui rend la recherche
# symétrique, « societe » trouvant « Société » et l'inverse.
#
# Les libellés réels sont en français et en anglais, plus des noms propres
# européens (« abrdn », « Amundi », « Fondsdepot »). Le tréma allemand et les voyelles nordiques sont donc dans la
# table, le cyrillique n'y est pas.
EQUIVALENCES_ACCENTS = {
    "a": "aàáâäãåāăą",
    "c": "cçćĉċč",
    "e": "eéèêëēĕėęě",
    "i": "iíìîïĩīĭįı",
    "n": "nñńņňŉ",
    "o": "oóòôöõøōŏő",
    "u": "uúùûüũūŭůűų",
    "y": "yýÿŷ",
    "s": "sśŝşš",
    "z": "zźżž",
    "g": "gĝğġģ",
    "l": "lĺļľłŀ",
    "r": "rŕŗř",
    "t": "tţťŧ",
    "d": "dďđ",
}

# LA PONCTUATION AUSSI. La table ci-dessus ne couvrait que
# des lettres, et `re.escape` rendait le reste littéral : « Olivier » tapé au
# clavier ne trouvait PAS « O’Neil » importé avec l'apostrophe typographique,
# ni l'inverse. Mesuré dans les deux sens, sur une base où les deux formes
# cohabitent : un nom devenait donc invisible à qui le cherche, sans aucun
# signal. C'est le même piège que l'apostrophe qui faisait échouer une ancre de
# lecture en silence.
#
# Les cinq formes sont celles qu'un import, un traitement de texte ou un
# clavier produisent pour le même signe.
# Chaque forme pointe la classe ENTIERE, y compris elle-meme : sans cela la
# correspondance ne marchait que dans un sens (« O\'Neil » tape trouvait
# « O\u2019Neil », jamais l\'inverse), et c\'est justement le sens qui compte -
# les noms IMPORTES portent l\'apostrophe typographique.
_APOSTROPHES = "\'\u2019\u2018`\u00b4"
EQUIVALENCES_PONCTUATION = {forme: _APOSTROPHES for forme in _APOSTROPHES}


def motif_sans_accents(motif: str) -> str:
    """Le motif saisi, en expression rationnelle qui ignore les accents.

    Chaque lettre accentuable devient la classe de ses écritures possibles :
    « Societe » donne `[sśŝşš][oóòôöõøōŏő]...`, qui trouve « Société » comme
    « societe ». La saisie accentuée passe par la même porte, sa forme
    décomposée étant ramenée à la lettre nue avant construction.

    **Corrige au serveur, jamais dans un filtre local** : une liste paginée
    n'a en mémoire que la page courante, et un filtre côté écran ferait
    disparaître les résultats des pages suivantes sans que rien ne le dise.

    Pourquoi pas `unaccent` : l'extension est la réponse standard, mais elle
    demande une migration `CREATE EXTENSION` jouée contre la base de production
    au déploiement, sur une instance dont on ne peut pas vérifier d'ici qu'elle
    l'autorise ni dans quel schéma elle la range. Un échec y bloquerait le
    déploiement pour une recherche. Cette table-ci ne dépend de rien.
    Le jour où la recherche demandera un index trigram, `unaccent` reviendra
    avec lui, et ce sera un travail de performance mesuré.
    """
    nu = unicodedata.normalize("NFD", motif)
    nu = "".join(c for c in nu if not unicodedata.combining(c))
    # UN BLANC SAISI VAUT UNE SUITE DE BLANCS. « Lambert espaces » ne trouvait
    # pas « Lambert   espaces   multiples » : un nom collé depuis un tableur ou
    # un PDF porte souvent des espaces doubles, et personne ne les retape.
    # Les blancs consécutifs du motif se replient d'abord en un seul.
    nu = re.sub(r"\s+", " ", nu)
    morceaux = []
    for c in nu:
        if c == " ":
            morceaux.append(r"\s+")
        elif c.lower() in EQUIVALENCES_ACCENTS:
            morceaux.append(f"[{EQUIVALENCES_ACCENTS[c.lower()]}]")
        elif c in EQUIVALENCES_PONCTUATION:
            morceaux.append(f"[{EQUIVALENCES_PONCTUATION[c]}]")
        else:
            morceaux.append(re.escape(c))
    return "".join(morceaux)


def condition_recherche(recherche: str | None, colonnes: list[Any]) -> Any:
    """La condition de recherche seule, sans l'appliquer (None si le motif est
    vide). Sert aux listes qui ne filtrent pas des lignes de table mais des
    GROUPES de lignes : la base client retient un foyer entier dès qu'un de
    ses membres porte le motif, ce qu'un `where` sur la personne ne
    sait pas dire. Le comportement de `appliquer_recherche`, qui délègue
    ici, est inchangé."""
    motif = (recherche or "").strip()
    if not motif:
        return None
    expression = motif_sans_accents(motif)
    return sa.or_(*[colonne.op("~*")(expression) for colonne in colonnes])


def condition_recherche_par_mots(
    recherche: str | None, colonnes: list[Any]
) -> Any:
    """La recherche des listes de PERSONNES : chaque mot du motif doit
    trouver sur l'une des colonnes, et tous les mots doivent trouver (None
    si le motif est vide).

    Sans cela, « Géraldine Vasseur », « vasseur géraldine »
    ou « Michael BRUN » ne trouvaient personne, aucune colonne ne portant à
    la fois le prénom et le nom. Un CGP tape le nom complet de son client.

    Réservée aux personnes : les autres listes gardent `condition_recherche`
    (un libellé s'y cherche comme une suite de mots). Chaque mot
    passe par la même porte que le motif entier, accents et jokers compris."""
    mots = (recherche or "").split()
    if not mots:
        return None
    return sa.and_(*[condition_recherche(mot, colonnes) for mot in mots])


def appliquer_recherche_par_mots(
    requete: Select, recherche: str | None, colonnes: list[Any]
) -> Select:
    """`appliquer_recherche` mot par mot (`condition_recherche_par_mots`)."""
    condition = condition_recherche_par_mots(recherche, colonnes)
    if condition is None:
        return requete
    return requete.where(condition)


def appliquer_recherche(
    requete: Select, recherche: str | None, colonnes: list[Any]
) -> Select:
    """Recherche insensible à la casse **et aux accents** sur les colonnes
    fournies (OU logique).

    Insensible aux accents : un libellé porte « Société Générale » ou
    « Épargne Active », et le chercher exigeait de saisir l'accent au bon endroit. Le motif devient une
    expression rationnelle (`motif_sans_accents`) comparée par `~*`, qui est
    l'opérateur insensible à la casse de Postgres.

    Les jokers saisis par l'utilisateur sont cherchés tels quels :
    `re.escape` les rend littéraux, et un `%` saisi n'élargit plus la
    recherche (il le faisait sous l'ancien `ILIKE`).
    """
    condition = condition_recherche(recherche, colonnes)
    if condition is None:
        return requete
    return requete.where(condition)
