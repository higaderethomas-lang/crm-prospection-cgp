"""Évaluation de la conformité du cabinet : statuts, contrôles légaux, formation, score."""

from datetime import date, datetime, timezone
from decimal import Decimal

from app.models.conformite_cabinet import PieceCabinet
from app.services.cadre_conseil import RAISONS_COMBINAISON
from app.services.conformite_cabinet.evaluation import controles_legaux, evaluer
from tests.factories import make_assureur, make_cabinet, make_utilisateur

AUJOURDHUI = date(2026, 11, 2)


def _cabinet(session, *agrements, **champs):
    cabinet = make_cabinet(session)
    for a in agrements:
        setattr(cabinet, f"agrement_{a}", True)
    for cle, valeur in champs.items():
        setattr(cabinet, cle, valeur)
    session.flush()
    return cabinet


def _piece(session, cabinet, type_piece, etat="validee", **champs):
    piece = PieceCabinet(
        cabinet_id=cabinet.id,
        type_piece=type_piece,
        etat=etat,
        fichier_cle=f"pieces-cabinet/{type_piece}.pdf",
        nom_fichier=f"{type_piece}.pdf",
        mime="application/pdf",
        taille_octets=10,
        depose_le=champs.pop("depose_le", datetime(2026, 3, 1, tzinfo=timezone.utc)),
        **champs,
    )
    session.add(piece)
    session.flush()
    return piece


def _ligne(evaluation, code):
    for bloc in evaluation.blocs:
        for ligne in bloc.lignes:
            if ligne.code == code:
                return ligne
    return None


RC_OK = {"montant_sinistre": 1_500_000, "montant_annee": 2_000_000}


def test_sans_agrement_rien_a_compter(session):
    cabinet = _cabinet(session)
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert ev.verdict == "a_declarer"
    assert ev.total == 0
    assert ev.blocs == []


def test_piece_absente_manquante(session):
    cabinet = _cabinet(session, "coa")
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert _ligne(ev, "rc_pro").statut == "manquant"
    assert ev.verdict == "non_conforme"


def test_expire_aujourd_hui_a_renouveler_hier_perime(session):
    cabinet = _cabinet(session, "coa")
    piece = _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 11, 2))
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "a_renouveler"
    piece.date_expiration = date(2026, 11, 1)
    session.flush()
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "perime"


def test_60_jours_borne(session):
    cabinet = _cabinet(session, "coa")
    piece = _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2027, 1, 1))
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "a_renouveler"
    piece.date_expiration = date(2027, 1, 2)
    session.flush()
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "conforme"


def test_habilitation_carte_t_par_personne_61_jours(session):
    """Carte T portée par la structure qui habilite : une attestation
    d'habilitation par personne, « à renouveler » à 61 jours (2 mois, délai
    de la carte T)."""
    cabinet = _cabinet(session, "carte_t")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    conseiller = make_utilisateur(session, cabinet, role="conseiller", nom="Martin", prenom="Sophie")
    piece = _piece(
        session, cabinet, "attestation_habilitation", utilisateur_id=titulaire.id,
        date_expiration=date(2027, 1, 2),
    )
    ev = evaluer(session, cabinet, AUJOURDHUI)
    ligne = _ligne(ev, "attestation_habilitation")
    assert ligne.libelle == "Attestation d'habilitation (carte T)"
    assert ligne in [b for b in ev.blocs if b.code == "carte_t"][0].lignes
    par_nom = {d["libelle"]: d for d in ligne.detail}
    assert par_nom["Paul Dupont"]["statut"] == "a_renouveler"
    assert par_nom["Sophie Martin"]["statut"] == "manquant"
    assert par_nom["Sophie Martin"]["utilisateur_id"] == conseiller.id
    assert ligne.statut == "manquant"
    piece.date_expiration = date(2027, 1, 3)
    session.flush()
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "attestation_habilitation")
    assert {d["libelle"]: d["statut"] for d in ligne.detail}["Paul Dupont"] == "conforme"


