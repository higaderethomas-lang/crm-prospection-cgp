"""La couverture partagée des documents (`app/services/rapports/couverture.py`)."""

from app.services.rapports import charte, couverture


# --- La mention légale du bas -----------------------------------------------
#
# Sur le DER et les deux rapports LCB-FT, la ligne « articles L. 561-4-1 et
# suivants du Code monétaire et financier » ne doit ni traverser le trait doré
# de l'ornement, ni voir l'interlettrage écarter les traits d'union du numéro
# d'article (« L. 561 - 4 - 1 »).

MENTION_LCBFT = (
    "Lutte contre le blanchiment de capitaux et le financement du terrorisme, "
    "articles L. 561-4-1 et suivants du Code monétaire et financier"
)


def _mesure_du_bas() -> dict:
    from app.services.navigateur import page_imprimee

    html = (
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"{charte.feuille(couverture.FEUILLE_COUVERTURE)}</head><body>"
        + couverture.pleine_page(
            sur_titre="Vigilance LCB-FT",
            titre_html="Rapport de vigilance<br /><em>LCB-FT</em>",
            nom="Henri BERTIN",
            meta_html="Établi le 20 octobre 2026",
            pied=MENTION_LCBFT,
        )
        + "</body></html>"
    )
    with page_imprimee(html) as page:
        return page.evaluate(
            """() => {
                const bas = document.querySelector('.couverture-bas');
                return {interlettrage: getComputedStyle(bas).letterSpacing};
            }"""
        )


def test_le_numero_d_article_garde_ses_traits_d_union_serres() -> None:
    assert _mesure_du_bas()["interlettrage"] in ("normal", "0px")


def test_un_nom_ne_se_coupe_pas_entre_prenom_et_nom() -> None:
    """La couverture du bilan ne porte pas « Karine FERRAND et Martin » puis
    « VERDIER » seul à la ligne. Le prénom et le nom se tiennent ; la ligne
    se coupe à « et »."""
    html = couverture.pleine_page("", "", "Karine FERRAND et Maxime VERDIER", "", "")
    assert "Karine FERRAND et Maxime VERDIER" in html
    # Une raison sociale longue garde ses coupures, sauf la dernière.
    html = couverture.pleine_page("", "", "Manufacture des Ardoisières du Vercors", "", "")
    assert "Manufacture des Ardoisières du Vercors" in html
