"""Constructeurs d'objets de test, réutilisables par tous les modules de test.

Par défaut tout est rattaché au cabinet de développement, donc visible par
l'utilisateur que résout l'authentification. Passer un autre cabinet pour
tester le hors périmètre.
"""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session as SessionSql

from app.models.activite import AppelLead, Interaction, RendezVous
from app.models.conformite_cabinet import Assureur
from app.models.crm import FichePatrimoniale, Foyer, ImportLot, Opportunite, Personne
from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services.appels_lead import DECROCHES
from app.services.horloge import aujourdhui_paris


def _suffixe() -> str:
    return uuid.uuid4().hex[:8]


def make_reseau(
    session: SessionSql,
    nom: str | None = None,
    responsable_id: uuid.UUID | None = None,
) -> Reseau:
    reseau = Reseau(nom=nom or f"Réseau {_suffixe()}", responsable_id=responsable_id)
    session.add(reseau)
    session.flush()
    return reseau


def make_cabinet(
    session: SessionSql,
    reseau: Reseau | None = None,
    nom: str | None = None,
) -> Cabinet:
    cabinet = Cabinet(
        nom=nom or f"Cabinet {_suffixe()}",
        reseau_id=(reseau or make_reseau(session)).id,
    )
    session.add(cabinet)
    session.flush()
    return cabinet


def make_utilisateur(
    session: SessionSql,
    cabinet: Cabinet | None = None,
    role: str = "conseiller",
    role_global: str | None = None,
    nom: str = "Dupont",
    prenom: str = "Marie",
    actif: bool = True,
) -> Utilisateur:
    """`cabinet=None` : aucun rattachement (cas d'un rôle groupe)."""
    utilisateur = Utilisateur(
        id=uuid.uuid4(),
        email=f"{_suffixe()}@exemple.fr",
        nom=nom,
        prenom=prenom,
        statut_contractuel="independant",
        role_global=role_global,
        actif=actif,
    )
    session.add(utilisateur)
    session.flush()
    if cabinet is not None:
        session.add(
            UtilisateurCabinet(
                utilisateur_id=utilisateur.id, cabinet_id=cabinet.id, role=role
            )
        )
        session.flush()
    return utilisateur


def make_lead(
    session: SessionSql,
    cabinet_id: uuid.UUID = ID_CABINET_DEV,
    conseiller_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
    nom: str = "Petit",
    prenom: str = "Julien",
    statut_lead: str = "nouveau",
    archive: bool = False,
    origine: str = "linkedin",
    telephone: str = "06 10 20 30 40",
    created_at: datetime | None = None,
) -> Personne:
    """`created_at` : à poser explicitement pour les tests de période
    (sinon `now()` côté serveur)."""
    personne = Personne(
        cabinet_id=cabinet_id,
        conseiller_id=conseiller_id,
        statut="lead",
        nom=nom,
        prenom=prenom,
        telephone=telephone,
        email=f"{_suffixe()}@exemple.com",
        origine=origine,
        statut_lead=statut_lead,
        archive=archive,
    )
    if created_at is not None:
        personne.created_at = created_at
    session.add(personne)
    session.flush()
    return personne


def make_import_lot(
    session: SessionSql,
    cabinet_id: uuid.UUID = ID_CABINET_DEV,
    auteur_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
    origine: str = "linkedin",
    nb_lignes: int = 1,
) -> ImportLot:
    lot = ImportLot(
        cabinet_id=cabinet_id, auteur_id=auteur_id, origine=origine, nb_lignes=nb_lignes,
    )
    session.add(lot)
    session.flush()
    return lot


def make_personne(
    session: SessionSql,
    cabinet_id: uuid.UUID = ID_CABINET_DEV,
    conseiller_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
    statut: str = "prospect",
    nom: str = "Petit",
    prenom: str = "Julien",
    date_naissance: date | None = None,
    nature: str = "physique",
) -> Personne:
    """Personne nue, sans opportunité. Pour un prospect avec son opportunité
    implicite, voir `make_prospect_avec_opportunite`. `nature="morale"` dès
    la création : posée après coup, la raison sociale aurait déjà pris la
    forme d'un nom de personne physique."""
    personne = Personne(
        cabinet_id=cabinet_id,
        conseiller_id=conseiller_id,
        statut=statut,
        nature=nature,
        nom=nom,
        prenom=prenom,
        date_naissance=date_naissance,
        email=f"{_suffixe()}@exemple.com",
    )
    session.add(personne)
    session.flush()
    return personne


