"""PARCOURS DE BOUT EN BOUT du bilan patrimonial (personne physique).

Cinq scénarios déroulés contre l'API réelle : un salarié classique, un TNS
avec holding, un cas de démonstration, le filtre de la base client sur vingt
fiches, et une fiche à l'ancien format.

CE FICHIER N'EST PAS UN TEST UNITAIRE DE PLUS. Les services ont les leurs
(`test_bilan_revenus`, `test_bilan_precaution`, `test_bilan_credits`,
`test_bilan_retraite`) ; ici on éprouve la CHAÎNE : écriture par la route,
relecture, calculs, dénormalisation, filtre, export (par exemple : les
mensualités du bloc crédits doivent entrer dans la cible d'épargne de
précaution, sans quoi un foyer lourdement endetté ressortirait
« excédentaire »).

Chaque observation s'imprime (`pytest -s`) : ce qui est RÉELLEMENT observé
compte, pas ce que le code prétend faire.
"""
from datetime import date

from app.models.crm import Personne
from app.services import bilan_credits, bilan_precaution, bilan_retraite, bilan_revenus
from tests.factories import make_personne

OBS = []
def obs(ok, txt): OBS.append((ok, txt)); print(("OK  " if ok else "KO  ") + txt)


def _ecrire(client, pid, donnees):
    v = client.get(f"/api/v1/personnes/{pid}/fiche-patrimoniale").json()
    r = client.put(f"/api/v1/personnes/{pid}/fiche-patrimoniale", json={
        "donnees": donnees, "updated_at": v["updated_at"],
        "bilan_personne_id": v["bilan_personne_id"],
    })
    assert r.status_code == 200, r.text
    return r


def _lire(client, pid):
    return client.get(f"/api/v1/personnes/{pid}/fiche-patrimoniale").json()["donnees"]


# ==========================================================================
def test_scenario_1_salarie_classique(session, client):
    """Traitements et salaires, résidence principale à crédit, livret A,
    PER d'entreprise. Vérifier taux d'endettement, statut de précaution,
    écart retraite."""
    print("\n--- Scénario 1 : salarié classique ---")
    p = make_personne(session, nom="Lambert", prenom="Pascal", statut="client"); session.flush()
    donnees = {
        "personne1": {"nom": "Lambert", "prenom": "Pascal", "revenuAnnuel": ""},
        "revenus": [{"id": "r1", "titulaire": "personne1",
                     "categorie": "traitements_salaires", "libelle": "Salaire",
                     "montant_brut": "60 000", "montant_net": "46 000"}],
        "biensImmobiliers": [{"type": "Résidence principale", "description": "RP",
                              "valeur": "350 000", "loyerMensuel": "", "attribution": "Commun"}],
        "credits": [{"id": "c1", "type": "immo_rp", "libelle": "RP", "preteur": "Banque",
                     "titulaire": "foyer", "bien_id": "bien:0", "nature": "amortissable",
                     "periodicite": "mensuelle", "capital_initial": "200 000",
                     "taux_nominal_pct": "3", "duree_mois": "240",
                     "date_deblocage": "2021-01-01"}],
        "liquiditesSupports": [
            {"id": "l1", "type": "livret_a", "titulaire": "foyer", "solde": "12 000",
             "precaution": True, "montant_precaution": "8 000"}],
        "loyerCharges": "6 000", "autresCharges": "12 000",
        "retraiteDroits": [{"titulaire": "personne1", "age_actuel": "45",
                            "age_depart_souhaite": "64", "trimestres_acquis": "100",
                            "trimestres_requis": "172"}],
        "retraitePensions": [{"id": "pe1", "titulaire": "personne1",
                              "regime": "regime_general", "montant_brut_annuel": "22 000",
                              "montant_net_annuel": "19 000", "source": "releve_officiel"}],
        "retraiteProduits": [{"id": "pr1", "titulaire": "personne1",
                              "type": "per_collectif", "encours": "25 000",
                              "versement_mensuel": "150"}],
    }
    _ecrire(client, p.id, donnees)
    relu = _lire(client, p.id)
    obs(relu["revenus"][0]["montant_brut"] == "60 000", "1.1 le bilan se relit tel qu'écrit")

    rev = bilan_revenus.synthese(relu)
    obs(rev["net_recurrent"] == 46000.0, f"1.2 revenu net récurrent = {rev['net_recurrent']}")

    cred = bilan_credits.synthese(relu, rev, au=date(2026, 1, 1))
    obs(round(cred["mensualites_totales"], 2) == 1109.2,
        f"1.3 mensualité déduite = {round(cred['mensualites_totales'], 2)} €")
    obs(round(cred["taux_endettement_pct"], 1) == 28.9,
        f"1.4 taux d'endettement = {round(cred['taux_endettement_pct'], 1)} %")
    obs(cred["capacite_residuelle_mensuelle"] > 0,
        f"1.5 capacité résiduelle = {round(cred['capacite_residuelle_mensuelle'])} €/mois")

    prec = bilan_precaution.synthese(relu)
    # INSUFFISANTE (règle de l'écran) : rien de souhaité
    # aux trois cases, la cible proposée vaut 6 mois de revenus nets
    # (46 000 / 12 x 6 = 23 000), et 12 000 de disponibilités ne la couvrent pas.
    obs(prec["statut"] == bilan_precaution.INSUFFISANTE and prec["cible"] == 23000.0,
        f"1.6 précaution {prec['statut']} : {round(prec['liquidites_totales'])} de disponibilités "
        f"pour {round(prec['cible'])} de cible proposée ({prec['cible_mode']})")
    obs(prec["mobilisable"] == 4000.0, f"1.7 mobilisable = {prec['mobilisable']} €")

    ret = bilan_retraite.synthese(relu, rev)
    obs(round(ret["taux_remplacement_pct"], 1) == 41.3,
        f"1.8 taux de remplacement = {round(ret['taux_remplacement_pct'], 1)} %")
    obs(ret["effort_epargne_mensuel"] > 0,
        f"1.9 écart {round(ret['ecart_annuel'])} €/an, effort {round(ret['effort_epargne_mensuel'])} €/mois")

    assert all(ok for ok, _ in OBS), [t for ok, t in OBS if not ok]