def test_carte_t_seule_habilitation_et_formation(session):
    """Un cabinet carte T seule (improbable) ne doit que l'habilitation et la
    formation immobilière : ni socle, ni RC pro, ni bloc conseil."""
    cabinet = _cabinet(session, "carte_t")
    ev = evaluer(session, cabinet, AUJOURDHUI)
    codes = [l.code for b in ev.blocs for l in b.lignes]
    assert codes == ["attestation_habilitation", "formation_carte_t"]
    assert [b.code for b in ev.blocs] == ["carte_t"]


def test_coa_et_carte_t_blocs(session):
    cabinet = _cabinet(session, "coa", "carte_t")
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert [b.code for b in ev.blocs] == ["socle", "coa", "carte_t", "conseil"]
    carte_t = [b for b in ev.blocs if b.code == "carte_t"][0]
    assert [l.code for l in carte_t.lignes] == ["attestation_habilitation", "formation_carte_t"]
    socle = [b for b in ev.blocs if b.code == "socle"][0]
    assert {l.code for l in socle.lignes} == {"kbis", "statuts", "organigramme", "casier_judiciaire"}


def test_annuelle_sans_expiration_date_du_document_plus_12_mois(session):
    """Une pièce annuelle sans expiration vaut un an à
    compter de son document (jour clampé), plus le 31 décembre."""
    cabinet = _cabinet(session, "coa")
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_document=date(2025, 6, 1))
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "perime"
    _piece(session, cabinet, "registre_rgpd", date_document=date(2026, 11, 2))
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "registre_rgpd")
    assert ligne.date_expiration == date(2027, 11, 2)
    assert ligne.statut == "conforme"
    _piece(session, cabinet, "politique_conflits", date_document=date(2024, 2, 29))
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "politique_conflits").date_expiration == date(2025, 2, 28)


def test_annuelle_sans_date_repli_sur_le_jour_de_depot_a_paris(session):
    """Sans date de document, le jour de dépôt À PARIS : 23 h 30 UTC le 28
    février est déjà le 1er mars à Paris."""
    cabinet = _cabinet(session, "coa")
    _piece(
        session, cabinet, "registre_rgpd",
        depose_le=datetime(2026, 2, 28, 23, 30, tzinfo=timezone.utc),
    )
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "registre_rgpd").date_expiration == date(2027, 3, 1)


def test_kbis_juge_au_depot_et_valable_un_an(session):
    """« Moins de 3 mois » se juge au dépôt (validation),
    pas aujourd'hui ; la pièce vaut ensuite un an."""
    cabinet = _cabinet(session, "coa")
    valide_le = datetime(2026, 3, 1, 10, tzinfo=timezone.utc)
    kbis = _piece(
        session, cabinet, "kbis", date_document=date(2026, 1, 10),
        date_expiration=date(2027, 1, 10), valide_le=valide_le,
    )
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "kbis")
    assert (ligne.statut, ligne.raisons) == ("conforme", [])
    kbis.date_document = date(2025, 11, 1)
    session.flush()
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "kbis")
    assert ligne.statut == "non_conforme"
    assert ligne.raisons == ["Kbis de plus de 3 mois au dépôt"]


def test_rc_pro_sous_le_seuil_coa(session):
    cabinet = _cabinet(session, "coa")
    _piece(
        session,
        cabinet,
        "rc_pro",
        valeurs={"montant_sinistre": 1_000_000, "montant_annee": 2_000_000},
        date_expiration=date(2027, 6, 1),
    )
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro")
    assert ligne.statut == "non_conforme"
    assert ligne.raisons == ["Garantie 1 000 000 € par sinistre < 1 500 000 € exigés (COA)"]


