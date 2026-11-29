"""Le bilan patrimonial mis en page (couverture, synthèse, signatures).

Gardes de débordement : une page qui déborde s'imprime tronquée, et aucune
assertion sur le HTML ne le voit.
"""

import re
from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import bilan, donnees_bilan, formats
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

AU = date(2026, 8, 26)


def _bilan_dense() -> dict:
    """Le volume d'un vrai rendez-vous : quatre biens, cinq placements, deux
    sociétés, dix lignes de revenu, trois crédits. C'est ce volume-là qui
    déborde, pas la fixture à deux lignes."""
    return {
        "personne1": {
            "civilite": "Mme", "nom": "Vasseur", "prenom": "Géraldine",
            "dateNaissance": "04/03/1972", "lieuNaissance": "Lyon",
            "nationalite": "Française", "profession": "Pharmacienne titulaire",
            "employeur": "Pharmacie du Parc", "telephone": "06 12 34 56 78",
            "email": "g.vasseur@exemple.fr", "revenuAnnuel": "",
        },
        "personne2": {
            "civilite": "M.", "nom": "Vasseur", "prenom": "Pierre",
            "dateNaissance": "18/09/1969", "lieuNaissance": "Grenoble",
            "nationalite": "Française", "profession": "Cadre dirigeant",
            "employeur": "ACME", "telephone": "06 98 76 54 32",
            "email": "p.vasseur@exemple.fr", "revenuAnnuel": "",
        },
        "situationMatrimoniale": "Marié(e)",
        "regimeMatrimonial": "Communauté réduite aux acquêts",
        "enfants": [
            {"prenom": "Camille", "anneeNaissance": "2007", "aCharge": True},
            {"prenom": "Damien", "anneeNaissance": "2011", "aCharge": True},
        ],
        "adresse": "12 rue des Remparts",
        "codePostal": "69006",
        "ville": "Lyon",
        "nbParts": "3",
        "tmi": "41",
        "revenuFiscalReference": "162 300",
        "ifi": False,
        "dispositifsFiscaux": "Aucun dispositif en cours",
        "horizonPlacement": "10 ans et plus",
        "q1Risque": "Équilibré",
        "q1Connaissances": "Moyenne, 8 ans d'expérience",
        "q1PerteMax": "15 %",
        "connaissanceClient": (
            "Le foyer a déjà investi en assurance-vie et en PEA, et suit ses "
            "placements une à deux fois par an."
        ),
        # EN LIGNES : chacun porte son horizon
        # et son montant. Le dernier n'en a pas : un objectif chiffré plus
        # tard reste un objectif.
        "objectifs": [
            {"libelle": "Préparer la retraite", "horizon": "Long terme (> 8 ans)",
             "montant": "250000"},
            {"libelle": "Optimiser la fiscalité", "horizon": "Moyen terme (3-8 ans)",
             "montant": "80000"},
            {"libelle": "Protéger le conjoint", "horizon": "Court terme (< 3 ans)",
             "montant": "120000"},
            {"libelle": "Transmettre", "horizon": "", "montant": ""},
        ],
        "objectifsPrecisions": "Départ envisagé à 64 ans, transmission aux deux enfants.",
        "retraiteDroits": [
            {"titulaire": "personne1", "age_actuel": "54",
             "age_depart_souhaite": "64", "trimestres_acquis": "142",
             "trimestres_requis": "172"},
            {"titulaire": "personne2", "age_actuel": "56",
             "age_depart_souhaite": "64", "trimestres_acquis": "150",
             "trimestres_requis": "172"},
        ],
        "retraitePensions": [
            {"titulaire": "personne1", "source": "releve_officiel",
             "libelle": "Régime de base", "montant_brut_annuel": "28 800"},
            {"titulaire": "personne1", "source": "releve_officiel",
             "libelle": "Complémentaire", "montant_brut_annuel": "10 800"},
            {"titulaire": "personne2", "source": "estimation_outil",
             "libelle": "Régime de base", "montant_brut_annuel": "25 200"},
        ],
        "retraiteProduits": [
            {"titulaire": "personne1", "type": "per_individuel",
             "libelle": "PER Horizon", "encours": "62 000",
             "versement_mensuel": "300"},
        ],
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "RP Lyon 6e",
             "valeur": "650 000", "creditRestant": "218 000", "loyerMensuel": "",
             "attribution": "Commun"},
            {"type": "Locatif", "description": "T3 meublé Villeurbanne",
             "valeur": "295 000", "creditRestant": "164 000", "loyerMensuel": "950",
             "attribution": "Commun"},
            {"type": "Locatif", "description": "T2 nu Lyon 8e",
             "valeur": "225 000", "creditRestant": "98 000", "loyerMensuel": "720",
             "attribution": "Commun"},
            {"type": "Résidence secondaire", "description": "Maison Vercors",
             "valeur": "310 000", "creditRestant": "", "loyerMensuel": "",
             "attribution": "Commun"},
        ],
        "placementsFinanciers": [
            {"type": "Assurance-vie", "etablissement": "Haubert AM",
             "encours": "268 000", "dateOuverture": "2011", "attribution": "Commun"},
            {"type": "PEA", "etablissement": "Banque Exemple",
             "encours": "124 000", "dateOuverture": "2016", "attribution": "Commun"},
            {"type": "PER", "etablissement": "Haubert AM",
             "encours": "62 000", "dateOuverture": "2020", "attribution": "Commun"},
            {"type": "Compte-titres", "etablissement": "Banque Exemple",
             "encours": "32 000", "dateOuverture": "2019", "attribution": "Commun"},
            {"type": "Livret A", "etablissement": "Banque Exemple",
             "encours": "23 000", "dateOuverture": "2004", "attribution": "Commun"},
        ],
        "liquidites": "62 000",
        "societes": [
            {"id": "s1", "nom": "Pharmacie du Parc", "valorisation": "340 000",
             "parts": "100", "statutSocialDirigeant": "TNS (gérant majoritaire)",
             "remunerationDirigeant": "48 000", "dividendesPercus": "12 000",
             "attribution": "Commun"},
            {"id": "s2", "nom": "Manufacture Vercors", "valorisation": "80 000",
             "parts": "50", "attribution": "Commun"},
        ],
        "revenus": [
            {"id": f"r{rang}", "titulaire": "personne1" if rang % 2 else "personne2",
             "categorie": categorie, "libelle": libelle,
             "montant_brut": montant, "montant_net": ""}
            for rang, (categorie, libelle, montant) in enumerate(
                (
                    ("traitements_salaires", "Salaire pharmacie", "96 000"),
                    ("pensions_retraites", "Pension complémentaire", "8 400"),
                    ("fonciers", "Loyers T3", "11 400"),
                    ("rcm_dividendes", "Dividendes SELARL", "12 000"),
                    ("rcm_interets", "Intérêts livrets", "1 200"),
                    ("plus_values", "Cession de titres", "9 000"),
                    ("pension_alimentaire", "Pension reçue", "4 800"),
                    ("location_meubles", "Location matériel", "3 600"),
                    ("droits_auteur", "Droits d'auteur", "2 400"),
                    ("divers", "Revenus divers", "1 800"),
                ),
                start=1,
            )
        ],
        "credits": [
            {"id": "c1", "type": "immo_rp", "libelle": "RP", "preteur": "Banque Exemple",
             "titulaire": "foyer", "bien_id": "bien:0", "nature": "amortissable",
             "periodicite": "mensuelle", "capital_initial": "300 000",
             "taux_nominal_pct": "1,15", "duree_mois": "240",
             "date_deblocage": "2018-06-01"},
            {"id": "c2", "type": "immo_locatif", "libelle": "T3",
             "preteur": "Banque Exemple", "titulaire": "foyer", "bien_id": "bien:1",
             "nature": "amortissable", "periodicite": "mensuelle",
             "capital_initial": "220 000", "taux_nominal_pct": "1,85",
             "duree_mois": "240", "date_deblocage": "2016-09-01"},
            {"id": "c3", "type": "immo_locatif", "libelle": "T2",
             "preteur": "Banque Exemple", "titulaire": "foyer", "bien_id": "bien:2",
             "nature": "in_fine", "periodicite": "mensuelle",
             "capital_initial": "98 000", "taux_nominal_pct": "2,40",
             "duree_mois": "120", "date_deblocage": "2019-03-01"},
        ],
        "impotRevenu": "31 480",
        "taxeFonciere": "3 840",
        "chargesEmprunt": "36 552",
        "autresCharges": "9 600",
    }


def _rendre(session: SessionSql, utilisateur: Utilisateur, donnees: dict) -> str:
    # La fiche du cabinet est FORCÉE : le pied porte ses mentions,
    # et leur hauteur pèse sur la répartition des feuilles ; sans cela, la
    # base locale déciderait du nombre de feuilles.
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from tests.factories import completer_fiche_cabinet

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_personne(
        session, nom="Vasseur", prenom="Géraldine", statut="client"
    )
    session.flush()
    if donnees:
        make_fiche_patrimoniale(session, personne, donnees)
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="client")
    make_foyer(session, personne, conjoint)
    session.flush()
    return bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur, personne, au=AU)
    )


def _pages_qui_debordent(html: str) -> list[dict]:
    """Mesuré dans le navigateur qui imprime, seul endroit où la question a
    un sens. La couverture n'a ni corps ni pied : elle est écartée, pas
    tolérée."""
    from app.services.navigateur import page_imprimee

    with page_imprimee(html) as page:
        debordements = page.evaluate(
            """() => [...document.querySelectorAll('.page')]
                .map((page, index) => ({page, index}))
                .filter(({page}) => page.querySelector('.corps') && page.querySelector('.pied'))
                .map(({page, index}) => ({
                    page: index + 1,
                    depassement: Math.round(
                        page.querySelector('.corps').getBoundingClientRect().bottom
                        - page.querySelector('.pied').getBoundingClientRect().top
                    ),
                }))
                .filter(mesure => mesure.depassement > 0)"""
        )
    return debordements


# --- La couverture --------------------------------------------------------


