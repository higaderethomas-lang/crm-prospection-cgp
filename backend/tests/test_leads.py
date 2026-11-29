"""Tests du module Leads : liste, stats de prospection, création,
édition, interactions, import."""

import uuid
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import Interaction
from app.models.crm import ImportLot, Personne
from app.models.organisation import Cabinet, Utilisateur, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_appel_lead,
    make_cabinet,
    make_lead,
    make_prospect_avec_opportunite,
    make_utilisateur,
)

# ---------------------------------------------------------------------------
# GET /leads
# ---------------------------------------------------------------------------


def test_liste_leads_forme_element(client: TestClient, session: SessionSql) -> None:
    make_lead(
        session,
        nom="Petit",
        prenom="Julien",
        statut_lead="rdv_pris",
        origine="linkedin",
    )
    reponse = client.get("/api/v1/leads")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["total"] == 1
    assert corps["page"] == 1
    assert corps["par_page"] == 25
    element = corps["elements"][0]
    assert set(element) == {
        "id",
        "civilite",
        "nom",
        "prenom",
        # Un lead société se lit dans la colonne Société.
        "nature",
        "date_naissance",
        "telephone",
        "email",
        "origine",
        "statut_lead",
        "archive",
        "conseiller_id",
        "conseiller_nom",
        "titre_poste",
        "entreprise",
        "linkedin_url",
        "photo_url",
        "import_lot_id",
        "date_relance",
        "statut_lead_depuis",
        "created_at",
        "updated_at",
        "peut_ecrire",
        "profil_lead",
        "entreprise_ville",
        "entreprise_forme",
        "entreprise_siren",
        "entreprise_naf",
        "entreprise_effectif",
        "entreprise_activite",
        "entreprise_ca",
        "entreprise_resultat",
        "base_legale",
        "date_collecte",
        "date_purge",
        "dernier_appel",
        "bloque_jusqu_au",
        "opposition",
        "info_donnee_le",
        "conseiller_precedent_id",
        "conseiller_precedent_nom",
        # Migration 0217 : le reste de la fiche du fichier de phoning.
        "annee_naissance",
        "entreprise_exercice",
        "entreprise_region",
        "entreprise_autres",
        "societe_op_nom",
        "societe_op_siren",
        "societe_op_ca",
        "commentaire_import",
        "source_donnees",
        "rdv_pris_le",
    }
    assert element["nom"] == "PETIT"
    assert element["statut_lead"] == "rdv_pris"
    assert element["archive"] is False
    assert element["conseiller_nom"] == "Compte DÉVELOPPEMENT"
    assert element["import_lot_id"] is None


def test_liste_leads_datetime_suffixe_z(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session)
    element = client.get("/api/v1/leads").json()["elements"][0]
    assert element["created_at"].endswith("Z")
    assert element["updated_at"].endswith("Z")


def test_liste_leads_exclut_les_prospects(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, nom="Lead")
    make_prospect_avec_opportunite(session, nom="Prospect")
    corps = client.get("/api/v1/leads").json()
    assert corps["total"] == 1
    assert corps["elements"][0]["nom"] == "LEAD"


def test_liste_leads_archive_defaut_false(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, nom="Actif", archive=False)
    make_lead(session, nom="Archive", archive=True)
    actifs = client.get("/api/v1/leads").json()
    assert [e["nom"] for e in actifs["elements"]] == ["ACTIF"]
    archives = client.get("/api/v1/leads?archive=true").json()
    assert [e["nom"] for e in archives["elements"]] == ["ARCHIVE"]


def test_liste_leads_filtre_statut_lead(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, nom="Nouveau", statut_lead="nouveau")
    make_lead(session, nom="Rappel", statut_lead="a_rappeler")
    corps = client.get("/api/v1/leads?statut_lead=a_rappeler").json()
    assert [e["nom"] for e in corps["elements"]] == ["RAPPEL"]


def test_liste_leads_statut_lead_invalide_400(
    client: TestClient, session: SessionSql
) -> None:
    reponse = client.get("/api/v1/leads?statut_lead=inconnu")
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"


def test_une_page_absurde_se_refuse_au_lieu_de_faire_tomber_la_base(
    client: TestClient, session: SessionSql
) -> None:
    """`500` sur NEUF routes de liste.

    `par_page` était borné (`le=200`), `page` ne l'était pas. `offset =
    (page - 1) * par_page` débordait alors le `bigint` de Postgres, et la
    requête mourait en `NumericValueOutOfRange` - une erreur INTERNE pour un
    paramètre d'URL, c'est-à-dire le contraire de ce que la borne de
    `par_page` obtient juste à côté. Mesuré : `page=3689348814741910` passait
    encore, `page=9223372036854775807` cassait.

    Le test porte sur `/leads` parce qu'il faut bien en choisir une, mais la
    borne vit dans `pagination()`, donc les neuf en héritent ensemble.
    """
    reponse = client.get("/api/v1/leads?page=99999999999999999999")
    assert reponse.status_code == 400, reponse.text
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"
    # La pagination ordinaire ne bouge pas.
    assert client.get("/api/v1/leads?page=1").status_code == 200
    assert client.get("/api/v1/leads?page=2").status_code == 200


def test_liste_leads_recherche(client: TestClient, session: SessionSql) -> None:
    make_lead(session, nom="Petit", telephone="06 10 20 30 40")
    make_lead(session, nom="Durand", telephone="06 99 88 77 66")
    corps = client.get("/api/v1/leads?recherche=petit").json()
    assert corps["total"] == 1
    assert corps["elements"][0]["nom"] == "PETIT"
    corps = client.get("/api/v1/leads?recherche=99+88").json()
    assert corps["total"] == 1
    assert corps["elements"][0]["nom"] == "DURAND"


def test_liste_leads_tri_conseiller_nom(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, nom="A")
    corps = client.get("/api/v1/leads?tri=conseiller_nom&ordre=asc").json()
    assert corps["total"] == 1


