"""Le groupe de sociétés du dirigeant dans les variables des gabarits (sans
elles, le bilan remis au client n'avait pas le groupe)."""

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale
from app.models.organisation import Utilisateur
from tests.socle import ID_UTILISATEUR_DEV
from app.services import societes_fiche
from app.services.reglementaire import synthese_societes, variables_de_rendu
from tests.factories import make_personne

SOCIETES = [
    {"id": "s2", "nom": "Bellerive Gestion", "forme": "SAS", "nature": "exploitation", "parts": "100",
     "detenuPar": "s1", "valorisation": "1 200 000", "mandatExerce": "Président",
     "statutSocialDirigeant": "Assimilé salarié (président de SAS/SASU, gérant minoritaire, PDG de SA)",
     "remunerationDirigeant": "80 000", "dividendesPercus": "20000"},
    {"id": "s1", "nom": "Bellerive Holding", "forme": "SARL", "nature": "holding", "parts": "60",
     "detenuPar": "", "valorisation": "2000000,50", "mandatExerce": "Gérant",
     "statutSocialDirigeant": "TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)",
     "remunerationDirigeant": "", "dividendesPercus": "50 000"},
]


def test_la_synthese_dit_la_detention_et_les_totaux(session: SessionSql) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    synthese = synthese_societes({"societes": SOCIETES}, personne)
    assert synthese["nombre"] == 2
    # Holding d'abord, comme à l'écran.
    assert [l["nom"] for l in synthese["lignes"]] == ["Bellerive Holding", "Bellerive Gestion"]
    assert synthese["lignes"][0]["detenue_par"] == "En direct (Pascal LAMBERT)"
    assert synthese["lignes"][1]["detenue_par"] == "Bellerive Holding"
    assert synthese["valorisation_totale"] == 3200000.5
    assert synthese["remuneration_totale"] == 80000.0
    assert synthese["dividendes_totaux"] == 70000.0


def test_deux_liens_de_detention_se_nomment_et_se_totalisent(session: SessionSql) -> None:
    """La holding en détient 95 % et la personne physique 5 % en direct.
    La colonne nomme les deux, la part est le
    total, et c'est ce total qui fait la quote-part."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    societes = [
        {"id": "s1", "nom": "Bellerive Holding", "nature": "holding", "parts": "100",
         "valorisation": "1 000 000"},
        {"id": "s2", "nom": "Bellecour Immobilier", "detenuPar": "s1", "parts": "95",
         "autresDetenteurs": [{"detenuPar": "", "parts": "5"}], "valorisation": "500 000"},
    ]
    synthese = synthese_societes({"societes": societes}, personne)
    sci = synthese["lignes"][1]
    assert sci["detenue_par"] == "Bellerive Holding 95 % · En direct (Pascal LAMBERT) 5 %"
    assert sci["part_detenue"] == "100"


def test_sous_le_statut_aucun_la_remuneration_ne_compte_pas(session: SessionSql) -> None:
    """« Aucun » dit qu'il n'y a ni rémunération ni facturation. Un
    montant resté dans la case n'entre pas dans le total."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    societes = [
        {"id": "s1", "nom": "Bellerive Holding", "statutSocialDirigeant": "Aucun",
         "remunerationDirigeant": "10 000", "dividendesPercus": "4 000"},
    ]
    synthese = synthese_societes({"societes": societes}, personne)
    assert synthese["remuneration_totale"] == 0.0
    assert synthese["dividendes_totaux"] == 4000.0


def test_en_direct_nomme_le_membre_que_l_attribution_designe(session: SessionSql) -> None:
    """« En direct (Pascal LAMBERT) » sortait sur la
    société du conjoint. La racine suit l'attribution : le membre,
    ou le foyer entier quand elle est commune ou qu'on ne sait pas."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    detenteurs = societes_fiche.Detenteurs.des_membres(
        [(str(personne.id), "Pascal", "Lambert"), ("p-vasseur", "Géraldine", "Vasseur")]
    )
    societes = [
        {"id": "s1", "nom": "Lambert Famille", "parts": "100", "attribution": "personne1"},
        {"id": "s2", "nom": "Vasseur Pharma", "parts": "100", "attribution": "personne2"},
        {"id": "s3", "nom": "Bellecour Immobilier", "parts": "100",
         "attribution": "personne:p-vasseur"},
        {"id": "s4", "nom": "Bellerive Gestion", "parts": "100", "attribution": "Commun"},
        {"id": "s5", "nom": "Haubert AM", "parts": "100", "attribution": "Madame"},
    ]
    lignes = synthese_societes({"societes": societes}, personne, detenteurs)["lignes"]
    assert [l["detenue_par"] for l in lignes] == [
        "En direct (Pascal LAMBERT)",
        "En direct (Géraldine VASSEUR)",
        "En direct (Géraldine VASSEUR)",
        "En direct (Pascal LAMBERT et Géraldine VASSEUR)",
        "En direct (Pascal LAMBERT et Géraldine VASSEUR)",
    ]
    # Sans membres connus, la personne seule, comme avant.
    seule = synthese_societes({"societes": societes[1:2]}, personne)
    assert seule["lignes"][0]["detenue_par"] == "En direct (Pascal LAMBERT)"


def test_les_variables_de_rendu_portent_la_synthese(session: SessionSql) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    session.add(FichePatrimoniale(personne_id=personne.id, donnees={"societes": SOCIETES}))
    session.flush()
    utilisateur = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    variables = variables_de_rendu(session, utilisateur, personne.id, personne)
    assert variables["synthese_societes"]["nombre"] == 2
    assert variables["fiche"]["societes"][0]["nom"] == "Bellerive Gestion"


def test_sans_societe_la_synthese_est_vide(session: SessionSql) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    assert synthese_societes({}, personne) == {
        "nombre": 0, "lignes": [], "valorisation_totale": 0,
        "remuneration_totale": 0, "dividendes_totaux": 0,
    }