def make_foyer(session: SessionSql, *membres: Personne) -> Foyer:
    """Un foyer et, éventuellement, les membres qu'on y pose d'un coup.

    Depuis la migration 0073, `personne.foyer_id` est une FK : un `uuid4`
    posé à la main sur une personne échoue à l'écriture. Le foyer se crée
    donc ici, et lui seul donne un identifiant valide."""
    foyer = Foyer(id=uuid.uuid4())
    session.add(foyer)
    session.flush()
    for membre in membres:
        membre.foyer_id = foyer.id
    if membres:
        session.flush()
    return foyer


def version_lue(client, personne_id: uuid.UUID) -> dict:
    """La version du document servi, à renvoyer au `PUT` du bilan depuis le
    verrou optimiste.

    Un écran écrit toujours sur la fiche qu'il vient de lire ; un test qui
    écrit sans lire écrirait à l'aveugle, ce que le serveur refuse. Le GET
    d'une personne hors périmètre rend un corps d'erreur : les deux clés en
    sortent nulles, et c'est le 404 du PUT qui parlera."""
    servie = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale").json()
    return {
        "updated_at": servie.get("updated_at"),
        "bilan_personne_id": servie.get("bilan_personne_id"),
    }


def make_fiche_patrimoniale(
    session: SessionSql, personne: Personne, donnees: dict
) -> FichePatrimoniale:
    fiche = session.get(FichePatrimoniale, personne.id)
    if fiche is None:
        fiche = FichePatrimoniale(personne_id=personne.id, donnees=donnees)
        session.add(fiche)
    else:
        fiche.donnees = donnees
    session.flush()
    return fiche


def make_prospect_avec_opportunite(
    session: SessionSql,
    etape: str = "r_moins_1",
    cabinet_id: uuid.UUID = ID_CABINET_DEV,
    conseiller_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
    nom: str = "Chevalier",
    prenom: str = "Anne",
    statut_personne: str = "prospect",
    statut_opportunite: str = "en_cours",
    date_prochain_rdv: date | None = None,
) -> tuple[Personne, Opportunite]:
    """Prospect et son opportunité implicite. `statut_personne`
    pour construire directement un client déjà signé, sans repasser par
    l'endpoint de signature (tests d'agrégats rattachés à une affaire)."""
    personne = Personne(
        cabinet_id=cabinet_id,
        conseiller_id=conseiller_id,
        statut=statut_personne,
        nom=nom,
        prenom=prenom,
        email=f"{_suffixe()}@exemple.com",
    )
    session.add(personne)
    session.flush()
    opportunite = Opportunite(
        personne_id=personne.id,
        conseiller_id=conseiller_id,
        etape=etape,
        statut=statut_opportunite,
        date_prochain_rdv=date_prochain_rdv,
    )
    session.add(opportunite)
    session.flush()
    return personne, opportunite


def make_conformite_cochee(
    session: SessionSql,
    opportunite: Opportunite,
    etapes: tuple[str, ...] | None = None,
    fait_par: uuid.UUID | None = ID_UTILISATEUR_DEV,
) -> None:
    """Coche toute la checklist de conformité de l'opportunité, ou
    des seules étapes données.

    N'est pas un PRÉALABLE à l'avancée d'étape : il n'y a pas de 409
    `conformite_incomplete` ni de bloc conformité dans la modale. Les appels
    restés dans les tests d'avancée sont inertes ;
    l'aide sert désormais à monter un dossier complet quand c'est l'état qui
    est testé."""
    from app.models.conformite_etapes import ConformiteEtape
    from app.services.conformite_etapes import DOCUMENTS_PAR_ETAPE

    # Idempotente : les tests qui avancent
    # plusieurs fois la même opportunité re-cochent sans violer l'unicité
    # (opportunite, etape, document).
    deja = {
        (ligne.etape, ligne.document)
        for ligne in session.query(ConformiteEtape).filter_by(
            opportunite_id=opportunite.id
        )
    }
    for etape, documents in DOCUMENTS_PAR_ETAPE.items():
        if etapes is not None and etape not in etapes:
            continue
        for document in documents:
            if (etape, document) in deja:
                continue
            session.add(
                ConformiteEtape(
                    opportunite_id=opportunite.id,
                    etape=etape,
                    document=document,
                    fait=True,
                    fait_le=datetime.now(timezone.utc),
                    fait_par=fait_par,
                )
            )
    session.flush()


