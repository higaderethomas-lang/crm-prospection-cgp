"""Nettoyage du HTML de l'éditeur riche (garde XSS).

La liste blanche est celle de TipTap StarterKit, le seul producteur légitime
du champ : ce qu'il produit passe intact, le reste disparaît."""

import pytest

from app.services.nettoyage_html import nettoyer

@pytest.mark.parametrize(
    "html",
    [
        "<p>Rapport d'adéquation.</p>",
        "tentative de modification",
        "<p>A &amp; B&nbsp;C « d »</p>",
        '<ol start="3"><li>x</li></ol>',
        "<h1>DER</h1><p>Contenu de test.</p>",
        "<ul><li><p>un</p></li></ul><blockquote><p>cité</p></blockquote><hr>",
        "<p><strong>g</strong> <em>i</em> <u>s</u> <s>b</s> <code>c</code></p>",
    ],
)
def test_ce_que_l_editeur_produit_passe_intact(html):
    assert nettoyer(html) == html

@pytest.mark.parametrize(
    ("entree", "sortie"),
    [
        ('<p>ok</p><script>fetch("http://api:8000/")</script>', "<p>ok</p>"),
        ('<iframe src="http://api:8000/health"></iframe><p>ok</p>', "<p>ok</p>"),
        ('<img src="http://10.0.0.1/x" onerror="a()"><p>t</p>', "<p>t</p>"),
        ("<style>@import url(http://x)</style><p style='color:red'>t</p>", "<p>t</p>"),
        ("<!-- note --><h2>T</h2>", "<h2>T</h2>"),
        ("<script>seul</script>", ""),
    ],
)
def test_le_reste_disparait(entree, sortie):
    assert nettoyer(entree) == sortie

def test_un_lien_javascript_perd_son_href():
    assert nettoyer('<a href="javascript:alert(1)" target="_blank">x</a>') == (
        '<a target="_blank" rel="noopener noreferrer">x</a>'
    )

def test_un_lien_https_garde_son_href():
    assert nettoyer(
        '<a href="https://www.groupe-exemple.fr" target="_blank" '
        'rel="noopener noreferrer nofollow">site</a>'
    ) == (
        '<a href="https://www.groupe-exemple.fr" target="_blank" '
        'rel="noopener noreferrer">site</a>'
    )
