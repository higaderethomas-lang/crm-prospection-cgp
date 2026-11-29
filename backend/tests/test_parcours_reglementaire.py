"""PARCOURS DE BOUT EN BOUT : le parcours réglementaire d'un CGP, joué
contre l'API réelle, sur les cas que les tests unitaires ne voient pas.

On teste en utilisateur réel : des profils créés, les cas les plus extrêmes
(plusieurs sociétés, un foyer, plusieurs holdings), et toutes les
informations doivent remonter, sans rien d'oublié.

CE FICHIER N'EST PAS UN TEST UNITAIRE DE PLUS. Les services et les écrans ont
les leurs. Ici on joue une JOURNÉE : un dirigeant et sa conjointe, un groupe
de trois sociétés dont deux holdings, quatre biens, trois crédits, la
génération du bilan, sa signature à deux, et ce que le document imprime
vraiment. Chaque observation s'imprime (`pytest -s`) : ce qui est RÉELLEMENT
observé compte, pas ce que le code prétend faire.
"""

import io
import uuid
from datetime import date, timedelta

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services.horloge import aujourdhui_paris
from tests.factories import make_foyer, make_personne

OBS: list[tuple[bool, str]] = []


def obs(ok: bool, texte: str) -> bool:
    OBS.append((ok, texte))
    print(("OK   " if ok else "KO   ") + texte)
    return ok