def test_liste_leads_tri_defaut_created_at_desc(
    client: TestClient, session: SessionSql
) -> None:
    # `now()` est stable au sein d'une transaction Postgres : les deux
    # insertions partageraient le même `created_at` sans ce forçage explicite.
    premier = make_lead(session, nom="Premier")
    second = make_lead(session, nom="Second")
    session.execute(
        sa.update(Personne)
        .where(Personne.id == premier.id)
        .values(created_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    )
    session.execute(
        sa.update(Personne)
        .where(Personne.id == second.id)
        .values(created_at=datetime(2026, 1, 2, tzinfo=timezone.utc))
    )
    session.flush()
    corps = client.get("/api/v1/leads").json()
    assert [e["id"] for e in corps["elements"]] == [str(second.id), str(premier.id)]


def test_liste_leads_hors_perimetre(client: TestClient, session: SessionSql) -> None:
    autre_cabinet = make_cabinet(session)
    make_lead(session, cabinet_id=autre_cabinet.id, nom="Invisible")
    corps = client.get("/api/v1/leads").json()
    assert corps["total"] == 0


def test_liste_leads_filtre_equipe_cabinet(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, nom="Ici")
    corps = client.get(f"/api/v1/leads?cabinet_id={ID_CABINET_DEV}").json()
    assert corps["total"] == 1
    # Hors périmètre : 404, plus 200 et zéro ligne.
    autre_cabinet = make_cabinet(session)
    assert client.get(f"/api/v1/leads?cabinet_id={autre_cabinet.id}").status_code == 404


# ---------------------------------------------------------------------------
# GET /crm/stats/prospection
# ---------------------------------------------------------------------------


def test_stats_prospection_base_activite(client: TestClient, session: SessionSql) -> None:
    """Base activité : un lead créé avant la fenêtre mais
    appelé DANS la fenêtre est absent de la cohorte et présent en activité
    (deux répondeurs du jour ne laissent pas les tuiles à 0)."""
    lead = make_lead(session, nom="Ancien", statut_lead="injoignable", archive=False)
    lead.created_at = datetime.now(timezone.utc) - timedelta(days=2)
    lead.statut_lead_depuis = datetime.now(timezone.utc)
    make_appel_lead(session, lead, "pas_de_reponse")
    session.flush()

    # Jour de PARIS : le serveur compte au jour de Paris, le test aussi. Le
    # jour UTC divergeait entre minuit et 2 h.
    jour = aujourdhui_paris().isoformat()
    fenetre = f"date_debut={jour}&date_fin={jour}"
    # Depuis le journal, les appels se fenêtrent sur `appele_le`
    # dans les deux bases ; seule la tuile « Leads » garde la cohorte.
    cohorte = client.get(f"/api/v1/crm/stats/prospection?{fenetre}").json()
    assert cohorte["leads"] == 0
    assert cohorte["appeles"] == 1

    activite = client.get(
        f"/api/v1/crm/stats/prospection?{fenetre}&base=activite"
    ).json()
    assert activite["appeles"] == 1
    assert activite["leads"] == 1


def test_stats_prospection_formules(client: TestClient, session: SessionSql) -> None:
    make_lead(session, nom="L1", statut_lead="nouveau", archive=False)
    lead_2 = make_lead(session, nom="L2", statut_lead="a_rappeler", archive=False)
    lead_3 = make_lead(session, nom="L3", statut_lead="rdv_pris", archive=False)
    lead_4 = make_lead(session, nom="L4", statut_lead="pas_interesse", archive=True)
    promu, _ = make_prospect_avec_opportunite(session, nom="Promu")
    promu.statut_lead = "rdv_pris"
    session.flush()
    # Un appel par lead appelé : les tuiles comptent le journal.
    make_appel_lead(session, lead_2, "a_relancer", commentaire="Rappeler")
    make_appel_lead(session, lead_3, "rdv")
    make_appel_lead(session, lead_4, "pas_interesse", commentaire="Non")
    make_appel_lead(session, promu, "rdv")

    corps = client.get("/api/v1/crm/stats/prospection").json()
    assert corps == {
        "leads": 5,
        "appeles": 4,
        "decroches": 4,
        "taux_decroche_pct": 100,
        "rdv_pris": 2,
        "taux_rdv_pct": 50,
        "nb_actifs": 3,
        "nb_archives": 1,
    }


def test_stats_prospection_denominateurs_nuls(
    client: TestClient, session: SessionSql
) -> None:
    make_lead(session, statut_lead="nouveau")
    corps = client.get("/api/v1/crm/stats/prospection").json()
    assert corps["appeles"] == 0
    assert corps["taux_decroche_pct"] == 0
    assert corps["decroches"] == 0
    assert corps["taux_rdv_pct"] == 0


def test_stats_prospection_periode_cohorte_creation(
    client: TestClient, session: SessionSql
) -> None:
    """La période filtre par date de création du lead (cohorte).
    Isolé par conseiller dédié : les comptages absolus ne dépendent pas de
    l'état de la base partagée."""
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    juillet = make_lead(
        session,
        conseiller_id=conseiller.id,
        statut_lead="rdv_pris",
        created_at=datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc),
    )
    aout = make_lead(
        session,
        conseiller_id=conseiller.id,
        statut_lead="a_rappeler",
        created_at=datetime(2026, 8, 5, 10, 0, tzinfo=timezone.utc),
    )
    # Les appels comptent pour leur auteur.
    make_appel_lead(
        session,
        juillet,
        "rdv",
        appele_le=datetime(2026, 7, 2, 10, tzinfo=timezone.utc),
        auteur_id=conseiller.id,
    )
    make_appel_lead(
        session,
        aout,
        "a_relancer",
        appele_le=datetime(2026, 8, 6, 10, tzinfo=timezone.utc),
        auteur_id=conseiller.id,
        commentaire="Rappeler",
    )
    corps = client.get(
        "/api/v1/crm/stats/prospection?date_debut=2026-08-01&date_fin=2026-08-31"
        f"&conseiller_id={conseiller.id}"
    ).json()
    assert corps["leads"] == 1
    assert corps["appeles"] == 1
    assert corps["decroches"] == 1
    assert corps["rdv_pris"] == 0


