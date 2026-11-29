"""Le bilan d'un couple est le même document, quelle que soit la fiche d'où
on le tire.

Foyer Denis TEXIER (porteur du bilan) et Lydie BARBIER. Tiré depuis Lydie :
- la rémunération de gérance de Denis, son assurance vie et son
  PEA étaient imprimés au nom de Lydie, le salaire de Lydie au nom de Denis.
  Le document plaçait la personne ouverte en rang 1, alors que les positions
  héritées (`personne1`, `personne2`) se lisent contre le PORTEUR du bilan,
  comme l'écran (`membres_bilan`) ;
- l'état civil de Lydie saisi sur la fiche de Denis (« Conjoint
  saisi sur cette fiche », lieu de naissance, employeur...) ne s'imprimait
  pas : seule sa propre fiche, vide sur ce foyer, était lue ;
- la situation familiale (régime, enfants) se lisait sur la fiche
  ouverte : « Situation matrimoniale - / Enfants - » depuis le conjoint, sur
  un document « à signer par les deux parties ».
"""

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale
from app.services import bilan_foyer
from app.services.rapports import bilan, donnees_bilan
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne


def _bloc(**champs) -> dict:
    return {"revenuAnnuel": "", **champs}


def _foyer(session: SessionSql):
    denis = make_personne(session, nom="Texier", prenom="Denis")
    lydie = make_personne(session, nom="Barbier", prenom="Lydie")
    make_foyer(session, denis, lydie)
    make_fiche_patrimoniale(session, denis, {
        "personne1": _bloc(
            civilite="M.", nom="Texier", prenom="Denis", lieuNaissance="Bordeaux",
            employeur="Manufacture Vercors",
        ),
        "personne2": _bloc(
            civilite="Mme", nom="Barbier", prenom="Lydie", lieuNaissance="Toulouse",
            nationalite="Française", employeur="Haubert AM", niveauEtudes="bac_5",
            assurancesDetenues="Prévoyance collective employeur",
            revenuAnnuel="95 000",
        ),
        "situationMatrimoniale": "Marié(e)",
        "regimeMatrimonial": "Séparation de biens",
        "enfants": [{"prenom": "Anne", "anneeNaissance": "2009", "aCharge": True}],
        "personnesACharge": "1",
        "placementsFinanciers": [
            {"type": "Assurance vie", "etablissement": "Assureur Suisse Exemple",
             "encours": "250 000", "attribution": "personne1"},
            {"type": "Compte-titres", "etablissement": "Banque Exemple",
             "encours": "42 000", "attribution": "personne2"},
        ],
        "revenus": [
            {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
             "libelle": "Rémunération de gérance", "montant_brut": "180 000"},
            {"id": "r2", "titulaire": "personne2", "categorie": "traitements_salaires",
             "libelle": "Salaire", "montant_brut": "95 000"},
        ],
        "liquidites": "10 000",
    })
    return denis, lydie


def _titulaires(donnees: bilan.Donnees) -> dict[str, str]:
    return {
        ligne["libelle"]: bilan._libelle_titulaire(ligne["titulaire"], donnees.identite, donnees.fiche)
        for ligne in donnees.revenus["lignes"]
    }


def test_les_revenus_vont_au_meme_membre_des_deux_portes(
    session: SessionSql, utilisateur_dev
) -> None:
    denis, lydie = _foyer(session)
    depuis_david = donnees_bilan.rassembler(session, utilisateur_dev, denis)
    depuis_leda = donnees_bilan.rassembler(session, utilisateur_dev, lydie)
    attendu = {"Rémunération de gérance": "Denis", "Salaire": "Lydie"}
    assert _titulaires(depuis_david) == attendu
    assert _titulaires(depuis_leda) == attendu


def test_les_placements_vont_au_meme_membre_des_deux_portes(
    session: SessionSql, utilisateur_dev
) -> None:
    denis, lydie = _foyer(session)
    for porte in (denis, lydie):
        html = bilan.construire_html(
            donnees_bilan.rassembler(session, utilisateur_dev, porte)
        )
        assureur_suisse = html[html.index("Assureur Suisse Exemple"):].split("</tr>")[0]
        compte_titres = html[html.index("Compte-titres"):].split("</tr>")[0]
        assert "Denis" in assureur_suisse and "Lydie" not in assureur_suisse, porte.prenom
        assert "Lydie" in compte_titres and "Denis" not in compte_titres, porte.prenom


def test_le_porteur_du_bilan_est_nomme_en_tete_des_deux_portes(
    session: SessionSql, utilisateur_dev
) -> None:
    denis, lydie = _foyer(session)
    for porte in (denis, lydie):
        donnees = donnees_bilan.rassembler(session, utilisateur_dev, porte)
        assert [m.prenom for m in donnees.identite.membres] == ["Denis", "Lydie"]
        assert donnees.fiche["personne1"]["employeur"] == "Manufacture Vercors"


def test_l_etat_civil_du_conjoint_saisi_chez_le_porteur_s_imprime(
    session: SessionSql, utilisateur_dev
) -> None:
    denis, lydie = _foyer(session)
    for porte in (denis, lydie):
        bloc = donnees_bilan.rassembler(session, utilisateur_dev, porte).fiche["personne2"]
        assert bloc["lieuNaissance"] == "Toulouse", porte.prenom
        assert bloc["employeur"] == "Haubert AM"
        assert bloc["nationalite"] == "Française"
        assert bloc["niveauEtudes"] == "bac_5"
        assert bloc["assurancesDetenues"] == "Prévoyance collective employeur"