def test_controles_legaux_garantie_orias_kbis(session):
    cabinet = _cabinet(session, "coa")
    assert controles_legaux("garantie_financiere", {"montant": 100_000}, cabinet, ["coa"], AUJOURDHUI) == [
        "Garantie financière 100 000 € < 115 000 € exigés (COA)"
    ]
    assert controles_legaux("garantie_financiere", {"montant": 115_000}, cabinet, ["coa"], AUJOURDHUI) == []
    # ORIAS : seule la catégorie COA se contrôle ; une catégorie CIF ou IOBSP
    # lue sur l'attestation ne compte pour rien.
    assert controles_legaux(
        "attestation_orias", {"categories": ["cif"]}, cabinet, ["coa"], AUJOURDHUI
    ) == ["Attestation ORIAS : catégorie COA absente"]
    assert controles_legaux(
        "attestation_orias", {"categories": ["COA"]}, cabinet, ["coa"], AUJOURDHUI
    ) == []
    # Kbis : 3 mois pleins le 2026-08-02 pour un dépôt du jour, au-delà trop vieux.
    vieux = _piece(session, cabinet, "kbis", date_document=date(2026, 8, 1))
    assert controles_legaux("kbis", {}, cabinet, ["coa"], AUJOURDHUI, vieux.date_document) == [
        "Kbis de plus de 3 mois au dépôt"
    ]
    assert controles_legaux("kbis", {}, cabinet, ["coa"], AUJOURDHUI, date(2026, 8, 2)) == []
    # Jugé au jour du dépôt quand il est donné.
    assert controles_legaux(
        "kbis", {}, cabinet, ["coa"], AUJOURDHUI, date(2026, 8, 1), date_depot=date(2026, 9, 1)
    ) == []
    assert controles_legaux(
        "casier_judiciaire", {}, cabinet, ["coa"], AUJOURDHUI, date(2026, 8, 1)
    ) == ["Casier judiciaire de plus de 3 mois au dépôt"]


def test_kbis_d_un_autre_cabinet(session):
    """Un Kbis d'un autre SIREN passait sans alerte."""
    cabinet = _cabinet(session, "coa")
    cabinet.siren = "901234567"
    assert controles_legaux(
        "kbis", {"siren": "912 345 678"}, cabinet, ["coa"], AUJOURDHUI, date(2026, 10, 15)
    ) == ["Kbis d'un autre SIREN (912345678 au lieu de 901234567)"]
    assert controles_legaux(
        "kbis", {"siren": "901 234 567"}, cabinet, ["coa"], AUJOURDHUI, date(2026, 10, 15)
    ) == []
    # Un SIRET lu se compare sur son SIREN.
    assert controles_legaux(
        "kbis", {"siren": "901 234 567 00012"}, cabinet, ["coa"], AUJOURDHUI, date(2026, 10, 15)
    ) == []
    # SIREN non lu, ou fiche sans SIREN : rien à comparer.
    assert controles_legaux("kbis", {}, cabinet, ["coa"], AUJOURDHUI, date(2026, 10, 15)) == []
    cabinet.siren = None
    assert controles_legaux(
        "kbis", {"siren": "912345678"}, cabinet, ["coa"], AUJOURDHUI, date(2026, 10, 15)
    ) == []


def test_un_brouillon_ne_compte_pas(session):
    cabinet = _cabinet(session, "coa")
    _piece(session, cabinet, "rc_pro", etat="lue", valeurs=RC_OK, date_expiration=date(2027, 6, 1))
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "manquant"


def test_agrement_retire_sort_du_score_puis_revient(session):
    cabinet = _cabinet(session, "coa", "carte_t")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    _piece(session, cabinet, "attestation_habilitation", utilisateur_id=titulaire.id)
    avant = evaluer(session, cabinet, AUJOURDHUI)
    assert _ligne(avant, "attestation_habilitation").statut == "conforme"
    cabinet.agrement_carte_t = False
    session.flush()
    sans = evaluer(session, cabinet, AUJOURDHUI)
    assert _ligne(sans, "attestation_habilitation") is None
    assert sans.total < avant.total
    cabinet.agrement_carte_t = True
    session.flush()
    retour = evaluer(session, cabinet, AUJOURDHUI)
    assert _ligne(retour, "attestation_habilitation").statut == "conforme"
    assert retour.total == avant.total