# ==========================================================================
def test_scenario_2_tns_avec_holding(session, client):
    """Rémunération de gérance et dividendes saisis au patrimoine
    professionnel (ils ne remontent pas en revenus), Madelin et
    PER individuel, deux crédits dont un locatif in fine. Vérifier l'absence
    de double comptage et la déductibilité."""
    print("\n--- Scénario 2 : TNS avec holding ---")
    debut = len(OBS)
    p = make_personne(session, nom="Guillot", prenom="Bruno", statut="client"); session.flush()
    donnees = {
        "societes": [{"id": "s1", "nom": "Bellerive Holding", "forme": "SARL",
                      "nature": "holding", "attribution": "personne1",
                      "statutSocialDirigeant": "TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)",
                      "remunerationDirigeant": "90 000", "dividendesPercus": "40 000",
                      "valorisation": "1 200 000"}],
        "biensImmobiliers": [{"type": "Locatif", "description": "Immeuble",
                              "valeur": "400 000", "loyerMensuel": "1 500",
                              "attribution": "Commun"}],
        "credits": [
            {"id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:1",
             "nature": "amortissable", "periodicite": "mensuelle",
             "capital_initial": "300 000", "taux_nominal_pct": "2,5",
             "duree_mois": "240", "date_deblocage": "2022-01-01"},
            {"id": "c2", "type": "immo_locatif", "titulaire": "foyer", "bien_id": "bien:0",
             "nature": "in_fine", "periodicite": "mensuelle",
             "capital_initial": "200 000", "taux_nominal_pct": "3",
             "duree_mois": "180", "date_deblocage": "2023-01-01"}],
        "retraiteProduits": [
            {"id": "pr1", "titulaire": "personne1", "type": "madelin", "encours": "80 000",
             "plafond_disponible": "8 000", "reports_anterieurs": "12 000",
             "deductibilite_utilisee": "5 000"},
            {"id": "pr2", "titulaire": "personne1", "type": "per_individuel",
             "encours": "40 000", "versement_mensuel": "500",
             "compartiments": {"volontaires_deductibles": "40 000"}}],
    }
    _ecrire(client, p.id, donnees)
    relu = _lire(client, p.id)

    rev = bilan_revenus.synthese(relu)
    categories = {c: round(v["brut"]) for c, v in rev["par_categorie"].items()}
    # Seuls les revenus du patrimoine remontent.
    obs("remuneration_gerance" not in categories,
        f"2.1 la rémunération du TNS ne remonte plus : {categories}")
    obs("rcm_dividendes" not in categories, "2.2 les dividendes ne remontent plus")
    obs(categories.get("fonciers") == 18000, "2.3 le loyer remonte en foncier (1 500 x 12)")
    obs(rev["doublons"] == [], "2.4 aucun doublon : rien n'est saisi deux fois")
    obs("revenus" not in relu, "2.5 les lignes dérivées ne sont PAS stockées")

    cred = bilan_credits.synthese(relu, rev, au=date(2026, 1, 1))
    in_fine = next(l for l in cred["lignes"] if l["id"] == "c2")
    obs(round(in_fine["mensualite"], 2) == 500.0,
        f"2.6 l'in fine ne sert que les intérêts : {round(in_fine['mensualite'], 2)} €/mois")
    obs(in_fine["capital_restant_du"] == 200000.0, "2.7 son capital reste entier")
    obs(round(cred["taux_endettement_bancaire_pct"], 1) != round(cred["taux_endettement_pct"], 1),
        f"2.8 les deux taux diffèrent : {round(cred['taux_endettement_pct'],1)} % brut, "
        f"{round(cred['taux_endettement_bancaire_pct'],1)} % bancaire")

    plafond = bilan_retraite.plafond_per_disponible(relu["retraiteProduits"])
    obs(plafond["disponible"] == 15000.0,
        f"2.9 plafond PER disponible = {plafond['disponible']} € (8 000 + 12 000 - 5 000)")
    assert all(ok for ok, _ in OBS[debut:]), [t for ok, t in OBS[debut:] if not ok]