def test_stats_prospection_periode_bornes_inclusives(
    client: TestClient, session: SessionSql
) -> None:
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    make_lead(
        session,
        conseiller_id=conseiller.id,
        statut_lead="a_rappeler",
        # 1er août 0 h à Paris (heure d'été, UTC+2).
        created_at=datetime(2026, 7, 31, 22, 0, tzinfo=timezone.utc),
    )
    make_lead(
        session,
        conseiller_id=conseiller.id,
        statut_lead="a_rappeler",
        # 31 août 23 h 59 à Paris.
        created_at=datetime(2026, 8, 31, 21, 59, tzinfo=timezone.utc),
    )
    corps = client.get(
        "/api/v1/crm/stats/prospection?date_debut=2026-08-01&date_fin=2026-08-31"
        f"&conseiller_id={conseiller.id}"
    ).json()
    assert corps["leads"] == 2


def test_stats_prospection_periode_au_jour_de_paris(
    client: TestClient, session: SessionSql
) -> None:
    """Un lead saisi le 1er septembre à 1 h 30 à
    Paris (23 h 30 UTC la veille) appartient à septembre. Au jour UTC, la
    session de la base, il tombait en août."""
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    make_lead(
        session,
        conseiller_id=conseiller.id,
        statut_lead="a_rappeler",
        created_at=datetime(2026, 8, 31, 23, 30, tzinfo=timezone.utc),
    )
    url = (
        "/api/v1/crm/stats/prospection?date_debut={}&date_fin={}"
        f"&conseiller_id={conseiller.id}"
    )
    assert client.get(url.format("2026-08-01", "2026-08-31")).json()["leads"] == 0
    assert client.get(url.format("2026-09-01", "2026-09-30")).json()["leads"] == 1


def test_stats_prospection_periode_invalide_400(
    client: TestClient, session: SessionSql
) -> None:
    reponse = client.get(
        "/api/v1/crm/stats/prospection?date_debut=2026-09-01&date_fin=2026-08-01"
    )
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"


def test_stats_prospection_arrondi_superieur_sur_demi(
    client: TestClient, session: SessionSql
) -> None:
    # 1 décroché / 8 appelés = 12,5 % : le front fait `Math.round` (13), pas
    # l'arrondi bancaire de `round()` Python (12).
    for _ in range(7):
        make_appel_lead(session, make_lead(session, statut_lead="injoignable"), "pas_de_reponse")
    make_appel_lead(
        session,
        make_lead(session, statut_lead="a_rappeler"),
        "a_relancer",
        commentaire="Rappeler",
    )

    corps = client.get("/api/v1/crm/stats/prospection").json()
    assert corps["taux_decroche_pct"] == 13


# ---------------------------------------------------------------------------
# POST /leads
# ---------------------------------------------------------------------------


def test_creer_lead(client: TestClient, session: SessionSql) -> None:
    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": "Martin",
            "prenom": "Luc",
            "telephone": "06 10 20 30 40",
            "email": "l.martin@exemple.com",
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
        },
    )
    assert reponse.status_code == 201
    element = reponse.json()
    assert element["nom"] == "MARTIN"
    assert element["statut_lead"] == "nouveau"
    assert element["archive"] is False
    assert element["origine"] == "linkedin"
    assert element["conseiller_nom"] == "Compte DÉVELOPPEMENT"
    assert element["import_lot_id"] is None


def test_creer_lead_nom_seul_obligatoire(
    client: TestClient, session: SessionSql
) -> None:
    """Le nom et UN moyen de contact : le prénom reste
    facultatif."""
    reponse = client.post(
        "/api/v1/leads", json={"nom": "Seul", "telephone": "06 11 22 33 44"}
    )
    assert reponse.status_code == 201
    assert reponse.json()["nom"] == "SEUL"


def test_creer_lead_nom_vide_rejete(client: TestClient, session: SessionSql) -> None:
    """La création n'accepte pas `nom` vide ou blanc,
    comme le PATCH le refuse ; même exigence aux deux endpoints."""
    for nom in ("", "   "):
        reponse = client.post("/api/v1/leads", json={"nom": nom})
        assert reponse.status_code == 422, nom
        assert reponse.json()["erreur"]["code"] == "champs_invalides", nom


def test_creer_lead_cabinet_ambigu_atomique(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    second = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=second.id, role="assistante"
        )
    )
    session.flush()
    avant = session.execute(
        sa.select(sa.func.count()).select_from(Personne)
    ).scalar_one()

    reponse = client.post("/api/v1/leads", json={"nom": "Fantome", "telephone": "06 11 22 33 44"})
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "cabinet_ambigu"

    apres = session.execute(
        sa.select(sa.func.count()).select_from(Personne)
    ).scalar_one()
    assert apres == avant


def test_creer_lead_cabinet_deduit_du_conseiller(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Déduction : périmètre multi-cabinets mais conseiller
    désigné rattaché à un seul cabinet visible : ce cabinet l'emporte, plus
    de 409."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    second = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=second.id, role="assistante"
        )
    )
    session.flush()
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))

    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": "Deduit",
            "telephone": "06 11 22 33 44",
            "conseiller_id": str(conseiller.id),
        },
    )

    assert reponse.status_code == 201, reponse.text
    personne = session.get(Personne, uuid.UUID(reponse.json()["id"]))
    assert personne.cabinet_id == ID_CABINET_DEV