def test_la_fiche_propre_du_conjoint_prime_sur_la_saisie_chez_le_porteur(
    session: SessionSql, utilisateur_dev
) -> None:
    denis, lydie = _foyer(session)
    make_fiche_patrimoniale(session, lydie, {
        "personne1": _bloc(nom="Barbier", prenom="Lydie", employeur="Man Group"),
    })
    bloc = donnees_bilan.rassembler(session, utilisateur_dev, lydie).fiche["personne2"]
    assert bloc["employeur"] == "Man Group"
    assert bloc["lieuNaissance"] == "Toulouse"


def test_le_revenu_declare_ne_se_lit_que_sur_la_ligne_du_membre(
    session: SessionSql, utilisateur_dev
) -> None:
    """Le revenu du conjoint vient de SA ligne, comme à l'écran
    (`membres_bilan.revenu_annuel`) : le combler depuis la saisie du porteur
    ferait un total du foyer que l'écran n'affiche pas."""
    denis, _ = _foyer(session)
    bloc = donnees_bilan.rassembler(session, utilisateur_dev, denis).fiche["personne2"]
    assert bloc.get("revenuAnnuel", "") == ""


def test_un_bloc_au_nom_d_un_autre_ne_comble_rien(
    session: SessionSql, utilisateur_dev
) -> None:
    """Un « conjoint saisi sur cette fiche » qui n'est pas le membre du foyer
    (saisie d'avant le rattachement) ne lui prête pas son état civil."""
    denis, lydie = _foyer(session)
    donnees = dict(session.get(FichePatrimoniale, denis.id).donnees)
    donnees["personne2"] = {**donnees["personne2"], "prenom": "Karine", "nom": "Ferrand"}
    make_fiche_patrimoniale(session, denis, donnees)
    bloc = donnees_bilan.rassembler(session, utilisateur_dev, lydie).fiche["personne2"]
    assert not bloc.get("lieuNaissance")
    assert not bloc.get("employeur")


def test_la_famille_du_couple_est_la_meme_des_deux_portes(
    session: SessionSql, utilisateur_dev
) -> None:
    denis, lydie = _foyer(session)
    for porte in (denis, lydie):
        fiche = donnees_bilan.rassembler(session, utilisateur_dev, porte).fiche
        assert fiche["situationMatrimoniale"] == "Marié(e)", porte.prenom
        assert fiche["regimeMatrimonial"] == "Séparation de biens"
        assert [e["prenom"] for e in fiche["enfants"]] == ["Anne"]
        assert fiche["personnesACharge"] == "1"


def test_la_famille_saisie_chez_le_conjoint_seul_s_imprime_aussi(
    session: SessionSql, utilisateur_dev
) -> None:
    """Le porteur n'a rien dit de la famille, le conjoint l'a saisie sur sa
    fiche : c'est elle qui s'imprime, des deux portes."""
    denis, lydie = _foyer(session)
    donnees = dict(session.get(FichePatrimoniale, denis.id).donnees)
    for cle in ("situationMatrimoniale", "regimeMatrimonial", "personnesACharge"):
        donnees[cle] = ""
    donnees["enfants"] = []
    make_fiche_patrimoniale(session, denis, donnees)
    make_fiche_patrimoniale(session, lydie, {
        "personne1": _bloc(nom="Barbier", prenom="Lydie"),
        "situationMatrimoniale": "Pacsé(e)",
    })
    for porte in (denis, lydie):
        fiche = donnees_bilan.rassembler(session, utilisateur_dev, porte).fiche
        assert fiche["situationMatrimoniale"] == "Pacsé(e)", porte.prenom


def test_une_situation_videe_ne_ressuscite_pas_d_une_autre_ligne(
    session: SessionSql, utilisateur_dev
) -> None:
    """Défaut corrigé : vider le régime depuis la fiche du conjoint laissait
    l'ancienne valeur sur sa ligne, et elle revenait à la relecture."""
    denis, lydie = _foyer(session)
    make_fiche_patrimoniale(session, lydie, {
        "personne1": _bloc(nom="Barbier", prenom="Lydie"),
        "regimeMatrimonial": "Séparation de biens",
    })
    with bilan_foyer.ecrire_bilan(session, utilisateur_dev, lydie) as ecriture:
        assert ecriture.donnees["regimeMatrimonial"] == "Séparation de biens"
        ecriture.donnees["situationMatrimoniale"] = "Célibataire"
        ecriture.donnees["regimeMatrimonial"] = ""
    session.flush()
    for porte in (denis, lydie):
        lu = bilan_foyer.lire_bilan(session, utilisateur_dev, porte)
        assert lu["regimeMatrimonial"] == "", porte.prenom
        assert lu["situationMatrimoniale"] == "Célibataire"


def test_la_situation_du_conjoint_se_reprend_avant_toute_ecriture(
    session: SessionSql, utilisateur_dev
) -> None:
    """Un foyer ancien : la référence ne porte pas la situation."""
    denis, lydie = _foyer(session)
    donnees = dict(session.get(FichePatrimoniale, denis.id).donnees)
    donnees["situationMatrimoniale"] = ""
    make_fiche_patrimoniale(session, denis, donnees)
    make_fiche_patrimoniale(session, lydie, {"situationMatrimoniale": "Pacsé(e)"})
    for porte in (denis, lydie):
        assert bilan_foyer.lire_bilan(session, utilisateur_dev, porte)["situationMatrimoniale"] == "Pacsé(e)"