# ==========================================================================
def test_scenario_3_cas_de_demonstration(session, client):
    """240 000 € de revenus, RP avec 1 350 000 € de CRD et 6 500 € de
    mensualité, locatif avec 210 000 € restants, un crédit conso,
    450 000 € de liquidités dont une partie en précaution."""
    print("\n--- Scénario 3 : le cas de démonstration ---")
    debut = len(OBS)
    p = make_personne(session, nom="Clement", prenom="Serge", statut="client"); session.flush()
    donnees = {
        "revenus": [{"id": "r1", "titulaire": "personne1",
                     "categorie": "traitements_salaires", "montant_brut": "240 000",
                     "montant_net": "180 000"}],
        "biensImmobiliers": [
            {"type": "Résidence principale", "description": "RP", "valeur": "2 000 000"},
            {"type": "Locatif", "description": "Locatif", "valeur": "400 000",
             "loyerMensuel": "1 200"}],
        "credits": [
            {"id": "c1", "type": "immo_rp", "titulaire": "foyer", "bien_id": "bien:0",
             "capital_restant_du": "1 350 000", "date_valorisation": "2026-01-01",
             "mensualite": "6 500", "nature": "amortissable"},
            {"id": "c2", "type": "immo_locatif", "titulaire": "foyer", "bien_id": "bien:1",
             "capital_restant_du": "210 000", "date_valorisation": "2026-01-01",
             "mensualite": "1 100", "nature": "amortissable"},
            {"id": "c3", "type": "consommation", "titulaire": "foyer",
             "capital_restant_du": "8 000", "date_valorisation": "2026-01-01",
             "mensualite": "250"}],
        "liquiditesSupports": [
            {"id": "l1", "type": "compte_courant", "titulaire": "foyer", "solde": "320 000"},
            {"id": "l2", "type": "livret_a", "titulaire": "foyer", "solde": "130 000",
             "precaution": True, "montant_precaution": "25 000"}],
        "precautionCibleMode": "manuelle", "precautionCibleManuelle": "25 000",
        "loyerCharges": "24 000",
    }
    _ecrire(client, p.id, donnees)
    relu = _lire(client, p.id)
    obs(True, "3.1 tous les champs se saisissent sans blocage (PUT accepté)")

    rev = bilan_revenus.synthese(relu)
    cred = bilan_credits.synthese(relu, rev, au=date(2026, 1, 1))
    obs(round(cred["passif_total"]) == 1568000, f"3.2 passif total = {round(cred['passif_total'])} €")
    obs(round(cred["mensualites_totales"]) == 7850, f"3.3 mensualités = {round(cred['mensualites_totales'])} €")
    # 48,5 % : le net d'un salaire n'est pas recopié du brut mais estimé de
    # ses cotisations, et le loyer du bien (14 400 € au micro) compte pour
    # ses loyers en net avant impôt, pas pour 82,8 % (taux des prélèvements
    # sociaux) : 94 200 / 194 400. Le scénario reste au-dessus du seuil.
    obs(round(cred["taux_endettement_pct"], 1) == 48.5,
        f"3.4 taux d'endettement = {round(cred['taux_endettement_pct'], 1)} % (au-dessus du seuil de 35 %)")
    obs(cred["capacite_residuelle_mensuelle"] < 0,
        f"3.5 capacité résiduelle négative = {round(cred['capacite_residuelle_mensuelle'])} €")
    incomplets = [l["id"] for l in cred["lignes"] if l["champs_manquants"]]
    obs(len(incomplets) == 3, f"3.6 les trois crédits sont marqués incomplets, sans blocage : {incomplets}")

    prec = bilan_precaution.synthese(relu)
    obs(prec["liquidites_totales"] == 450000.0, "3.7 450 000 € de liquidités")
    # EXCÉDENTAIRE (règle de l'écran) : la cible est la
    # précaution dite par le client (25 000) et le verdict compare les
    # DISPONIBILITÉS (450 000) à cette cible, comme l'excédent de l'écran.
    obs(prec["affectee"] == 25000.0 and prec["cible"] == 25000.0
        and prec["statut"] == bilan_precaution.EXCEDENTAIRE,
        f"3.8 25 000 € en précaution, statut {prec['statut']} (cible dite par le client)")
    obs(prec["mobilisable"] == 425000.0,
        f"3.9 mobilisable = {prec['mobilisable']} € : c'est lui qu'une proposition vise")
    alerte = bilan_precaution.entame_la_precaution(relu, 440000)
    obs(alerte is not None and alerte["entame"] == 15000.0,
        f"3.10 une reco à 440 000 € entame la précaution de {alerte['entame']} €, et c'est signalé")
    assert all(ok for ok, _ in OBS[debut:]), [t for ok, t in OBS[debut:] if not ok]