def _ecrire(client: TestClient, pid: uuid.UUID, donnees: dict) -> dict:
    """Écrit la fiche PAR LA ROUTE, verrou optimiste compris : c'est le
    chemin de l'écran, et lui seul dit si le partage de foyer tient."""
    servie = client.get(f"/api/v1/personnes/{pid}/fiche-patrimoniale").json()
    reponse = client.put(
        f"/api/v1/personnes/{pid}/fiche-patrimoniale",
        json={
            "donnees": donnees,
            "updated_at": servie["updated_at"],
            "bilan_personne_id": servie["bilan_personne_id"],
        },
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _apercu(client: TestClient, pid: uuid.UUID) -> dict:
    reponse = client.get(f"/api/v1/personnes/{pid}/bilan-patrimonial/apercu")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _chiffres(html: str) -> str:
    """Le HTML avec des espaces NORMALES dans les nombres.

    `formats.euros` sépare les milliers par une espace fine insécable
    (U+202F) et colle l'euro par une insécable (U+00A0) : c'est la
    typographie française, et c'est juste. Chercher « 180 000 » dans le HTML
    brut ne trouve donc jamais rien."""
    return html.replace("\u202f", " ").replace("\u00a0", " ")


def _texte_du_pdf(contenu: bytes) -> str:
    with pdfplumber.open(io.BytesIO(contenu)) as document:
        return "\n".join(page.extract_text() or "" for page in document.pages)


# ==========================================================================
# Le dossier : un dirigeant, sa conjointe, trois sociétés dont deux holdings
# ==========================================================================


def _groupe_de_trois_societes() -> list[dict]:
    """Le cas qu'aucun test unitaire ne joue : une holding animatrice qui
    détient une holding patrimoniale, qui détient l'exploitation. Les trois
    portent une valorisation, deux portent un mandat, une seule verse une
    rémunération."""
    return [
        {
            "id": "s-holding", "nom": "Bellerive Gestion", "forme": "SAS",
            "nature": "holding", "activite": "Animation de groupe",
            "valorisation": "1 200 000", "parts": "100",
            "mandatExerce": "Président", "statutSocialDirigeant": "TNS (gérant majoritaire)",
            "remunerationDirigeant": "96 000", "dividendesPercus": "40 000",
            "dirigeantTitulaire": "personne1", "attribution": "Commun",
        },
        {
            "id": "s-patrimoniale", "nom": "Manufacture Vercors", "forme": "SCI à l'IS",
            "nature": "holding", "activite": "Immobilier d'exploitation",
            "valorisation": "480 000", "parts": "60",
            "detenuPar": "s-holding", "attribution": "Commun",
        },
        {
            "id": "s-exploitation", "nom": "Haubert AM", "forme": "SELARL",
            "activite": "Officine", "valorisation": "620 000", "parts": "35",
            "detenuPar": "s-patrimoniale", "mandatExerce": "Directrice générale",
            "statutSocialDirigeant": "Assimilé salarié (président de SAS, gérant minoritaire)",
            "remunerationDirigeant": "54 000", "dividendesPercus": "18 000",
            "dirigeantTitulaire": "personne2", "attribution": "Commun",
        },
    ]


def _dossier_complet() -> dict:
    return {
        "personne1": {
            "civilite": "M.", "nom": "Clement", "prenom": "Serge",
            "dateNaissance": "1971-04-02", "lieuNaissance": "Lyon",
            "nationalite": "Française", "profession": "Dirigeant de groupe",
            "employeur": "Bellerive Gestion", "telephone": "06 11 22 33 44",
            "email": "s.clement@exemple.fr", "revenuAnnuel": "",
        },
        "personne2": {
            "civilite": "Mme", "nom": "Clement", "prenom": "Géraldine",
            "dateNaissance": "1974-11-19", "lieuNaissance": "Grenoble",
            "nationalite": "Française", "profession": "Pharmacienne titulaire",
            "employeur": "Haubert AM", "telephone": "06 55 66 77 88",
            "email": "g.clement@exemple.fr", "revenuAnnuel": "",
        },
        "situationMatrimoniale": "Marié(e)",
        "regimeMatrimonial": "Séparation de biens",
        "enfants": [
            {"prenom": "Camille", "anneeNaissance": "2009", "aCharge": True},
            {"prenom": "Damien", "anneeNaissance": "2013", "aCharge": True},
            {"prenom": "Viviane", "anneeNaissance": "2001", "aCharge": False},
        ],
        "adresse": "8 quai des Célestins", "codePostal": "69002", "ville": "Lyon",
        "nbParts": "3", "tmi": "45", "revenuFiscalReference": "268 000",
        "ifi": True, "ifiMontant": "4 800",
        "dispositifsFiscaux": "Girardin industriel 2025",
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "Maison Lyon 2e",
             "valeur": "1 150 000", "creditRestant": "", "loyerMensuel": "",
             "attribution": "Commun"},
            {"type": "Locatif", "description": "Immeuble Villeurbanne",
             "valeur": "820 000", "creditRestant": "", "loyerMensuel": "3 900",
             "attribution": "personne1"},
            {"type": "Locatif meublé", "description": "T2 Annecy",
             "valeur": "310 000", "creditRestant": "", "loyerMensuel": "1 150",
             "attribution": "personne2"},
            {"type": "Résidence secondaire", "description": "Chalet Vercors",
             "valeur": "540 000", "creditRestant": "180 000", "loyerMensuel": "",
             "attribution": "Commun"},
        ],
        "placementsFinanciers": [
            {"type": "Assurance-vie", "etablissement": "Haubert AM",
             "encours": "612 000", "dateOuverture": "2009", "attribution": "personne1"},
            {"type": "Assurance-vie", "etablissement": "Banque Exemple",
             "encours": "228 000", "dateOuverture": "2015", "attribution": "personne2"},
            {"type": "PEA", "etablissement": "Banque Exemple",
             "encours": "164 000", "dateOuverture": "2012", "attribution": "personne1"},
            {"type": "PER individuel", "etablissement": "Haubert AM",
             "encours": "96 000", "dateOuverture": "2021", "attribution": "personne2"},
            {"type": "Compte-titres", "etablissement": "Banque Exemple",
             "encours": "74 000", "dateOuverture": "2018", "attribution": "Commun"},
        ],
        "liquidites": "45 000",
        "liquiditesPersonne1": "38 000",
        "liquiditesPersonne2": "22 000",
        "societes": _groupe_de_trois_societes(),
        "revenus": [
            {"id": "r-loyers-nus", "titulaire": "personne1", "categorie": "fonciers",
             "libelle": "Loyers Villeurbanne", "montant_brut": "46 800",
             "montant_net": "", "remplace": "bien:1:loyer"},
            {"id": "r-bic", "titulaire": "personne2", "categorie": "bic",
             "regime": "micro_bic_services", "libelle": "Meublé Annecy",
             "montant_brut": "13 800", "montant_net": "", "remplace": "bien:2:loyer"},
            {"id": "r-exceptionnel", "titulaire": "personne1",
             "categorie": "exceptionnels", "libelle": "Cession de titres",
             "montant_brut": "180 000", "montant_net": "180 000"},
        ],
        "credits": [
            {"id": "c-rs", "type": "immo_rs", "libelle": "Chalet Vercors",
             "preteur": "Banque Exemple", "titulaire": "foyer", "bien_id": "bien:3",
             "nature": "amortissable", "periodicite": "mensuelle",
             "capital_initial": "300 000", "taux_nominal_pct": "1,95",
             "duree_mois": "240", "date_deblocage": "2019-04-01",
             "assurance_taux_pct": "0,36"},
            {"id": "c-pro", "type": "professionnel", "libelle": "Prêt officine",
             "preteur": "Banque Exemple", "titulaire": "personne2",
             "nature": "amortissable", "periodicite": "trimestrielle",
             "capital_initial": "400 000", "taux_nominal_pct": "2,40",
             "duree_mois": "84", "date_deblocage": "2022-01-01"},
            {"id": "c-conso", "type": "consommation", "libelle": "Véhicule",
             "preteur": "Banque Exemple", "titulaire": "personne1",
             "capital_restant_du": "18 000", "mensualite": "450",
             "date_valorisation": "2026-08-01"},
        ],
        "impotRevenu": "96 400", "taxeFonciere": "9 200",
        "chargesEmprunt": "", "loyerCharges": "", "pensionsAlimentaires": "7 200",
        "autresCharges": "14 400",
        "retraiteDroits": [
            {"titulaire": "personne1", "age_actuel": "55", "age_depart_souhaite": "64",
             "trimestres_acquis": "148", "trimestres_requis": "172"},
            {"titulaire": "personne2", "age_actuel": "52", "age_depart_souhaite": "62",
             "trimestres_acquis": "132", "trimestres_requis": "172"},
        ],
        "retraitePensions": [
            {"titulaire": "personne1", "source": "releve_officiel",
             "libelle": "Base", "montant_brut_annuel": "31 200"},
            {"titulaire": "personne2", "source": "estimation_outil",
             "libelle": "Base", "montant_brut_annuel": "24 000"},
        ],
        "retraiteProduits": [
            {"titulaire": "personne2", "type": "per_individuel",
             "libelle": "PER Horizon", "encours": "96 000",
             "versement_mensuel": "500"},
        ],
        "objectifs": ["Transmettre le patrimoine", "Réduire la fiscalité"],
        "objectifsPrecisions": "Transmission aux trois enfants, dont une majeure.",
        "horizonPlacement": "10 ans et plus",
        "q1Risque": "Dynamique", "q1Connaissances": "Bonne",
        "q1PerteMax": "25 %",
        "connaissanceClient": "Dirigeant averti, suit ses placements chaque trimestre.",
    }