# Avant le 1er octobre : l'année en cours n'est pas encore « à compléter ».
SEPTEMBRE = date(2026, 9, 15)


def test_formation_par_personne(session):
    """L'année jugée est l'année civile précédente (2025
    pour 2026), obligation close."""
    cabinet = _cabinet(session, "coa")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    conseiller = make_utilisateur(session, cabinet, role="conseiller", nom="Martin", prenom="Sophie")
    _piece(
        session, cabinet, "formation", utilisateur_id=titulaire.id, heures=Decimal("15"),
        date_document=date(2025, 5, 1), statuts_couverts=["coa", "carte_t"],
    )
    _piece(
        session, cabinet, "formation", utilisateur_id=conseiller.id, heures=Decimal("4"),
        date_document=date(2025, 5, 1), statuts_couverts=["coa"],
    )
    ligne = _ligne(evaluer(session, cabinet, SEPTEMBRE), "formation_coa")
    assert ligne.statut == "incomplet"
    assert ligne.libelle == "Formation COA 2025 : 1 personne sur 2 à 15 h"
    assert len(ligne.detail) == 2
    martin = [d for d in ligne.detail if d["libelle"] == "Sophie Martin"][0]
    assert martin["raisons"] == ["4 h sur 15 h en 2025"]
    # Une attestation couvrant coa et carte_t compte pour les deux.
    cabinet.agrement_carte_t = True
    session.flush()
    ev = evaluer(session, cabinet, SEPTEMBRE)
    assert {l.code for b in ev.blocs for l in b.lignes if l.code.startswith("formation_")} == {
        "formation_coa", "formation_carte_t",
    }
    carte_t = _ligne(ev, "formation_carte_t")
    assert carte_t.statut == "incomplet"  # le conseiller n'a que 4 h de COA seul
    assert carte_t.libelle == "Formation Carte T 2025 : 1 personne sur 2 à 14 h"
    titulaire_t = [d for d in carte_t.detail if d["libelle"] == "Paul Dupont"][0]
    assert titulaire_t["statut"] == "conforme"


def test_formation_annee_en_cours_en_progression(session):
    """Les heures de l'année en cours ne jugent pas : elles s'affichent en
    progression dans le détail."""
    cabinet = _cabinet(session, "coa")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    _piece(
        session, cabinet, "formation", utilisateur_id=titulaire.id, heures=Decimal("15"),
        date_document=date(2025, 5, 1), statuts_couverts=["coa"],
    )
    _piece(
        session, cabinet, "formation", utilisateur_id=titulaire.id, heures=Decimal("6"),
        date_document=date(2026, 5, 1), statuts_couverts=["coa"],
    )
    ligne = _ligne(evaluer(session, cabinet, SEPTEMBRE), "formation_coa")
    assert ligne.statut == "conforme"
    assert ligne.detail[0]["progression"] == "2026 : 6 h sur 15 h"