def test_creer_lead_conseiller_inexistant_404_meme_en_multi_cabinets(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La visibilité du conseiller se vérifie AVANT la
    résolution du cabinet. Sinon, un conseiller
    inexistant produisait un 409 cabinet_ambigu trompeur au lieu du 404
    contractuel dès que le périmètre comptait plusieurs cabinets."""
    second = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=second.id, role="assistante"
        )
    )
    session.flush()

    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": "Fantome",
            "telephone": "06 11 22 33 44",
            "conseiller_id": str(uuid.uuid4()),
        },
    )

    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_creer_lead_pas_de_deduction_vers_un_cabinet_inactif(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La déduction ne rattache jamais à un cabinet inactif :
    les rattachements survivent à la désactivation, mais on ne
    crée pas de personne dans un cabinet que l'UI ne peut plus afficher."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV

    second = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=second.id, role="assistante"
        )
    )
    inactif = make_cabinet(session)
    inactif.statut = "inactif"
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=inactif.id, role="assistante"
        )
    )
    conseiller = make_utilisateur(session, cabinet=inactif)
    session.flush()

    reponse = client.post(
        "/api/v1/leads",
        json={
            "nom": "Oriente",
            "telephone": "06 11 22 33 44",
            "conseiller_id": str(conseiller.id),
        },
    )

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "cabinet_ambigu"
    assert session.get(Cabinet, ID_CABINET_DEV) is not None


def test_creer_lead_conseiller_invisible_404_sans_ecriture(
    client: TestClient, session: SessionSql
) -> None:
    """Conseiller inexistant ou hors périmètre : 404 avant toute écriture."""
    autre = make_cabinet(session)
    etranger = make_utilisateur(session, cabinet=autre)
    for conseiller_id in (uuid.uuid4(), etranger.id):
        reponse = client.post(
            "/api/v1/leads",
            json={
                "nom": "Durand",
                "telephone": "06 11 22 33 44",
                "conseiller_id": str(conseiller_id),
            },
        )
        assert reponse.status_code == 404, conseiller_id
        assert reponse.json()["erreur"]["code"] == "introuvable", conseiller_id
    assert (
        session.execute(
            sa.select(sa.func.count())
            .select_from(Personne)
            .where(Personne.nom == "Durand")
        ).scalar_one()
        == 0
    )


# ---------------------------------------------------------------------------
# PATCH /leads/{id}
# ---------------------------------------------------------------------------


def test_patch_lead_nom_prenom(client: TestClient, session: SessionSql) -> None:
    """Les imports LinkedIn polluent le nom ("Prénom CPA Auditeur NOM"),
    le drawer doit pouvoir le corriger."""
    lead = make_lead(session, nom="Denis CPA Auditeur Texier")
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"nom": "Texier", "prenom": "Denis"}
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["nom"] == "TEXIER"
    assert element["prenom"] == "Denis"


def test_patch_lead_prenom_null_efface(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, prenom="Anne")
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"prenom": None})
    assert reponse.status_code == 200
    assert reponse.json()["prenom"] is None


def test_patch_lead_nom_vide_rejete(client: TestClient, session: SessionSql) -> None:
    """`nom` est NOT NULL et obligatoire au métier : ni null ni blanc."""
    lead = make_lead(session, nom="Texier")
    for corps in ({"nom": None}, {"nom": ""}, {"nom": "   "}):
        reponse = client.patch(f"/api/v1/leads/{lead.id}", json=corps)
        assert reponse.status_code == 422, corps
        assert reponse.json()["erreur"]["code"] == "champs_invalides", corps
    session.refresh(lead)
    assert lead.nom == "TEXIER"


def test_patch_lead_champ_absent_inchange(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="nouveau")
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"entreprise": "Acme"})
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["entreprise"] == "Acme"
    assert element["statut_lead"] == "nouveau"


def test_patch_lead_null_explicite_efface(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    session.execute(
        sa.update(Personne).where(Personne.id == lead.id).values(entreprise="Acme")
    )
    session.flush()
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"entreprise": None})
    assert reponse.status_code == 200
    assert reponse.json()["entreprise"] is None


def test_patch_lead_archive_null_rejete(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"archive": None})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_patch_lead_statut_terminal_force_archive(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="rdv_pris", archive=False)
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"statut_lead": "hors_cible"}
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["statut_lead"] == "hors_cible"
    assert element["archive"] is True

    lead2 = make_lead(session, statut_lead="rdv_pris", archive=False)
    reponse2 = client.patch(
        f"/api/v1/leads/{lead2.id}", json={"statut_lead": "opposition"}
    )
    assert reponse2.json()["archive"] is True

    # « Pas intéressé » n'archive pas : il bloque deux mois.
    lead3 = make_lead(session, statut_lead="rdv_pris", archive=False)
    reponse3 = client.patch(
        f"/api/v1/leads/{lead3.id}", json={"statut_lead": "pas_interesse"}
    )
    assert reponse3.json()["statut_lead"] == "pas_interesse"
    assert reponse3.json()["archive"] is False


def test_patch_lead_retour_actif_ne_desarchive_pas(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="pas_interesse", archive=True)
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"statut_lead": "a_rappeler"}
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["statut_lead"] == "a_rappeler"
    assert element["archive"] is True


def test_patch_lead_desarchivage_explicite(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="a_rappeler", archive=True)
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"archive": False})
    assert reponse.status_code == 200
    assert reponse.json()["archive"] is False


def test_patch_lead_desarchivage_explicite_sur_statut_terminal(
    client: TestClient, session: SessionSql
) -> None:
    """Le désarchivage est un geste explicite (`archive: false`) : un lead déjà
    terminal ne doit pas être re-forcé en archivé."""
    lead = make_lead(session, statut_lead="pas_interesse", archive=True)
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"archive": False})
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["archive"] is False
    assert element["statut_lead"] == "pas_interesse"


def test_patch_lead_statut_lead_null_rejete(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="a_rappeler")
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"statut_lead": None})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_patch_lead_conseiller_invisible_404_sans_ecriture(
    client: TestClient, session: SessionSql
) -> None:
    autre = make_cabinet(session)
    etranger = make_utilisateur(session, cabinet=autre)
    lead = make_lead(session)
    for conseiller_id in (uuid.uuid4(), etranger.id):
        reponse = client.patch(
            f"/api/v1/leads/{lead.id}",
            json={"conseiller_id": str(conseiller_id), "entreprise": "Acme"},
        )
        assert reponse.status_code == 404, conseiller_id
        assert reponse.json()["erreur"]["code"] == "introuvable", conseiller_id
    session.refresh(lead)
    assert lead.entreprise is None


def test_patch_lead_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    autre_cabinet = make_cabinet(session)
    lead = make_lead(session, cabinet_id=autre_cabinet.id)
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"entreprise": "Acme"})
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_patch_lead_pas_un_lead_404(client: TestClient, session: SessionSql) -> None:
    prospect, _ = make_prospect_avec_opportunite(session)
    reponse = client.patch(f"/api/v1/leads/{prospect.id}", json={"entreprise": "Acme"})
    assert reponse.status_code == 404


# ---------------------------------------------------------------------------
# Interactions
# ---------------------------------------------------------------------------


def test_interactions_liste_vide(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.get(f"/api/v1/personnes/{lead.id}/interactions")
    assert reponse.status_code == 200
    assert reponse.json() == {"elements": []}


def test_creer_interaction(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    maj_avant = lead.updated_at

    reponse = client.post(
        f"/api/v1/personnes/{lead.id}/interactions", json={"texte": "Appelé, à rappeler."}
    )
    assert reponse.status_code == 201
    element = reponse.json()
    assert set(element) == {"id", "date", "texte", "auteur_id", "auteur_nom"}
    assert element["texte"] == "Appelé, à rappeler."
    assert element["auteur_id"] == str(ID_UTILISATEUR_DEV)
    assert element["auteur_nom"] == "Compte DÉVELOPPEMENT"
    assert element["date"].endswith("Z")

    session.refresh(lead)
    # LA FICHE EST TOUCHÉE : c'est ce que ce test garde, et rien de plus.
    #
    # Comparer par `>` rendait ce test fragile : rouge de temps en temps à
    # quelques MICROSECONDES près, et vert en isolé derrière. La cause
    # n'est pas une régression, ce sont DEUX
    # HORLOGES : la valeur de départ vient du `server_default=sa.func.now()`
    # du modèle, donc de Postgres, qui tourne dans un conteneur ; la valeur
    # d'arrivée est posée en Python par `leads.py` (`datetime.now`), donc par
    # l'hôte. Rien ne garantit que ces deux horloges s'ordonnent à la
    # microseconde, et c'est sous charge que l'inversion se voit.
    #
    # `!=` ne perd rien de la garde : le défaut qu'elle vise est que la
    # fiche ne soit PAS touchée, et il rougit toujours (vérifié en retirant
    # l'écriture de `leads.py`).
    assert lead.updated_at != maj_avant


def test_creer_interaction_texte_vide_rejete(
    client: TestClient, session: SessionSql
) -> None:
    """Un texte vide ou blanc ne doit pas être accepté :
    il bumperait quand même `personne.updated_at` sans rien tracer d'utile."""
    lead = make_lead(session)
    maj_avant = lead.updated_at
    for texte in ("", "   "):
        reponse = client.post(
            f"/api/v1/personnes/{lead.id}/interactions", json={"texte": texte}
        )
        assert reponse.status_code == 422, texte
        assert reponse.json()["erreur"]["code"] == "champs_invalides", texte
    session.refresh(lead)
    assert lead.updated_at == maj_avant


def test_interactions_ordre_plus_recent_premier(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    client.post(f"/api/v1/personnes/{lead.id}/interactions", json={"texte": "Premier"})
    client.post(f"/api/v1/personnes/{lead.id}/interactions", json={"texte": "Second"})
    # `now()` est constant dans la transaction du harnais : les deux POST
    # partagent la même date. On recule explicitement la première (en prod,
    # chaque POST a sa propre transaction donc son propre horodatage).
    premiere = session.execute(
        sa.select(Interaction).filter_by(personne_id=lead.id, texte="Premier")
    ).scalar_one()
    premiere.date = premiere.date - timedelta(seconds=1)
    session.flush()
    corps = client.get(f"/api/v1/personnes/{lead.id}/interactions").json()
    assert [e["texte"] for e in corps["elements"]] == ["Second", "Premier"]


def test_interactions_ordre_departage_created_at(
    client: TestClient, session: SessionSql
) -> None:
    # `date` a un `server_default=now()`, stable au sein d'une transaction :
    # sans départage sur `created_at`, deux interactions à la même seconde
    # sortiraient dans un ordre libre.
    lead = make_lead(session)
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    premiere = Interaction(
        personne_id=lead.id, texte="Premier", date=base, created_at=base
    )
    seconde = Interaction(
        personne_id=lead.id,
        texte="Second",
        date=base,
        created_at=base + timedelta(seconds=1),
    )
    session.add_all([premiere, seconde])
    session.flush()

    corps = client.get(f"/api/v1/personnes/{lead.id}/interactions").json()
    assert [e["texte"] for e in corps["elements"]] == ["Second", "Premier"]


def test_interactions_vaut_pour_tout_statut(
    client: TestClient, session: SessionSql
) -> None:
    prospect, _ = make_prospect_avec_opportunite(session)
    reponse = client.post(
        f"/api/v1/personnes/{prospect.id}/interactions", json={"texte": "RDV pris"}
    )
    assert reponse.status_code == 201
    corps = client.get(f"/api/v1/personnes/{prospect.id}/interactions").json()
    assert len(corps["elements"]) == 1


def test_interactions_hors_perimetre(client: TestClient, session: SessionSql) -> None:
    autre_cabinet = make_cabinet(session)
    lead = make_lead(session, cabinet_id=autre_cabinet.id)
    assert (
        client.get(f"/api/v1/personnes/{lead.id}/interactions").status_code == 404
    )
    reponse = client.post(
        f"/api/v1/personnes/{lead.id}/interactions", json={"texte": "x"}
    )
    assert reponse.status_code == 404


# ---------------------------------------------------------------------------
# POST /leads/import
# ---------------------------------------------------------------------------


def test_import_leads(client: TestClient, session: SessionSql) -> None:
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [
                {
                    "nom": "Martin",
                    "prenom": "Luc",
                    "telephone": "06 10 20 30 40",
                    "email": "l.martin@exemple.com",
                    "titre_poste": "Directeur",
                    "entreprise": "Acme",
                    "linkedin_url": "https://www.linkedin.com/in/luc-martin",
                    # La civilité ne se perd pas.
                    "civilite": "M.",
                },
                {"nom": "Durand", "telephone": "06 99 88 77 66"},
            ],
        },
    )
    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["nb_importes"] == 2
    lot_id = uuid.UUID(corps["import_lot_id"])

    lot = session.get(ImportLot, lot_id)
    assert lot is not None
    assert lot.origine == "linkedin"
    assert lot.nb_lignes == 2
    assert lot.auteur_id == ID_UTILISATEUR_DEV

    personnes = session.execute(
        sa.select(Personne).where(Personne.import_lot_id == lot_id)
    ).scalars().all()
    assert len(personnes) == 2
    for personne in personnes:
        assert personne.statut == "lead"
        assert personne.statut_lead == "nouveau"
        assert personne.archive is False
        assert personne.origine == "linkedin"
    noms = {p.nom for p in personnes}
    assert noms == {"MARTIN", "DURAND"}
    martin = next(p for p in personnes if p.nom == "MARTIN")
    assert martin.titre_poste == "Directeur"
    assert martin.entreprise == "Acme"
    assert martin.linkedin_url == "https://www.linkedin.com/in/luc-martin"
    assert martin.civilite == "M."
    durand = next(p for p in personnes if p.nom == "DURAND")
    assert durand.titre_poste is None
    assert durand.civilite is None