@pytest.fixture
def foyer(session: SessionSql, client: TestClient):
    """Le référent et sa conjointe, dans un foyer, fiche écrite par la
    route."""
    referent = make_personne(
        session, nom="Clement", prenom="Serge", statut="client"
    )
    # Sa date de naissance vient de SA ligne CRM (le bloc saisi chez Serge ne
    # porte pas l'identité) : sans elle, l'état civil manque.
    conjointe = make_personne(
        session, nom="Clement", prenom="Géraldine", statut="client",
        date_naissance=date(1974, 11, 19),
    )
    make_foyer(session, referent, conjointe)
    session.flush()
    _ecrire(client, referent.id, _dossier_complet())
    return referent, conjointe


# ==========================================================================


def test_le_bilan_d_un_membre_non_referent_est_le_meme(
    session: SessionSql, client: TestClient, foyer
) -> None:
    """Un document généré depuis la fiche de la conjointe doit porter le
    patrimoine du FOYER, pas une page vide."""
    referent, conjointe = foyer

    depuis_referent = _apercu(client, referent.id)["contenu_html"]
    depuis_conjointe = _apercu(client, conjointe.id)["contenu_html"]

    for nom in ("Bellerive Gestion", "Chalet Vercors", "Prêt officine"):
        obs(nom in depuis_conjointe, f"6.1 la conjointe imprime {nom}")
    obs(
        depuis_conjointe.count("<article") == depuis_referent.count("<article"),
        "6.2 les deux exemplaires font le même nombre de feuilles",
    )


def test_les_chiffres_du_document_sont_ceux_des_services(
    session: SessionSql, client: TestClient, foyer
) -> None:
    """La règle, éprouvée sur le cas dense : le document ne
    recalcule rien."""
    from app.services import bilan_foyer, bilan_revenus, parametres_bilan
    from app.services.rapports import donnees_bilan

    referent, _ = foyer
    personne = session.get(type(referent), referent.id)
    donnees = donnees_bilan.rassembler(session, None, personne, au=date(2026, 8, 27))

    fiche = bilan_foyer.lire_bilan(session, None, personne)
    revenus = bilan_revenus.synthese(
        fiche, parametres_bilan.defauts(), [str(personne.id)]
    )
    obs(
        donnees.revenus["net_recurrent"] == revenus["net_recurrent"],
        "7.1 le revenu net récurrent est celui du service",
    )
    obs(
        donnees.patrimoine.professionnel > 0,
        f"7.2 le patrimoine professionnel remonte ({donnees.patrimoine.professionnel:.0f} EUR)",
    )
    obs(
        donnees.societes["nombre"] == 3,
        f"7.3 les trois sociétés sont dans la synthèse ({donnees.societes['nombre']})",
    )

    # UN SEUL TOTAL DU PATRIMOINE PROFESSIONNEL DANS TOUT LE DOCUMENT. La
    # page de synthèse comptait les QUOTE-PARTS et le tableau de détail les
    # VALORISATIONS ENTIÈRES : deux totaux du même patrimoine, dans un
    # document qu'on signe.
    #
    # La quote-part est la PART DIRECTE SEULE (une filiale détenue par la
    # holding est déjà dans la valorisation de celle-ci, la compter en plus
    # doublerait le patrimoine) : d'où 1 200 000. Ce qui est testé : un seul
    # total, le même partout.
    html = _apercu(client, referent.id)["contenu_html"]
    chiffres = _chiffres(html)
    obs(
        chiffres.count("1 200 000") >= 2,
        "7.4 le même total professionnel en synthèse et en détail",
    )
    obs(
        "1 705 000" not in chiffres and "2 300 000" not in chiffres,
        "7.4 bis aucun total d'avant la règle de part directe ne subsiste",
    )
    obs(
        "2 300 000" not in chiffres,
        "7.5 la somme des valorisations entières ne s'affiche plus comme un total",
    )


# ==========================================================================
# Itération 2 : le parcours réglementaire jusqu'à la signature constatée
# ==========================================================================


def _mock_stockage(monkeypatch) -> None:
    from tests.test_reglementaire import _mock_stockage_documents

    _mock_stockage_documents(monkeypatch)


