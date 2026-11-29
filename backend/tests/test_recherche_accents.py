"""Recherche insensible aux accents (`appliquer_recherche`).

Des noms comme « Société Générale » ou « Épargne Active » ne doivent pas
exiger de saisir l'accent au bon endroit, sur des écrans où l'on tape vite
un fragment de nom. Corrigé **au serveur**, jamais dans un filtre d'écran :
une liste paginée n'a en mémoire que sa page courante, et un filtre local
ferait disparaître les résultats des pages suivantes sans que rien ne le
dise.
"""

import re

import pytest

from app.pagination import motif_sans_accents


def _trouve(motif: str, texte: str) -> bool:
    """Ce que fait `~*` de Postgres : recherche non ancrée, insensible à la
    casse."""
    return re.search(motif_sans_accents(motif), texte, re.IGNORECASE) is not None


@pytest.mark.parametrize(
    "saisi, libelle",
    [
        ("societe generale", "Société Générale Gestion"),
        ("Société", "Societe Generale Gestion"),  # l'inverse aussi
        ("SOCIETE", "Société Générale Gestion"),
        ("epargne active", "Abeille Épargne Active"),
        ("reactif", "Amundi Actions Réactif"),
        ("Réactif", "Amundi Actions Reactif"),
        ("lazard freres", "Lazard Frères Gestion"),
        ("frères", "Lazard Freres Gestion"),
    ],
)
def test_l_accent_ne_decide_plus_du_resultat(saisi: str, libelle: str) -> None:
    assert _trouve(saisi, libelle)


def test_une_recherche_reste_discriminante() -> None:
    """L'insensibilité aux accents n'est pas une insensibilité aux lettres : le
    piège d'une table d'équivalences trop large serait de rapprocher des mots
    qui n'ont rien à voir."""
    assert not _trouve("carmignac", "Lazard Frères Gestion")
    assert not _trouve("mirova", "Amundi Actions Réactif")


def test_les_jokers_saisis_sont_cherches_tels_quels() -> None:
    """Corrige au passage le raccourci de l'ancienne version : un `%` saisi
    élargissait la recherche au lieu d'être cherché littéralement. Un point ou
    une parenthèse ne doivent pas davantage devenir des métacaractères."""
    assert _trouve("100 %", "Fonds 100 % actions")
    assert not _trouve("100 %", "Fonds 100 actions")
    assert _trouve("(C)", "Amundi Actions (C)")
    assert not _trouve("a.c", "abc")


def test_le_tiret_et_les_chiffres_traversent() -> None:
    assert _trouve("R-co Valor", "R-co Valor F EUR")
    assert _trouve("FR0011261197", "FR0011261197")


def test_les_langues_de_la_gamme_sont_couvertes() -> None:
    """Les libellés réels mêlent français, anglais et noms propres européens."""
    assert _trouve("fondsdepot", "Fondsdepot Bank")
    assert _trouve("Zurich", "Zürich Invest")
    assert _trouve("Nordea", "Nordeå Invest")


# --- Ponctuation et blancs -------------------------------------------------


def test_les_deux_apostrophes_se_trouvent_l_une_l_autre() -> None:
    """Un nom importé avec l'apostrophe TYPOGRAPHIQUE était invisible à qui
    tape au clavier, et sans aucun signal.

    La table des équivalences ne couvrait que des lettres ; `re.escape`
    rendait le reste littéral. Mesuré dans les deux sens sur une base où les
    deux formes cohabitent : `O'Brien` ne trouvait pas `O’Brien`, ni l'inverse.
    C'est le même piège que l'apostrophe qui ferait échouer une ancre de
    lecture en silence.

    LES DEUX SENS COMPTENT, et le second plus que le premier : ce sont les
    noms IMPORTÉS qui portent l'apostrophe typographique, et le conseiller qui
    les cherche tape la droite.
    """
    assert _trouve("O'Brien", "O’Brien Patrimoine")
    assert _trouve("O’Brien", "O'Brien Patrimoine")
    assert _trouve("O'Brien", "O'Brien Patrimoine")
    assert _trouve("O’Brien", "O’Brien Patrimoine")
    # L'accent grave et l'apostrophe culbutée voyagent avec : un traitement de
    # texte produit l'une ou l'autre selon sa configuration.
    assert _trouve("O`Brien", "O’Brien Patrimoine")


def test_un_blanc_saisi_vaut_une_suite_de_blancs() -> None:
    """« Lambert espaces » ne trouvait pas « Lambert   espaces   multiples ».

    Un nom collé depuis un tableur ou un PDF porte souvent des espaces
    doubles, et personne ne les retape. `\\s+` plutôt qu'une classe POSIX :
    Postgres la comprend (vérifié sur l'API vivante) ET ce test est joué par
    le `re` de Python, qui ne connaît pas `[[:space:]]`.
    """
    assert _trouve("Lambert espaces", "Lambert   espaces   multiples")
    assert _trouve("Societe Generale", "Société    Générale")
    # Un blanc reste un blanc : il ne se laisse pas franchir par autre chose.
    assert not _trouve("Lambert espaces", "Lambert-espaces")