def test_import_leads_cabinet_ambigu_atomique(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    second = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id, cabinet_id=second.id, role="assistante"
        )
    )
    session.flush()
    avant_lots = session.execute(
        sa.select(sa.func.count()).select_from(ImportLot)
    ).scalar_one()
    avant_personnes = session.execute(
        sa.select(sa.func.count()).select_from(Personne)
    ).scalar_one()

    reponse = client.post(
        "/api/v1/leads/import",
        json={"origine": "linkedin", "conseiller_id": str(utilisateur_dev.id), "lignes": [{"nom": "X", "telephone": "0600000000"}]},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "cabinet_ambigu"

    apres_lots = session.execute(
        sa.select(sa.func.count()).select_from(ImportLot)
    ).scalar_one()
    apres_personnes = session.execute(
        sa.select(sa.func.count()).select_from(Personne)
    ).scalar_one()
    assert apres_lots == avant_lots
    assert apres_personnes == avant_personnes


def test_import_leads_lignes_vide_422(client: TestClient, session: SessionSql) -> None:
    reponse = client.post(
        "/api/v1/leads/import", json={"origine": "linkedin", "lignes": []}
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_import_leads_plafond_lignes_422(client: TestClient, session: SessionSql) -> None:
    """Garde anti-abus : un lot ne dépasse pas 500 lignes.
    Un lot réaliste (~400) passe, 501 non."""
    lignes = [{"nom": f"Lead {i}", "telephone": "06 10 20 30 40"} for i in range(501)]
    reponse = client.post(
        "/api/v1/leads/import", json={"origine": "linkedin", "conseiller_id": str(ID_UTILISATEUR_DEV), "lignes": lignes}
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


# ---------------------------------------------------------------------------
# Horodatage du statut et file à rappeler
# ---------------------------------------------------------------------------


def test_patch_statut_lead_horodate(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, statut_lead="nouveau")
    corps = client.patch(
        f"/api/v1/leads/{lead.id}", json={"statut_lead": "rdv_pris"}
    ).json()
    assert corps["statut_lead_depuis"] is not None

    # Éditer la fiche ne touche pas l'horodatage du statut.
    depuis = corps["statut_lead_depuis"]
    corps = client.patch(
        f"/api/v1/leads/{lead.id}", json={"titre_poste": "Directeur"}
    ).json()
    assert corps["statut_lead_depuis"] == depuis


def test_creation_et_import_horodatent_le_statut(
    client: TestClient, session: SessionSql
) -> None:
    corps = client.post(
        "/api/v1/leads",
        json={"nom": "Riva", "telephone": "06 01 02 03 04", "origine": "linkedin"},
    ).json()
    assert corps["statut_lead_depuis"] is not None

    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [{"nom": "Sole", "telephone": "06 05 06 07 08"}],
        },
    ).json()
    lot_id = uuid.UUID(reponse["import_lot_id"])
    personne = session.execute(
        sa.select(Personne).where(Personne.import_lot_id == lot_id)
    ).scalar_one()
    assert personne.statut_lead_depuis is not None


def test_date_relance_posee_et_filtree(
    client: TestClient, session: SessionSql
) -> None:
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    proche = make_lead(session, conseiller_id=conseiller.id, statut_lead="a_rappeler")
    lointain = make_lead(session, conseiller_id=conseiller.id, statut_lead="a_rappeler")
    # Relatives au jour : une relance passée se refuse.
    jour = aujourdhui_paris()
    demain = (jour + timedelta(days=1)).isoformat()
    client.patch(f"/api/v1/leads/{proche.id}", json={"date_relance": demain})
    client.patch(
        f"/api/v1/leads/{lointain.id}",
        json={"date_relance": (jour + timedelta(days=40)).isoformat()},
    )

    corps = client.get(
        f"/api/v1/leads?relance_avant={(jour + timedelta(days=2)).isoformat()}"
        f"&conseiller_id={conseiller.id}"
    ).json()
    assert [e["id"] for e in corps["elements"]] == [str(proche.id)]
    assert corps["elements"][0]["date_relance"] == demain

    # null explicite = effacement.
    corps = client.patch(
        f"/api/v1/leads/{proche.id}", json={"date_relance": None}
    ).json()
    assert corps["date_relance"] is None


def test_quitter_a_rappeler_purge_la_relance(
    client: TestClient, session: SessionSql
) -> None:
    """Sans purge, la file "À rappeler aujourd'hui" garde des faux positifs."""
    lead = make_lead(session, statut_lead="nouveau")
    client.patch(
        f"/api/v1/leads/{lead.id}",
        json={
            "statut_lead": "a_rappeler",
            "date_relance": (aujourdhui_paris() + timedelta(days=1)).isoformat(),
        },
    )
    corps = client.patch(
        f"/api/v1/leads/{lead.id}", json={"statut_lead": "rdv_pris"}
    ).json()
    assert corps["date_relance"] is None

    # Rester "à rappeler" (édition de la seule date) ne purge rien.
    relance = (aujourdhui_paris() + timedelta(days=20)).isoformat()
    client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"statut_lead": "a_rappeler", "date_relance": relance},
    )
    corps = client.patch(
        f"/api/v1/leads/{lead.id}", json={"titre_poste": "Dir"}
    ).json()
    assert corps["date_relance"] == relance


