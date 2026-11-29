"""L'enchaînement des sections sur une même feuille (`pagination.repartir`).

Trop d'espaces vides dans le document généré nuisent : plus c'est condensé,
plus c'est lu. Une section qui ouvre toujours sa feuille laisserait, sur la
page des signatures, 192 millimètres de blanc sous deux cases.

Les hauteurs sont posées à la main : ce fichier tient la RÈGLE de
répartition, pas la mesure (`test_rapport_bilan` mesure dans Chromium).
"""

from app.services.rapports import pagination
from app.services.rapports.pagination import Bloc, Feuille, Section

UTILE = 100.0


def _section(titre: str, *hauteurs: float, coupure_a: int | None = None) -> Section:
    return Section(
        titre=titre, detail="",
        blocs=[
            Bloc(html=f"<p>{titre} {rang}</p>", hauteur_mm=h,
                 coupure_preferee=(rang == coupure_a))
            for rang, h in enumerate(hauteurs)
        ],
    )


# --- Par défaut, rien ne change --------------------------------------------


def test_par_defaut_une_section_ouvre_toujours_une_feuille() -> None:
    feuilles = pagination.repartir([_section("A", 10, 10), _section("B", 10)], UTILE)

    assert [f.titre for f in feuilles] == ["A", "B"]
    assert pagination.plages(feuilles, premiere=2) == [("2", "A"), ("3", "B")]


# --- L'enchaînement --------------------------------------------------------


def test_une_section_qui_tient_dans_le_reste_rejoint_la_feuille_precedente() -> None:
    feuilles = pagination.repartir(
        [_section("A", 10, 20), _section("B", 15)], UTILE, enchainer=True
    )

    assert len(feuilles) == 1
    feuille = feuilles[0]
    assert feuille.titre == "A"
    assert feuille.titres == ("A", "B")
    assert "class='enchainement'" in feuille.html
    assert feuille.html.index("A 1") < feuille.html.index("B 0")
    # 30 de A, l'espace, 15 de B.
    assert feuille.hauteur_mm == 30 + pagination.ESPACE_ENCHAINEMENT_MM + 15
    assert pagination.plages(feuilles, premiere=2) == [("2", "A"), ("2", "B")]


def test_une_section_dont_l_amorce_ne_tient_pas_ouvre_sa_feuille() -> None:
    # A laisse 100 - 60 - 7 = 33 ; l'amorce de B (ses deux premiers blocs,
    # faute de coupure préférée) fait 40.
    feuilles = pagination.repartir(
        [_section("A", 60), _section("B", 20, 20, 20)], UTILE, enchainer=True
    )

    assert [f.titre for f in feuilles] == ["A", "B"]
    assert feuilles[1].titres == ("B",)
    assert feuilles[1].suite is False


def test_une_section_qui_commence_puis_continue_en_feuille_de_suite() -> None:
    # A laisse 100 - 40 - 7 = 53. B : titre 10, tableau 30, puis une coupure
    # préférée devant 40 et 20. L'amorce (10 + 30) tient ; le reste suit.
    feuilles = pagination.repartir(
        [_section("A", 40), _section("B", 10, 30, 40, 20, coupure_a=2)],
        UTILE, enchainer=True,
    )

    assert len(feuilles) == 2
    assert feuilles[0].titres == ("A", "B")
    assert "B 1" in feuilles[0].html and "B 2" not in feuilles[0].html
    assert feuilles[1].titre == "B" and feuilles[1].suite is True
    assert "B 2" in feuilles[1].html and "B 3" in feuilles[1].html
    assert pagination.plages(feuilles, premiere=2) == [("2", "A"), ("2-3", "B")]


def test_une_coupure_preferee_sur_le_premier_bloc_ne_laisse_pas_le_titre_seul() -> None:
    """« Revenus, charges et crédits » ne doit pas finir en bas de feuille 5,
    rien dessous, la suite en feuille 6.

    Une coupure préférée posée sur le TOUT PREMIER bloc de contenu (rang 1,
    comme la première tranche du tableau sécable de `_section_flux`)
    réduisait l'amorce au titre seul : il tenait dans un reste minuscule,
    la section enchaînait, et le bloc entier partait en feuille de suite -
    le titre orphelin que ce module existe pour éviter. L'amorce doit
    inclure ce premier bloc, pas s'arrêter avant lui.
    """
    # A laisse 100 - 70 - 12 = 18. B : titre 10, puis une coupure préférée
    # dès le premier bloc (50). Le titre seul (10) tiendrait dans les 18 ;
    # titre + bloc (60) n'y tient pas : la section entière doit rester
    # groupée sur sa propre feuille.
    feuilles = pagination.repartir(
        [_section("A", 70), _section("B", 10, 50, coupure_a=1)],
        UTILE, enchainer=True,
    )

    assert [f.titre for f in feuilles] == ["A", "B"]
    assert feuilles[1].titres == ("B",)
    assert "B 0" in feuilles[1].html and "B 1" in feuilles[1].html