def test_formation_a_completer_a_partir_du_1er_octobre(session):
    """Du 1er octobre au 31 décembre, une année en cours sous le seuil passe
    `a_renouveler` (compte conforme, alerte), raison « À compléter avant le
    31/12 »."""
    cabinet = _cabinet(session, "coa")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    _piece(
        session, cabinet, "formation", utilisateur_id=titulaire.id, heures=Decimal("15"),
        date_document=date(2025, 5, 1), statuts_couverts=["coa"],
    )
    ev = evaluer(session, cabinet, date(2026, 10, 1))
    ligne = _ligne(ev, "formation_coa")
    assert ligne.statut == "a_renouveler"
    assert ligne.detail[0]["statut"] == "a_renouveler"
    assert ligne.detail[0]["raisons"] == ["À compléter avant le 31/12"]
    assert ligne.libelle == "Formation COA 2025 : 1 personne sur 1 à 15 h"
    bloc = [b for b in ev.blocs if b.code == "coa"][0]
    assert ligne in bloc.lignes and bloc.conformes >= 1
    _piece(
        session, cabinet, "formation", utilisateur_id=titulaire.id, heures=Decimal("15"),
        date_document=date(2026, 6, 1), statuts_couverts=["coa"],
    )
    assert _ligne(evaluer(session, cabinet, date(2026, 10, 1)), "formation_coa").statut == "conforme"


def test_carte_t_triennale(session):
    """Trois années civiles finissant par l'année jugée (2023-2025 en 2026)."""
    cabinet = _cabinet(session, "carte_t")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="Dupont", prenom="Paul")
    for annee, h in ((2023, "20"), (2024, "15"), (2025, "10")):
        _piece(
            session, cabinet, "formation", utilisateur_id=titulaire.id, heures=Decimal(h),
            date_document=date(annee, 5, 1), statuts_couverts=["carte_t"],
        )
    assert _ligne(evaluer(session, cabinet, SEPTEMBRE), "formation_carte_t").statut == "conforme"


def test_bloc_conseil_cadre_par_defaut(session):
    cabinet = _cabinet(
        session, "coa", categorie_orias_assurance="coa", categorie_courtier="b", niveau_conseil=1
    )
    make_assureur(session, perimetre_cabinet=cabinet.id)
    ev = evaluer(session, cabinet, AUJOURDHUI)
    bloc = [b for b in ev.blocs if b.code == "conseil"][0]
    assert bloc.libelle == "Catégorie et niveau de conseil"
    assert {l.code for l in bloc.lignes} == {"cadre_declare", "combinaison", "assureurs_der"}
    assert all(l.statut == "conforme" for l in bloc.lignes)
    assert bloc.conformes == bloc.total == 3


def test_c_niveau_1_en_base_ligne_rouge(session):
    cabinet = _cabinet(
        session, "coa", categorie_orias_assurance="coa", categorie_courtier="c", niveau_conseil=1
    )
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "combinaison")
    assert ligne.statut == "non_conforme"
    assert ligne.raisons == [RAISONS_COMBINAISON["incoherent"]]


def test_categorie_c_sans_liste_33_pct(session):
    cabinet = _cabinet(
        session, "coa", categorie_orias_assurance="coa", categorie_courtier="c", niveau_conseil=2
    )
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert _ligne(ev, "assureurs_33_pct").statut == "manquant"
    analyse = _ligne(ev, "analyse_marche")
    assert analyse.statut == "manquant"
    bloc = [b for b in ev.blocs if b.code == "conseil"][0]
    assert analyse in bloc.lignes


def test_cadre_non_declare_manquant_et_assureurs_der_vide(session):
    cabinet = _cabinet(session, "coa", categorie_courtier="b", niveau_conseil=1)
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert _ligne(ev, "cadre_declare").statut == "manquant"
    assert _ligne(ev, "assureurs_der").statut == "manquant"


def test_mia_cadre_mandant(session):
    cabinet = _cabinet(
        session, "coa", categorie_orias_assurance="mia", categorie_courtier="a", niveau_conseil=1
    )
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "cadre_mandant")
    assert ligne.statut == "non_conforme"


def test_carte_t_seule_pas_de_bloc_conseil(session):
    cabinet = _cabinet(session, "carte_t")
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert "conseil" not in [b.code for b in ev.blocs]