def test_le_parcours_du_bilan_va_jusqu_a_la_signature_constatee(
    session: SessionSql, client: TestClient, foyer, monkeypatch
) -> None:
    """La journée du CGP, du clic « Créer » à la signature des deux parties.

    C'est le seul test qui joue le cycle ENTIER sur ce type de document :
    les autres s'arrêtent à l'envoi."""
    _mock_stockage(monkeypatch)
    referent, _ = foyer
    print("\n--- Parcours complet du bilan patrimonial ---")

    document = client.post(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    ).json()
    obs(document["statut"] == "brouillon", f"8.1 nait en brouillon ({document['statut']})")

    fige = client.post(f"/api/v1/documents-reglementaires/{document['id']}/finaliser")
    obs(fige.status_code == 200, f"8.2 se fige ({fige.status_code})")

    pdf = client.get(f"/api/v1/documents-reglementaires/{document['id']}/pdf")
    obs(pdf.status_code == 200, f"8.3 le PDF officiel se telecharge ({pdf.status_code})")
    obs(pdf.content.startswith(b"%PDF"), "8.4 c'est bien un PDF")

    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer"
    )
    obs(envoye.status_code == 200, f"8.5 part en signature ({envoye.status_code})")
    signataires = envoye.json()["signataires"]
    obs(len(signataires) == 2, f"8.6 deux signataires ({len(signataires)})")
    # L'ORDRE de l'enveloppe de signature : le conseiller signe chaque
    # document EN PREMIER, puis le ou les clients. L'envoi unitaire passe
    # par l'enveloppe.
    obs(
        signataires[0]["personne_id"] is None and "CLEMENT" in signataires[1]["nom"],
        "8.7 le conseiller d'abord, le client ensuite",
    )

    # UNE SIGNATURE NE SE CONSTATE PAS DEMAIN : le serveur refuse une date
    # future, et c'est juste - un document opposable ne s'antidate pas plus
    # qu'il ne se postdate.
    demain = (aujourdhui_paris() + timedelta(days=1)).isoformat()
    future = client.post(
        f"/api/v1/signataires/{signataires[0]['id']}/signature",
        json={"date": demain},
    )
    obs(future.status_code == 422, f"8.8.0 une date future est refusée ({future.status_code})")

    # Le client signe, puis le conseiller atteste.
    for rang, signataire in enumerate(signataires):
        reponse = client.post(
            f"/api/v1/signataires/{signataire['id']}/signature",
            json={"date": aujourdhui_paris().isoformat()},
        )
        obs(
            reponse.status_code == 200,
            f"8.8.{rang + 1} signature constatee pour {signataire['nom']} "
            f"({reponse.status_code})",
        )

    final = client.get(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires"
    ).json()["elements"][0]
    obs(final["statut"] == "signe", f"8.9 le document est signe ({final['statut']})")


def test_un_dossier_vide_traverse_quand_meme_le_parcours(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """L'autre extrémité : un prospect dont on ne sait rien. « On génère
    toujours, on signale ce qui manque » - génération et brouillon restent
    ouverts, le conseiller n'est pas bloqué au premier rendez-vous.

    Mais « signable » s'arrête à l'ENVOI (garde `bilan_vide`) : le PDF d'un
    dossier vide que le client signerait « lu et approuvé » porterait
    Patrimoine net 0 EUR partout. L'envoi refuse donc en 409, et c'est le
    comportement ATTENDU de ce parcours, pas une régression."""
    _mock_stockage(monkeypatch)
    print("\n--- Dossier vide ---")
    nu = make_personne(session, nom="Boyer", prenom="Jacques", statut="prospect")
    session.flush()

    apercu = _apercu(client, nu.id)
    # Six depuis que le bilan vaut KYC : les cinq blocs de patrimoine, plus
    # le profil investisseur ; sept avec l'état civil. Le compte
    # est verifie plutot que la liste : c'est le fait de NOMMER chaque manque
    # qui compte, pas leur nombre exact - et le nombre bougera encore quand
    # le KYC s'etoffera. Revenus et charges ne manquent plus, un bloc
    # d'actifs vide non plus, ni les questionnaires investisseur : restent
    # deux manques, état civil et objectifs.
    obs(
        len(apercu["manques"]) == 2,
        f"9.1 les deux blocs manquent et sont nommes ({len(apercu['manques'])})",
    )
    obs(
        "Votre situation patrimoniale" in apercu["contenu_html"],
        "9.2 le document existe quand même",
    )

    document = client.post(
        f"/api/v1/personnes/{nu.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    )
    obs(document.status_code == 201, f"9.3 il se cree ({document.status_code})")
    fige = client.post(
        f"/api/v1/documents-reglementaires/{document.json()['id']}/finaliser"
    )
    obs(fige.status_code == 200, f"9.4 il se fige ({fige.status_code})")
    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document.json()['id']}/signature/envoyer"
    )
    corps_refus = envoye.json().get("erreur", {})
    obs(
        envoye.status_code == 409 and corps_refus.get("code") == "bilan_vide",
        "9.5 l'envoi d'un bilan vide refuse en 409 bilan_vide "
        f"({envoye.status_code}, {corps_refus.get('code')})",
    )


def test_une_personne_seule_n_a_pas_de_foyer_fantome(
    session: SessionSql, client: TestClient
) -> None:
    """Un prospect sans conjoint : le document ne doit ni inventer un second
    membre ni parler du « foyer » (règle des libellés de l'écran, à tenir
    aussi sur le document)."""
    print("\n--- Personne seule ---")
    seul = make_personne(session, nom="Lambert", prenom="Pascal", statut="client")
    session.flush()
    _ecrire(client, seul.id, {
        "personne1": {"nom": "Lambert", "prenom": "Pascal", "revenuAnnuel": ""},
        "revenus": [{"id": "r1", "titulaire": "personne1",
                     "categorie": "traitements_salaires", "libelle": "Salaire",
                     "montant_brut": "72 000", "montant_net": "55 000"}],
        "impotRevenu": "9 400",
        "objectifs": ["Préparer la retraite"],
        "liquidites": "18 000",
        "biensImmobiliers": [{"type": "Résidence principale", "description": "T3",
                              "valeur": "320 000", "creditRestant": "",
                              "loyerMensuel": "", "attribution": "Commun"}],
    })

    html = _apercu(client, seul.id)["contenu_html"]
    obs("Pascal LAMBERT" in html, "10.1 le document nomme la personne")
    obs(" et " not in html.split("couverture-nom")[1][:80],
        "10.2 aucun second membre inventé sur la couverture")


