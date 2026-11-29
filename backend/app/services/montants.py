"""Un montant SAISI À L'ÉCRAN, lu en nombre.

Le bilan patrimonial stocke ses montants en TEXTE dans le JSONB :
c'est ce que le champ de saisie produit, espaces insécables et virgule
décimale compris. Chaque calcul qui les relit doit les convertir de la même
façon, sinon « 1 200 000 » vaut un million deux cent mille ici et zéro là.
"""

import math
import re
from typing import Any

# Les milliers ponctuels qui ne se discutent pas : un point suivi d'une virgule
# décimale (« 1.234,56 »), plusieurs points (« 1.234.567 »), et l'inverse à
# l'anglaise. Un seul séparateur reste la décimale, trois chiffres derrière
# compris : les taux du bilan passent par ici (« 1,125 »). Même règle que le
# front (`montantEnNombre`) et la base client.
_MILLIERS_POINTS = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+,\d*$|^[+-]?\d{1,3}(\.\d{3}){2,}$")
_MILLIERS_VIRGULES = re.compile(r"^[+-]?\d{1,3}(,\d{3})+\.\d*$|^[+-]?\d{1,3}(,\d{3}){2,}$")

# La notation scientifique n'est pas un montant tapé : l'écran
# (`montantEnNombre`) la lit zéro ; lire « 1e5 » 100 000 au serveur ferait
# dire au bilan imprimé un autre patrimoine que la fiche.
_NOTATION_SCIENTIFIQUE = re.compile(r"\d[eE]")

# Ce que `parseFloat` (l'écran, `montantEnNombre`) lit : le plus long début
# qui est un nombre décimal. `float` acceptait le tiret bas (« 1_000 » valait
# 1 000 ici, 1 à l'écran) et refusait tout reste (« 100€ » valait 0 ici, 100
# à l'écran) : deux chiffres pour la même saisie.
# `[0-9]` et non `\d` : en Python, `\d` lit aussi les chiffres arabes et
# pleine chasse (« ٣ » vaudrait 3 ici, 0 à l'écran).
_DEBUT_NUMERIQUE = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)")


def sans_milliers(brut: str) -> str:
    """Les milliers ponctuels qui ne se discutent pas, retirés : jumelle de
    `nombreSansMilliers` (front)."""
    if _MILLIERS_POINTS.match(brut):
        return brut.replace(".", "")
    if _MILLIERS_VIRGULES.match(brut):
        return brut.replace(",", "")
    return brut

_ESPACES = (" ", " ", " ", " ")


def depuis_saisie(valeur: Any) -> float:
    """Le montant en nombre ; 0.0 pour tout ce qui n'en est pas un.

    NE LÈVE JAMAIS : une saisie en cours (« 12 », « 1 2 »), un champ vide ou
    une clé absente valent zéro. Un bilan à moitié rempli doit s'afficher,
    c'est la règle du bloc (aucun champ bloquant)."""
    if isinstance(valeur, bool):
        return 0.0
    if isinstance(valeur, (int, float)):
        return float(valeur) if math.isfinite(valeur) else 0.0
    if not isinstance(valeur, str):
        return 0.0
    brut = valeur.strip()
    for espace in _ESPACES:
        brut = brut.replace(espace, "")
    brut = sans_milliers(brut).replace(",", ".")
    if _NOTATION_SCIENTIFIQUE.search(brut):
        return 0.0
    # « inf », « nan », « - » : `parseFloat` n'y lit aucun nombre.
    debut = _DEBUT_NUMERIQUE.match(brut)
    if debut is None:
        return 0.0
    nombre = float(debut.group(0))
    return nombre if math.isfinite(nombre) else 0.0


def est_renseigne(valeur: Any) -> bool:
    """Un montant SAISI, même à zéro. Distinct de `depuis_saisie() == 0` :
    « 0 » est une réponse, un champ vide n'en est pas une, et la complétude
    du bilan se calcule sur cette différence."""
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        return True
    return isinstance(valeur, str) and valeur.strip() != ""