def test_en_mode_enchaine_la_coupure_preferee_n_est_pas_forcee_quand_le_bloc_tient() -> None:
    """La coupure préférée ne doit pas être forcée
    quand le bloc qui la porte tient dans le reste : la feuille garderait
    118 mm de blanc sous « Immobilier » alors qu'« Épargne financière »
    (55 mm) y tenait. En mode enchaîné, elle ne sert qu'à l'amorce : ce
    qui tient reste, seul ce qui ne tient pas part en feuille de suite."""
    # A laisse 100 - 20 - 7 = 73. B : 10, 10, puis 30 (coupure) et 40.
    # 10 + 10 + 30 = 50 tient ; le bloc de 40 ne tient plus.
    feuilles = pagination.repartir(
        [_section("A", 20), _section("B", 10, 10, 30, 40, coupure_a=2)],
        UTILE, enchainer=True,
    )

    assert feuilles[0].titres == ("A", "B")
    assert "B 2" in feuilles[0].html and "B 3" not in feuilles[0].html
    assert [f.suite for f in feuilles] == [False, True]

    # Même règle quand la section ouvre sa propre feuille (l'amorce ne
    # tenait pas sur celle de A) : forcée, la coupure devant le 45 faisait
    # trois feuilles (50 · 45 + 40 · 40, une feuille de suite n'offre que
    # 85) ; deux suffisent (50 + 45 · 40 + 40).
    feuilles = pagination.repartir(
        [_section("A", 80), _section("B", 50, 45, 40, 40, coupure_a=1)],
        UTILE, enchainer=True,
    )
    assert [f.titre for f in feuilles] == ["A", "B", "B"]
    assert "B 1" in feuilles[1].html and "B 2" not in feuilles[1].html


def test_sans_enchainement_la_coupure_preferee_reste_forcee() -> None:
    """Un document qui n'enchaîne pas coupe entre deux sujets par décision
    éditoriale, et rien ne change pour lui."""
    feuilles = pagination.repartir(
        [_section("B", 10, 10, 30, 60, coupure_a=2)], UTILE,
    )

    assert len(feuilles) == 2
    assert "B 1" in feuilles[0].html and "B 2" not in feuilles[0].html
    assert "B 2" in feuilles[1].html and "B 3" in feuilles[1].html


def test_une_feuille_resserree_est_pleine() -> None:
    """Une section resserrée à 96 % occupe sa feuille entière, même si ses
    millimètres mesurés en laissent : les y enchaîner déborderait."""
    feuilles = pagination.repartir(
        [_section("A", 60, 44), _section("B", 5)], UTILE, enchainer=True
    )

    assert feuilles[0].compression < 1.0
    assert [f.titre for f in feuilles] == ["A", "B"]


def test_trois_sections_courtes_font_une_feuille() -> None:
    feuilles = pagination.repartir(
        [_section("A", 20), _section("B", 20), _section("C", 20)], UTILE, enchainer=True
    )

    assert len(feuilles) == 1
    assert feuilles[0].titres == ("A", "B", "C")
    assert pagination.plages(feuilles, premiere=2) == [("2", "A"), ("2", "B"), ("2", "C")]


def test_les_plages_lisent_les_feuilles_d_avant_l_enchainement() -> None:
    """Une feuille sans `titres` (construite à la main, ou par un document
    qui n'enchaîne pas) se lit par son titre, comme avant."""
    feuilles = [
        Feuille("A", "", False), Feuille("A", "", True), Feuille("B", "", False),
    ]

    assert pagination.plages(feuilles, premiere=5) == [("5-6", "A"), ("7", "B")]


def test_le_sommaire_annonce_ses_pages_en_francais() -> None:
    """« page 5-6 » se lisait comme une coquille dans un document remis."""
    assert pagination.annonce("5") == "page 5"
    assert pagination.annonce("5-6") == "pages 5 à 6"


# --- Les feuilles presque vides ---------------------------------------------


def test_l_amorce_ne_va_pas_chercher_une_coupure_lointaine() -> None:
    """Bilan de Maxime VERDIER : « Revenus, charges et crédits » ne
    s'enchaînait pas sous la fin du Patrimoine, faute de trois millimètres,
    parce que son amorce courait jusqu'à la coupure préférée posée sur son
    quatrième bloc (151 mm). La feuille restait au tiers. En mode enchaîné, la
    suite d'une section se coupe à n'importe quel bloc : l'amorce n'exige que
    le titre et le premier bloc, jamais un titre seul."""
    # A laisse 100 - 60 - 12 = 28. B : titre 10, 15, 30, puis une coupure
    # préférée devant 20. L'amorce (10 + 15) tient ; la suite part en suite.
    feuilles = pagination.repartir(
        [_section("A", 60), _section("B", 10, 15, 30, 20, coupure_a=3)],
        UTILE, enchainer=True,
    )

    assert feuilles[0].titres == ("A", "B")
    assert "B 1" in feuilles[0].html and "B 2" not in feuilles[0].html
    assert feuilles[1].titre == "B" and feuilles[1].suite is True