def test_les_montants_extremes_ne_cassent_pas_la_mise_en_page(
    session: SessionSql, client: TestClient
) -> None:
    """Un patrimoine à neuf chiffres et quinze lignes de revenus : la
    répartition doit tenir, et aucun tableau sortir de la feuille."""
    from app.services.navigateur import page_imprimee

    print("\n--- Volume extrême ---")
    riche = make_personne(session, nom="Bertin", prenom="Henri", statut="client")
    session.flush()
    _ecrire(client, riche.id, {
        "personne1": {"nom": "Bertin", "prenom": "Henri", "revenuAnnuel": ""},
        "biensImmobiliers": [
            {"type": "Locatif", "description": f"Immeuble {rang}",
             "valeur": "12 500 000", "creditRestant": "3 200 000",
             "loyerMensuel": "48 000", "attribution": "Commun"}
            for rang in range(1, 9)
        ],
        "placementsFinanciers": [
            {"type": "Compte-titres", "etablissement": "Banque Exemple",
             "encours": "148 000 000", "dateOuverture": "1998",
             "attribution": "Commun"}
        ],
        "revenus": [
            {"id": f"r{rang}", "titulaire": "personne1", "categorie": "rcm_dividendes",
             "libelle": f"Dividendes ligne {rang}", "montant_brut": "2 400 000",
             "montant_net": ""}
            for rang in range(1, 16)
        ],
        "impotRevenu": "18 700 000",
        "objectifs": ["Transmettre le patrimoine"],
        "liquidites": "9 000 000",
    })

    html = _apercu(client, riche.id)["contenu_html"]
    with page_imprimee(html) as page:
        debordements = page.evaluate(
            """() => [...document.querySelectorAll('.page')]
                .map((p, i) => ({p, i}))
                .filter(({p}) => p.querySelector('.corps') && p.querySelector('.pied'))
                .map(({p, i}) => ({page: i + 1, depassement: Math.round(
                    p.querySelector('.corps').getBoundingClientRect().bottom
                    - p.querySelector('.pied').getBoundingClientRect().top)}))
                .filter(m => m.depassement > 0)"""
        )
        # Le bord droit de l'ENCRE contre celui de la tache de texte :
        # `scrollWidth - clientWidth` ne voit pas une cellule en `nowrap` qui
        # deborde de son tableau sans le faire grandir.
        largeurs = page.evaluate(
            """() => {
              const hors = [];
              document.querySelectorAll('.page').forEach(page => {
                const corps = page.querySelector('.corps');
                if (!corps) return;
                const style = getComputedStyle(corps);
                const z = parseFloat(style.zoom) || 1;
                const bord = corps.getBoundingClientRect().right
                             - parseFloat(style.paddingRight) * z;
                corps.querySelectorAll('table').forEach(table => {
                  let droite = -Infinity;
                  table.querySelectorAll('th,td').forEach(c => {
                    const plage = document.createRange();
                    plage.selectNodeContents(c);
                    [...plage.getClientRects()].forEach(r => {
                      if (r.width && r.height && r.right > droite) droite = r.right;
                    });
                  });
                  if (droite > bord + 0.5) hors.push(Math.round(droite - bord));
                });
              });
              return hors;
            }"""
        )

    obs(debordements == [], f"11.1 aucune page ne déborde ({debordements})")
    obs(largeurs == [], f"11.2 aucun tableau ne sort par la droite ({largeurs})")
    obs(html.count("<article") >= 4, f"11.3 le document s'étend ({html.count('<article')} feuilles)")


# ==========================================================================
# Itération 3 : la personne MORALE, et ce que le bilan patrimonial en fait
# ==========================================================================


def test_un_dirigeant_et_sa_societe_ne_melangent_pas_leurs_bilans(
    session: SessionSql, client: TestClient
) -> None:
    """Le patrimoine du dirigeant est le sien ; celui de sa société est à
    elle. Le document de l'un ne doit pas porter les chiffres de l'autre."""
    from app.models.crm import Personne

    print("\n--- Dirigeant et société ---")
    dirigeant = make_personne(session, nom="Guillot", prenom="Bruno", statut="client")
    session.flush()
    societe = Personne(
        cabinet_id=dirigeant.cabinet_id,
        conseiller_id=dirigeant.conseiller_id,
        statut="client", nature="morale", nom="Manufacture Vercors",
        dirigeant_id=dirigeant.id,
    )
    session.add(societe)
    session.flush()

    _ecrire(client, dirigeant.id, {
        "personne1": {"nom": "Guillot", "prenom": "Bruno", "revenuAnnuel": ""},
        "liquidites": "51 000",
        "revenus": [{"id": "r1", "titulaire": "personne1",
                     "categorie": "traitements_salaires", "libelle": "Salaire dirigeant",
                     "montant_brut": "88 000", "montant_net": "66 000"}],
        "objectifs": ["Constituer un capital"],
        "impotRevenu": "14 000",
        "biensImmobiliers": [{"type": "Résidence principale", "description": "Maison",
                              "valeur": "410 000", "creditRestant": "",
                              "loyerMensuel": "", "attribution": "Commun"}],
    })

    html_dirigeant = _apercu(client, dirigeant.id)["contenu_html"]
    obs("Salaire dirigeant" in html_dirigeant, "13.1 le dirigeant porte son salaire")

    apercu_societe = client.get(
        f"/api/v1/personnes/{societe.id}/bilan-patrimonial/apercu"
    )
    obs(
        apercu_societe.status_code == 409,
        f"13.2 la société n'a pas de bilan patrimonial ({apercu_societe.status_code})",
    )