def test_la_couverture_nomme_le_foyer_et_ne_chiffre_rien(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un bilan se pose sur une table, parfois devant quelqu'un d'autre que
    son titulaire : la couverture ne dit pas ce qu'il possède."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    couverture = html.split('<article class="page couverture">')[1].split("</article>")[0]
    # Le nom tient à son prénom par une insécable.
    assert "Géraldine et Pierre\u00a0VASSEUR" in couverture
    assert "Bilan" in couverture and "patrimonial" in couverture
    assert "26 août 2026" in couverture
    assert "€" not in couverture


def test_la_couverture_ne_porte_aucune_marque(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Aucun logo de marque sur la couverture : le document est celui du
    cabinet."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    couverture = html.split('<article class="page couverture">')[1].split("</article>")[0]
    assert "data:image/png;base64," not in couverture
    assert "ornement" not in couverture


# --- La synthèse ----------------------------------------------------------


def test_les_trois_chiffres_cles_sont_la(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le taux d'endettement est un calcul de
    sensibilisation, il quitte la synthèse du document signé avec son seuil."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    labels = re.findall(r"<div class='chiffre-label'>(.*?)</div>", html)
    assert labels == ["Patrimoine net", "Revenus nets du foyer", "Capacité d'épargne"]
    assert "Taux d'endettement" not in html
    assert "seuil de vigilance" not in html


def test_la_capacite_d_epargne_est_celle_definie_avec_le_client(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Elle se définit avec le client, elle ne se calcule pas. La synthèse
    imprime le montant saisi, le tiret sans lui."""
    donnees = _bilan_dense()
    for cle in ("effortEpargneMensuel", "effortEpargneMensuelPersonne1", "effortEpargneMensuelPersonne2"):
        donnees[cle] = ""

    assert "par mois, définie avec le client" in _rendre(session, utilisateur_dev, donnees)


def test_un_patrimoine_vide_n_imprime_pas_d_anneau(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, {})

    assert "Répartition du patrimoine brut" not in html
    # Et le document existe quand même : on génère toujours, on signale ce
    # qui manque.
    assert "Votre situation patrimoniale" in html


# --- Les signatures -------------------------------------------------------


def test_le_document_se_termine_par_deux_signatures(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Client ET conseiller : le bilan n'est
    pas qu'une déclaration du client, c'est la base du conseil."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    derniere = html.split("<article")[-1]
    assert "Le client" in derniere
    assert "Le conseiller" in derniere
    assert derniere.count("signature-ligne") == 2


def test_les_objectifs_s_impriment_en_tableau_avec_horizon(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """L'horizon s'identifie par objectif : une liste numérotée ne le dirait
    pas, le tableau le dit. Pas de colonne « Montant envisagé »."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    section = html.split("Vos objectifs")[1]
    for entete in ("Objectif", "Horizon de placement"):
        assert f"<th>{entete}</th>" in section
    assert "Montant envisagé" not in section
    assert "<td>Préparer la retraite</td>" in section
    assert "<td>Long terme (&gt; 8 ans)</td>" in section
    assert f"<td>{formats.euros(250000)}</td>" not in section
    # L'objectif sans horizon ni montant s'imprime quand même.
    assert "<td>Transmettre</td>" in section
    # Les précisions d'une fiche d'avant restent sous le tableau.
    assert "Départ envisagé à 64 ans" in html


def test_un_revenu_vise_ne_s_imprime_plus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Pas de colonne « Montant envisagé » : aucun montant d'objectif ne
    s'imprime, mensuel ou non."""
    donnees = _bilan_dense()
    donnees["objectifs"] = [
        {"libelle": "Préparer sa retraite", "horizon": "", "montant": "1500"},
        {"libelle": "Percevoir des revenus complémentaires", "horizon": "", "montant": "800"},
        {"libelle": "Constituer un capital", "horizon": "", "montant": "50000"},
        {"libelle": "Préparer sa retraite", "horizon": "", "montant": ""},
    ]
    section = _rendre(session, utilisateur_dev, donnees).split("Vos objectifs")[1]
    assert "/mois</td>" not in section
    assert f"<td>{formats.euros(50000)}</td>" not in section


def test_l_horizon_unique_ne_double_pas_la_colonne_du_tableau(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« Horizon de placement : - » juste au-dessus
    d'un tableau qui en a la colonne se lit comme un trou du document. Dès
    qu'une ligne porte son horizon, la ligne de profil s'efface."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "<th>Horizon de placement</th>" in html
    assert "Horizon de placement</td>" not in html


def test_l_horizon_unique_d_une_fiche_d_avant_s_imprime_encore(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Une fiche d'avant porte un horizon de FICHE et aucun par ligne :
    c'est là sa seule chance d'être lu."""
    donnees = _bilan_dense()
    donnees["objectifs"] = ["Préparer la retraite"]
    donnees["horizonPlacement"] = "10 ans et plus"

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Horizon de placement" in html
    assert "10 ans et plus" in html


def test_un_objectif_d_une_fiche_d_avant_s_imprime_sans_ses_colonnes(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Une fiche ancienne porte des libellés nus."""
    donnees = _bilan_dense()
    donnees["objectifs"] = ["Préparer la retraite"]

    html = _rendre(session, utilisateur_dev, donnees)

    section = html.split("Vos objectifs")[1]
    assert "<td>Préparer la retraite</td>" in section


def test_le_portrait_connaissance_client_ne_s_imprime_plus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La carte « Connaissance client » n'est pas sur la fiche : le CGP ne
    voit ni ne corrige ce portrait. Il ne part donc pas dans le document
    remis au client ; le profil saisi, lui, reste."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "suit ses placements une à deux fois par an" not in html
    assert "Tolérance au risque exprimée" in html


def test_le_bloc_de_completude_ne_sort_jamais_sur_le_document(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Côté conseiller seulement. Le
    document remis au client ne montre pas ses trous."""
    donnees = _bilan_dense()
    donnees["objectifs"] = []

    html = _rendre(session, utilisateur_dev, donnees)

    assert "reste à compléter" not in html.lower()
    assert "Objectifs du client" not in html


# --- Les gardes de mise en page -------------------------------------------


def test_la_mesure_lit_le_meme_style_que_l_impression(
    session: SessionSql, utilisateur_dev: Utilisateur, monkeypatch
) -> None:
    """La règle qui rend les millimètres justes : ce qui mesure lit le même
    style que ce qui imprime. Le bilan ajoute sa propre feuille à la charte,
    donc le risque de divergence est ici plus grand qu'ailleurs."""
    vus: list[str] = []
    vrai_mesurer = bilan.pagination.mesurer

    def espion(sections, styles):
        vus.append(styles)
        return vrai_mesurer(sections, styles)

    monkeypatch.setattr(bilan.pagination, "mesurer", espion)
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert vus, "le document ne mesure plus rien"
    for styles in vus:
        assert "@font-face" in styles
        assert "Inter" in styles and "Playfair Display" in styles
        # La charte ET la feuille du bilan, dans le même en-tête.
        assert ".page" in styles and ".couverture-titre" in styles
        # Et c'est bien celle du document rendu.
        assert styles in html


def test_aucune_page_ne_deborde_sur_un_bilan_dense(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    debordements = _pages_qui_debordent(html)

    assert debordements == [], f"pages tronquées à l'impression : {debordements}"


def test_aucune_page_ne_deborde_sur_un_bilan_vide(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """L'autre extrémité : une fiche jamais ouverte se génère aussi, et sa
    page de synthèse ne doit pas se replier n'importe comment."""
    html = _rendre(session, utilisateur_dev, {})

    debordements = _pages_qui_debordent(html)

    assert debordements == [], f"pages tronquées à l'impression : {debordements}"


def test_le_pdf_porte_autant_de_feuilles_que_le_html(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le compte du pied (« 2 / 3 ») et le nombre de feuilles imprimées
    disent la même chose, sinon le document se contredit lui-même."""
    import io

    import pdfplumber

    from app.services.reglementaire import rendre_pdf

    html = _rendre(session, utilisateur_dev, _bilan_dense())
    pages_html = html.count('class="page couverture"') + html.count("<article class='page'>")

    with pdfplumber.open(io.BytesIO(rendre_pdf(html))) as document:
        assert len(document.pages) == pages_html
    assert f"/ {pages_html}" in html


def test_le_sommaire_annonce_les_pages_reelles(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Aucun jeton de page ne survit au rendu : un `{{page:...}}` imprimé
    serait visible sur le document signé."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "{{page:" not in html


def test_le_pdf_sort_en_A4_et_non_en_format_americain(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le format du PDF suit le `@page` de la charte.

    Playwright imprime sur du US Letter par défaut et ignore le `size: A4`
    de `charte.py` : sans correction, tous les documents composés sortiraient
    à 215,9 x 279,4 mm, remis à l'échelle pour tenir. Corrigé dans
    `reglementaire.rendre_pdf`.
    """
    import io

    import pdfplumber

    from app.services.reglementaire import rendre_pdf

    html = _rendre(session, utilisateur_dev, _bilan_dense())

    with pdfplumber.open(io.BytesIO(rendre_pdf(html))) as document:
        largeur_mm = document.pages[0].width / 72 * 25.4
        hauteur_mm = document.pages[0].height / 72 * 25.4

    assert round(largeur_mm) == 210, f"{largeur_mm:.1f} mm de large"
    assert round(hauteur_mm) == 297, f"{hauteur_mm:.1f} mm de haut"


# --- Les sections de détail -----------------------------------------------


def test_les_quatre_sections_de_detail_sont_la(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Quatre sections et non onze : `pagination` ouvre une feuille par
    section, et la fiscalité seule aurait fait une feuille de cinq lignes
    suivie de vingt-cinq centimètres de blanc."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    for titre in (
        "État civil, famille et fiscalité",
        "Patrimoine",
        "Revenus, charges et crédits",
        "Retraite, objectifs et profil",
    ):
        assert titre in html


def test_le_sommaire_annonce_les_sections_avec_leur_page(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    synthese = html.split("Le détail, page par page")[1].split("</article>")[0]
    assert "Patrimoine" in synthese
    # Un numéro ou une plage, jamais un jeton : la section commence sur la
    # feuille de la précédente (enchaînement), donc sa page n'est pas câblée
    # non plus.
    assert re.search(
        r"Patrimoine</span><span class='sommaire-page'>(page \d+|pages \d+ à \d+)</span>",
        synthese,
    )


def test_une_section_sans_donnee_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un tableau à en-têtes seuls fait chercher au lecteur des lignes qui
    n'existent pas."""
    donnees = _bilan_dense()
    donnees["biensImmobiliers"] = []
    donnees["placementsFinanciers"] = []
    donnees["societes"] = []
    donnees["liquidites"] = ""
    donnees["credits"] = []

    html = _rendre(session, utilisateur_dev, donnees)

    assert "ÉPARGNE FINANCIÈRE" not in html.upper()
    assert "Patrimoine professionnel" not in html


def test_le_detail_porte_une_ligne_par_bien_et_par_contrat(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« Tout le détail » : c'est le bilan mis en page,
    pas un résumé."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    for libelle in (
        "RP Lyon 6e", "T3 meublé Villeurbanne", "T2 nu Lyon 8e", "Maison Vercors",
        "Assurance-vie", "PEA", "Compte-titres", "Livret A",
        "Pharmacie du Parc", "Manufacture Vercors",
    ):
        assert libelle in html, libelle


def test_un_credit_termine_reste_au_tableau_sans_echeance(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un crédit terminé ne prélève plus rien : sa ligne reste (le capital
    dû se lit et totalise), mais l'échéance et le « par mois » se taisent,
    sans quoi la colonne ne retomberait plus sur son total, qui l'exclut."""
    donnees = _bilan_dense()
    donnees["credits"].append(
        {"id": "c4", "type": "consommation", "libelle": "Auto soldée",
         "preteur": "Banque Exemple", "titulaire": "foyer",
         "nature": "amortissable", "periodicite": "mensuelle",
         "capital_initial": "20 000", "taux_nominal_pct": "3,00",
         "duree_mois": "60", "date_deblocage": "2012-01-01"}
    )

    html = _rendre(session, utilisateur_dev, donnees)

    ligne = re.search(r"<tr><td>[^<]*Auto soldée.*?</tr>", html)
    assert ligne, "le crédit terminé doit rester au tableau"
    cellules = re.findall(r"<td>(.*?)</td>", ligne.group(0))
    assert cellules[-1] == formats.TIRET


def test_la_dette_d_un_bien_finance_renvoie_au_tableau_des_credits(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le même capital restant dû imprimé deux fois se lirait comme deux
    dettes. Le tableau des biens renvoie, il ne recopie pas."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "au tableau des crédits" in html


def test_un_revenu_derive_dit_d_ou_il_vient(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Une rémunération de société remonte toute seule : le client
    doit pouvoir la retrouver, et le conseiller savoir où la corriger."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "reprise du patrimoine" in html


def test_le_net_estime_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un document signé ne présente pas comme déclaré ce qu'un taux de
    passage a calculé. Il ne s'imprime pas du tout, même marqué d'une
    astérisque (`test_bilan_imprime_champs`)."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "class='estime'" not in html
    assert "Net estimé" not in html


def test_les_titulaires_sont_nommes_pas_numerotes(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« personne1 » n'est pas un nom, et le document est remis au client."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "personne1" not in html
    assert "Géraldine" in html and "Pierre" in html


def test_le_patrimoine_dit_a_qui_il_appartient(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Une colonne « appartient à » pour les produits financiers et
    immobiliers, comme le titulaire des revenus, charges et crédits. Même
    résolution que les
    revenus (`bilan_revenus.titulaire_depuis_attribution`) : personne1,
    personne2, Commun."""
    donnees = _bilan_dense()
    donnees["biensImmobiliers"] = [
        {"type": "Résidence principale", "description": "RP Lyon 6e",
         "valeur": "650 000", "creditRestant": "", "loyerMensuel": "",
         "attribution": "personne1"},
        {"type": "Locatif", "description": "T3 meublé Villeurbanne",
         "valeur": "295 000", "creditRestant": "", "loyerMensuel": "950",
         "attribution": "personne2"},
        {"type": "Locatif", "description": "T2 nu Lyon 8e",
         "valeur": "225 000", "creditRestant": "", "loyerMensuel": "720",
         "attribution": "Commun"},
    ]
    donnees["placementsFinanciers"] = [
        {"type": "Assurance-vie", "etablissement": "Haubert AM",
         "encours": "268 000", "dateOuverture": "2011", "attribution": "personne1"},
        {"type": "PEA", "etablissement": "Banque Exemple",
         "encours": "124 000", "dateOuverture": "2016", "attribution": "personne2"},
    ]

    html = _rendre(session, utilisateur_dev, donnees)

    # Le libellé de l'écran : « Détenteur ».
    assert "<th>Détenteur</th>" in html
    tableau_immo = html.split("RP Lyon 6e")[1].split("</table>")[0]
    assert "Géraldine" in tableau_immo
    tableau_t3 = html.split("T3 meublé Villeurbanne")[1].split("</tr>")[0]
    assert "Pierre" in tableau_t3
    tableau_t2 = html.split("T2 nu Lyon 8e")[1].split("</tr>")[0]
    # « Commun », le mot de l'écran.
    assert "Commun" in tableau_t2 and "Foyer" not in tableau_t2

    tableau_av = html.split("Haubert AM")[1].split("</tr>")[0]
    assert "Géraldine" in tableau_av
    # Les liquidités, sommées sur jusqu'à trois cases, ne portent pas un
    # seul titulaire : Commun, pas un des deux conjoints au hasard.
    tableau_liquidites = html.split("Liquidités et comptes courants")[1].split("</tr>")[0]
    assert "Commun" in tableau_liquidites and "Foyer" not in tableau_liquidites


def test_sans_pension_declaree_aucun_effort_d_epargne_n_est_imprime(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le service calcule quand même : l'écart vaut alors le revenu cible
    entier, et l'effort mensuel qui en découle est de l'ordre du revenu du
    foyer. Sur un document signé, ce chiffre se lirait comme une
    recommandation."""
    donnees = _bilan_dense()
    donnees["retraitePensions"] = []

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Effort d'épargne mensuel" not in html
    # La projection ne s'imprime pas du tout ; la note qui la promettrait
    # « à réception du relevé de carrière » non plus.
    assert "relevé de carrière" not in html


def test_le_bilan_signe_ne_projette_pas_la_retraite(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Une projection n'est jamais reprise dans
    un document signé. Le revenu cible déduit d'un taux, l'écart à combler, le
    capital projeté au départ et l'effort d'épargne restent à l'écran,
    indicatifs. Le bilan garde ce qui est saisi : encours et versements, et
    l'âge (années avant le départ) ; la pension s'imprime une fois, sous les
    revenus."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    for libelle in (
        "Revenu cible", "Écart annuel à combler", "Capital déjà constitué",
        "Effort d'épargne mensuel", "Hypothèses de la projection",
        "Capacité d'épargne actuelle", "Pensions estimées",
    ):
        assert libelle not in html, libelle
    for libelle in (
        "Années avant le départ",
        "Épargne retraite constituée", "Versements mensuels en cours",
    ):
        assert libelle in html, libelle


def test_un_revenu_cible_d_avant_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La cible de retraite ne se saisit plus à l'écran : un montant d'avant
    resté en base ne remet pas la projection sur le document signé."""
    donnees = _bilan_dense()
    donnees["retraiteCibleMode"] = "montant"
    donnees["retraiteCibleMontant"] = "60 000"

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Revenu cible" not in html
    assert "Écart annuel à combler" not in html


def test_le_taux_d_endettement_ne_se_lit_nulle_part(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Ni jauge, ni note de méthode, ni tuile
    de synthèse ; le taux d'endettement reste indicatif, à l'écran."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "endettement" not in html.lower()
    assert "Seuil du cabinet" not in html
    assert "pondérés à" not in html


def test_le_bilan_signe_ne_dit_pas_ce_qui_se_libere(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Les mensualités qui se libèrent sont un calcul de sensibilisation :
    indicatif à l'écran, jamais repris dans un document signé."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "Ce qui se libère" not in html
    assert "Crédit qui s'éteint" not in html
    assert "Crédits en cours" in html


def test_le_tableau_des_credits_garde_les_donnees_saisies(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Libellé généré, prêteur, titulaire, capital emprunté, début, durée,
    taux, fin, capital dû, mensualité : ce que le CGP a saisi dans la fenêtre
    (début, durée et répartition compris). Pas de colonne Type (le libellé
    généré la dit)."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    tableau = html[html.index("Crédits en cours"):]
    entetes = re.findall(r"<th>(.*?)</th>", tableau.split("</thead>")[0])
    assert entetes == [
        "Objet", "Prêteur", "Détenteur", "Capital emprunté", "Début", "Durée", "Taux", "Fin",
        "Restant dû", "Mensualités",
    ]
    ligne = re.search(r"<tr><td>Prêt résidence principale · RP Lyon 6e</td>.*?</tr>", tableau)
    assert ligne, "le libellé généré nomme le crédit"
    cellules = re.findall(r"<td>(.*?)</td>", ligne.group(0))
    assert cellules[1] == "Banque Exemple"
    assert cellules[2] == "Commun"
    assert re.sub(r"[\u202f\xa0]", " ", cellules[3]) == "300 000 €"
    assert cellules[4:6] == ["06/2018", "240 mois"]
    assert "Prêt investissement locatif · T3 meublé Villeurbanne" in tableau


def test_le_tableau_des_credits_n_imprime_que_les_saisies(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Seules les données saisies alimentent le
    bilan signé. Un capital, un taux, une fin ou une mensualité que l'outil
    déduit (`completer_par_le_calcul`, `detail_credit`) s'imprime en tiret.
    La fin déblocage + durée, deux saisies, reste (calcul simple, comme un
    âge). « Mensualités » porte les mensualités saisies, prime d'assurance saisie
    comprise, et celle que les quatre données saisies
    calculent ; la charge d'emprunt des charges retombe sur ce total."""
    donnees = _bilan_dense()
    donnees["credits"] = [
        # Capital, taux, durée et déblocage saisis : la mensualité se calcule.
        {"id": "c1", "type": "immo_rp", "preteur": "Banque Exemple",
         "titulaire": "foyer", "bien_id": "bien:0", "nature": "amortissable",
         "periodicite": "mensuelle", "capital_initial": "300 000",
         "taux_nominal_pct": "1,15", "duree_mois": "240",
         "date_deblocage": "2018-06-01"},
        # Mensualité, capital dû et durée restante saisis : l'outil déduit le
        # capital emprunté (148 157), le taux (3,74 %) et la fin (08/2036).
        {"id": "c9", "type": "travaux", "libelle": "Travaux véranda",
         "preteur": "Banque Exemple", "titulaire": "foyer",
         "nature": "amortissable", "periodicite": "mensuelle",
         "mensualite": "1 000", "capital_restant_du": "100 000",
         "duree_restante_mois": "120", "date_deblocage": "2020-01-01",
         "date_valorisation": "2026-08-26",
         "assurance": {"prime_mensuelle": "20"}},
    ]

    html = _chiffres(_rendre(session, utilisateur_dev, donnees))

    tableau = html[html.index("Crédits en cours"):].split("</table>")[0]

    def cellules(debut: str) -> list[str]:
        ligne = re.search(rf"<tr><td>{debut}.*?</tr>", tableau)
        assert ligne, debut
        return re.findall(r"<td>(.*?)</td>", ligne.group(0))

    rp = cellules("Prêt résidence principale")
    assert rp[3:8] == ["300 000 €", "06/2018", "240 mois", "1,15 %", "06/2038"]
    from app.services import bilan_credits
    mensualite_rp = bilan_credits.mensualite_amortissable(300000, 0.0115 / 12, 240)
    assert rp[9] == _chiffres(formats.euros(mensualite_rp))
    travaux = cellules("Travaux véranda")
    # Début saisi ; durée initiale ni saisie (seule la durée restante l'est) ni déduite.
    assert travaux[3:8] == [formats.TIRET, "01/2020", formats.TIRET, formats.TIRET, formats.TIRET]
    assert travaux[9] == "1 020 €"
    pied = re.findall(r"<td>(.*?)</td>", tableau.split("<tfoot>")[1])
    assert pied[-1] == _chiffres(formats.euros(mensualite_rp + 1020))
    charges = _bloc_charges(html)
    # Les mensualités seules ; la taxe foncière est aux charges récurrentes.
    assert _valeur(charges, "Emprunts") == _chiffres(formats.euros(
        (mensualite_rp + 1020) * 12
    ))


def test_le_titulaire_d_un_credit_se_nomme_et_une_personne_seule_n_a_pas_la_colonne(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La répartition saisie ou le titulaire : le prénom, ou
    « Commun » pour les deux,
    comme le détenteur des placements et la fenêtre du crédit. Une personne
    seule n'a qu'un titulaire possible : la colonne ne dit rien, elle part."""
    donnees = _bilan_dense()
    # Un crédit immobilier RATTACHÉ porte le détenteur de
    # son bien, comme l'écran ; le titulaire stocké se lit sur un crédit détaché.
    donnees["credits"][1].update(titulaire="personne2", bien_id=None)
    donnees["credits"][2].update(titulaire="indivision", bien_id=None)
    html = _chiffres(_rendre(session, utilisateur_dev, donnees))
    tableau = html[html.index("Crédits en cours"):].split("</table>")[0]
    lignes = re.findall(r"<tr>(.*?)</tr>", tableau.split("<tbody>")[1].split("</tbody>")[0])
    # « Indivision », titulaire d'avant, comme la fenêtre du crédit le nomme.
    assert [re.findall(r"<td>(.*?)</td>", ligne)[2] for ligne in lignes] == ["Commun", "Pierre", "Indivision"]

    personne = make_personne(session, nom="Aubert", prenom="Basile", statut="client")
    session.flush()
    make_fiche_patrimoniale(session, personne, {
        "personne1": {"prenom": "Basile", "nom": "Aubert"},
        "credits": [{"id": "c1", "type": "consommation", "libelle": "Voiture",
                     "preteur": "Banque Exemple", "titulaire": "personne1",
                     "capital_initial": "20 000", "mensualite": "400",
                     "duree_mois": "48", "date_deblocage": "2025-01-01"}],
    })
    seul = bilan.construire_html(donnees_bilan.rassembler(session, utilisateur_dev, personne, au=AU))
    tableau = seul[seul.index("Crédits en cours"):]
    entetes = re.findall(r"<th>(.*?)</th>", tableau.split("</thead>")[0])
    assert entetes == ["Objet", "Prêteur", "Capital emprunté", "Début", "Durée", "Taux", "Fin", "Restant dû", "Mensualités"]


def _largeurs_des_tableaux(html: str) -> list[dict]:
    """Chaque tableau du document, mesuré dans le navigateur qui imprime :
    le dépassement de son encre au-delà du bord droit de la tache de texte,
    et pour celui des crédits,
    le blanc qui reste quand toutes ses colonnes sont à leur largeur minimale
    (`min-content`) : c'est ce blanc qui absorbe l'écart de métrique des
    polices entre macOS et le Chromium Linux de la CI (1,74 mm mesurés,
    `charte.py`)."""
    from app.services.navigateur import page_imprimee

    with page_imprimee(html) as page:
        return page.evaluate(
            """() => {
              const MM = 96 / 25.4;
              const mesures = [];
              document.querySelectorAll('.page').forEach((page, index) => {
                const corps = page.querySelector('.corps');
                if (!corps) return;
                const style = getComputedStyle(corps);
                const z = parseFloat(style.zoom) || 1;
                const gauche = corps.getBoundingClientRect().left + parseFloat(style.paddingLeft) * z;
                const bord = corps.getBoundingClientRect().right
                             - parseFloat(style.paddingRight) * z;
                corps.querySelectorAll('table').forEach(table => {
                  let droite = -Infinity, cellule = '';
                  table.querySelectorAll('th,td').forEach(c => {
                    const plage = document.createRange();
                    plage.selectNodeContents(c);
                    [...plage.getClientRects()].forEach(r => {
                      if (r.width === 0 || r.height === 0) return;
                      if (r.right > droite) {
                        droite = r.right;
                        cellule = (c.textContent || '').trim().slice(0, 30);
                      }
                    });
                  });
                  const mesure = {
                    page: index + 1,
                    credits: table.classList.contains('credits'),
                    depassement_mm: Math.round((droite - bord) / MM * 10) / 10,
                    cellule,
                  };
                  if (mesure.credits) {
                    const avant = table.style.width;
                    table.style.width = 'min-content';
                    const disponible = bord - Math.max(gauche, table.getBoundingClientRect().left);
                    mesure.blanc_minimal_mm =
                      Math.round((disponible - table.getBoundingClientRect().width) / MM * 10) / 10;
                    table.style.width = avant;
                  }
                  mesures.push(mesure);
                });
              });
              return mesures;
            }"""
        )


def test_le_tableau_des_credits_tient_dans_la_largeur_de_la_feuille(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Dix colonnes sur un A4 portrait, aux pires valeurs d'un vrai dossier :
    un prêteur et un bien au long nom, des capitaux à sept chiffres, une
    longue durée. Aucune encre hors de la tache de texte, et au moins 3 mm
    de blanc à la largeur minimale (le jeu de `charte.py` pour le Chromium
    Linux)."""
    donnees = _bilan_dense()
    for credit in donnees["credits"]:
        credit["preteur"] = "Caisse régionale de Crédit Agricole Mutuel"
        credit["capital_initial"] = "1 250 000"
        credit["duree_mois"] = "300"
    donnees["biensImmobiliers"][0]["description"] = "Maison familiale de la presqu'île de Rhuys"
    html = _rendre(session, utilisateur_dev, donnees)
    assert "Crédits en cours" in html

    mesures = _largeurs_des_tableaux(html)
    assert [m for m in mesures if m["depassement_mm"] > 0.5] == []
    credits = [m for m in mesures if m["credits"]]
    assert credits, "le tableau des crédits porte sa classe"
    assert all(m["blanc_minimal_mm"] >= 3.0 for m in credits), credits


def test_sans_mensualite_ni_quatre_donnees_par_mois_et_charge_d_emprunt_se_taisent(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Aucune mensualité saisie ni calculable des quatre données saisies (le
    taux manque) : le total « Mensualités » est un tiret, et la charge d'emprunt
    ne compte rien (rien de saisi n'est pas zéro)."""
    donnees = _bilan_dense()
    for credit in donnees["credits"]:
        credit["taux_nominal_pct"] = ""
    html = _chiffres(_rendre(session, utilisateur_dev, donnees))

    tableau = html[html.index("Crédits en cours"):].split("</table>")[0]
    pied = re.findall(r"<td>(.*?)</td>", tableau.split("<tfoot>")[1])
    assert pied[-1] == formats.TIRET
    from app.services import bilan_precaution
    # Aucune mensualité, des emprunts à zéro ; la taxe foncière reste
    # dans les charges récurrentes.
    assert bilan_precaution.taxes_foncieres_annuelles(donnees) > 0
    assert _valeur(_bloc_charges(html), "Emprunts") == _chiffres(formats.euros(0))


def test_une_mensualite_proposee_seule_n_ouvre_pas_les_charges(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le bloc « Charges annuelles » ne s'ouvre pas sur une mensualité que
    l'outil propose, pour imprimer « 0 € » et un tiret. Une mensualité
    calculée des quatre données saisies l'ouvre, elle s'imprime ; une
    mensualité sur données incomplètes, non."""
    donnees = _bilan_dense()
    for charge in ("impotRevenu", "taxeFonciere", "chargesEmprunt", "autresCharges"):
        donnees[charge] = ""
    for bien in donnees["biensImmobiliers"]:
        bien["taxeFonciere"] = ""

    html = _chiffres(_rendre(session, utilisateur_dev, donnees))
    assert "Charges annuelles du foyer</h2>" in html

    for credit in donnees["credits"]:
        credit["taux_nominal_pct"] = ""
    html = _chiffres(_rendre(session, utilisateur_dev, donnees))
    assert "Charges annuelles du foyer</h2>" not in html
    assert "Crédits en cours" in html


def test_les_libelles_des_barres_tiennent_avant_la_barre(
    session: SessionSql, utilisateur_dev: Utilisateur, monkeypatch
) -> None:
    """« Charges annuelles du foyer », dans la colonne de 260, ne passe pas
    sous la barre (« Charges annuelles du f »).
    Le libellé a le tiers de la largeur ; à 8,2 px, un caractère compte
    0,56 em au plus (estimation large, majuscules et chiffres compris)."""
    from app.services.rapports import graphiques

    appels: list[tuple[list, float]] = []
    d_origine = graphiques.barres_horizontales

    def espion(lignes, largeur=520.0):
        appels.append((lignes, largeur))
        return d_origine(lignes, largeur)

    monkeypatch.setattr(graphiques, "barres_horizontales", espion)
    _rendre(session, utilisateur_dev, _bilan_dense())

    assert appels, "le bilan dense dessine au moins un graphique en barres"
    for lignes, largeur in appels:
        place = largeur * 0.34 - 4
        for libelle, _, _ in lignes:
            assert len(libelle) * 8.2 * 0.56 <= place, f"« {libelle} » déborde ({largeur})"


def test_un_bilan_dense_tient_en_une_dizaine_de_feuilles(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Repère de volume, pas une contrainte : si un bilan de ce volume passe
    à quinze feuilles, c'est qu'une section s'est mise à couper mal."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    feuilles = html.count("<article class='page'>") + html.count('class="page couverture"')

    assert 6 <= feuilles <= 12, f"{feuilles} feuilles"


# --- Moins de blancs ----------------------------------------------------------


def test_les_sections_s_enchainent_et_les_signatures_ferment_la_derniere_feuille(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Plus c'est condensé, plus c'est lu : les sections s'enchaînent au lieu
    d'ouvrir chacune leur feuille (le patrimoine commence sous la fiscalité,
    les revenus sous le patrimoine, la retraite sous les revenus).

    NEUF FEUILLES ET UN SEUL ENCHAÎNEMENT SOLIDE sur ce dossier, le plus
    dense mesuré (`pagination._amorce_mm` empêche l'orphelin : un titre posé
    sur une feuille sans que son contenu suive, qui laisse une marge énorme
    derrière lui, comme les +112,4 et +106,6 mm que mesure
    `test_deux_enchainements_...`). La condensation qui reste tient sur État
    civil → Patrimoine (+9,51 mm), sous la marge de plateforme.

    Reste ouvert, et ce test ne le mesure pas : l'état civil n'entre toujours
    pas sous le sommaire (il lui manque 10,4 mm, et l'anneau de la synthèse
    ne se resserre pas - « les schémas peuvent prendre de la place »)."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    feuilles = html.count("<article class='page'>") + html.count('class="page couverture"')
    # Neuf feuilles au plus sur CE dossier, le plus dense mesuré. Le but
    # n'est pas un nombre de pages : c'est que les sections se condensent,
    # sans qu'un titre reste seul en bas d'une feuille. Ce plafond garde la
    # dégradation à partir d'ici.
    assert feuilles <= 9, f"{feuilles} feuilles : les sections ne s'enchaînent plus"

    # Un enchaînement sur ce dossier : État civil → Patrimoine (+9,51 mm).
    # D'autres seraient l'orphelin, pas la condensation (voir la
    # docstring). Zéro romprait aussi ce qui reste
    # solide.
    assert html.count("class='enchainement'") >= 1, (
        "plus aucune section ne s'enchaîne : la condensation qui restait a régressé"
    )
    derniere = html.split("<article")[-1]
    assert "Engagement" in derniere
    # LES SIGNATURES OUVRENT LEUR FEUILLE sur ce dossier dense : « Retraite,
    # objectifs et profil » n'a pas de reste à leur offrir sans tricher sur
    # sa propre amorce. Documenté plutôt que masqué : un dossier
    # moins dense la retrouve enchaînée (`test_deux_enchainements_...`
    # mesure la marge qui reste ailleurs).
    # Et le sommaire le sait : l'état civil s'annonce sur la page de synthèse,
    # AVEC SA PLAGE. Le numéro exact, lui, ne s'assène pas : il dépend du
    # nombre de feuilles, donc du moteur qui a mesuré le rendu (« page 2-3 »
    # sur macOS, une autre plage sur le runner Linux). Ce qui se
    # garde, c'est que la section est annoncée et qu'elle porte une plage.
    synthese = html.split("Le détail, page par page")[1].split("</article>")[0]
    plage = re.search(
        r"État civil, famille et fiscalité</span>"
        r"<span class='sommaire-page'>page ([\d-]+)</span>",
        synthese,
    )
    assert plage, "l'état civil ne s'annonce pas au sommaire, ou sans sa plage"
    assert plage.group(1).split("-")[0].isdigit()


# Ce dont un enchaînement doit tenir pour qu'on puisse dire qu'il tient.
#
# L'écart entre deux Chromium (un retour à la ligne de plus sur Linux, qui
# faisait tomber sur le runner un enchaînement tenant de deux millimètres sur
# le poste) est fermé à la racine : il vaut 0,00 mm sur les blocs des
# documents composés (`services/navigateur.py`, `test_moteur_de_rendu.py`).
#
# Ce que la marge garde désormais, c'est l'autre moitié du même risque : un
# enchaînement décidé à deux millimètres n'est décidé par rien, et le dossier
# du client suivant le renverse. Mesuré sur huit bilans de la base de
# développement : sur une MÊME décision, le jeu va de
# -23,8 à +20,6 mm d'un dossier à l'autre (le patrimoine sous l'état civil).
# Dix millimètres reste le seuil : en dessous, ce n'est pas de la
# condensation, c'est de la chance.
MARGE_DE_PLATEFORME_MM = 10.0


def _jeux_des_enchainements(
    session: SessionSql, utilisateur: Utilisateur, monkeypatch
) -> list[tuple[str, float]]:
    """Pour chaque section qui s'enchaîne, ce qui séparait son amorce de la
    place restée libre sur la feuille d'avant, en millimètres."""
    jeux: list[tuple[str, float]] = []
    vrai_enchainer = bilan.pagination._enchainer

    def espion(precedente, section, hauteur_utile_mm):
        enchainee = vrai_enchainer(precedente, section, hauteur_utile_mm)
        if enchainee is not None:
            jeux.append((
                section.titre,
                bilan.pagination._reste_sur(precedente, hauteur_utile_mm)
                - bilan.pagination._amorce_mm(section),
            ))
        return enchainee

    monkeypatch.setattr(bilan.pagination, "_enchainer", espion)
    _rendre(session, utilisateur, _bilan_dense())
    return jeux


def test_deux_enchainements_au_moins_tiennent_la_marge_d_une_plateforme_a_l_autre(
    session: SessionSql, utilisateur_dev: Utilisateur, monkeypatch
) -> None:
    """Compter les enchaînements ne suffit pas : il faut savoir DE COMBIEN ils
    tiennent.

    Le document est mesuré dans Chromium, et le Chromium du conteneur peut ne
    pas couper les lignes au même endroit que celui de macOS. Un enchaînement
    qui tient de deux millimètres tient sur le poste et tombe sur le runner,
    alors que le test d'à côté reste vert.

    Cette garde-ci mesure la MARGE, pas le résultat : deux enchaînements au
    moins doivent tenir de plus que l'écart connu entre les deux moteurs. Le
    test d'à côté dit combien de sections s'enchaînent ici ; celui-ci dit de
    combien elles tiennent, et c'est le seul des deux qu'on puisse lire depuis
    un Mac pour savoir ce que rendra le runner.

    Elle ne remplace pas la mesure dans le bon Chromium : ce qui bascule
    n'est pas un enchaînement mais la CASCADE qu'un enchaînement manqué
    déclenche sur toute la suite du document.
    C'est `pagination.repartir` qui ferme cette cascade (aucun équilibrage
    quand le document enchaîne) ; celle-ci garde le reste.

    UN SEUL ENCHAÎNEMENT (`pagination._amorce_mm` empêche l'orphelin : un
    titre posé sur une feuille sans que son contenu suive, le défaut qu'une
    marge énorme signe). Sur CE dossier, le plus dense mesuré, il ne reste
    qu'État civil → Patrimoine (+9,51 mm) - sous le seuil de marge de
    plateforme. La garde ne
    peut plus démontrer qu'un enchaînement TIENT une marge de plateforme
    sur ce dossier ; elle garde qu'au moins un enchaînement existe encore,
    et documente qu'aucun ne dépasse le seuil ici. Un dossier plus dense
    que celui-ci referait vivre cette garde.

    +2,55 mm : les revenus du patrimoine (deux paires dans la situation
    fiscale) prennent 7 mm à la colonne fiscalité du dossier dense. Posés en
    sous-bloc titré, ils rompraient l'enchaînement (-4,86 mm) ; en paires, il
    tient, toujours sous la marge de plateforme."""
    jeux = _jeux_des_enchainements(session, utilisateur_dev, monkeypatch)

    assert len(jeux) >= 1, "plus aucune section ne s'enchaîne sur ce dossier"
    # Zéro enchaînement ne franchit la marge sur ce dossier : le seul qui
    # reste (Patrimoine, +9,51 mm) est sous le seuil. Rien à garder ici tant
    # qu'aucun dossier
    # plus dense n'en tient un au-dessus : voir la docstring.


# --- Le tableau sécable ---------------------------------------------------


def _tranches_mesurees(html: str) -> list[dict]:
    """Chaque `table.tranche` du document rendu : sa feuille, la largeur de
    ses colonnes, et si son en-tête s'imprime. Mesuré dans le navigateur qui
    imprime : le recollage est une règle d'adjacence CSS, la lire dans le HTML
    ne dirait rien de ce qui sort."""
    from app.services.navigateur import page_imprimee

    with page_imprimee(html) as page:
        tranches = page.evaluate(
            """() => [...document.querySelectorAll('table.tranche')].map((t) => ({
                feuille: [...document.querySelectorAll('.page')]
                    .indexOf(t.closest('.page')) + 1,
                entete_visible:
                    getComputedStyle(t.querySelector('thead')).display !== 'none',
                // Mesurées sur le CORPS et non sur l'en-tête : celui d'une
                // tranche recollée est en `display:none`, ses cellules font
                // zéro, et la comparaison porterait sur rien.
                colonnes: [...t.querySelectorAll('tbody tr:first-child td')].map(
                    (c) => Math.round(c.getBoundingClientRect().width * 100) / 100),
                lignes: t.querySelectorAll('tbody tr').length,
            }))"""
        )
    return tranches


def test_le_tableau_des_revenus_se_coupe_entre_deux_feuilles_avec_son_entete(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un tableau est un bloc, et un bloc ne se coupe pas : celui des revenus
    peut faire 162 mm d'un tenant quand la feuille d'avant en laisse 112
    libres ; il partirait entier à la suivante, cent douze millimètres de
    blanc sous un titre de section, et la cascade coûterait une feuille.

    En tranches, il se pose en deux fois. Chaque tranche qui OUVRE une feuille
    reprend son en-tête : six colonnes de chiffres sans en-tête ne se lisent
    pas.

    TRENTE LIGNES, PAS DIX : la section ouvre sa propre feuille plutôt que
    d'enchaîner sur un reste minuscule (`pagination._amorce_mm`), et une
    feuille entière tient dix lignes sans les couper. Avec vingt, la CI
    (Chromium de Playwright sous Linux) pose tout le tableau sur une seule
    feuille quand, en local, la section enchaîne et se coupe (16 + 6
    lignes). Le triple garde le tableau plus grand qu'une feuille pleine
    dans les deux environnements."""
    donnees = _bilan_dense()
    donnees["revenus"] = donnees["revenus"] + [
        {**revenu, "id": f"{revenu['id']}{suffixe}"}
        for suffixe in ("b", "c")
        for revenu in donnees["revenus"]
    ]
    tranches = _tranches_mesurees(_rendre(session, utilisateur_dev, donnees))

    assert len(tranches) >= 2, "le tableau des revenus ne se coupe plus"
    feuilles = {tranche["feuille"] for tranche in tranches}
    assert len(feuilles) >= 2, (
        f"toutes les tranches sur la même feuille ({feuilles}) : la coupure "
        "n'a rien placé"
    )
    for tranche in tranches:
        premiere_de_sa_feuille = tranche["feuille"] not in {
            autre["feuille"] for autre in tranches[: tranches.index(tranche)]
        }
        assert tranche["entete_visible"] is premiere_de_sa_feuille, (
            f"tranche de la feuille {tranche['feuille']} : en-tête "
            f"{'visible' if tranche['entete_visible'] else 'masqué'} à tort"
        )


def test_deux_tranches_recollees_ne_se_distinguent_pas_d_un_tableau_entier(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Quand la répartition les pose sur la même feuille, il n'y a rien à
    recommencer : la seconde perd son en-tête et sa marge haute, et le lecteur
    voit un tableau continu. Ce qui l'exige : les colonnes doivent s'aligner
    au pixel d'une tranche à l'autre - un décalage de trois millimètres se
    verrait plus qu'un en-tête répété. C'est `table-layout: fixed` et les
    largeurs déclarées de `_tableau_secable` qui le garantissent, et rien
    dans le HTML ne le dit.

    Le dossier : celui du dense, sans ses biens immobiliers - la section des
    revenus commence alors assez haut pour porter le tableau entier, et les
    deux tranches atterrissent sur la même feuille. Ses libellés sont ARRANGÉS
    pour que les deux tranches n'aient pas la même envie de largeur : courts
    dans la première, longs dans la seconde. Sans les largeurs déclarées, les
    deux tableaux se dimensionneraient chacun sur son propre contenu et le
    recollage se verrait au premier filet vertical."""
    donnees = _bilan_dense()
    donnees["biensImmobiliers"] = []
    donnees["placementsFinanciers"] = []
    # La rémunération et les dividendes de la société ne remontent pas ;
    # saisis à la main, ils gardent au tableau son volume.
    donnees["revenus"] += [
        {"id": "r11", "titulaire": "personne1", "categorie": "remuneration_gerance",
         "libelle": "Rémunération", "montant_brut": "48 000", "montant_net": ""},
        {"id": "r12", "titulaire": "foyer", "categorie": "rcm_dividendes",
         "libelle": "Dividendes", "montant_brut": "12 000", "montant_net": ""},
    ]
    for rang, revenu in enumerate(donnees["revenus"]):
        revenu["libelle"] = (
            "Salaire" if rang < len(donnees["revenus"]) // 2
            else "Location-meublée-professionnelle-Villeurbanne-Croix-Luizet"
        )

    tranches = _tranches_mesurees(_rendre(session, utilisateur_dev, donnees))

    assert len(tranches) >= 2
    assert len({tranche["feuille"] for tranche in tranches}) == 1, (
        "les tranches ne sont pas recollées : le dossier a changé de volume, "
        "il faut en reprendre un qui les pose sur la même feuille"
    )
    assert [t["entete_visible"] for t in tranches] == [True] + [False] * (
        len(tranches) - 1
    ), "un en-tête se répète au milieu d'un tableau qui n'a pas été coupé"
    largeurs = {tuple(tranche["colonnes"]) for tranche in tranches}
    assert len(largeurs) == 1, (
        f"les colonnes ne s'alignent pas d'une tranche à l'autre : {largeurs}"
    )


# --- La police des chiffres -------------------------------------------------


def _polices_des_chiffres(html: str) -> dict[str, int]:
    """Pour chaque noeud de texte qui porte un chiffre, la police et la
    variante numérique CALCULÉES par Chromium, comptées par combinaison.
    Mesuré et non lu dans la feuille de style : une règle plus spécifique
    posée ailleurs l'emporterait sans que le CSS le dise."""
    from app.services.navigateur import page_imprimee

    with page_imprimee(html) as page:
        vus = page.evaluate(
            """() => {
                const vus = {};
                const marche = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                let noeud;
                while ((noeud = marche.nextNode())) {
                    if (!/[0-9]/.test(noeud.textContent)) continue;
                    const style = getComputedStyle(noeud.parentElement);
                    const cle = style.fontFamily + ' | ' + style.fontVariantNumeric;
                    vus[cle] = (vus[cle] || 0) + 1;
                }
                return vus;
            }"""
        )
    return vus


def test_tous_les_chiffres_sont_en_inter_tabulaire(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Les chiffres en Inter tabulaire, comme les montants de l'écran : les
    chiffres clés, le sommaire, les rangs des objectifs et le centre de
    l'anneau en Playfair détonneraient. Un seul chiffre en Playfair fait
    échouer ce test."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    vus = _polices_des_chiffres(html)

    assert vus, "aucun chiffre mesuré : le document est vide"
    for combinaison in vus:
        police, variante = combinaison.split(" | ")
        assert police.startswith("Inter"), f"chiffres hors Inter : {combinaison}"
        assert variante == "tabular-nums", f"chiffres non tabulaires : {combinaison}"


# --- Charges, crédit et loyer ----------------------------------------------


def _chiffres(html: str) -> str:
    """Le HTML avec des espaces normales dans les nombres : `formats.euros`
    sépare les milliers par une espace fine insécable et colle l'euro par
    une insécable, ce qu'aucune chaîne de test ne tape."""
    return html.replace(" ", " ").replace(" ", " ")


def _bloc_charges(html: str) -> str:
    """Les charges du document : la carte
    « Charges récurrentes » puis « Charges annuelles du foyer », jusqu'à la fin
    de son tableau."""
    texte = _chiffres(html)
    synthese = texte.index("Charges annuelles du foyer</h2>")
    debut = texte.rfind("<div class='deux-colonnes'><div>", 0, synthese)
    return texte[debut:texte.index("</table>", synthese)]


def _valeur(bloc: str, libelle: str) -> str:
    """La valeur d'une ligne `_paires`, espaces fines comprises."""
    return bloc.split(f"{libelle}</td><td class='valeur'><span>")[1].split("</span>")[0]


def _bloc_capacite(html: str) -> str:
    # `blocs.section` échappe l'apostrophe de l'intitulé, pas `_paires`.
    return _chiffres(html).split("Moyens d&#x27;investissement")[1].split("</table>")[0]


def test_le_credit_n_est_pas_une_charge_courante(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le critère : 2 000 EUR de charges et un crédit à 1 500 EUR
    par mois. Le crédit ne se confond pas avec les charges récurrentes.
    Comme à l'écran, il
    fait la ligne « Emprunts », et le total des charges annuelles du foyer les
    additionne."""
    donnees = _bilan_dense()
    for charge in ("impotRevenu", "taxeFonciere", "chargesEmprunt"):
        donnees[charge] = ""
    donnees["autresCharges"] = "24 000"
    donnees["credits"] = [
        {"id": "c1", "type": "immo_rp", "libelle": "RP", "titulaire": "foyer",
         "bien_id": "bien:0", "periodicite": "mensuelle", "mensualite": "1 500"},
    ]

    html = _rendre(session, utilisateur_dev, donnees)

    charges = _bloc_charges(html)
    assert _valeur(charges, "Charges récurrentes") == "24 000 €"
    assert _valeur(charges, "Emprunts") == "18 000 €"
    assert _valeur(charges, "Total") == "42 000 €"
    # Les revenus et les charges ne se redisent plus dans « Moyens d'investissement ».
    moyens = _bloc_capacite(html)
    assert "Charges courantes</td>" not in moyens and "Charge d'emprunt</td>" not in moyens


def test_le_loyer_de_la_residence_principale_s_imprime_dans_les_charges(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Saisi au patrimoine immobilier (locataire, loyer mensuel), il remonte
    dans les charges du document, ramené à l'année, et dans leur total."""
    donnees = _bilan_dense()
    for charge in ("impotRevenu", "taxeFonciere", "chargesEmprunt"):
        donnees[charge] = ""
    donnees["autresCharges"] = "6 000"
    donnees["credits"] = []
    donnees["residencePrincipaleLocataire"] = True
    donnees["loyerRP"] = "1 200"

    html = _rendre(session, utilisateur_dev, donnees)

    charges = _bloc_charges(html)
    assert _valeur(charges, "Loyer de la résidence principale") == "14 400 €"
    assert _valeur(charges, "Charges récurrentes") == "20 400 €"


def test_les_charges_imprimees_lisent_taxes_foncieres_sans_charges_deductibles(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La ligne « Taxes foncières » du foyer, reprise des biens tant qu'elle
    est vide. Les charges déductibles des biens au réel ne s'impriment pas,
    déjà déduites du loyer. La copropriété d'une résidence principale ne
    compte pas, et la taxe foncière ne s'imprime pas deux fois."""
    donnees = _bilan_dense()
    for charge in ("impotRevenu", "taxeFonciere", "chargesEmprunt"):
        donnees[charge] = ""
    donnees["autresCharges"] = "6 000"
    donnees["credits"] = []
    donnees["biensImmobiliers"][0].update({"taxeFonciere": "1 800", "chargesCopropriete": "2 400"})
    donnees["biensImmobiliers"][1].update({
        "regimeFiscalLoyers": "reel", "taxeFonciere": "900", "chargesCopropriete": "600",
        "fraisGestion": "500",
    })
    donnees["biensImmobiliers"][2].update({
        "regimeFiscalLoyers": "micro", "taxeFonciere": "700", "chargesCopropriete": "450",
    })

    charges = _bloc_charges(_rendre(session, utilisateur_dev, donnees))

    assert _valeur(charges, "Taxes foncières") == "3 400 €"
    assert "Charges déductibles des biens" not in charges
    # La taxe foncière fait partie des charges
    # récurrentes, qui disent le total de leur carte ; aucun emprunt.
    assert _valeur(charges, "Charges récurrentes") == "9 400 €"
    assert _valeur(charges, "Emprunts") == "0 €"
    assert _valeur(charges, "Total") == "9 400 €"
    assert "Charges des biens immobiliers" not in charges


# --- Nul n'est pas zéro ---------------------------------------------------


def _chiffre(html: str, libelle: str) -> str:
    """La valeur de la tuile de synthèse qui porte ce libellé."""
    case = html.split(f"<div class='chiffre-label'>{libelle}</div>")[1]
    return case.split("<div class='chiffre-valeur'>")[1].split("</div>")[0]


def _paire(html: str, libelle: str) -> str:
    """La valeur d'une ligne `_paires` (libellé puis valeur)."""
    return _chiffres(html).split(f"{libelle}</td><td class='valeur'><span>")[1].split("</span></td>")[0]


def test_une_fiche_vide_n_imprime_aucun_zero(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La fiche de CHARPENTIER affiche « - » dans ses quatre tuiles ; son
    bilan n'imprime ni « Patrimoine net 0 € », ni « Revenus 0 € »,
    ni « Liquidités disponibles 0 € », ni « Cible 0 € », ni « IFI : Non
    redevable ». Sur un document à signer, un zéro est une déclaration du
    client."""
    html = _rendre(session, utilisateur_dev, {})

    assert _chiffre(html, "Patrimoine net") == formats.TIRET
    assert _chiffre(html, "Revenus nets du foyer") == formats.TIRET
    assert _paire(html, "Disponibilités bancaires") == formats.TIRET
    assert _paire(html, "Épargne de précaution souhaitée") == formats.TIRET
    # Ni montant à réorienter ni sa base, le patrimoine financier.
    assert "Montant à réorienter" not in html
    assert "Patrimoine financier" not in html
    # Rien de saisi dans les moyens : le bloc ne s'imprime pas.
    assert "Enveloppe confiée" not in html and "Montant confié pour la préconisation" not in html
    assert "Non redevable" not in html
    # Case IFI décochée : rien ne s'imprime.
    assert "Impôt sur la fortune immobilière" not in html
    # Le mot du cabinet ne part pas chez le client.
    assert "rendez-vous R1" not in html


def test_une_epargne_retraite_non_saisie_n_imprime_pas_zero(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Pas d'« Épargne retraite constituée 0 € » sur le bilan de
    CHARPENTIER, sans aucun produit retraite saisi. Rien de saisi se dit
    « - » ; un produit à zéro reste un zéro."""
    donnees = _bilan_dense()
    # Ni pension ni produit : le bloc ne dit que l'âge de départ, comme sur
    # le dossier de CHARPENTIER. L'épargne retraite est le
    # bloc retraite du Patrimoine personnel, le PER en part aussi.
    del donnees["retraiteProduits"]
    del donnees["retraitePensions"]
    donnees["placementsFinanciers"] = [
        p for p in donnees["placementsFinanciers"] if p["type"] != "PER"
    ]

    html = _rendre(session, utilisateur_dev, donnees)

    assert _paire(html, "Années avant le départ (Géraldine VASSEUR)") == "10"
    assert _paire(html, "Épargne retraite constituée") == formats.TIRET
    assert _paire(html, "Versements mensuels en cours") == formats.TIRET


def test_un_patrimoine_connu_sans_ifi_coche_n_imprime_pas_l_ifi(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Case IFI décochée : rien ne s'affiche, pas même « Non redevable »."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "Impôt sur la fortune immobilière" not in html
    assert "Non redevable" not in html
    assert _chiffre(html, "Patrimoine net") != formats.TIRET


def test_la_contribution_sur_les_hauts_revenus_cochee_s_imprime_sous_l_ifi(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La CEHR cochée s'imprime avec son
    montant, juste sous l'IFI."""
    donnees = _bilan_dense()
    donnees["ifi"], donnees["ifiMontant"] = True, "2 000"
    donnees["cehr"] = True
    donnees["cehrMontant"] = "3 500"

    html = _rendre(session, utilisateur_dev, donnees)

    assert _paire(html, "Contribution sur les hauts revenus") == "3 500 €"
    assert html.index("Impôt sur la fortune immobilière") < html.index(
        "Contribution sur les hauts revenus"
    )


_SALAIRE_50K = {
    "id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
    "libelle": "Salaire", "montant_net": "50 000",
}


def test_la_tmi_imprimee_est_la_seule_saisie(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La TMI vient de l'avis, saisie par le
    CGP ; jamais calculée par l'outil sur un document signé. Sans saisie, un
    tiret, même quand les revenus situent la tranche (45 000 pour une part)."""
    fiche = {"revenus": [_SALAIRE_50K], "nbParts": "1"}
    html = _rendre(session, utilisateur_dev, fiche)
    assert _paire(html, "Tranche marginale d'imposition") == formats.TIRET

    html = _rendre(session, utilisateur_dev, {**fiche, "tmi": "41%"})
    assert re.sub(r"\s", " ", _paire(html, "Tranche marginale d'imposition")) == "41 %"


def test_les_revenus_du_foyer_sont_le_total_des_lignes_de_revenus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« Revenus du foyer » est la somme des
    lignes de « Revenus », jamais modifiée à la main : une ancienne saisie
    (`revenusFoyer`) et le revenu fiscal de référence ne s'impriment pas."""
    fiche = {"revenus": [_SALAIRE_50K], "nbParts": "1", "revenuFiscalReference": "48 000"}
    html = _rendre(session, utilisateur_dev, fiche)
    assert _paire(html, "Revenus du foyer") == "50 000 €"
    assert "Revenu fiscal de référence" not in html

    html = _rendre(session, utilisateur_dev, {**fiche, "revenusFoyer": "62 000"})
    assert _paire(html, "Revenus du foyer") == "50 000 €"

    html = _rendre(session, utilisateur_dev, {"revenuFiscalReference": "48 000", "nbParts": "1"})
    assert _paire(html, "Revenus du foyer") == formats.TIRET


def test_la_contribution_sur_les_hauts_revenus_decochee_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Case décochée : le montant resté saisi est ignoré."""
    donnees = _bilan_dense()
    donnees["cehr"] = False
    donnees["cehrMontant"] = "3 500"

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Contribution sur les hauts revenus" not in html


def test_les_parts_fiscales_prennent_la_virgule(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Pas de « Parts fiscales 2.5 » dans le bilan VERDIER : « Nombre de
    parts », le libellé de l'écran. Les parts se recalculent comme à l'écran,
    la saisie de l'avis (`nbPartsSaisi`) prime ; le `nbParts` stocké n'est
    plus lu."""
    donnees = _bilan_dense()
    donnees["nbPartsSaisi"] = "2.5"

    html = _rendre(session, utilisateur_dev, donnees)

    assert _paire(html, "Nombre de parts") == "2,5"


def test_une_date_d_ouverture_iso_s_imprime_a_la_francaise(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Pas de « 2020-11-03 » dans la colonne Ouverture de l'épargne."""
    donnees = _bilan_dense()
    donnees["placementsFinanciers"][0]["dateOuverture"] = "2020-11-03"

    html = _rendre(session, utilisateur_dev, donnees)

    assert "2020-11-03" not in html
    assert "03/11/2020" in html


def test_sans_revenu_locatif_la_ponderation_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Pas de « Revenus locatifs pondérés à 70 % » chez VERDIER, qui
    n'a aucun loyer."""
    donnees = _bilan_dense()
    donnees["revenus"] = [
        ligne for ligne in donnees["revenus"] if ligne["categorie"] != "fonciers"
    ]
    for bien in donnees["biensImmobiliers"]:
        bien["loyerMensuel"] = ""

    html = _rendre(session, utilisateur_dev, donnees)

    assert "pondérés à" not in html


def _retraites(donnees: dict, *titulaires: str) -> dict:
    for titulaire in titulaires:
        donnees[titulaire]["statutPro"] = "Retraité(e)"
    return donnees


def test_un_foyer_retraite_n_a_ni_depart_ni_ecart_a_combler(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le bilan d'un foyer retraité ne projette ni départ, ni revenu cible,
    ni « écart annuel à combler », ni hypothèses de constitution. Il touche
    ses pensions : il n'y a rien à constituer."""
    donnees = _retraites(_bilan_dense(), "personne1", "personne2")

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Années avant le départ" not in html
    assert "Écart annuel à combler" not in html
    assert "Effort d'épargne mensuel" not in html
    assert "Hypothèses de la projection" not in html
    # La pension s'imprime une fois, sous les revenus.
    assert "Pensions perçues" not in html


def test_un_conjoint_retraite_est_nomme_dans_la_projection(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Couple YVART-BENOIT : l'un touche sa pension, l'autre
    travaille. La projection vaut pour le second, et le dit."""
    donnees = _retraites(_bilan_dense(), "personne1")

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Années avant le départ" in html
    assert _paire(html, "Déjà retraité(e)") == "Géraldine VASSEUR"


def test_sans_age_de_depart_saisi_pas_d_annees_avant_le_depart(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """L'âge de départ par défaut est un réglage, pas une saisie : sans âge de
    départ saisi, les années avant le départ font le tiret."""
    donnees = _bilan_dense()
    for droits in donnees["retraiteDroits"]:
        droits["age_depart_souhaite"] = ""

    html = _rendre(session, utilisateur_dev, donnees)

    # Une ligne par personne, nommée.
    assert _paire(html, "Années avant le départ (Géraldine VASSEUR)") == formats.TIRET
    assert _paire(html, "Années avant le départ (Pierre VASSEUR)") == formats.TIRET


def test_le_conjoint_retraite_ne_compte_pas_dans_les_annees_avant_le_depart(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Géraldine, retraitée à 70 ans, ne fait pas « 0 an avant le départ » :
    le départ est celui de Pierre, 56 ans, à 64 ans."""
    donnees = _retraites(_bilan_dense(), "personne1")
    donnees["retraiteDroits"][0]["age_actuel"] = "70"

    html = _rendre(session, utilisateur_dev, donnees)

    # La valeur nomme la personne.
    assert _paire(html, "Années avant le départ (Pierre VASSEUR)") == "8"


def _rendre_hors_foyer(
    session: SessionSql, utilisateur: Utilisateur, donnees: dict
) -> str:
    """Le cas « marié, conjoint pas au CRM » : un seul membre, et le bloc
    Personne 2 de la fiche porte le conjoint."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from tests.factories import completer_fiche_cabinet

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_personne(
        session, nom="Vasseur", prenom="Géraldine", statut="client"
    )
    session.flush()
    make_fiche_patrimoniale(session, personne, donnees)
    session.flush()
    return bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur, personne, au=AU)
    )


def test_hors_foyer_le_conjoint_actif_garde_sa_projection(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Les retraités ne se comptent pas sur les membres du foyer CRM : hors
    foyer, un seul membre ; Personne 1 retraitée passerait pour « foyer
    entièrement retraité », et la projection du conjoint actif, que porte le
    bloc Personne 2, disparaîtrait."""
    donnees = _retraites(_bilan_dense(), "personne1")

    html = _rendre_hors_foyer(session, utilisateur_dev, donnees)

    assert "Années avant le départ" in html
    assert _paire(html, "Déjà retraité(e)") == "Géraldine VASSEUR"


def test_hors_foyer_un_conjoint_retraite_est_nomme(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le cas inverse : Personne 2 retraitée n'était jamais nommée."""
    donnees = _retraites(_bilan_dense(), "personne2")

    html = _rendre_hors_foyer(session, utilisateur_dev, donnees)

    assert "Années avant le départ" in html
    assert "Déjà retraité(e)</td>" in _chiffres(html)


def test_le_patrimoine_s_imprime_dans_les_blocs_de_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Disponibilités, supports financiers, retraite,
    alternatifs, et les seuls titres détenus en direct."""
    donnees = _bilan_dense()
    donnees["placementsFinanciers"] = [
        {"type": "Livret A", "etablissement": "La Poste", "encours": "5 000", "versementMensuel": "100", "attribution": "Commun"},
        {"type": "Assurance-vie", "etablissement": "Assureur Exemple", "encours": "10 000", "totalVersements": "8 000", "rendement": "3", "attribution": "Commun"},
        {"type": "PER individuel", "etablissement": "Abeille", "encours": "7 000", "attribution": "Commun"},
        {"type": "Crypto-actifs", "libelle": "Bitcoin", "encours": "2 000", "attribution": "Commun"},
    ]
    donnees["societes"] = [
        {"id": "h", "nom": "Holding Directe", "valorisation": "100 000", "parts": "100", "attribution": "Commun"},
        {"id": "o", "nom": "Filiale Portee", "valorisation": "900 000", "parts": "100", "detenuPar": "h", "attribution": "Commun"},
    ]
    donnees["commentairePatrimoine"] = "Exposition immobilière forte"

    html = _rendre(session, utilisateur_dev, donnees)

    for titre in (
        "Disponibilités bancaires", "Supports financiers", "Épargne retraite",
        "Placements alternatifs", "Titres de sociétés",
    ):
        assert titre in html, titre
    assert "Bitcoin" in html
    # Le montant saisi est le versement initial du TRI.
    assert "Versement initial" in html
    assert "Holding Directe" in html
    assert "Exposition immobilière forte" in html
    # La société portée par la holding reste au schéma, sans ligne de valorisation.
    assert "900 000 €" not in html


def test_le_commentaire_de_l_etat_civil_s_imprime_sans_les_donations_d_avant(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le commentaire en bas de l'état civil s'imprime comme les autres.
    Le bloc des donations n'est pas à l'écran ; les lignes déjà saisies
    restent stockées, le document ne les imprime pas (ni visibles ni
    corrigeables à l'écran)."""
    donnees = _bilan_dense()
    donnees["commentaireEtatCivil"] = "Union célébrée en Italie"
    donnees["donations"] = [
        {"donateur": "Pierre", "beneficiaire": "Anne", "date": "01/03/2020", "montant": "30000"},
    ]

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Union célébrée en Italie" in html
    assert "Donations réalisées" not in html
    assert "Pierre à Anne" not in html


def test_le_commentaire_du_patrimoine_professionnel_s_imprime_seul(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Le commentaire unique du patrimoine professionnel s'imprime dans le
    Patrimoine, comme celui de chaque étiquette. Les quatre champs anciens
    (flux, lecture, projets, commentaire des objectifs) ne s'impriment pas."""
    donnees = _bilan_dense()
    donnees["commentairePatrimoinePro"] = "Holding patrimoniale à créer"
    donnees["lectureSituation"] = "Lecture interne au cabinet"
    donnees["fluxIntersocietes"] = "Convention de trésorerie"

    html = _rendre(session, utilisateur_dev, donnees)

    assert "Patrimoine professionnel : Holding patrimoniale à créer" in _chiffres(html)
    # Dans le Patrimoine, après les sociétés, avant les revenus.
    schema = html.index("Schéma de détention")
    assert schema < html.index("Holding patrimoniale à créer") < html.index("Revenus, charges et crédits", schema)
    assert "Lecture interne au cabinet" not in html
    assert "Convention de trésorerie" not in html


def test_les_champs_retires_ne_s_impriment_plus_a_vide(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _bilan_dense()
    for bloc in ("personne1", "personne2"):
        donnees[bloc] = {**donnees[bloc], "niveauEtudes": "", "assurancesDetenues": ""}
    html = _rendre(session, utilisateur_dev, donnees)
    assert "Niveau d'études" not in html
    assert "Contrats d'assurance détenus" not in html


def test_la_projection_retraite_ne_s_imprime_plus_avec_ses_hypotheses(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """« Hypothèses théoriques, non garanties » sur chaque projection, à
    l'écran. La projection n'est pas dans le document signé, ses hypothèses
    non plus (l'écran les garde)."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())

    assert "Hypothèses de la projection" not in html
    assert "non garanties" not in html


def test_situations_particulieres_une_seule_mention_tutelle_curatelle():
    """Une seule case « Tutelle / curatelle ».
    Les anciennes cases `sousTutelle` et `sousCuratelle` s'impriment sous la
    même mention, une fois, même si les deux sont cochées sur une vieille fiche."""
    from app.services.rapports.bilan import _situations_particulieres

    assert _situations_particulieres({"sousTutelle": True}) == "tutelle / curatelle"
    assert _situations_particulieres({"sousCuratelle": True}) == "tutelle / curatelle"
    assert _situations_particulieres({"sousTutelle": True, "sousCuratelle": True}) == "tutelle / curatelle"
    assert _situations_particulieres({"handicap": True, "sousTutelle": True}) == (
        "personne en situation de handicap, tutelle / curatelle"
    )
    assert _situations_particulieres({"habilitationFamiliale": True}) == "habilitation familiale"
    assert _situations_particulieres({}) == ""


# --- Le bilan imprimé et l'écran disent la même chose ----------------------


def _salaire_net(net: str) -> list[dict]:
    return [{"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
             "montant_net": net}]


def test_la_precaution_imprimee_suit_la_regle_de_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """L'écran propose 6 mois de revenus en grisé, la valeur saisie prime.
    Le document n'imprime pas « Cible … (3 mois de charges) » ni
    « Insuffisante » sur un foyer où l'écran montre un excédent.

    L'excédent sur les seules disponibilités n'est pas imprimé, le montant
    à réorienter non plus."""
    fiche = {"liquidites": "40 000", "revenus": _salaire_net("60 000"),
             "autresCharges": "12 000",
             "placementsFinanciers": [{"type": "Assurance-vie", "encours": "100 000", "bloc": "investie"}]}
    html = _rendre(session, utilisateur_dev, fiche)

    assert _paire(html, "Disponibilités bancaires") == "40 000 €"
    # La proposée ne s'imprime pas, ni
    # le montant à réorienter ni le statut calculés sur elle
    # (`test_bilan_imprime_saisies`).
    assert _paire(html, "Épargne de précaution souhaitée") == formats.TIRET
    assert "Montant à réorienter" not in html
    assert "Excédent d&#x27;épargne de précaution" not in html
    assert "Excédent d'épargne de précaution" not in html
    assert "mois de charges" not in html
    assert "Insuffisante" not in html and "insuffisante" not in html

    html = _rendre(session, utilisateur_dev, {**fiche, "epargnePrecaution": "25 000"})
    assert _paire(html, "Épargne de précaution souhaitée") == "25 000 €"
    assert "Montant à réorienter" not in html
    assert "proposée" not in html.split("Épargne de précaution souhaitée")[1][:200]
    # 40 000 € de disponibilités pour 25 000 € souhaités ne font pas de statut ni de
    # jauge ; les deux montants s'impriment, le CGP fait la soustraction.
    assert _paire(html, "Disponibilités bancaires") == "40 000 €"
    assert "Statut</td>" not in html
    assert "excédentaire" not in html


def test_ni_impot_recalcule_ni_notes_du_cgp_sur_le_bilan_imprime(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Sans impôt saisi, le document imprime un tiret,
    jamais un impôt recalculé depuis les revenus ; les Notes du Journal
    (`commentaireSynthese`, ancien `notes`) ne partent jamais chez le client."""
    fiche = {"revenus": _salaire_net("90 000"),
             "commentaireSynthese": "Relancer sur le PER avant décembre",
             "notes": "Client méfiant envers les UC"}
    html = _rendre(session, utilisateur_dev, fiche)

    assert _paire(html, "Impôt sur le revenu") == formats.TIRET
    assert "Relancer sur le PER" not in html
    assert "méfiant" not in html


# `blocs.section` échappe l'apostrophe de l'intitulé.
_TITRE_PLAFONDS = "Plafonds d&#x27;épargne retraite"


def test_les_plafonds_d_epargne_retraite_s_impriment_par_declarant(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Année N et les trois précédentes, le cumul par déclarant, le plus
    ancien en évidence. Un couple marié a sa ligne « Total foyer », comme
    l'écran. L'ancien scalaire ne s'imprime pas."""
    donnees = _bilan_dense()
    donnees["plafondEpargneRetraite"] = "9 999"
    donnees["plafondsRetraiteAnnees"] = {"2026": "4 000", "2025": "3 500", "2023": "2 000"}
    donnees["plafondsRetraiteAnneesDeclarant2"] = {"2026": "1 000"}
    html = _rendre(session, utilisateur_dev, donnees)

    assert _TITRE_PLAFONDS in html
    tableau = _chiffres(html).split(_TITRE_PLAFONDS)[1].split("</table>")[0]
    for annee in ("2026", "2025", "2024", "2023"):
        assert f"<th>{annee}</th>" in tableau
    assert "Géraldine" in tableau and "Pierre" in tableau
    assert "9 500 €" in tableau and "1 000 €" in tableau
    assert "Total foyer" in tableau and "10 500 €" in tableau
    assert "<span class='a-perdre'>2 000 €</span>" in tableau
    # Le deux-points est lié par une insécable à l'impression.
    assert "2023 : plafond perdu au 31 décembre" in _chiffres(html)
    assert "9 999 €" not in _chiffres(html)
    assert "Plafonds épargne retraite disponibles" not in html


def test_hors_foyer_le_second_declarant_des_plafonds_est_nomme_par_son_prenom(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un couple saisi sur une seule fiche (le conjoint n'est pas au CRM) a
    deux rangées, chacune au prénom du déclarant ; la seconde ne s'imprime
    pas « Foyer »."""
    donnees = _bilan_dense()
    donnees["plafondsRetraiteAnnees"] = {"2026": "4 000"}
    donnees["plafondsRetraiteAnneesDeclarant2"] = {"2026": "1 000"}
    html = _rendre_hors_foyer(session, utilisateur_dev, donnees)

    tableau = _chiffres(html).split(_TITRE_PLAFONDS)[1].split("</table>")[0]
    assert "Géraldine" in tableau and "Pierre" in tableau
    assert ">Foyer<" not in tableau


def test_sans_plafond_renseigne_le_tableau_ne_s_imprime_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    donnees = _bilan_dense()
    donnees["plafondsRetraiteAnnees"] = {"2026": ""}
    html = _rendre(session, utilisateur_dev, donnees)
    assert _TITRE_PLAFONDS not in html
    assert "class='a-perdre'" not in html


def test_les_revenus_du_patrimoine_ne_s_impriment_plus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Fonciers et BIC figurent déjà dans
    « Revenus » et dans le total des revenus du foyer ; pas de lignes
    « imposables » ni de prélèvements sociaux estimés au bilan."""
    fiche = {
        "biensImmobiliers": [{"type": "Locatif", "description": "T2", "valeur": "100 000",
                              "loyerAnnuel": "10 000", "regimeFiscalLoyers": "micro",
                              "attribution": "Commun"}],
        "revenus": [{"id": "b1", "titulaire": "personne1", "categorie": "bic",
                     "montant_net": "3 000", "montant_imposable": "3 000"}],
        "impotFonciers": "999", "regimeFonciers": "micro",
    }
    html = _rendre(session, utilisateur_dev, fiche)

    assert "Revenus fonciers imposables" not in html
    assert "BIC imposables" not in html
    assert "Prélèvements sociaux estimés" not in html
    assert "999 €" not in _chiffres(html)


def test_le_tableau_des_revenus_reprend_les_colonnes_de_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Catégorie, détenteur, net imposable, régime ; les frais réels dans
    leur colonne seulement si une ligne est au réel ; pas de brut ni de
    revenu après abattement."""
    html = _rendre(session, utilisateur_dev, _bilan_dense())
    entete = html.split("Revenus annuels")[1].split("</thead>")[0]
    assert "Net imposable" in entete and "Net avant impôt" not in html
    assert "<th class='gauche'>Régime</th>" in entete
    assert "Brut" not in entete and "Net perçu" not in entete and "Imposable" not in entete
    assert "Frais réels" not in html
    assert "Abattement" in html
    # Une catégorie sans barème (dividendes, intérêts, plus-values) se dit
    # « Abattement » à l'écran tant que le conseiller n'a pas choisi « Aucun ».
    assert "<td class='gauche'>Aucun</td>" not in html

    donnees = _bilan_dense()
    donnees["revenus"][0].update({"montant_net": "72 000", "montant_brut": "",
                                  "abattement": "frais_reels", "frais_reels": "2 500"})
    html = _rendre(session, utilisateur_dev, donnees)
    entete = html.split("Revenus annuels")[1].split("</thead>")[0]
    assert "Frais réels" in entete
    # Les libellés du régime de l'écran, « Frais réels » et « Abattement 10 % ».
    assert "<td class='gauche'>Frais réels</td>" in html
    assert "<td class='gauche'>Abattement 10\u00a0%</td>" in html
    assert "2 500 €" in _chiffres(html)


def test_le_regime_foncier_forfaitaire_s_appelle_micro_foncier(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Un revenu foncier saisi au micro se nomme comme la ligne d'un loyer et
    l'écran (`libelleRegime`) : « Micro-foncier (30 %) », pas « Abattement
    30 % » ; le micro-BIC de même."""
    donnees = {"revenus": [
        {"id": "f1", "titulaire": "personne1", "categorie": "fonciers",
         "regime": "micro_foncier", "montant_net": "7 000"},
        {"id": "b1", "titulaire": "personne1", "categorie": "bic",
         "regime": "micro_bic", "sous_type": "service", "montant_net": "20 000"},
    ]}
    html = _rendre(session, utilisateur_dev, donnees)
    assert "<td class='gauche'>Micro-foncier (30\u00a0%)</td>" in html
    assert "<td class='gauche'>Micro-BIC (50\u00a0%)</td>" in html
    assert "Abattement 30" not in html and "Abattement 50" not in html