def test_la_derniere_section_ne_ferme_pas_seule_sa_feuille() -> None:
    """Les signatures seules sur une feuille au quart (bilans de YVART,
    TEXIER, BARBIER) : la fin de la section d'avant les rejoint, en suite,
    autant qu'il faut pour que les deux dernières feuilles soient le moins
    vides possible."""
    # A remplit sa feuille (100) ; B (30) ne s'y enchaîne pas.
    feuilles = pagination.repartir(
        [_section("A", 10, 40, 30, 20), _section("B", 30)], UTILE, enchainer=True
    )

    assert len(feuilles) == 2
    assert "A 2" in feuilles[0].html and "A 3" not in feuilles[0].html
    derniere = feuilles[1]
    assert derniere.titre == "A" and derniere.suite is True
    assert derniere.titres == ("A", "B")
    assert derniere.html.index("A 3") < derniere.html.index("class='enchainement'")
    assert derniere.html.index("class='enchainement'") < derniere.html.index("B 0")
    assert feuilles[0].hauteur_mm == 80
    assert derniere.hauteur_mm == 20 + pagination.ESPACE_ENCHAINEMENT_MM + 30
    assert pagination.plages(feuilles, premiere=2) == [("2-3", "A"), ("3", "B")]


def test_sur_une_feuille_partagee_seule_la_section_d_en_bas_rend_sa_fin() -> None:
    """La feuille d'avant porte deux sections (C s'est enchaînée sous A) :
    seule C rend son dernier bloc, A reste entière en tête de feuille, et
    l'espace qui les sépare reste en place."""
    # A (20), l'espace (12), C (65) : 97 sur 100. B (40) ne s'y enchaîne pas.
    feuilles = pagination.repartir(
        [_section("A", 20), _section("C", 10, 20, 20, 15), _section("B", 40)],
        UTILE, enchainer=True,
    )

    assert len(feuilles) == 2
    partagee, derniere = feuilles
    assert partagee.titres == ("A", "C")
    assert partagee.html.index("A 0") < partagee.html.index("class='enchainement'")
    assert partagee.html.index("class='enchainement'") < partagee.html.index("C 0")
    assert "C 2" in partagee.html and "C 3" not in partagee.html
    assert partagee.hauteur_mm == 20 + pagination.ESPACE_ENCHAINEMENT_MM + 50
    assert derniere.titre == "C" and derniere.suite is True
    assert derniere.titres == ("C", "B")
    assert derniere.html.index("C 3") < derniere.html.index("B 0")


def test_sur_une_feuille_partagee_le_titre_de_la_section_d_en_bas_ne_reste_pas_seul() -> None:
    # C ne porte que son titre et un bloc sous A : rien à rendre.
    feuilles = pagination.repartir(
        [_section("A", 20), _section("C", 10, 55), _section("B", 40)],
        UTILE, enchainer=True,
    )

    assert [f.titres for f in feuilles] == [("A", "C"), ("B",)]


def test_la_derniere_section_ne_laisse_jamais_un_titre_seul() -> None:
    # A : son titre et un seul bloc ; les déplacer laisserait le titre seul.
    feuilles = pagination.repartir(
        [_section("A", 10, 85), _section("B", 30)], UTILE, enchainer=True
    )

    assert [f.titres for f in feuilles] == [("A",), ("B",)]


def test_la_derniere_section_ne_prend_que_ce_qui_tient() -> None:
    # Le dernier bloc de A (70) et B (40) ne tiennent pas ensemble.
    feuilles = pagination.repartir(
        [_section("A", 10, 20, 70), _section("B", 40)], UTILE, enchainer=True
    )

    assert [f.titres for f in feuilles] == [("A",), ("B",)]


def test_une_derniere_feuille_deja_pleine_ne_bouge_pas() -> None:
    # B (90) remplit déjà sa feuille : rien à gagner à lui donner la fin de A.
    feuilles = pagination.repartir(
        [_section("A", 10, 40, 30, 15), _section("B", 90)], UTILE, enchainer=True
    )

    assert [f.titres for f in feuilles] == [("A",), ("B",)]


def test_sans_enchainement_la_derniere_section_garde_sa_feuille() -> None:
    feuilles = pagination.repartir(
        [_section("A", 10, 40, 30, 20), _section("B", 30)], UTILE
    )

    assert [f.titres for f in feuilles] == [("A",), ("B",)]