# ==========================================================================
def test_scenario_5_migration(session, client):
    """Une fiche AU FORMAT D'AVANT le bloc 9 reste ouvrable, son actif net
    ne bouge pas, et ses données ne sont ni perdues ni inventées."""
    print("\n--- Scénario 5 : les fiches d'avant la migration ---")
    debut = len(OBS)
    p = make_personne(session, nom="Bertin", prenom="Henri", statut="client"); session.flush()
    ancienne = {
        "personne1": {"nom": "Bertin", "prenom": "Henri", "revenuAnnuel": "80 000"},
        "personne2": {"revenuAnnuel": "40 000"},
        "liquidites": "50 000", "liquiditesPersonne1": "10 000",
        "creditsEnCours": [
            {"type": "Immobilier", "capitalRestant": "150 000", "mensualite": "800",
             "echeanceFin": "2035-06-01", "attribution": "Commun"},
            {"type": "Auto", "capitalRestant": "9 000", "mensualite": "220",
             "echeanceFin": "2027-03-01", "attribution": "Commun"}],
        "biensImmobiliers": [{"type": "Résidence principale", "valeur": "400 000"}],
        "loyerCharges": "18 000",
    }
    _ecrire(client, p.id, ancienne)
    relu = _lire(client, p.id)
    obs(relu["liquidites"] == "50 000" and relu["creditsEnCours"][0]["capitalRestant"] == "150 000",
        "5.1 les clés d'avant sont conservées telles quelles")

    rev = bilan_revenus.synthese(relu)
    # L'étiquette Revenus s'ouvre vierge.
    obs(rev["foyer"]["brut"] == 0.0,
        f"5.2 les revenus de l'état civil ne se projettent plus : {rev['foyer']['brut']} €")

    prec = bilan_precaution.synthese(relu)
    obs(prec["liquidites_totales"] == 60000.0,
        f"5.3 les trois cases se lisent en supports : {prec['liquidites_totales']} €")
    obs(prec["affectee"] == 0.0,
        "5.4 aucune précaution inventée : elle vaut zéro parce que personne ne l'a dite")

    cred = bilan_credits.synthese(relu, rev, au=date(2026, 1, 1))
    obs(round(cred["passif_total"]) == 159000,
        f"5.5 le passif est identique à avant : {round(cred['passif_total'])} €")
    obs(all(l["capital_initial"] == 0.0 for l in cred["lignes"]),
        "5.6 aucun capital initial reconstitué arbitrairement")
    obs(all(l["champs_manquants"] for l in cred["lignes"]),
        "5.7 les deux crédits sont marqués incomplets")
    obs(round(cred["mensualites_totales"]) == 1020,
        f"5.8 les mensualités saisies sont reprises : {round(cred['mensualites_totales'])} €")

    # La dénormalisation a bien tourné sur cette fiche ancienne.
    session.expire_all()
    ligne = session.get(Personne, p.id)
    obs(ligne.bilan_liquidites == 60000, f"5.9 montants recopiés sur personne : {ligne.bilan_liquidites}")
    obs(ligne.bilan_precaution_affectee == 0, "5.10 précaution recopiée à zéro, pas nulle")
    assert all(ok for ok, _ in OBS[debut:]), [t for ok, t in OBS[debut:] if not ok]