# ---------------------------------------------------------------------------
# Photo de profil à l'import
# ---------------------------------------------------------------------------


def test_import_telecharge_et_enregistre_la_photo(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    appels = []

    def faux_telechargement(personne_id, url_source):
        appels.append((personne_id, url_source))
        return f"/api/v1/personnes/{personne_id}/photo" if url_source else None

    monkeypatch.setattr(
        "app.routers.leads.telecharger_et_enregistrer", faux_telechargement
    )
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [
                {
                    # Hors des seeds : un homonyme semé serait écarté comme doublon.
                    "nom": "Favre", "prenom": "Emile",
                    "telephone": "06 10 20 30 40",
                    "photo_url": "https://media.licdn.com/dms/image/v2/photo.jpg",
                },
                {"nom": "Sans photo", "telephone": "06 99 88 77 66"},
            ],
        },
    )
    assert reponse.status_code == 201
    lot_id = uuid.UUID(reponse.json()["import_lot_id"])
    personnes = {
        p.nom: p
        for p in session.execute(
            sa.select(Personne).where(Personne.import_lot_id == lot_id)
        ).scalars()
    }
    assert personnes["FAVRE"].photo_url == f"/api/v1/personnes/{personnes['FAVRE'].id}/photo"
    assert personnes["SANS PHOTO"].photo_url is None
    # L'URL LinkedIn brute n'est jamais conservée : seule la copie servie l'est.
    # Une ligne sans photo n'appelle pas le téléchargement.
    assert appels == [
        (personnes["FAVRE"].id, "https://media.licdn.com/dms/image/v2/photo.jpg"),
    ]


