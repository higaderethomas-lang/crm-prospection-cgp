"""Pendant back de `frontend/src/lib/noms.ts`.

Module sans dépendance : `models/emails.py` importe `services/mails_rdv.py`,
qui compose des noms ; le ranger dans `services/personnes.py` (qui importe les
modèles) ferait une boucle d'import.

« Prénom NOM » partout, sans que le CGP
corrige la casse. Les mêmes deux fonctions servent l'affichage (données
anciennes) et l'enregistrement (`models/crm.py`, personne physique).
"""

import re

#: Espace, tiret, apostrophe droite ou typographique : chaque partie qu'ils
#: séparent prend sa majuscule (« d'arc » -> « D'Arc »).
_SEPARATEURS = re.compile(r"([ '’-])")


def _espaces(valeur: str | None) -> str:
    """Rognée, chaque suite de blancs ramenée à une espace."""
    return " ".join((valeur or "").split())


def prenom_affiche(prenom: str | None) -> str:
    """Prénom avec la seule initiale de chaque partie en majuscule
    (« jean-pierre » -> « Jean-Pierre », « MARIE CLAIRE » -> « Marie
    Claire », « d'arc » -> « D'Arc »), même règle que `prenomAffiche` du
    front. Espaces de bord rognés, espaces multiples ramenées à une."""
    parties = _SEPARATEURS.split(_espaces(prenom))
    return "".join(partie[:1].upper() + partie[1:].lower() for partie in parties)


#: Particule en tête du nom, suivie d'un mot (usage français) : liste
#: fermée de, d', du, des. « Le » et « La » font partie du
#: nom. Même expression que `PARTICULE` du front.
_PARTICULE = re.compile(r"^(?:de|du|des) (?=\S)|^d['’](?=\S)", re.IGNORECASE)


def nom_famille(nom: str | None) -> str:
    """NOM en capitales, accents compris (« Lefèvre » -> « LEFÈVRE »), rogné,
    espaces multiples ramenées à une. Une particule de tête reste en
    minuscules s'il y a un mot après (« de bertin » -> « de BERTIN »,
    « d'arnaud » -> « d'ARNAUD », « de la fontaine » -> « de LA
    FONTAINE »). Même règle que `nomFamille` du front."""
    valeur = _espaces(nom)
    particule = _PARTICULE.match(valeur)
    if particule is None:
        return valeur.upper()
    return particule.group(0).lower() + valeur[particule.end():].upper()