def make_admin_groupe(session: SessionSql) -> Utilisateur:
    """Utilisateur au rôle groupe : voit tous les cabinets."""
    return make_utilisateur(session, role_global="admin_groupe")


def make_interaction(
    session: SessionSql,
    personne: Personne,
    texte: str = "Rappelé, ne décroche pas.",
    auteur_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
    date: datetime | None = None,
) -> Interaction:
    interaction = Interaction(personne_id=personne.id, texte=texte, auteur_id=auteur_id)
    if date is not None:
        interaction.date = date
    session.add(interaction)
    session.flush()
    return interaction


def make_appel_lead(
    session: SessionSql,
    personne: Personne,
    resultat: str,
    appele_le: datetime | None = None,
    auteur_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
    date_prevue: datetime | None = None,
    commentaire: str | None = None,
) -> AppelLead:
    """Un appel du journal d'un lead ; `decroche` suit le résultat."""
    appel = AppelLead(
        personne_id=personne.id,
        auteur_id=auteur_id,
        resultat=resultat,
        decroche=resultat in DECROCHES,
        date_prevue=date_prevue,
        commentaire=commentaire,
    )
    if appele_le is not None:
        appel.appele_le = appele_le
    session.add(appel)
    session.flush()
    return appel


def make_rendez_vous(
    session: SessionSql,
    opportunite: Opportunite,
    type: str = "bilan_patrimonial",
    date_prevue: date | None = None,
    statut: str = "planifie",
) -> RendezVous:
    rdv = RendezVous(
        opportunite_id=opportunite.id,
        type=type,
        date_prevue=date_prevue or aujourdhui_paris(),
        statut=statut,
    )
    session.add(rdv)
    session.flush()
    return rdv


# --- Le contrôle LCB-FT, sans lequel plus rien ne se signe -----------------


def reponses_lcbft_propres() -> dict:
    """Un dossier LCB-FT propre : aucun couperet, score au plancher.

    Le même jeu que `test_lcbft_magasin.REPONSES`, ici pour les dizaines de
    tests qui ne parlent pas de LCB-FT mais signent une affaire : « pas de
    RLAB, pas d'exécution » les concerne tous.
    """
    return {
        "identite_verifiee": True,
        "residence_fiscale": "france",
        "pays_liste": "aucun",
        "ppe": "non",
        "situation_professionnelle": "salarie",
        "origine_fonds": "revenus_activite",
        "origine_fonds_justifiee": "oui",
        "entree_en_relation": "face_a_face",
        "coherence_patrimoine": "coherent",
        "secteur_activite_sensible": False,
        "tiers_payeur": False,
        "operation_complexe": False,
        "montant_versement": 20_000,
        "montant_versement_12_mois": 20_000,
        "gel_avoirs": "aucune_correspondance",
    }


def poser_controle_lcbft(client, personne_id) -> None:
    """Le contrôle client par l'API, pour les helpers de test qui n'ont que
    l'identifiant de la personne sous la main."""
    reponse = client.post(
        f"/api/v1/personnes/{personne_id}/lcbft",
        json={
            "modele": "lcbft_client",
            "reponses": reponses_lcbft_propres(),
            "engagement": True,
        },
    )
    assert reponse.status_code == 201, reponse.text


