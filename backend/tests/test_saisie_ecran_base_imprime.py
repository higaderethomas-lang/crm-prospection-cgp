"""Contrôle de la saisie : écran, base et bilan imprimé.

Aucune donnée saisie ne doit se perdre entre l'écran, la base et le bilan
imprimé. Quatre familles de cas, valeurs attendues posées à la main :

1. un montant LU PAR L'ÉCRAN (`montantEnNombre`, parseFloat) doit valoir la même
   chose au serveur (`depuis_saisie`) : les valeurs de l'écran sont figées dans
   la table (relevées sur `frontend/src/lib/formats.ts`) ;
2. aller-retour PUT puis GET : la clé revient telle qu'elle a été écrite, avec
   virgule française et espaces des milliers, et un champ vidé reste vidé ;
3. ce que l'aperçu du bilan imprime de chaque saisie (sous-chaîne attendue) ;
4. quelques sommes calculées à la main.

Un rouge est un constat sur l'application, pas une erreur de test.
"""

import html
import re
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services.montants import depuis_saisie
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne


# --------------------------------------------------------------------------
# 1. Un montant lu par l'écran est lu pareil par le serveur
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("saisie", "lu_par_l_ecran"),
    [
        ("1 234,56", 1234.56),
        ("1 234,56", 1234.56),
        ("1 234,56", 1234.56),
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("1234.56", 1234.56),
        ("1.234", 1.234),
        ("1,234", 1.234),
        ("-500", -500.0),
        ("+500", 500.0),
        ("12 000,", 12000.0),
        (",5", 0.5),
        ("1 2 3", 123.0),
        ("1 000 000", 1_000_000.0),
        ("1.000.000", 1_000_000.0),
        ("1,000,000", 1_000_000.0),
        ("  42  ", 42.0),
        ("4 2,5", 42.5),
        ("1 234,5 6", 1234.56),
        ("007", 7.0),
        ("1e3", 0.0),
        ("abc", 0.0),
        # Les saisies que la case de montant LAISSE passer (elle ne retire que
        # les espaces) : l'écran en lit le début, le serveur aussi (il lisait
        # zéro).
        ("500 €", 500.0),
        ("1 000 €/mois", 1000.0),
        ("5 %", 5.0),
        ("1_000", 1.0),
        ("10k", 10.0),
        ("1,5,5", 1.5),
        ("1'234", 1.0),
        ("500€", 500.0),
        ("−500", 0.0),
        ("(500)", 0.0),
        # `\d` de Python lisait les chiffres arabes et pleine chasse, que
        # `parseFloat` ne lit pas : 3 ici, 0 à l'écran.
        ("٣", 0.0),
        ("１２３", 0.0),
        # Le « + » de tête n'empêche pas de lire les
        # milliers, des deux côtés (l'écran lisait 1,234).
        ("+1.234.567", 1_234_567.0),
        ("+1.234,56", 1234.56),
        ("+1,234.56", 1234.56),
        ("+1,234,567", 1_234_567.0),
        ("-1.234,56", -1234.56),
    ],
)
def test_montant_serveur_egal_montant_ecran(saisie, lu_par_l_ecran):
    assert depuis_saisie(saisie) == pytest.approx(lu_par_l_ecran), repr(saisie)


# --------------------------------------------------------------------------
# Outils des familles 2 à 4
# --------------------------------------------------------------------------
def _fiche_vierge(prenom: str, nom: str) -> dict:
    return {"personne1": {"nom": nom, "prenom": prenom, "civilite": "M."}}


def _personne(session: SessionSql, prenom="Henri", nom="Bertin"):
    personne = make_personne(session, nom=nom, prenom=prenom, statut="client")
    session.flush()
    return personne