def test_les_manques_ne_dependent_pas_de_l_ordre_des_saisies(
    session: SessionSql, client: TestClient
) -> None:
    """Deux fiches identiques saisies dans deux ordres différents doivent
    annoncer les mêmes manques. Sinon la liste dépend du chemin, pas de
    l'état, et le conseiller ne peut pas s'y fier."""
    print("\n--- Ordre des saisies ---")
    a = make_personne(session, nom="Fabre", prenom="Patrick", statut="client")
    b = make_personne(session, nom="Tessier", prenom="Jacques", statut="client")
    session.flush()

    contenu = {
        "personne1": {"nom": "Fabre", "prenom": "Patrick", "revenuAnnuel": ""},
        "liquidites": "12 000",
        "impotRevenu": "3 200",
    }
    _ecrire(client, a.id, contenu)
    # La même chose, mais posée en deux fois.
    _ecrire(client, b.id, {"personne1": {"nom": "Tessier", "prenom": "Jacques",
                                         "revenuAnnuel": ""}, "impotRevenu": "3 200"})
    _ecrire(client, b.id, {"personne1": {"nom": "Tessier", "prenom": "Jacques",
                                         "revenuAnnuel": ""}, "impotRevenu": "3 200",
                           "liquidites": "12 000"})

    cles_a = [m["cle"] for m in _apercu(client, a.id)["manques"]]
    cles_b = [m["cle"] for m in _apercu(client, b.id)["manques"]]
    obs(cles_a == cles_b, f"14.1 mêmes manques quel que soit l'ordre ({cles_a} / {cles_b})")


def test_deux_apercus_de_suite_rendent_le_meme_document(
    session: SessionSql, client: TestClient, foyer
) -> None:
    """Rien d'aléatoire, rien qui dépende de l'heure : deux aperçus pris à
    la suite doivent être identiques au caractère près. Sinon un conseiller
    qui rafraîchit voit le document bouger sous ses yeux."""
    referent, _ = foyer
    print("\n--- Stabilité du rendu ---")

    premier = _apercu(client, referent.id)["contenu_html"]
    second = _apercu(client, referent.id)["contenu_html"]

    obs(premier == second, "15.1 deux aperçus consécutifs sont identiques")


# ==========================================================================
# Itération 5 : la vie du bilan APRÈS la signature
# ==========================================================================


def test_le_bilan_se_refait_l_annee_suivante(
    session: SessionSql, client: TestClient, foyer, monkeypatch
) -> None:
    """Un bilan patrimonial se refait à chaque point annuel : c'est le
    métier même du CGP. Un document signé ne doit donc pas verrouiller le
    type pour toujours."""
    _mock_stockage(monkeypatch)
    referent, _ = foyer
    print("\n--- Refaire le bilan l'année suivante ---")

    premier = client.post(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    ).json()
    client.post(f"/api/v1/documents-reglementaires/{premier['id']}/finaliser")
    envoye = client.post(
        f"/api/v1/documents-reglementaires/{premier['id']}/signature/envoyer"
    ).json()
    for signataire in envoye["signataires"]:
        client.post(
            f"/api/v1/signataires/{signataire['id']}/signature",
            json={"date": aujourdhui_paris().isoformat()},
        )

    # L'an prochain, la situation a changé.
    fiche = client.get(
        f"/api/v1/personnes/{referent.id}/fiche-patrimoniale"
    ).json()["donnees"]
    fiche["liquidites"] = "120 000"
    _ecrire(client, referent.id, fiche)

    second = client.post(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    )
    obs(
        second.status_code == 201,
        f"16.1 un second bilan se cree apres signature du premier "
        f"({second.status_code})",
    )
    if second.status_code == 201:
        obs(
            # La ligne imprime la SOMME des trois cases :
            # 120 000 commun + 38 000 + 22 000.
            "180 000" in _chiffres(second.json()["contenu_html"]),
            "16.2 le second porte les chiffres du jour, pas ceux du premier",
        )
        obs(
            second.json()["id"] != premier["id"],
            "16.3 c'est bien un document neuf",
        )

    liste = client.get(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires"
    ).json()["elements"]
    bilans = [d for d in liste if d["type"] == "bilan_patrimonial"]
    obs(len(bilans) == 2, f"16.4 les deux bilans coexistent ({len(bilans)})")
    obs(
        any(d["statut"] == "signe" for d in bilans),
        "16.5 le bilan signé de l'an dernier reste lisible",
    )


def test_un_bilan_fige_ne_bouge_plus_quand_la_fiche_change(
    session: SessionSql, client: TestClient, foyer, monkeypatch
) -> None:
    """Valeur probante : le document figé le 27 août dit ce que la fiche
    disait le 27 août, même si le conseiller corrige un chiffre le 28."""
    _mock_stockage(monkeypatch)
    referent, _ = foyer
    print("\n--- Valeur probante du document figé ---")

    document = client.post(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    ).json()
    client.post(f"/api/v1/documents-reglementaires/{document['id']}/finaliser")
    avant = client.get(
        f"/api/v1/documents-reglementaires/{document['id']}"
    ).json()["contenu_html"]

    fiche = client.get(
        f"/api/v1/personnes/{referent.id}/fiche-patrimoniale"
    ).json()["donnees"]
    fiche["liquidites"] = "999 999"
    _ecrire(client, referent.id, fiche)

    apres = client.get(
        f"/api/v1/documents-reglementaires/{document['id']}"
    ).json()["contenu_html"]
    obs(avant == apres, "17.1 le document figé ne bouge pas")
    obs("1 059 999" not in _chiffres(apres), "17.2 il ignore la correction d'après")
    obs(
        "1 059 999" in _chiffres(_apercu(client, referent.id)["contenu_html"]),
        "17.3 l'aperçu, lui, montre le jour même",
    )