def test_import_photo_indisponible_n_echoue_pas_le_lot(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Best-effort : une photo qui échoue au téléchargement
    n'empêche jamais l'import de la ligne."""
    monkeypatch.setattr(
        "app.routers.leads.telecharger_et_enregistrer", lambda *a, **k: None
    )
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [{
                "nom": "Boyer", "telephone": "06 16 79 00 90",
                "photo_url": "https://media.licdn.com/photo-morte.jpg",
            }],
        },
    )
    assert reponse.status_code == 201
    assert reponse.json()["nb_importes"] == 1


def test_lead_element_expose_photo_url(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    lead.photo_url = f"/api/v1/personnes/{lead.id}/photo"
    session.flush()
    corps = client.get(f"/api/v1/leads?cabinet_id={ID_CABINET_DEV}").json()
    element = next(e for e in corps["elements"] if e["id"] == str(lead.id))
    assert element["photo_url"] == f"/api/v1/personnes/{lead.id}/photo"


def test_import_avec_conseiller(client: TestClient, session: SessionSql) -> None:
    """Un conseiller optionnel pour tout le lot, comme
    l'origine. Sans lui, aucun chemin n'assignerait les leads importés."""
    conseiller = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(conseiller.id),
            "lignes": [{"nom": "Clement", "telephone": "06 10 20 30 40"}],
        },
    )
    assert reponse.status_code == 201
    lot_id = uuid.UUID(reponse.json()["import_lot_id"])
    personne = session.execute(
        sa.select(Personne).where(Personne.import_lot_id == lot_id)
    ).scalar_one()
    assert personne.conseiller_id == conseiller.id


def test_import_conseiller_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    autre_cabinet = make_cabinet(session)
    invisible = make_utilisateur(session, cabinet=autre_cabinet)
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(invisible.id),
            "lignes": [{"nom": "X", "telephone": "0600000000"}],
        },
    )
    assert reponse.status_code == 404


def test_patch_lead_email_telephone(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"email": "nouveau@exemple.com", "telephone": "06 99 88 77 66"},
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["email"] == "nouveau@exemple.com"
    assert element["telephone"] == "06 99 88 77 66"


def test_patch_lead_email_telephone_null_efface(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    session.execute(
        sa.update(Personne)
        .where(Personne.id == lead.id)
        .values(email="ancien@exemple.com", telephone="06 10 20 30 40")
    )
    session.flush()
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"email": None, "telephone": None}
    )
    assert reponse.status_code == 200
    element = reponse.json()
    assert element["email"] is None
    assert element["telephone"] is None


def test_patch_lead_email_telephone_champ_absent_inchange(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, telephone="06 10 20 30 40")
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"nom": "Nouveau"})
    assert reponse.status_code == 200
    assert reponse.json()["telephone"] == "06 10 20 30 40"


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------


def test_import_sans_conseiller_422(client: TestClient, session: SessionSql) -> None:
    """Le conseiller du lot est OBLIGATOIRE (sinon un lot entier entre sans
    conseiller) : erreur explicite et rien d'écrit."""
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "lignes": [{"nom": "Mercier", "prenom": "Claude",
                        "telephone": "06 10 20 30 40"}],
        },
    )
    assert reponse.status_code == 422
    corps = reponse.json()["erreur"]
    assert corps["code"] == "champs_invalides"
    assert "conseiller_id" in corps["details"]
    assert session.execute(
        sa.select(sa.func.count()).select_from(Personne).where(Personne.nom == "Mercier")
    ).scalar_one() == 0


def test_import_lead_sans_telephone_mais_avec_email(
    client: TestClient, session: SessionSql, utilisateur_dev
) -> None:
    """Un export de prospection par mail (200 contacts, zéro numéro) n'est pas
    refusé en entier : c'est justement le lot qu'on enrichit ensuite pour
    obtenir les téléphones."""
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(utilisateur_dev.id),
            "lignes": [{"nom": "Dupin", "prenom": "Philippe",
                        "email": "p.dupin@exemple.com"}],
        },
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["nb_importes"] == 1
    personne = session.execute(
        sa.select(Personne).where(Personne.nom == "DUPIN")
    ).scalar_one()
    assert personne.telephone is None
    assert personne.email == "p.dupin@exemple.com"


def test_import_lead_sans_telephone_ni_email_refuse(
    client: TestClient, utilisateur_dev
) -> None:
    """Le plancher qui reste : un lead que personne ne peut joindre
    encombrerait le pipe sans qu'aucune action ne soit possible."""
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(utilisateur_dev.id),
            "lignes": [{"nom": "Dupin"}],
        },
    )

    assert reponse.status_code == 422, reponse.text


# ---------------------------------------------------------------------------
# Format de l'adresse e-mail
# ---------------------------------------------------------------------------


def test_creer_lead_email_malforme_refuse(client: TestClient) -> None:
    """`pas-un-email` ne passe pas la création, ne se range pas en base et ne
    s'affiche pas tel quel dans la liste. Le champ n'est pas d'affichage, il
    est le destinataire figé de toute la file des mails automatiques."""
    for email in ("pas-un-email", "jean@", "@exemple.fr", "jean dupont@exemple.fr",
                  "jean@mail", "jean@.fr"):
        reponse = client.post(
            "/api/v1/leads",
            json={"nom": "Caron", "prenom": "Ivan", "email": email},
        )
        assert reponse.status_code == 422, f"{email} : {reponse.text}"
        assert reponse.json()["erreur"]["code"] == "champs_invalides", email