# Ce que le document d'entrée en relation exige de la fiche cabinet
# (`services/fiche_cabinet.py`).
FICHE_CABINET_COMPLETE: dict = {
    "forme_juridique": "SAS",
    "capital_social": Decimal("10000.00"),
    "siren": "812 345 678",
    "rcs": "Paris",
    "code_naf": "6622Z",
    "adresse": "12 rue de la Bourse, 75002 Paris",
    "telephone": "01 42 00 00 00",
    "email": "contact@exemple.test",
    "code_orias": "12345678",
    "categorie_courtier": "b",
    "niveau_conseil": 1,
    "encaisse_des_fonds": False,
    "modes_remuneration": ["commission"],
    "rcp_assureur": "Assureur Exemple",
    "rcp_numero_police": "127 000 111",
    "reclamation_adresse": "Service réclamation, 12 rue de la Bourse, 75002 Paris",
    "reclamation_email": "reclamation@exemple.test",
    "reclamation_responsable": "Jean DUPONT",
    "mediateur_nom": "Médiateur de la consommation",
    "mediateur_adresse": "1 rue de la Médiation, 75001 Paris",
    "mediateur_email": "mediation@exemple.test",
    "rgpd_responsable": "Jean DUPONT, contact@exemple.test",
}


# Les trois champs dont dépendent les exigences conditionnelles : forcés,
# pas seulement comblés, sinon une base locale où le cabinet de dev est en
# catégorie b sans assureur, ou encaisse sans garantie, laisserait la fiche
# incomplète et toute la suite qui crée un DER en 409 sans rien dire.
FICHE_CABINET_FORCES: dict = {
    "categorie_courtier": "c",
    "encaisse_des_fonds": False,
    "modes_remuneration": ["commission"],
}
# Les facultatifs, remis à vide quand on force : un site ou un nom
# commercial saisis sur la base locale ne doivent pas s'imprimer dans un
# document que les tests lisent mot à mot.
FICHE_CABINET_FACULTATIFS_VIDES: dict = {
    "nom_commercial": None,
    "site_internet": None,
    "numero_cncef": None,
    "rcp_date_expiration": None,
    "date_adhesion": None,
    "liens_financiers": None,
    "reclamation_procedure_url": None,
    "mediateur_site": None,
    "rgpd_dpo": None,
}


def completer_fiche_cabinet(
    session: SessionSql, cabinet: Cabinet, forcer: bool = True, **sur
) -> Cabinet:
    """Pose ce que le DER exige (et rien d'autre) : un DER se crée alors.

    `forcer` (défaut) : les valeurs de la fixture ÉCRASENT celles en base,
    annulées avec la transaction du test comme le reste. Sans cela, un
    cabinet de dev rempli à la main sur la base locale ferait lire ses
    vraies valeurs aux tests. `forcer=False` ne comble que le vide, les trois conditionnels
    restant forcés."""
    base = {**FICHE_CABINET_FACULTATIFS_VIDES, **FICHE_CABINET_COMPLETE} if forcer else FICHE_CABINET_COMPLETE
    for champ, valeur in {**base, **sur}.items():
        if forcer or champ in FICHE_CABINET_FORCES or getattr(cabinet, champ) in (None, ""):
            setattr(cabinet, champ, valeur)
    session.flush()
    return cabinet


def make_der_signe(
    session: SessionSql, personne: Personne, signe_le: date | None = None
):
    """Le DER SIGNÉ de la personne : sans lui, la conformité
    client n'est jamais « à jour »."""
    from app.models.reglementaire import DocumentGenere

    document = DocumentGenere(
        personne_id=personne.id, type="der", statut="signe",
        signe_le=signe_le or aujourdhui_paris(),
    )
    session.add(document)
    session.flush()
    return document




def make_assureur(
    session: SessionSql,
    nom: str | None = None,
    actif: bool = True,
    perimetre_cabinet: uuid.UUID = ID_CABINET_DEV,
) -> Assureur:
    """Un assureur de la liste d'un cabinet (`perimetre_cabinet`, le cabinet
    de développement par défaut)."""
    assureur = Assureur(
        cabinet_id=perimetre_cabinet, nom=nom or f"Assureur {_suffixe()}", actif=actif
    )
    session.add(assureur)
    session.flush()
    return assureur