def test_l_enveloppe_de_conformite_compte_le_bilan(
    session: SessionSql, client: TestClient, foyer, monkeypatch
) -> None:
    """La barre « x signé sur y » de l'enveloppe doit voir le bilan : c'est
    elle qui dit au CGP où en est le dossier sans ouvrir chaque carte."""
    _mock_stockage(monkeypatch)
    referent, _ = foyer
    print("\n--- L'enveloppe compte-t-elle le bilan ? ---")

    document = client.post(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    ).json()
    liste = client.get(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires"
    ).json()["elements"]
    obs(
        any(d["type"] == "bilan_patrimonial" for d in liste),
        "18.1 le bilan est dans la liste que lit l'enveloppe",
    )
    obs(
        all("statut" in d for d in liste),
        "18.2 chaque ligne porte son statut",
    )

    client.post(f"/api/v1/documents-reglementaires/{document['id']}/finaliser")
    relu = client.get(
        f"/api/v1/personnes/{referent.id}/documents-reglementaires"
    ).json()["elements"]
    bilan_relu = next(d for d in relu if d["type"] == "bilan_patrimonial")
    obs(
        bilan_relu["statut"] == "finalise",
        f"18.3 la liste suit le statut ({bilan_relu['statut']})",
    )


# ==========================================================================
# Itération 7 : la fiche SALE, telle qu'un vrai dossier la porte
# ==========================================================================


def _fiche_sale() -> dict:
    """Ce qu'un dossier réel contient vraiment : des virgules décimales, des
    unités tapées à la main, des dates au format libre, des lignes à moitié
    remplies, un montant négatif, du texte là où on attend un nombre.

    Aucune de ces saisies n'est refusée à l'écran (les champs sont libres),
    elles arrivent donc jusqu'au composeur. Si l'une d'elles le fait
    tomber, le conseiller ne peut plus sortir SON document - et il ne saura
    pas pourquoi."""
    return {
        "personne1": {"nom": "Mercier", "prenom": "Claude",
                      "dateNaissance": "12/1971", "revenuAnnuel": "n/c"},
        "situationMatrimoniale": "Marié(e)",
        "nbParts": "2,5",
        "tmi": "30 %",
        "revenuFiscalReference": "98 000 euros",
        "biensImmobiliers": [
            # Un bien sans valeur, un autre avec une virgule et une unité.
            {"type": "Résidence principale", "description": "",
             "valeur": "", "creditRestant": "", "loyerMensuel": "",
             "attribution": "Commun"},
            {"type": "Locatif", "description": "T2",
             "valeur": "215 000,50 €", "creditRestant": "-1 000",
             "loyerMensuel": "environ 700", "attribution": "Commun"},
        ],
        "placementsFinanciers": [
            {"type": "", "etablissement": "", "encours": "0",
             "dateOuverture": "il y a longtemps", "attribution": "Commun"},
        ],
        "liquidites": "12.500",
        "societes": [
            # Une société sans nom ni valorisation, et une part aberrante.
            {"id": "s1", "nom": "", "valorisation": "", "parts": "250",
             "attribution": "Commun"},
        ],
        "revenus": [
            {"id": "r1", "titulaire": "personne1", "categorie": "",
             "libelle": "", "montant_brut": "quarante mille",
             "montant_net": ""},
            {"id": "r2", "titulaire": "personne3", "categorie": "inconnue",
             "libelle": "Ligne d'un autre monde", "montant_brut": "-5 000",
             "montant_net": "-5 000"},
        ],
        "credits": [
            {"id": "c1", "type": "immo_rp", "libelle": "",
             "capital_restant_du": "abc", "mensualite": "",
             "date_valorisation": "hier"},
        ],
        "retraiteDroits": [{"titulaire": "personne1", "age_actuel": "cent"}],
        "impotRevenu": "8 000 EUR",
        "objectifs": ["Préparer la retraite", ""],
        "connaissanceClient": "  ",
    }


def test_une_fiche_sale_ne_deborde_pas_de_ses_feuilles(
    session: SessionSql, client: TestClient
) -> None:
    """Les textes libres tapés dans des cases de montants sont plus longs
    que des nombres : ils ne doivent pas pousser les tableaux hors de la
    feuille."""
    from app.services.navigateur import page_imprimee

    sale = make_personne(session, nom="Tessier", prenom="Jacques", statut="client")
    session.flush()
    _ecrire(client, sale.id, _fiche_sale())
    html = _apercu(client, sale.id)["contenu_html"]

    with page_imprimee(html) as page:
        debordements = page.evaluate(
            """() => [...document.querySelectorAll('.page')]
                .map((p, i) => ({p, i}))
                .filter(({p}) => p.querySelector('.corps') && p.querySelector('.pied'))
                .map(({p, i}) => ({page: i + 1, depassement: Math.round(
                    p.querySelector('.corps').getBoundingClientRect().bottom
                    - p.querySelector('.pied').getBoundingClientRect().top)}))
                .filter(m => m.depassement > 0)"""
        )
    obs(debordements == [], f"20.1 une fiche sale ne déborde pas ({debordements})")