def test_score_compte_conforme_et_a_renouveler(session):
    cabinet = _cabinet(session, "coa")
    _piece(session, cabinet, "registre_rgpd")
    _piece(session, cabinet, "statuts", date_expiration=date(2026, 12, 1))
    ev = evaluer(session, cabinet, AUJOURDHUI)
    assert ev.conformes == 2
    assert ev.total == sum(len(b.lignes) for b in ev.blocs)


def test_convention_partenaire_par_assureur(session):
    cabinet = _cabinet(session, "coa")
    a1 = make_assureur(session, nom="Assureur Un", perimetre_cabinet=cabinet.id)
    make_assureur(session, nom="Assureur Deux", perimetre_cabinet=cabinet.id)
    _piece(session, cabinet, "conventions_partenaires", assureur_id=a1.id)
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "conventions_partenaires")
    assert ligne.statut == "manquant"
    assert sorted(d["statut"] for d in ligne.detail) == ["conforme", "manquant"]
    # Le détail désigne l'assureur : le geste de dépôt s'y adresse.
    assert {d["assureur_id"] for d in ligne.detail if d["statut"] == "conforme"} == {a1.id}


def test_formation_detail_porte_l_utilisateur_id(session):
    """Les alertes d'échéance préviennent la personne dont la formation est
    incomplète : le détail de la ligne la désigne."""
    cabinet = _cabinet(session, "coa")
    conseiller = make_utilisateur(session, cabinet, role="conseiller", nom="MARTIN", prenom="Julien")
    detail = _ligne(evaluer(session, cabinet, AUJOURDHUI), "formation_coa").detail
    assert [d["utilisateur_id"] for d in detail] == [conseiller.id]


def test_montants_stockes_en_chaine_evalues_sans_erreur(session):
    """Une pièce aux montants en chaîne (saisie ancienne) s'évalue ; un montant illisible vaut absent, avec sa raison."""
    cabinet = _cabinet(session, "coa")
    piece = _piece(
        session, cabinet, "rc_pro",
        valeurs={"montant_sinistre": "1500000.00", "montant_annee": "2 000 000"},
        date_expiration=date(2027, 6, 1),
    )
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro").statut == "conforme"
    piece.valeurs = {"montant_sinistre": "beaucoup", "montant_annee": 2_000_000}
    session.flush()
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro")
    assert ligne.statut == "non_conforme"
    assert "Montant illisible, à vérifier" in ligne.raisons
    assert "Garantie par sinistre non renseignée (COA)" in ligne.raisons


def test_casier_detail_porte_l_utilisateur_id(session):
    """Toute pièce par personne désigne la personne, sinon
    le front n'offre aucun geste de dépôt."""
    cabinet = _cabinet(session, "coa")
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="MARTIN", prenom="Julien")
    detail = _ligne(evaluer(session, cabinet, AUJOURDHUI), "casier_judiciaire").detail
    assert [d["utilisateur_id"] for d in detail] == [titulaire.id]


def test_rc_pro_une_seule_police_coa(session):
    """Sans CIF, plus de RC pro par statut : la dernière police
    validée est jugée aux seuils de la COA, quels que soient ses statuts
    couverts (une police ancienne peut n'en porter aucun)."""
    cabinet = _cabinet(session, "coa", "carte_t")
    _piece(session, cabinet, "rc_pro", valeurs={"montant_sinistre": 150_000, "montant_annee": 300_000},
           statuts_couverts=["carte_t"], date_expiration=date(2027, 6, 1))
    ligne = _ligne(evaluer(session, cabinet, AUJOURDHUI), "rc_pro")
    assert ligne.statut == "non_conforme"
    assert ligne.raisons == [
        "Garantie 150 000 € par sinistre < 1 500 000 € exigés (COA)",
        "Garantie 300 000 € par an < 2 000 000 € exigés (COA)",
    ]
    assert ligne.date_expiration == date(2027, 6, 1)