def _poser(client: TestClient, personne_id: uuid.UUID, donnees: dict) -> dict:
    lu = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale").json()
    reponse = client.put(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale",
        json={
            "donnees": donnees,
            "updated_at": lu["updated_at"],
            "bilan_personne_id": lu["bilan_personne_id"],
        },
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _relire(client: TestClient, personne_id: uuid.UUID) -> dict:
    return client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale").json()["donnees"]


def _texte_apercu(client: TestClient, personne_id: uuid.UUID) -> str:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/bilan-patrimonial/apercu")
    assert reponse.status_code == 200, reponse.text
    brut = reponse.json()["contenu_html"]
    brut = re.sub(r"<(style|script)[^>]*>.*?</\1>", "", brut, flags=re.S)
    brut = re.sub(r"<[^>]+>", " ", brut)
    brut = html.unescape(brut).replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", brut)


# --------------------------------------------------------------------------
# 2. Aller-retour PUT / GET, clés communes et état civil
# --------------------------------------------------------------------------
CLES_COMMUNES_A_VERBATIM = [
    ("loyerCharges", "1 200,50"),
    ("salariesDomicile", "3 000"),
    ("prevoyanceCharges", "900"),
    ("pensionsAlimentaires", "2 400,5"),
    ("impotRevenu", "14 500"),
    ("taxeFonciere", "1 100"),
    ("chargesEmprunt", "780,40"),
    ("autresCharges", "150"),
    ("autresChargesLibelle", "Cotisation club"),
    ("effortEpargneMensuel", "1 500,75"),
    ("epargnePrecaution", "20 000"),
    ("epargneDisponibleInvestir", "50 000"),
    ("liquidites", "12 345,67"),
    ("revenusFoyer", "127 500"),
    ("revenuFiscalReference", "98 765"),
    ("tmi", "30"),
    ("nbParts", "2.5"),
    ("ifiMontant", "3 400"),
    ("cehrMontant", "1 200"),
    ("adresse", "12 rue de la Paix"),
    ("codePostal", "75002"),
    ("ville", "Paris"),
    ("dateUnion", "14/06/2003"),
    ("ancienConjointNom", "Mercier"),
    ("ancienConjointPrenom", "Claude"),
    ("ancienConjointDateNaissance", "01/01/1950"),
    ("commentairePatrimoine", "Note patrimoine"),
    ("commentaireCharges", "Note charges"),
    ("commentaireRevenus", "Note revenus"),
    ("commentaireFiscalite", "Note fiscalité"),
    ("commentaireEtatCivil", "Note état civil"),
    ("commentairePatrimoinePro", "Note patrimoine professionnel"),
    ("commentaireSynthese", "Note de synthèse"),
    ("objectifsPrecisions", "Contexte, priorités"),
    ("situationMatrimoniale", "Pacsé(e)"),
    ("regimeMatrimonial", "PACS - indivision"),
    ("plafondEpargneRetraite", "4 500"),
    ("residencePrincipaleLocataire", True),
    ("loyerRP", "1 050"),
]


@pytest.mark.parametrize(("cle", "valeur"), CLES_COMMUNES_A_VERBATIM)
def test_cle_commune_revient_telle_qu_ecrite(client, session, cle, valeur):
    personne = _personne(session)
    donnees = {**_fiche_vierge("Henri", "BERTIN"), cle: valeur}
    _poser(client, personne.id, donnees)
    assert _relire(client, personne.id)[cle] == valeur


CLES_PERSONNELLES = [
    ("nomNaissance", "Guillot-Doucet"),
    ("lieuNaissance", "Omaha"),
    ("nationalite", "Américaine"),
    ("telephone", "06 12 34 56 78"),
    ("profession", "Directeur financier"),
    ("employeur", "Berkshire SAS"),
    ("secteurActivite", "Finance"),
    ("statutPro", "Dirigeant(e) de société"),
    ("ageDepartRetraite", "64"),
    ("ancienneProfession", "Gérant de fonds"),
    ("pensionRetraiteEstimee", "36 000"),
    ("residenceFiscale", "ue_eee"),
    ("residenceFiscaleAutreAdresse", True),
    ("adresseFiscale", "5 Avenue Foch"),
    ("codePostalFiscal", "75116"),
    ("villeFiscale", "Paris"),
    ("lieuDomicile", "Londres"),
    ("ppe", True),
    ("handicap", True),
    ("sousTutelle", True),
    ("pieceIdentite", "passeport"),
    ("numPiece", "12AB34567"),
    ("niveauEtudes", "bac_5"),
]


@pytest.mark.parametrize(("cle", "valeur"), CLES_PERSONNELLES)
def test_etat_civil_revient_tel_qu_ecrit(client, session, cle, valeur):
    personne = _personne(session)
    donnees = _fiche_vierge("Henri", "BERTIN")
    donnees["personne1"][cle] = valeur
    _poser(client, personne.id, donnees)
    assert _relire(client, personne.id)["personne1"][cle] == valeur


@pytest.mark.parametrize(
    "cle", ["loyerCharges", "impotRevenu", "effortEpargneMensuel", "epargnePrecaution",
            "revenusFoyer", "epargneDisponibleInvestir", "commentaireCharges", "ville"],
)
def test_un_champ_vide_reste_vide(client, session, cle):
    personne = _personne(session)
    _poser(client, personne.id, {**_fiche_vierge("Henri", "BERTIN"), cle: "12 000"})
    _poser(client, personne.id, {**_fiche_vierge("Henri", "BERTIN"), cle: ""})
    assert _relire(client, personne.id)[cle] == ""


# --------------------------------------------------------------------------
# 3. Ce que l'aperçu imprime de chaque saisie
# --------------------------------------------------------------------------
def _p1(**champs):
    base = _fiche_vierge("Henri", "BERTIN")
    base["personne1"].update(champs)
    return base


APERCU = [
    ("naissance et lieu", _p1(dateNaissance="12/03/1975", lieuNaissance="Omaha"), "12/03/1975 à Omaha"),
    ("nationalité", _p1(nationalite="Américaine"), "Américaine"),
    ("téléphone", _p1(telephone="06 12 34 56 78"), "06 12 34 56 78"),
    ("statut pro", _p1(statutPro="Salarié(e)"), "Salarié(e)"),
    ("profession", _p1(profession="Directeur financier"), "Directeur financier"),
    ("employeur", _p1(employeur="Berkshire SAS"), "Berkshire SAS"),
    ("âge de départ", _p1(statutPro="Salarié(e)", ageDepartRetraite="64"), "64 ans"),
    ("ancienne profession", _p1(statutPro="Retraité(e)", ancienneProfession="Gérant de fonds"), "Gérant de fonds"),
    # Stockée en €/an, imprimée en €/mois comme l'écran.
    ("pension estimée", _p1(statutPro="Retraité(e)", pensionRetraiteEstimee="36 000"), "3 000 € par mois"),
    ("adresse du foyer", {**_p1(), "adresse": "12 rue de la Paix", "codePostal": "75002", "ville": "Paris"}, "12 rue de la Paix, 75002 Paris"),
    ("situation", {**_p1(), "situationMatrimoniale": "Marié(e)", "regimeMatrimonial": "Communauté réduite aux acquêts"}, "Communauté réduite aux acquêts"),
    ("enfant à charge", {**_p1(), "enfants": [{"prenom": "Léa", "anneeNaissance": "05/05/2006", "aCharge": True}]}, "Léa (05/05/2006) - à charge"),
    ("impôt", {**_p1(), "impotRevenu": "14 500"}, "Impôt sur le revenu 14 500 €"),
    ("loyer d'habitation", {**_p1(), "loyerCharges": "1 200,50"}, "Loyer 1 201 €"),
    ("salarié à domicile", {**_p1(), "salariesDomicile": "3000"}, "Employé à domicile 3 000 €"),
    ("prévoyance", {**_p1(), "prevoyanceCharges": "900"}, "Prévoyance 900 €"),
    ("pension alimentaire", {**_p1(), "pensionsAlimentaires": "2 400"}, "2 400 €"),
    ("autre charge", {**_p1(), "autresChargesLignes": [{"id": "a1", "libelle": "Cotisation club", "montant": "1 800"}]}, "Autre : Cotisation club 1 800 €"),
    # La ligne imprime la somme de ses trois cases.
    ("autre charge à trois montants", {**_p1(), "autresChargesLignes": [{"id": "a2", "libelle": "Garde", "montant": "300", "montantPersonne1": "1 000", "montantPersonne2": "500"}]}, "Autre : Garde 1 800 €"),
    ("autre charge de Madame seule", {**_p1(), "autresChargesLignes": [{"id": "a3", "libelle": "Sport", "montant": "", "montantPersonne2": "700"}]}, "Autre : Sport 700 €"),
    ("capacité d'épargne", {**_p1(), "effortEpargneMensuel": "1 500,75"}, "Capacité d'épargne mensuelle 1 501 €"),
    ("épargne à investir", {**_p1(), "epargneDisponibleInvestir": "50 000"}, "Enveloppe confiée 50 000 €"),
    ("précaution souhaitée", {**_p1(), "epargnePrecaution": "20 000"}, "Épargne de précaution souhaitée 20 000 €"),
    ("déduction PER", {**_p1(), "dispositifsDeductions": [{"dispositif": "PER", "montant": "4 000", "anneeFin": ""}]}, "PER (4 000 €)"),
    ("réduction dons", {**_p1(), "dispositifsReductions": [{"dispositif": "Dons", "montant": "600", "anneeFin": ""}]}, "Dons (600 €)"),
    # Les donations d'avant ne s'impriment plus :
    # `test_bilan_imprime_saisies`.
    ("plafonds retraite", {**_p1(), "plafondsRetraiteAnnees": {"2026": "4 500", "2025": "4 400"}}, "8 900 €"),
    ("objectif en ligne", {**_p1(), "objectifs": [{"id": "o1", "libelle": "Préparer la transmission", "horizon": "Long terme", "montant": "100 000"}]}, "Préparer la transmission Long terme"),
    ("précisions objectifs", {**_p1(), "objectifsPrecisions": "Souhaite transmettre à sa fille"}, "Souhaite transmettre à sa fille"),
    ("commentaire charges", {**_p1(), "commentaireCharges": "Note charges"}, "Note charges"),
    ("commentaire revenus", {**_p1(), "commentaireRevenus": "Note revenus"}, "Note revenus"),
    ("commentaire patrimoine", {**_p1(), "commentairePatrimoine": "Note patrimoine"}, "Note patrimoine"),
    ("commentaire fiscalité", {**_p1(), "commentaireFiscalite": "Note fiscalité"}, "Note fiscalité"),
    ("commentaire état civil", {**_p1(), "commentaireEtatCivil": "Note identité"}, "Note identité"),
    ("revenus des deux membres", {**_p1(), "revenus": [
        {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires", "abattement": "auto", "periodicite": "annuelle", "recurrent": True, "montant_net": "85000,50"},
        {"id": "r2", "titulaire": "personne2", "categorie": "traitements_salaires", "abattement": "auto", "periodicite": "annuelle", "recurrent": True, "montant_net": "42500"},
    ]}, "Total 127 501 €"),
    ("assujetti IFI", {**_p1(), "ifi": True, "ifiMontant": "3 400"}, "3 400 €"),
    ("CEHR", {**_p1(), "cehr": True, "cehrMontant": "1 200"}, "1 200 €"),
    # Saisies que la fiche accepte et que le bilan imprimé ne montre nulle part :
    # constat (question produit ouverte).
    ("nom de naissance", _p1(nomNaissance="Guillot-Doucet"), "Guillot-Doucet"),
    ("secteur d'activité", _p1(secteurActivite="Finance"), "Finance"),
    ("adresse de résidence fiscale", _p1(residenceFiscaleAutreAdresse=True, adresseFiscale="5 Avenue Foch", codePostalFiscal="75116", villeFiscale="Paris"), "5 Avenue Foch"),
    # Le net « 60 000 € » tapé avec son signe est lu 60 000 à
    # l'écran, zéro au bilan.
    ("revenu net tapé avec €", {**_p1(), "revenus": [
        {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires", "abattement": "auto", "periodicite": "annuelle", "recurrent": True, "montant_net": "60 000 €"},
    ]}, "Total 60 000 €"),
    ("capacité tapée avec €", {**_p1(), "effortEpargneMensuel": "1 500 €"}, "Capacité d'épargne mensuelle 1 500 €"),
    ("précaution tapée avec €", {**_p1(), "epargnePrecaution": "30 000 €"}, "Épargne de précaution souhaitée 30 000 €"),
]


# Questions produit ouvertes : ces cas attendent une décision.
_RAISONS = {
    "impression_identite": "Question produit : nom de naissance, secteur d'activité et "
             "adresse de résidence fiscale doivent-ils s'imprimer au bilan ?",
    "saisie_isolee": "Question produit : une section dont seule une saisie isolée "
             "est renseignée (capacité, épargne à investir, précisions, "
             "commentaire) doit-elle s'imprimer ?",
}
_EN_ATTENTE = {
    "nom de naissance": "impression_identite", "secteur d'activité": "impression_identite",
    "adresse de résidence fiscale": "impression_identite", "capacité d'épargne": "saisie_isolee",
    "épargne à investir": "saisie_isolee", "précisions objectifs": "saisie_isolee",
    "commentaire charges": "saisie_isolee", "commentaire revenus": "saisie_isolee",
    "commentaire patrimoine": "saisie_isolee", "capacité tapée avec €": "saisie_isolee",
}
APERCU = [
    pytest.param(*cas, id=cas[0], marks=pytest.mark.skip(reason=_RAISONS[_EN_ATTENTE[cas[0]]]))
    if cas[0] in _EN_ATTENTE else pytest.param(*cas, id=cas[0])
    for cas in APERCU
]


@pytest.mark.parametrize(("libelle", "donnees", "attendu"), APERCU)
def test_l_apercu_imprime_la_saisie(client, session, libelle, donnees, attendu):
    personne = _personne(session)
    _poser(client, personne.id, donnees)
    assert attendu in _texte_apercu(client, personne.id), libelle


# --------------------------------------------------------------------------
# 4. Sommes calculées à la main
# --------------------------------------------------------------------------
def test_charges_courantes_somme_des_saisies(client, session):
    """14 500 + 1 200,50 + 3 000 + 900 = 19 600,50, imprimé 19 601 € ;
    5 101 € de récurrentes, 14 500 € de fiscalité."""
    personne = _personne(session)
    donnees = {**_p1(), "impotRevenu": "14 500", "loyerCharges": "1 200,50",
               "salariesDomicile": "3 000", "prevoyanceCharges": "900"}
    _poser(client, personne.id, donnees)
    texte = _texte_apercu(client, personne.id)
    assert "Charges récurrentes 5 101 €" in texte
    assert "Fiscalité 14 500 €" in texte
    assert "Total 19 601 €" in texte


def test_la_tmi_imprimee_n_est_jamais_calculee(client, session):
    """127 500 de revenus du foyer saisis à 3 parts
    situaient la tranche à 30 % ; la TMI vient désormais de l'avis, saisie
    par le CGP : sans saisie, un tiret, et une ancienne saisie des revenus
    du foyer n'est plus lue."""
    personne = _personne(session)
    donnees = {**_p1(), "revenusFoyer": "127 500", "nbParts": "3", "situationMatrimoniale": "Marié(e)"}
    _poser(client, personne.id, donnees)
    assert "Tranche marginale d'imposition 30 %" not in _texte_apercu(client, personne.id)
    _poser(client, personne.id, {**donnees, "tmi": "30%"})
    assert "Tranche marginale d'imposition 30 %" in _texte_apercu(client, personne.id)


@pytest.mark.skip(reason="Question produit : le serveur doit-il recalculer les "
                  "parts depuis situation et enfants (jumelle de partsFiscales), "
                  "nbParts n'étant qu'une surcharge ?")
def test_parts_fiscales_d_un_veuf_avec_un_enfant_a_charge(client, session):
    """Veuf, un enfant à charge : 2,5 parts (art. 194 CGI). Le serveur imprime
    `nbParts` tel que l'écran l'a écrit ; une fiche modifiée hors du formulaire
    (analyse de rendez-vous, lecture de pièces) garde le compte d'avant.
    Constat : ici nbParts absent, le bilan n'en recalcule aucun."""
    personne = _personne(session)
    donnees = {**_p1(), "situationMatrimoniale": "Veuf(ve)",
               "enfants": [{"prenom": "Léa", "anneeNaissance": "2008", "aCharge": True, "lien": "enfant"}],
               "personnesACharge": "1"}
    _poser(client, personne.id, donnees)
    assert "Parts fiscales 2,5" in _texte_apercu(client, personne.id)


def test_le_statut_du_conjoint_saisi_sur_la_fiche_survit_a_la_creation_de_sa_fiche(client, session):
    """« Dirigeant(e) de société » tapé dans l'onglet du conjoint
    (`personne2.statutPro` du porteur) ; une fois sa fiche créée et rattachée, le
    foyer sert un statut vide (`membres_bilan[].statut_pro`), et l'étiquette
    « Patrimoine professionnel » disparaît du menu."""
    bruno = make_personne(session, nom="Guillot", prenom="Bruno", statut="client")
    denis = make_personne(session, nom="Doucet", prenom="Denis", statut="client")
    make_foyer(session, bruno, denis)
    session.flush()
    donnees = _fiche_vierge("Bruno", "GUILLOT")
    donnees["personne2"] = {"nom": "Doucet", "prenom": "Denis", "statutPro": "Dirigeant(e) de société",
                            "profession": "Gérante", "employeur": "Doucet Conseil SAS"}
    make_fiche_patrimoniale(session, bruno, donnees)
    session.flush()
    lu = client.get(f"/api/v1/personnes/{bruno.id}/fiche-patrimoniale").json()
    statuts = {m["prenom"]: m["statut_pro"] for m in lu["membres_bilan"]}
    assert statuts["Denis"] == "Dirigeant(e) de société"


@pytest.mark.skip(reason="Question produit ouverte : le bloc Retraite lit des clés sans "
                  "écran ; rebrancher pensionRetraiteEstimee et "
                  "les pensions, réintroduire une saisie, ou retirer la phrase "
                  "« sera chiffré » ?")
def test_pension_estimee_d_un_retraite_nourrit_le_bloc_retraite(client, session):
    """La pension saisie dans Revenus (Info Retraite) et dans les
    revenus de pensions n'alimente pas `retraitePensions` (sans écran depuis la
    suppression de l'onglet Retraite) : le bloc imprime « Pensions
    perçues -»."""
    personne = _personne(session)
    donnees = _p1(statutPro="Retraité(e)", pensionRetraiteEstimee="36 000")
    donnees["revenus"] = [{"id": "r1", "titulaire": "personne1", "categorie": "pensions_retraites",
                           "abattement": "auto", "periodicite": "annuelle", "recurrent": True,
                           "montant_net": "36 000"}]
    _poser(client, personne.id, donnees)
    assert "Pensions perçues 36 000 €" in _texte_apercu(client, personne.id)


def test_creer_la_fiche_du_conjoint_recopie_ce_que_son_onglet_a_saisi(client, session):
    """Côté écriture : « Créer la fiche du conjoint » ne
    recopiait que téléphone, e-mail et date de naissance. Le statut, la
    profession, l'employeur, le lieu de naissance et l'âge de départ saisis
    dans l'onglet du conjoint suivent désormais sur SA fiche ; la fiche
    d'origine ne bouge pas."""
    bruno = make_personne(session, nom="Guillot", prenom="Bruno", statut="client")
    session.flush()
    donnees = _fiche_vierge("Bruno", "GUILLOT")
    donnees["situationMatrimoniale"] = "Marié(e)"
    donnees["personne2"] = {
        "nom": "Doucet", "prenom": "Denis", "statutPro": "Dirigeant(e) de société",
        "profession": "Gérante", "employeur": "Doucet Conseil SAS", "secteurActivite": "Conseil",
        "lieuNaissance": "Boston", "ageDepartRetraite": "67", "email": "denis@exemple.test",
    }
    make_fiche_patrimoniale(session, bruno, donnees)
    session.commit()
    reponse = client.post(
        f"/api/v1/personnes/{bruno.id}/foyer/conjoint",
        json={"civilite": "M.", "nom": "DOUCET", "prenom": "Denis"},
    )
    assert reponse.status_code == 201, reponse.text
    denis = uuid.UUID(reponse.json()["personne_id"])
    p1 = _relire(client, denis)["personne1"]
    assert p1["statutPro"] == "Dirigeant(e) de société"
    assert p1["profession"] == "Gérante"
    assert p1["employeur"] == "Doucet Conseil SAS"
    assert p1["secteurActivite"] == "Conseil"
    assert p1["lieuNaissance"] == "Boston"
    assert p1["ageDepartRetraite"] == "67"
    # L'identité reste celle de la ligne CRM : l'e-mail n'est pas recopié.
    assert "email" not in p1
    lu = client.get(f"/api/v1/personnes/{bruno.id}/fiche-patrimoniale").json()
    statuts = {m["prenom"]: m["statut_pro"] for m in lu["membres_bilan"]}
    assert statuts["Denis"] == "Dirigeant(e) de société"
    assert _relire(client, bruno.id)["personne2"]["profession"] == "Gérante"


def test_un_onglet_conjoint_d_un_autre_prenom_ne_se_recopie_pas(client, session):
    """Même garde que le bilan : un bloc qui nomme quelqu'un d'autre ne se
    prête pas au conjoint créé."""
    bruno = make_personne(session, nom="Guillot", prenom="Bruno", statut="client")
    session.flush()
    donnees = _fiche_vierge("Bruno", "GUILLOT")
    donnees["personne2"] = {"prenom": "Ivan", "profession": "Analyste"}
    make_fiche_patrimoniale(session, bruno, donnees)
    session.commit()
    reponse = client.post(
        f"/api/v1/personnes/{bruno.id}/foyer/conjoint",
        json={"civilite": "M.", "nom": "DOUCET", "prenom": "Denis"},
    )
    assert reponse.status_code == 201, reponse.text
    denis = uuid.UUID(reponse.json()["personne_id"])
    assert "profession" not in (_relire(client, denis).get("personne1") or {})
