"""Cadre de conseil du cabinet (catégories a/b/c, niveaux 1/2/3).

Catégories a/b/c = L. 521-2 II du code des assurances ; niveaux 1/2/3 =
L. 521-4 et L. 522-5. `CADRE_PAR_DEFAUT` vaut pour un cabinet qui n'a rien
déclaré. Module pur : il prend un `Cabinet` déjà
chargé et ne lit rien en base. Ce qui est proposé ici n'est jamais écrit sans
« Enregistrer » du CGP.
"""

from dataclasses import dataclass

from app.models.organisation import Cabinet

CADRE_PAR_DEFAUT: dict = {
    "categorie_orias_assurance": "coa",
    "categorie_courtier": "b",
    "niveau_conseil": 1,
    "evaluation_periodique_souscrite": False,
}

RAISONS_COMBINAISON = {
    "exclu": "Le niveau de conseil 3 est réservé à la catégorie c.",
    "incoherent": (
        "La catégorie c (analyse impartiale) suppose une recommandation "
        "personnalisée : niveau de conseil 2 ou 3."
    ),
}
RAISON_EVALUATION = "L'évaluation périodique n'est proposée qu'aux niveaux de conseil 2 et 3."
RAISON_MIA = (
    "Un mandataire d'intermédiaire reprend la catégorie et le niveau de son courtier mandant."
)

_TERMES_PROSCRITS_NIVEAU_1 = ("recommandation personnalisée", "adéquation", "le mieux adapté")


def combinaison(categorie: str | None, niveau: int | None) -> str:
    """Matrice du cadre : `a_declarer` si l'un des deux manque, `exclu` pour
    a ou b au niveau 3, `incoherent` pour c au niveau 1, sinon `possible`."""
    if categorie is None or niveau is None:
        return "a_declarer"
    if niveau == 3 and categorie in ("a", "b"):
        return "exclu"
    if categorie == "c" and niveau == 1:
        return "incoherent"
    return "possible"


def controler_cadre(
    categorie_orias: str | None,
    categorie: str | None,
    niveau: int | None,
    evaluation: bool,
) -> dict[str, str]:
    """Champ -> raison pour ce qui sort du cadre ; vide si tout tient."""
    refus: dict[str, str] = {}
    etat = combinaison(categorie, niveau)
    if etat in RAISONS_COMBINAISON:
        refus["niveau_conseil"] = RAISONS_COMBINAISON[etat]
    if evaluation and niveau == 1:
        refus["evaluation_periodique_souscrite"] = RAISON_EVALUATION
    if categorie_orias == "mia" and (
        categorie != CADRE_PAR_DEFAUT["categorie_courtier"]
        or niveau != CADRE_PAR_DEFAUT["niveau_conseil"]
    ):
        refus["categorie_courtier"] = RAISON_MIA
    return refus


def hors_cadre(cabinet: Cabinet) -> list[str]:
    """Écarts au cadre par défaut, en libellés lisibles. Une valeur non déclarée
    n'est pas un écart."""
    ecarts: list[str] = []
    if (
        cabinet.categorie_orias_assurance is not None
        and cabinet.categorie_orias_assurance != CADRE_PAR_DEFAUT["categorie_orias_assurance"]
    ):
        ecarts.append(
            f"Catégorie ORIAS {cabinet.categorie_orias_assurance} "
            f"(cadre par défaut : {CADRE_PAR_DEFAUT['categorie_orias_assurance']})"
        )
    if (
        cabinet.categorie_courtier is not None
        and cabinet.categorie_courtier != CADRE_PAR_DEFAUT["categorie_courtier"]
    ):
        ecarts.append(
            f"Catégorie de courtier {cabinet.categorie_courtier} "
            f"(cadre par défaut : {CADRE_PAR_DEFAUT['categorie_courtier']})"
        )
    if (
        cabinet.niveau_conseil is not None
        and cabinet.niveau_conseil != CADRE_PAR_DEFAUT["niveau_conseil"]
    ):
        ecarts.append(
            f"Niveau de conseil {cabinet.niveau_conseil} "
            f"(cadre par défaut : {CADRE_PAR_DEFAUT['niveau_conseil']})"
        )
    if cabinet.evaluation_periodique_souscrite and not CADRE_PAR_DEFAUT[
        "evaluation_periodique_souscrite"
    ]:
        ecarts.append("Évaluation périodique souscrite (cadre par défaut : non)")
    return ecarts


def nom_rapport(cabinet: Cabinet | None) -> str:
    """Titre de la pièce de conseil remise au client. Niveau effectif = celui
    du cabinet, ou celui du cadre par défaut s'il n'est pas déclaré. Niveau 2 ou 3 :
    « Déclaration d'adéquation » ; niveau 1 : « Rapport de conseil ». Plus de
    « Rapport d'adéquation » (niveau 1 avec CIF) : les CGP de l'application
    ne sont pas CIF."""
    niveau = cabinet.niveau_conseil if cabinet is not None else None
    if niveau is None:
        niveau = CADRE_PAR_DEFAUT["niveau_conseil"]
    if niveau in (2, 3):
        return "Déclaration d'adéquation"
    return "Rapport de conseil"


# Le déterminant au masculin et au féminin : le nom change de genre avec le
# cabinet (« le rapport de conseil », « la déclaration d'adéquation »).
_DETERMINANTS = {
    "le": ("le", "la"),
    "le présent": ("le présent", "la présente"),
}


def nom_en_phrase(nom: str, determinant: str = "le") -> str:
    """Le nom rendu DANS une phrase : déterminant accordé, initiale en
    minuscule (« le rapport de conseil », « la déclaration d'adéquation »).
    Seule « Déclaration » est féminin parmi les noms de `nom_rapport`.
    Jumeau front : `lib/nom-rapport.ts` (`enPhrase`)."""
    masculin, feminin = _DETERMINANTS[determinant]
    article = feminin if nom.startswith("Déclaration") else masculin
    return f"{article} {nom[:1].lower()}{nom[1:]}"


@dataclass(frozen=True)
class CadreDocuments:
    titre: str
    termes_proscrits: tuple[str, ...]
    solutions_comparees: bool
    evaluation_periodique: bool


def cadre_documents(cabinet: Cabinet) -> CadreDocuments:
    """Ce que les documents du cabinet ont le droit de dire. Les termes
    proscrits valent sous le titre « Rapport de conseil » (niveau 1)."""
    titre = nom_rapport(cabinet)
    if cabinet.niveau_conseil in (2, 3):
        return CadreDocuments(
            titre, (), True, bool(cabinet.evaluation_periodique_souscrite)
        )
    return CadreDocuments(titre, _TERMES_PROSCRITS_NIVEAU_1, False, False)
