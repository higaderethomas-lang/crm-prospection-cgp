"""Validation partagée des champs texte, tous périmètres.

Deux habitants : le refus de l'octet nul, et celui du saut de ligne dans un
NOM. Ils vivent dans leur propre module pour que chaque domaine les importe
sans dépendre d'un autre.
"""

from typing import Annotated

from pydantic import AfterValidator, StringConstraints


def _refuser_octet_nul(valeur: str) -> str:
    """L'octet nul se refuse AU SCHÉMA, pour que l'erreur nomme le champ.

    Postgres le refuse de toute façon (`ValueError` psycopg ou SQLSTATE
    22P05), mais son erreur ne porte pas le nom du champ : le gestionnaire de
    `app/main.py` la rattrapait en 422 anonyme, au corps entier. Refusé ici,
    c'est pydantic qui répond, avec le chemin exact du champ fautif. Le
    filet de `main.py` reste : il
    couvre les textes qui voyagent dans une structure JSON libre, sans champ
    déclaré, où aucun alias ne passe.
    """
    if "\x00" in valeur:
        raise ValueError(
            "contient un caractère que la base ne peut pas stocker "
            "(octet nul, souvent un copier-coller depuis un PDF)"
        )
    return valeur


SansOctetNul = AfterValidator(_refuser_octet_nul)


def _refuser_saut_de_ligne(valeur: str) -> str:
    """Un NOM tient sur une ligne. Le refuser au schéma, pas à l'affichage.

    Le saut de ligne passait toutes les portes et se rangeait tel quel :
    `personne.nom` est du `Text`, Postgres ne dit rien. Il ressort ensuite là
    où le nom est censé être atomique - en-tête de fiche, colonne de liste,
    en-tête d'un mail (`nom_affichage`), signataire d'une enveloppe. C'est le
    même motif que `coordonnees.py`, qui refuse `\\r` et `\\n` sur les
    coordonnées depuis toujours, et dont les noms étaient restés exclus.
    """
    if "\n" in valeur or "\r" in valeur:
        raise ValueError("ne peut pas contenir de saut de ligne")
    return valeur


SansSautDeLigne = AfterValidator(_refuser_saut_de_ligne)

#: Un texte requis : rogné, non vide après rognage, sans octet nul. LA
#: définition : dix modules en portaient chacun la leur, rognée ou
#: non, octet nul refusé ou non. Une borne propre au champ s'ajoute par-dessus.
TexteNonVide = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1), SansOctetNul
]

#: Un texte requis borné à 500. Une seule
#: `StringConstraints` : empilée sur `TexteNonVide`, la borne sortait en
#: `too_long` générique au lieu de `string_too_long`.
TexteNonVide500 = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    SansOctetNul,
]

#: Borne d'un nom de personne, physique ou morale.
#:
#: 120 n'est pas un chiffre neuf : c'est déjà celle de `CorpsCreerConjoint` et
#: `CorpsCreerBeneficiaire` (`Field(max_length=120)`), celle de
#: `enveloppe_signature.nom` en base (`String(120)`, la seule colonne de nom
#: bornée du schéma) et celle de `rendez_vous.titre`. Les autres portes vers
#: `personne.nom` n'en avaient AUCUNE, et un nom de 300 caractères a fait
#: sortir l'en-tête de fiche du viewport. La base, elle,
#: reste en `Text` : la borne est applicative.
LONGUEUR_MAX_NOM = 120

#: Nom d'une personne physique ou la raison sociale d'une morale, à toutes les
#: portes qui écrivent `personne.nom` / `personne.prenom`.
#:
#: `strip_whitespace` AVANT `min_length` : une saisie blanche est rognée à
#: vide, puis refusée - « ne se réduit pas à des espaces » n'a pas besoin d'un
#: validateur de plus. Un saut de ligne EN BORD est rogné lui aussi ; ce qui
#: est refusé, c'est celui qui coupe le nom en deux.
NomPersonne = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGUEUR_MAX_NOM),
    SansOctetNul,
    SansSautDeLigne,
]

#: Même règle, sans le `min_length` : pour les champs où une saisie blanche
#: EFFACE et ne vaut donc pas refus (le prénom d'un lead ; celui d'un
#: conjoint ou d'un bénéficiaire, que le routeur ramène à `None`). La forme
#: reste contrôlée : ce qui n'est pas vide tient sur une ligne et sous 120.
NomPersonneEffacable = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=LONGUEUR_MAX_NOM),
    SansOctetNul,
    SansSautDeLigne,
]


def nom_epure(valeur: object) -> str | None:
    """Le nom prêt à poser sur `personne`, ou None s'il n'est pas rangeable.

    MÊME définition que les alias ci-dessus, pour la seule porte qui ne peut
    pas les porter : le miroir d'identité du bilan patrimonial, dont
    le corps est un JSON libre (`donnees: dict[str, Any]`) où aucun champ
    n'est déclaré.

    Deux régimes pour une seule règle, exactement comme les coordonnées
    (`services/coordonnees.py`, partagé entre le portail public
    et ce même miroir) : **422 aux portes contrôlées, ignoré au miroir**. Le
    bilan est en autosave et un 422 y emporterait toute la fiche - un chiffre
    d'affaires, un crédit, une clause bénéficiaire - pour un nom. La saisie
    libre reste donc dans le JSONB ; ce qu'elle n'obtient pas, c'est
    d'écraser la colonne `personne.nom`, celle que lisent les listes, les
    en-têtes de mail et les signataires d'enveloppe.
    """
    if not isinstance(valeur, str):
        return None
    if "\n" in valeur or "\r" in valeur or "\x00" in valeur:
        return None
    epure = valeur.strip()
    if len(epure) > LONGUEUR_MAX_NOM:
        return None
    return epure or None
