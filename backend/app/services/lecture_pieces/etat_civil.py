"""État civil d'une pièce d'identité : casse d'écriture et découpe des prénoms.

Pourquoi ce module : sans lui, une carte d'identité déposée, la lecture acceptée, et le
prénom d'usage du client vaudrait « BERNARD ANDRE » partout, en tête de fiche comme sur la
carte du pipe. Deux causes, une seule cure :

1. **une pièce porte l'état civil COMPLET**, `personne.prenom` est le prénom
   d'USAGE : celui des listes, de la recherche et des mails. Les
   suivants vont dans `personne1.autresPrenoms` du bilan, la clé posée pour
   eux ; ils ne servent qu'aux documents réglementaires ;
2. **une pièce est écrite par une machine**, donc en capitales. Le stockage,
   lui, garde la casse d'écriture : la mise en capitales à l'affichage est
   le travail de l'écran (`frontend/src/lib/noms.ts`), pas celui de la base.

Ces deux fonctions sont PURES et s'appliquent à la PROPOSITION, jamais à
l'acceptation : ce que le conseiller lit avant de cliquer est exactement ce
qui sera écrit (l'OCR propose et le conseiller accepte).

**Aucun accent n'est inventé.** Une bande de lecture automatique
translittère : « ANDRE » y vaut peut-être « André », « MULLER » peut-être
« Müller », et rien dans le document ne permet de trancher. On rend ce qui
est écrit ; la fiche est l'endroit où le conseiller corrige, et elle écrase.
"""

from __future__ import annotations

import re
import unicodedata

# Particules qui s'écrivent en bas de casse, liste FERMÉE. Les articles
# « le », « la », « les » n'y sont volontairement PAS : ils font corps avec
# le nom et gardent leur capitale (« de La Rochefoucauld », « Le Goff »).
PARTICULES: frozenset[str] = frozenset(
    {
        # France, Italie, Espagne, Portugal.
        "de", "du", "des", "da", "das", "del", "della", "di", "do", "dos",
        # Pays-Bas, Belgique, Allemagne, pays nordiques.
        "van", "von", "der", "den", "ten", "ter", "af", "av",
        # Monde arabe et Israël.
        "el", "ben", "bin",
    }
)

# Les séparateurs internes d'un mot : le trait d'union d'un nom composé et
# les deux formes d'apostrophe. Capturés pour être recollés tels quels.
_SEPARATEURS_MOT = re.compile(r"([-'’])")

# Les séparateurs entre deux prénoms : blancs (la bande de lecture
# automatique les rend depuis ses chevrons) et virgules (un OCR de la zone
# imprimée en produit).
_SEPARATEURS_PRENOMS = re.compile(r"[,\s]+")


def _sans_accents(mot: str) -> str:
    """Forme de COMPARAISON d'un mot, pour reconnaître une particule."""
    decompose = unicodedata.normalize("NFD", mot.lower())
    return "".join(c for c in decompose if unicodedata.category(c) != "Mn")


def _fragment(fragment: str) -> str:
    """Une capitale, le reste en bas de casse. Les accents déjà là restent."""
    return fragment[:1].upper() + fragment[1:].lower()


def _mot(mot: str) -> str:
    """Un mot, ses traits d'union et ses apostrophes intacts.

    Chaque morceau reprend sa capitale : « JEAN-PAUL » donne « Jean-Paul »
    et non « Jean-paul », « O'BRIEN » donne « O'Brien ». Un titre-case naïf,
    qui ne capitalise qu'après un blanc, abîmerait les deux.
    """
    return "".join(
        morceau if _SEPARATEURS_MOT.fullmatch(morceau) else _fragment(morceau)
        for morceau in _SEPARATEURS_MOT.split(mot)
    )


def casse_nom_propre(valeur: str | None) -> str | None:
    """La casse d'écriture d'un nom ou d'un prénom lu sur une pièce.

    None quand il n'y a rien à lire : ce module ne rend jamais une chaîne
    vide, qui se confondrait avec une valeur effacée.

    Limites assumées, et documentées parce qu'elles se voient sur le nom
    d'un client plutôt que dans un test :

    - les accents ne s'inventent pas (voir l'en-tête du module) ;
    - une particule de la liste fermée reste en bas de casse même en tête
      de nom (« van den Berg » et non « Van den Berg », qui est l'usage
      néerlandais quand le nom est écrit seul). Le nom est presque toujours
      rendu derrière un prénom dans cet outil, et les écrans du CRM le
      passent de toute façon en capitales ;
    - une particule inconnue de la liste prend une capitale ;
    - la lettre qui précède une apostrophe garde sa capitale : « O'Brien »
      et « D'Angelo » sont justes, « D'Artagnan » l'est moins que
      « d'Artagnan ». Rien dans une pièce ne distingue une particule élidée
      d'une initiale de nom irlandais ou italien, et se tromper vers la
      capitale est le sens qui se relit le mieux.
    """
    if not valeur:
        return None
    mots = valeur.split()
    if not mots:
        return None
    return " ".join(
        mot.lower() if _sans_accents(mot) in PARTICULES else _mot(mot)
        for mot in mots
    )


def decouper_prenoms(prenoms: str | None) -> tuple[str | None, str | None]:
    """(prénom d'usage, autres prénoms) depuis les prénoms d'une pièce.

    Le premier prénom devient l'usage, les suivants sont recollés par des
    virgules : la forme fixée pour `personne1.autresPrenoms`, un
    champ libre et non trois cases (l'état civil français ne borne pas le
    nombre de prénoms).

    Limites assumées :

    - **le premier n'est pas toujours celui dont on se sert.** Beaucoup de
      Français portent leur deuxième prénom au quotidien, et aucune pièce ne
      le dit. Le conseiller réordonne sur la fiche, qui fait foi ;
    - un prénom composé se reconnaît à son trait d'union, jamais au blanc :
      « JEAN PAUL » sur une pièce donne deux prénoms, « JEAN-PAUL » un seul.
      C'est ce que la pièce écrit, on ne le corrige pas.
    """
    if not prenoms:
        return None, None
    morceaux = [m for m in _SEPARATEURS_PRENOMS.split(prenoms.strip()) if m]
    if not morceaux:
        return None, None
    autres = [casse_nom_propre(m) for m in morceaux[1:]]
    return casse_nom_propre(morceaux[0]), ", ".join(a for a in autres if a) or None