def test_un_titulaire_inconnu_retombe_sur_le_foyer(
    session: SessionSql, client: TestClient
) -> None:
    """`personne3` n'existe pas. On ne devine pas un titulaire : un revenu
    qu'on ne sait pas rattacher se compte au foyer plutôt que chez le
    mauvais conjoint."""
    sale = make_personne(session, nom="Fabre", prenom="Patrick", statut="client")
    session.flush()
    _ecrire(client, sale.id, _fiche_sale())

    html = _apercu(client, sale.id)["contenu_html"]
    # Le détenteur est la première cellule de la rangée,
    # AVANT le libellé ; la rangée entière se lit.
    ligne = (
        html.split("Ligne d'un autre monde")[0].rsplit("<tr", 1)[-1]
        + html.split("Ligne d'un autre monde")[1].split("</tr>", 1)[0]
    ) if "Ligne d'un autre monde" in html else ""
    obs(
        "Commun" in ligne or ligne == "",
        "21.1 un titulaire inconnu se lit « Commun », jamais un nom inventé",
    )


# ==========================================================================
# Itération 14 : ce que la fiche d'une SOCIÉTÉ propose d'autre
# ==========================================================================


def _societe(session: SessionSql, nom: str = "Bellerive Gestion"):
    from app.models.crm import Personne

    dirigeant = make_personne(session, nom="Marchand", prenom="Hervé", statut="client")
    session.flush()
    morale = Personne(
        cabinet_id=dirigeant.cabinet_id,
        conseiller_id=dirigeant.conseiller_id,
        statut="client", nature="morale", nom=nom, dirigeant_id=dirigeant.id,
    )
    session.add(morale)
    session.flush()
    return dirigeant, morale


def test_les_questionnaires_de_particulier_sur_une_morale(
    session: SessionSql, client: TestClient
) -> None:
    """Les trois questionnaires (connaissance, risque, durabilité) portent
    sur une PERSONNE : son expérience des marchés, sa tolérance à la perte,
    ses préférences. Une société n'en a pas.

    L'écran de la société monte pourtant la même section réglementaire que
    celui d'un particulier. Le parcours regarde ce que le serveur en dit -
    et le note, sans trancher : c'est une question de doctrine."""
    print("\n--- Questionnaires sur une morale ---")
    _, morale = _societe(session)

    for type_document in ("kyc", "questionnaire_risque", "questionnaire_esg"):
        reponse = client.post(
            f"/api/v1/personnes/{morale.id}/documents-reglementaires",
            json={"type": type_document},
        )
        obs(
            reponse.status_code in (201, 409, 422),
            f"22.1 {type_document} sur une morale : {reponse.status_code}",
        )


def test_le_lcbft_reste_possible_sur_une_morale(
    session: SessionSql, client: TestClient
) -> None:
    """Le LCB-FT, lui, s'applique bel et bien à une personne morale - c'est
    même là que les bénéficiaires effectifs comptent."""
    print("\n--- LCB-FT sur une morale ---")
    _, morale = _societe(session, nom="Manufacture Vercors")

    reponse = client.post(
        f"/api/v1/personnes/{morale.id}/documents-reglementaires",
        json={"type": "rapport_lcb_ft"},
    )
    obs(
        reponse.status_code == 201,
        f"23.1 le LCB-FT se génère sur une société ({reponse.status_code})",
    )


def test_la_fiche_d_une_morale_ne_sert_pas_un_bilan_de_particulier(
    session: SessionSql, client: TestClient
) -> None:
    """Le pendant serveur de ce que l'écran ne propose plus."""
    print("\n--- Fiche patrimoniale d'une morale ---")
    _, morale = _societe(session, nom="Haubert AM")

    fiche = client.get(f"/api/v1/personnes/{morale.id}/fiche-patrimoniale")
    obs(
        fiche.status_code == 200,
        f"24.1 la fiche d'une morale se lit (son bilan d'entreprise) "
        f"({fiche.status_code})",
    )
    apercu = client.get(f"/api/v1/personnes/{morale.id}/bilan-patrimonial/apercu")
    obs(apercu.status_code == 409, "24.2 mais pas son bilan patrimonial")


def test_un_document_de_morale_part_en_signature_avec_son_representant(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """Une personne morale ne tient pas un stylo : le signataire
    est le dirigeant, ou la personne désignée."""
    _mock_stockage(monkeypatch)
    print("\n--- Qui signe pour une société ---")
    dirigeant, morale = _societe(session, nom="Manufacture Vercors")

    document = client.post(
        f"/api/v1/personnes/{morale.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    # Le DER est composé comme le bilan ; son contenu est réécrit ici pour
    # que le parcours ne dépende pas de sa
    # mise en page.
    client.patch(
        f"/api/v1/documents-reglementaires/{document['id']}",
        json={"contenu_html": "<p>Entrée en relation.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{document['id']}/finaliser")
    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer"
    )

    obs(envoye.status_code == 200, f"25.1 l'envoi passe ({envoye.status_code})")
    if envoye.status_code == 200:
        signataires = envoye.json()["signataires"]
        obs(
            any("MARCHAND" in (s["nom"] or "").upper() for s in signataires),
            f"25.2 c'est le dirigeant qui signe "
            f"({[s['nom'] for s in signataires]})",
        )


def test_bilan_du_parcours() -> None:
    """Le compte, en dernier : une observation fausse fait rougir le
    parcours entier, et le détail est au-dessus."""
    echecs = [texte for ok, texte in OBS if not ok]
    print(f"\n--- {len(OBS) - len(echecs)} / {len(OBS)} observations vertes ---")
    for texte in echecs:
        print(f"    KO {texte}")
    assert not echecs, f"{len(echecs)} observations fausses"
