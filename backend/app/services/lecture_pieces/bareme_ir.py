"""Barème de l'impôt sur le revenu, par millésime, et la tranche du foyer.

POURQUOI CE MODULE EXISTE. Le taux marginal d'imposition (TMI) commande à
peu près tout le conseil patrimonial : il décide de l'intérêt d'un PER, du
choix entre PFU et barème sur les revenus de capitaux, de l'arbitrage entre
capitalisation et distribution. Il n'arrivait dans le bilan que d'UNE façon,
lu sur l'avis d'imposition **quand celui-ci l'imprime**. Or tous ne
l'impriment pas : trois avis sur six du corpus de mesure n'en portent aucun,
et le foyer se retrouvait alors sans TMI alors que l'avis porte tout ce
qu'il faut pour le déterminer - le revenu net imposable et le nombre de
parts.

Le millésime 2025 y est ajouté (loi de finances pour
2026), vérifié sur deux sources concordantes.

CE QUE CE MODULE FAIT, ET SA LIMITE EXACTE. Il rend la TRANCHE du barème
dans laquelle tombe le quotient familial (revenu net imposable / nombre de
parts). C'est la définition du TMI, et elle est stable : le plafonnement du
quotient familial, la décote, les réductions et les crédits d'impôt changent
le MONTANT de l'impôt, pas la tranche marginale. Ce module ne calcule donc
PAS l'impôt dû, et il ne faut pas le lui demander : ce serait un moteur
civilo-fiscal, ce que la maison ne construit pas.

DEUX REFUS, et ils sont la raison d'être du module :

- **le RFR n'est pas l'assiette.** C'est le revenu net IMPOSABLE qui entre
  au barème. Les confondre gonfle le quotient et fait sauter une tranche à
  des foyers qui n'y sont pas ;
- **un millésime absent de la table ne se devine pas.** Les seuils sont
  revalorisés chaque année par la loi de finances ; les extrapoler
  produirait une tranche fausse et invérifiable. `tranche_marginale` rend
  None, et le TMI reste vide comme avant - c'est le signal qu'il faut
  ajouter la ligne.

TENIR CETTE TABLE À JOUR. Une ligne par millésime de REVENUS (l'année des
revenus, pas celle de l'avis : un avis 2026 porte les revenus 2025). Source :
article 197 du CGI, tel que la loi de finances de l'année suivante le fixe.
"""

from __future__ import annotations

# Seuils SUPÉRIEURS de chaque tranche, en euros de quotient familial, et le
# taux qui s'y applique. Le dernier taux vaut au-delà du dernier seuil.
#
# Millésimes vérifiés au texte. Le suivant n'est PAS extrapolé : sans sa
# ligne ici, le TMI reste vide plutôt que faux.
BAREMES: dict[int, tuple[tuple[float | None, float], ...]] = {
    2022: ((10_777, 0.0), (27_478, 11.0), (78_570, 30.0), (168_994, 41.0), (None, 45.0)),
    2023: ((11_294, 0.0), (28_797, 11.0), (82_341, 30.0), (177_106, 41.0), (None, 45.0)),
    2024: ((11_497, 0.0), (29_315, 11.0), (83_823, 30.0), (180_294, 41.0), (None, 45.0)),
    # Loi de finances pour 2026 : revalorisation de 0,9 % des seuils.
    2025: ((11_600, 0.0), (29_579, 11.0), (84_577, 30.0), (181_917, 41.0), (None, 45.0)),
}


def tranche_marginale(
    revenu_imposable: float | None,
    nombre_parts: float | None,
    annee_revenus: int | None,
) -> float | None:
    """Le TMI du foyer, en pourcentage, ou None si l'un des trois manque.

    None n'est pas un échec : c'est le refus de conclure. Un revenu sans son
    année ne dit pas quel barème lui appliquer, et un foyer sans nombre de
    parts n'a pas de quotient familial. Dans les deux cas le TMI reste vide,
    comme avant ce module.

    Un revenu imposable NUL rend 0 %, qui est une réponse : ce foyer n'est
    pas imposable au barème, et c'est une information de conseil à part
    entière.
    """
    if revenu_imposable is None or nombre_parts is None or annee_revenus is None:
        return None
    bareme = BAREMES.get(annee_revenus)
    if bareme is None or nombre_parts <= 0 or revenu_imposable < 0:
        return None

    quotient = revenu_imposable / nombre_parts
    for plafond, taux in bareme:
        if plafond is None or quotient <= plafond:
            return taux
    return bareme[-1][1]