def test_orias_sans_date_de_fin_expire_fin_fevrier_suivant(session):
    """Immatriculation ORIAS (art. A.512-2 C. ass.) : l'inscription se renouvelle au 1er mars et expire
    fin février sans renouvellement. Une attestation du 2026-09-15 alerte en
    janvier 2027, pas en septembre."""
    cabinet = _cabinet(session, "coa")
    _piece(
        session, cabinet, "attestation_orias", valeurs={"categories": ["coa"]},
        date_document=date(2026, 9, 15),
    )
    ligne = _ligne(evaluer(session, cabinet, date(2026, 12, 1)), "attestation_orias")
    assert (ligne.statut, ligne.date_expiration) == ("conforme", date(2027, 2, 28))
    assert _ligne(evaluer(session, cabinet, date(2027, 1, 5)), "attestation_orias").statut == "a_renouveler"
    assert _ligne(evaluer(session, cabinet, date(2027, 2, 28)), "attestation_orias").statut == "a_renouveler"
    assert _ligne(evaluer(session, cabinet, date(2027, 3, 1)), "attestation_orias").statut == "perime"


def test_fin_fevrier_bissextile(session):
    cabinet = _cabinet(session, "coa")
    _piece(
        session, cabinet, "attestation_orias", valeurs={"categories": ["coa"]},
        date_document=date(2027, 3, 10),
    )
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "attestation_orias").date_expiration == date(2028, 2, 29)


def test_date_de_fin_saisie_l_emporte_sur_le_calendrier(session):
    cabinet = _cabinet(session, "coa")
    _piece(
        session, cabinet, "attestation_orias", valeurs={"categories": ["coa"]},
        date_document=date(2026, 9, 15), date_expiration=date(2027, 6, 30),
    )
    _piece(
        session, cabinet, "rc_pro", valeurs=RC_OK,
        date_document=date(2026, 9, 15), date_expiration=date(2027, 6, 30),
    )
    ev = evaluer(session, cabinet, date(2027, 3, 1))
    for code in ("attestation_orias", "rc_pro"):
        ligne = _ligne(ev, code)
        assert (ligne.statut, ligne.date_expiration) == ("conforme", date(2027, 6, 30))


def test_rc_pro_garantie_et_adhesion_suivent_le_meme_calendrier(session):
    """RC pro et garantie financière reconduites au 1er janvier (R.512-14 II),
    RC exigée valable jusqu'au 28 février N+1 par les associations ; campagnes
    d'adhésion jusqu'à fin février (socle, attestation_rc et
    association_professionnelle)."""
    cabinet = _cabinet(session, "coa", encaisse_des_fonds=True)
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_document=date(2026, 9, 15))
    _piece(session, cabinet, "garantie_financiere", valeurs={"montant": 115_000},
           date_document=date(2026, 9, 15))
    _piece(session, cabinet, "adhesion_association", date_document=date(2026, 9, 15))
    codes = ("rc_pro", "garantie_financiere", "adhesion_association")
    for jour, attendu in (
        (date(2026, 12, 1), "conforme"),
        (date(2027, 1, 5), "a_renouveler"),
        (date(2027, 3, 1), "perime"),
    ):
        ev = evaluer(session, cabinet, jour)
        assert {c: _ligne(ev, c).statut for c in codes} == dict.fromkeys(codes, attendu)
    assert {_ligne(ev, c).date_expiration for c in codes} == {date(2027, 2, 28)}


def test_raccourci_attestation_de_janvier_valable_jusqu_en_fevrier_suivant(session):
    """raccourci: une attestation de janvier-février N, antérieure au
    renouvellement du 1er mars N, est lue valable jusqu'en février N+1."""
    cabinet = _cabinet(session, "coa")
    _piece(
        session, cabinet, "attestation_orias", valeurs={"categories": ["coa"]},
        date_document=date(2026, 1, 20),
    )
    assert _ligne(evaluer(session, cabinet, AUJOURDHUI), "attestation_orias").date_expiration == date(2027, 2, 28)