def test_creer_lead_email_valide_accepte(client: TestClient) -> None:
    """Les formes réelles passent, alias compris : refuser trop serait pire
    que ne rien refuser."""
    for email in ("ivan.caron@exemple.fr", "i+crm@sous.domaine.co.uk",
                  "IVAN-CARON@Mail.FR"):
        reponse = client.post(
            "/api/v1/leads",
            json={"nom": "Caron", "prenom": "Ivan", "email": email},
        )
        assert reponse.status_code == 201, f"{email} : {reponse.text}"
        assert reponse.json()["email"] == email.strip()


def test_creer_lead_email_vide_vaut_absence(client: TestClient) -> None:
    """Un lead peut n'avoir qu'un téléphone : le vide traverse."""
    for email in (None, "", "   "):
        reponse = client.post(
            "/api/v1/leads",
            json={"nom": "Caron", "telephone": "06 01 02 03 04", "email": email},
        )
        assert reponse.status_code == 201, f"{email!r} : {reponse.text}"
        assert reponse.json()["email"] is None


def test_patch_lead_email_malforme_refuse(
    client: TestClient, session: SessionSql
) -> None:
    """Même exigence aux deux endpoints, comme pour `nom`."""
    lead = make_lead(session, nom="Caron", prenom="Ivan")
    session.commit()
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}", json={"email": "toujours-pas"}
    )
    assert reponse.status_code == 422, reponse.text


def test_patch_lead_email_null_efface_toujours(
    client: TestClient, session: SessionSql
) -> None:
    """L'effacement par `null` explicite survit au contrôle de format."""
    lead = make_lead(session, nom="Caron", prenom="Ivan")
    lead.email = "ivan.caron@exemple.fr"
    session.commit()
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"email": None})
    assert reponse.status_code == 200, reponse.text
    session.refresh(lead)
    assert lead.email is None


def test_import_email_malforme_vide_la_ligne_sans_refuser_le_lot(
    client: TestClient, utilisateur_dev
) -> None:
    """L'IMPORT ne se comporte pas comme la saisie : un fichier de 200
    contacts dont trois adresses sont fautives entre avec 197 adresses et
    trois vides. Le lead reste joignable par téléphone, et le rapport le dit
    plutôt que de le laisser découvrir sur un mail jamais parti."""
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(utilisateur_dev.id),
            "lignes": [
                {"nom": "Caron", "telephone": "06 01 02 03 04",
                 "email": "ivan.caron@exemple.fr"},
                {"nom": "Royer", "telephone": "06 02 03 04 05",
                 "email": "pas-un-email"},
                {"nom": "Chauvin", "telephone": "06 03 04 05 06",
                 "email": "wilfried@"},
            ],
        },
    )

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["nb_importes"] == 3
    assert corps["nb_emails_ignores"] == 2


def test_import_ecarte_une_adresse_du_cabinet_sans_refuser_la_ligne(
    client: TestClient, session: SessionSql, utilisateur_dev, caplog
) -> None:
    """Une adresse du cabinet n'est jamais celle d'un client
    (`adresses_du_cabinet`) : la ligne entre sans elle, le
    journal le dit sans la valeur."""
    session.get(Cabinet, ID_CABINET_DEV).email = "Contact@Cabinet-Tessier.test"
    session.commit()
    with caplog.at_level("WARNING"):
        reponse = client.post(
            "/api/v1/leads/import",
            json={
                "origine": "linkedin",
                "conseiller_id": str(utilisateur_dev.id),
                "lignes": [
                    {"nom": "Caron", "telephone": "06 01 02 03 04",
                     "email": " contact@cabinet-tessier.TEST"},
                    {"nom": "Royer", "telephone": "06 02 03 04 05",
                     "email": "guillaume.royer@exemple.fr"},
                    # La même adresse du cabinet sur une autre ligne n'en fait
                    # pas un doublon : elle n'entrera pas.
                    {"nom": "Chauvin", "telephone": "06 03 04 05 06",
                     "email": "contact@cabinet-tessier.test"},
                ],
            },
        )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["doublons"] == []
    caron, royer, chauvin = (
        session.get(Personne, uuid.UUID(i)) for i in reponse.json()["lead_ids"]
    )
    assert caron.email is None and chauvin.email is None
    assert caron.telephone
    assert royer.email == "guillaume.royer@exemple.fr"
    evenements = [
        r.evenement for r in caplog.records
        if getattr(r, "evenement", {}).get("type") == "import_leads_emails_du_cabinet_ecartes"
    ]
    assert [e["nb"] for e in evenements] == [2]
    assert "tessier" not in caplog.text.lower()


def test_import_adresse_du_cabinet_sans_telephone_refusee(
    client: TestClient, session: SessionSql, utilisateur_dev
) -> None:
    """Même ordre qu'une adresse fautive : écartée, la ligne sans téléphone
    n'est joignable par rien. 422 nommant la ligne, rien n'est écrit."""
    session.get(Cabinet, ID_CABINET_DEV).email = "contact@cabinet-tessier.test"
    session.commit()
    avant = session.execute(sa.select(sa.func.count(ImportLot.id))).scalar_one()
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(utilisateur_dev.id),
            "lignes": [
                {"nom": "Caron", "telephone": "06 01 02 03 04"},
                {"nom": "Royer", "email": "contact@cabinet-tessier.test"},
            ],
        },
    )

    assert reponse.status_code == 422, reponse.text
    assert list(reponse.json()["erreur"]["details"]) == ["lignes.1"]
    assert session.execute(sa.select(sa.func.count(ImportLot.id))).scalar_one() == avant


def test_import_email_malforme_sans_telephone_reste_refuse(
    client: TestClient, utilisateur_dev
) -> None:
    """LE NETTOYAGE PASSE AVANT LA JOIGNABILITÉ : une ligne dont la seule
    adresse est fautive n'est pas joignable, et doit être refusée comme si
    elle n'avait rien. Sans cet ordre, elle entrerait injoignable dans le
    pipe et personne ne pourrait jamais la contacter."""
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(utilisateur_dev.id),
            "lignes": [{"nom": "Royer", "email": "pas-un-email"}],
        },
    )

    assert reponse.status_code == 422, reponse.text
