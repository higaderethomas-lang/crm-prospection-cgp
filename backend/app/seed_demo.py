"""Données de démonstration, entièrement inventées.

    uv run python -m app.seed_demo

Idempotent : identifiants fixes, ce qui existe déjà n'est pas recréé. Pose :

- un réseau et le cabinet « Cabinet Démo Patrimoine », fiche réglementaire
  remplie (le DER se génère) ;
- le compte `demo@exemple.fr`, mot de passe `Demo-CRM-2026`, titulaire du
  cabinet (le mot de passe est remis à cette valeur à chaque passage) ;
- une vingtaine de leads à différents statuts d'appel ;
- des prospects sur chacune des cinq étapes du pipe (R-1, R0, R1, R2,
  Rsign), dont deux avec un bilan patrimonial partiellement rempli, un
  business potentiel saisi (PU, PP, PS) et un dossier déjà signé ;
- deux sociétés liées à leur dirigeant (bénéficiaire effectif) ;
- la conformité du cabinet : agréments CIF (association cncef), COA et carte T déclarés, une liste
  d'assureurs, des pièces validées, une à valider, une archivée (fichiers
  PDF factices écrits sur disque par `stockage_documents`) ;
- des documents de conformité client partis en signature (écran Suivi des
  signatures) : trois enveloppes en cours, dont une sans réponse depuis plus
  de cinq jours (à relancer), et deux signées ces derniers jours.

Noms courants, téléphones en 06 00 00 00 xx, emails en @exemple.fr : aucune
donnée réelle. Refuse toute base non locale (`exiger_base_locale`).
"""

import uuid

import sqlalchemy as sa
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.auth import hacher_mot_de_passe
from app.db import Session, exiger_base_locale
from app.models.activite import AppelLead, Potentiel, RendezVous
from app.models.analyse_rdv import AnalyseRdv, PropositionTranscript
from app.models.conformite_cabinet import Assureur, PieceCabinet
from app.models.crm import BeneficiaireEffectif, FichePatrimoniale, Opportunite, Personne
from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet
from app.models.reglementaire import (
    DocumentGenere,
    EnveloppeDocument,
    EnveloppeSignature,
    SignataireDocument,
)
from app.services import stockage_documents
from app.services.horloge import aujourdhui_paris

EMAIL_DEMO = "demo@exemple.fr"
MOT_DE_PASSE_DEMO = "Demo-CRM-2026"
NOM_CABINET_DEMO = "Cabinet Démo Patrimoine"


def _id(n: int) -> uuid.UUID:
    """Identifiants fixes et lisibles : c'est ce qui rend le seed idempotent."""
    return uuid.UUID(f"de000000-0000-4000-8000-{n:012d}")


ID_RESEAU = _id(1)
ID_CABINET = _id(2)
ID_UTILISATEUR = _id(3)


def _telephone(n: int) -> str:
    return f"06 00 00 00 {n:02d}"


FICHE_CABINET: dict[str, Any] = {
    "forme_juridique": "SAS",
    "capital_social": Decimal("10000.00"),
    "siren": "000 000 000",
    "rcs": "Lyon",
    "code_naf": "6622Z",
    "adresse": "1 place de l'Exemple, 69000 Lyon",
    "telephone": "04 00 00 00 00",
    "email": "contact@exemple.fr",
    "code_orias": "00000000",
    "categorie_courtier": "c",
    "niveau_conseil": 1,
    "encaisse_des_fonds": False,
    "modes_remuneration": ["commission"],
    "rcp_assureur": "Assureur Exemple",
    "rcp_numero_police": "000 000 000",
    "reclamation_adresse": "Service réclamations, 1 place de l'Exemple, 69000 Lyon",
    "reclamation_email": "reclamations@exemple.fr",
    "reclamation_responsable": "Claire MARTIN",
    "mediateur_nom": "Médiateur de la consommation (exemple)",
    "mediateur_adresse": "1 rue de la Médiation, 75000 Paris",
    "mediateur_email": "mediation@exemple.fr",
    "rgpd_responsable": "Claire MARTIN, contact@exemple.fr",
}

# (prénom, nom, civilité, statut_lead, profil, profession, entreprise, ville)
LEADS: list[tuple[str, str, str, str, str, str, str, str]] = [
    ("Julien", "Bernard", "M.", "nouveau", "dirigeant", "Gérant", "Bernard Menuiserie", "Lyon"),
    ("Sophie", "Thomas", "Mme", "nouveau", "salarie", "Ingénieure", "", "Villeurbanne"),
    ("Nicolas", "Petit", "M.", "nouveau", "dirigeant", "Président", "Petit Logistique", "Lyon"),
    ("Camille", "Robert", "Mme", "nouveau", "salarie", "Pharmacienne", "", "Caluire"),
    ("Antoine", "Richard", "M.", "injoignable", "dirigeant", "Gérant", "Richard Bâtiment", "Bron"),
    ("Laura", "Durand", "Mme", "injoignable", "salarie", "Cadre commerciale", "", "Lyon"),
    ("Maxime", "Dubois", "M.", "a_rappeler", "dirigeant", "Fondateur", "Dubois Conseil", "Lyon"),
    ("Emma", "Moreau", "Mme", "a_rappeler", "salarie", "Médecin", "", "Écully"),
    ("Hugo", "Laurent", "M.", "a_rappeler", "dirigeant", "Gérant", "Laurent Transports", "Vénissieux"),
    ("Léa", "Simon", "Mme", "a_rappeler", "salarie", "Avocate", "", "Lyon"),
    ("Thierry", "Michel", "M.", "rdv_pris", "dirigeant", "Président", "Michel Industrie", "Givors"),
    ("Chloé", "Lefebvre", "Mme", "rdv_pris", "salarie", "Architecte", "", "Lyon"),
    ("Lucas", "Leroy", "M.", "pas_interesse", "salarie", "Professeur", "", "Oullins"),
    ("Manon", "Roux", "Mme", "pas_interesse", "dirigeant", "Gérante", "Roux Fleurs", "Lyon"),
    ("Paul", "David", "M.", "hors_cible", "salarie", "Étudiant", "", "Lyon"),
    ("Inès", "Bertrand", "Mme", "nouveau", "dirigeant", "Directrice", "Bertrand Studio", "Lyon"),
    ("Louis", "Morel", "M.", "nouveau", "salarie", "Dentiste", "", "Tassin"),
    ("Sarah", "Fournier", "Mme", "injoignable", "salarie", "Infirmière", "", "Lyon"),
    ("Arthur", "Girard", "M.", "a_rappeler", "dirigeant", "Gérant", "Girard Auto", "Décines"),
    ("Jade", "Bonnet", "Mme", "nouveau", "salarie", "Consultante", "", "Lyon"),
    ("Gabriel", "Dupont", "M.", "opposition", "salarie", "Comptable", "", "Lyon"),
]

# Résultat d'appel cohérent avec chaque statut de lead.
APPEL_PAR_STATUT = {
    "injoignable": ("messagerie", False),
    "a_rappeler": ("a_relancer", True),
    "rdv_pris": ("rdv", True),
    "pas_interesse": ("pas_interesse", True),
    "hors_cible": ("hors_cible", True),
    "opposition": ("opposition", True),
}


def _etat_civil(**champs: str) -> dict[str, Any]:
    base = {
        "civilite": "", "nom": "", "nomNaissance": "", "prenom": "", "autresPrenoms": "",
        "dateNaissance": "", "lieuNaissance": "", "nationalite": "Française",
        "residenceFiscale": "france", "ppe": False,
        "pieceIdentite": "Carte nationale d'identité", "numPiece": "",
        "telephone": "", "email": "", "statutPro": "", "profession": "", "employeur": "",
        "secteurActivite": "", "revenuAnnuel": "", "niveauEtudes": "", "assurancesDetenues": "",
    }
    return base | champs


BILAN_MARTIN: dict[str, Any] = {
    "personne1": _etat_civil(
        civilite="M.", nom="Martin", prenom="Pierre", dateNaissance="12/04/1975",
        lieuNaissance="Lyon", statutPro="Dirigeant(e) de société",
        profession="Dirigeant de société", employeur="Martin Équipements",
        revenuAnnuel="120 000", telephone=_telephone(50), email="pierre.martin@exemple.fr",
    ),
    "personne2": _etat_civil(
        civilite="Mme", nom="Martin", prenom="Isabelle", dateNaissance="03/09/1977",
        lieuNaissance="Grenoble", statutPro="Salarié(e)", profession="Cadre bancaire",
        revenuAnnuel="65 000", telephone=_telephone(51), email="isabelle.martin@exemple.fr",
    ),
    "situationMatrimoniale": "Marié(e)",
    "regimeMatrimonial": "Communauté réduite aux acquêts",
    "enfants": [
        {"prenom": "Léo", "anneeNaissance": "2008", "aCharge": True},
        {"prenom": "Alice", "anneeNaissance": "2012", "aCharge": True},
    ],
    "personnesACharge": "2",
    "adresse": "10 rue de l'Exemple",
    "codePostal": "69006",
    "ville": "Lyon",
    "biensImmobiliers": [
        {"type": "Résidence principale", "description": "Appartement, 140 m²",
         "valeur": "650 000", "creditRestant": "210 000", "loyerMensuel": "",
         "attribution": "Commun"},
    ],
    "placementsFinanciers": [
        {"type": "Assurance vie", "etablissement": "Assureur Exemple", "encours": "120 000",
         "dateOuverture": "2016-05-01", "attribution": "personne1"},
        {"type": "PEA", "etablissement": "Banque Exemple", "encours": "45 000",
         "dateOuverture": "2014-02-10", "attribution": "personne2"},
    ],
    "liquidites": "30 000",
    "epargnePrecaution": "25 000",
    "revenus": [
        {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
         "libelle": "Rémunération de gérance", "montant_brut": "120 000"},
        {"id": "r2", "titulaire": "personne2", "categorie": "traitements_salaires",
         "libelle": "Salaire", "montant_brut": "65 000"},
    ],
    "credits": [
        {"id": "c1", "type": "immo_rp", "libelle": "Prêt résidence principale",
         "titulaire": "foyer", "nature": "amortissable", "periodicite": "mensuelle",
         "capital_initial": "320 000", "taux_nominal_pct": "1.60",
         "duree_mois": "240", "date_deblocage": "2017-06-01", "bien_id": "bien:0"},
    ],
    "tmi": "41",
    "nbParts": "3",
    "ifi": False,
}

BILAN_LEMAIRE: dict[str, Any] = {
    "personne1": _etat_civil(
        civilite="Mme", nom="Lemaire", prenom="Nathalie", dateNaissance="21/11/1968",
        lieuNaissance="Lyon", statutPro="Profession libérale", profession="Kinésithérapeute",
        revenuAnnuel="80 000", telephone=_telephone(52), email="nathalie.lemaire@exemple.fr",
    ),
    "situationMatrimoniale": "Divorcé(e)",
    "enfants": [{"prenom": "Hugo", "anneeNaissance": "2001", "aCharge": False}],
    "adresse": "5 avenue de l'Exemple",
    "codePostal": "69003",
    "ville": "Lyon",
    "placementsFinanciers": [
        {"type": "PER", "etablissement": "Assureur Exemple", "encours": "38 000",
         "dateOuverture": "2019-01-15", "attribution": "personne1"},
    ],
    "liquidites": "15 000",
    "revenus": [
        {"id": "r1", "titulaire": "personne1", "categorie": "bnc",
         "libelle": "Honoraires", "montant_brut": "80 000", "regime": "reel"},
    ],
    "tmi": "30",
    "nbParts": "1",
}

# (n, prénom, nom, civilité, étape, bilan, profession). L'étape « signe »
# est celle d'un dossier sorti du pipe après Rsign (opportunité signée).
PROSPECTS: list[tuple[int, str, str, str, str, dict | None, str]] = [
    (50, "Pierre", "Martin", "M.", "r1", BILAN_MARTIN, "Dirigeant de société"),
    (52, "Nathalie", "Lemaire", "Mme", "r1", BILAN_LEMAIRE, "Kinésithérapeute"),
    (53, "François", "Garnier", "M.", "r0", None, "Gérant"),
    (54, "Élise", "Faure", "Mme", "r0", None, "Notaire"),
    (55, "Vincent", "Rousseau", "M.", "r_moins_1", None, "Ingénieur"),
    (56, "Camille", "Bertrand", "Mme", "r2", None, "Pharmacienne"),
    (57, "Julien", "Moreau", "M.", "r2", None, "Architecte"),
    (58, "Sophie", "Lambert", "Mme", "r_sign", None, "Chirurgienne-dentiste"),
    (59, "Antoine", "Girard", "M.", "signe", None, "Expert-comptable"),
]

# Business potentiel saisi : (n du prospect, domaine, PU, PP annualisée, PS).
POTENTIELS: list[tuple[int, str, int, int, int]] = [
    (50, "epargne", 150_000, 0, 50_000),
    (50, "retraite", 0, 6_000, 0),
    (52, "retraite", 0, 4_800, 0),
    (53, "epargne", 40_000, 0, 0),
    (56, "epargne", 200_000, 0, 30_000),
    (57, "retraite", 20_000, 3_600, 0),
    (58, "epargne", 300_000, 0, 100_000),
    (59, "epargne", 120_000, 2_400, 0),
]

# Rendez-vous de l'étape courante (le type que pose le pipe).
TYPE_RDV_PAR_ETAPE = {
    "r_moins_1": "presentation", "r0": "presentation", "r1": "bilan_patrimonial",
    "r2": "allocation", "r_sign": "signature",
}

ASSUREURS: tuple[str, ...] = (
    "Assurances du Littoral", "Vie Exemple Mutuelle", "Prévoyance des Coteaux",
)

# Un PDF minimal, lisible par tout lecteur : les pièces de démonstration.
PDF_FACTICE = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)

# (n, raison sociale, dirigeant (n du prospect), part détenue)
SOCIETES: list[tuple[int, str, int, str]] = [
    (60, "Martin Équipements SAS", 50, "80"),
    (61, "Garnier Rénovation SARL", 53, "100"),
]


def _socle(session: SessionSql) -> Utilisateur:
    if session.get(Reseau, ID_RESEAU) is None:
        session.add(Reseau(id=ID_RESEAU, nom="Réseau Démo"))
    utilisateur = session.get(Utilisateur, ID_UTILISATEUR)
    if utilisateur is None:
        utilisateur = Utilisateur(
            id=ID_UTILISATEUR, email=EMAIL_DEMO, prenom="Claire", nom="Martin",
            statut_contractuel="independant", telephone=_telephone(1),
        )
        session.add(utilisateur)
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(MOT_DE_PASSE_DEMO)
    utilisateur.doit_changer_mdp = False
    utilisateur.actif = True
    session.flush()
    cabinet = session.get(Cabinet, ID_CABINET)
    if cabinet is None:
        cabinet = Cabinet(
            id=ID_CABINET, nom=NOM_CABINET_DEMO, reseau_id=ID_RESEAU,
            titulaire_id=ID_UTILISATEUR, agrement_coa=True, **FICHE_CABINET,
        )
        session.add(cabinet)
        session.flush()
    if session.get(UtilisateurCabinet, (ID_UTILISATEUR, ID_CABINET)) is None:
        session.add(
            UtilisateurCabinet(utilisateur_id=ID_UTILISATEUR, cabinet_id=ID_CABINET, role="titulaire")
        )
    session.flush()
    return utilisateur


def _leads(session: SessionSql, maintenant: datetime) -> int:
    crees = 0
    for rang, (prenom, nom, civilite, statut, profil, profession, entreprise, ville) in enumerate(
        LEADS, start=10
    ):
        if session.get(Personne, _id(rang)) is not None:
            continue
        lead = Personne(
            id=_id(rang), cabinet_id=ID_CABINET, conseiller_id=ID_UTILISATEUR,
            statut="lead", statut_lead=statut, statut_lead_depuis=maintenant - timedelta(days=rang),
            archive=statut in ("hors_cible", "opposition"),
            civilite=civilite, prenom=prenom, nom=nom, profil_lead=profil,
            profession=profession, entreprise=entreprise or None, ville=ville,
            telephone=_telephone(rang), email=f"{prenom.lower()}.{nom.lower()}@exemple.fr",
            origine="linkedin" if rang % 2 else "recommandation",
            date_relance=aujourdhui_paris() + timedelta(days=rang % 7) if statut == "a_rappeler" else None,
        )
        session.add(lead)
        session.flush()
        if statut in APPEL_PAR_STATUT:
            resultat, decroche = APPEL_PAR_STATUT[statut]
            session.add(
                AppelLead(
                    personne_id=lead.id, auteur_id=ID_UTILISATEUR, resultat=resultat,
                    decroche=decroche, appele_le=maintenant - timedelta(days=rang % 5, hours=2),
                    commentaire="Appel de démonstration.",
                )
            )
        crees += 1
    session.flush()
    return crees


def _prospects(session: SessionSql, maintenant: datetime) -> int:
    crees = 0
    for n, prenom, nom, civilite, etape, bilan, profession in PROSPECTS:
        if session.get(Personne, _id(n)) is not None:
            continue
        personne = Personne(
            id=_id(n), cabinet_id=ID_CABINET, conseiller_id=ID_UTILISATEUR,
            statut="prospect", civilite=civilite, prenom=prenom, nom=nom,
            profession=profession, ville="Lyon", telephone=_telephone(n),
            email=f"{prenom.lower()}.{nom.lower()}@exemple.fr", origine="recommandation",
        )
        session.add(personne)
        session.flush()
        signe = etape == "signe"
        prochain = None if signe else aujourdhui_paris() + timedelta(days=n % 10 + 2)
        opportunite = Opportunite(
            personne_id=personne.id, conseiller_id=ID_UTILISATEUR,
            etape="r_sign" if signe else etape,
            statut="signee" if signe else "en_cours", date_prochain_rdv=prochain,
        )
        session.add(opportunite)
        session.flush()
        session.add(
            RendezVous(
                opportunite_id=opportunite.id,
                type="signature" if signe else TYPE_RDV_PAR_ETAPE[etape],
                date_prevue=prochain or aujourdhui_paris() - timedelta(days=3),
                statut="honore" if signe else "planifie", auteur_id=ID_UTILISATEUR,
            )
        )
        for rang, (cible, domaine, pu, pp, ps) in enumerate(POTENTIELS):
            if cible == n:
                session.add(
                    Potentiel(
                        id=_id(500 + rang), personne_id=personne.id, domaine=domaine,
                        montant_pu=Decimal(pu), montant_pp_annualise=Decimal(pp),
                        montant_ps=Decimal(ps), auteur_id=ID_UTILISATEUR,
                    )
                )
        if bilan is not None:
            session.add(FichePatrimoniale(personne_id=personne.id, donnees=bilan))
        crees += 1
    session.flush()
    return crees


def _societes(session: SessionSql) -> int:
    crees = 0
    for n, raison_sociale, dirigeant, part in SOCIETES:
        if session.get(Personne, _id(n)) is not None:
            continue
        session.add(
            Personne(
                id=_id(n), cabinet_id=ID_CABINET, conseiller_id=ID_UTILISATEUR,
                statut="prospect", nature="morale", nom=raison_sociale,
                dirigeant_id=_id(dirigeant), ville="Lyon", telephone=_telephone(n),
                email=f"contact{n}@exemple.fr",
            )
        )
        session.flush()
        session.add(
            BeneficiaireEffectif(societe_id=_id(n), personne_id=_id(dirigeant), part_detenue=Decimal(part))
        )
        crees += 1
    session.flush()
    return crees


def _piece(
    session: SessionSql, n: int, type_piece: str, etat: str, maintenant: datetime, **champs: Any
) -> bool:
    if session.get(PieceCabinet, _id(n)) is not None:
        return False
    cle = stockage_documents.enregistrer_piece_cabinet(_id(n), PDF_FACTICE, "application/pdf")
    valide = etat in ("validee", "archivee")
    session.add(
        PieceCabinet(
            id=_id(n), cabinet_id=ID_CABINET, type_piece=type_piece, etat=etat,
            fichier_cle=cle, nom_fichier=f"{type_piece}.pdf", mime="application/pdf",
            taille_octets=len(PDF_FACTICE), depose_par=ID_UTILISATEUR,
            valide_par=ID_UTILISATEUR if valide else None,
            valide_le=maintenant - timedelta(days=30) if valide else None,
            archivee_le=maintenant - timedelta(days=10) if etat == "archivee" else None,
            **champs,
        )
    )
    session.flush()
    return True


def _conformite_cabinet(session: SessionSql, maintenant: datetime) -> int:
    """Agréments déclarés, liste d'assureurs et pièces dans divers états :
    deux validées, une lue à valider, une archivée (remplacée)."""
    cabinet = session.get(Cabinet, ID_CABINET)
    if cabinet.agrements_declares_le is None:
        cabinet.agrement_coa = True
        cabinet.agrement_carte_t = True
        cabinet.categorie_orias_assurance = "coa"
        cabinet.association = "autre"
        cabinet.agrements_declares_le = maintenant
    # Le cabinet de démonstration est aussi CIF (conseil non indépendant,
    # RTO rémunérée par honoraires). À part : une base semée avant le statut
    # CIF le reçoit au semis suivant ; un CIF déjà déclaré n'est pas touché.
    if not cabinet.agrement_cif and cabinet.association_cif is None:
        cabinet.agrement_cif = True
        cabinet.association_cif = "cncef"
        cabinet.numero_adherent_cif = "CNCEF-0000"
        cabinet.conseil_cif_independant = False
        cabinet.conditions_mission_cif = {
            "mode_remuneration": "honoraires", "honoraires_montant": "1 500 €",
            "duree_mois": 12, "suivi_periodique": True,
        }
        cabinet.rto_remuneration = "honoraires"
        cabinet.rto_bareme = [
            {"libelle": "Arbitrage entre OPC", "montant": "50 €"},
            {"libelle": "Souscription de parts d'OPC", "montant": "30 €"},
        ]
        cabinet.statuts_modifies_le = maintenant
    for rang, nom in enumerate(ASSUREURS):
        if session.get(Assureur, _id(400 + rang)) is None:
            session.add(Assureur(id=_id(400 + rang), cabinet_id=ID_CABINET, nom=nom))
    session.flush()
    aujourd_hui = aujourdhui_paris()
    rc = {
        "assureur": "Assurances du Littoral", "numero_police": "RC-0001",
        "montant_sinistre": 1_600_000, "montant_annee": 2_300_000,
    }
    creees = [
        _piece(session, 300, "kbis", "validee", maintenant,
               date_document=aujourd_hui - timedelta(days=20),
               date_expiration=aujourd_hui + timedelta(days=345)),
        _piece(session, 301, "rc_pro", "archivee", maintenant, valeurs=rc,
               date_expiration=aujourd_hui - timedelta(days=15)),
        _piece(session, 302, "rc_pro", "validee", maintenant, valeurs=rc, valeurs_lues=rc,
               date_document=aujourd_hui - timedelta(days=14),
               date_expiration=aujourd_hui + timedelta(days=20)),
        _piece(session, 303, "attestation_orias", "lue", maintenant,
               valeurs_lues={"numero_orias": "00000000"}),
    ]
    return sum(creees)


# Enveloppes de signature : (n, prospect, documents, jours depuis l'envoi,
# jours depuis la signature ou None si en cours, échéance en jours ou None).
ENVELOPPES: list[tuple[int, int, tuple[str, ...], int, int | None, int | None]] = [
    # Sans réponse depuis 8 jours : l'écran propose « Relancer ».
    (600, 58, ("der", "lettre_mission"), 8, None, 7),
    (601, 50, ("der", "bilan_patrimonial"), 2, None, 28),
    (602, 54, ("rapport_lcb_ft",), 3, None, None),
    (603, 59, ("der", "lettre_mission"), 12, 9, None),
    (604, 56, ("der",), 6, 4, None),
]


def _signatures(session: SessionSql, maintenant: datetime) -> int:
    """Des documents de conformité client envoyés par enveloppe, comme le
    fait l'écran : le conseiller signe en premier (déjà fait ici), puis le
    client. Sans prestataire : aucune référence externe."""
    conseiller = session.get(Utilisateur, ID_UTILISATEUR)
    nom_conseiller = f"{conseiller.prenom} {conseiller.nom.upper()}"
    aujourd_hui = aujourdhui_paris()
    creees = 0
    for n, prospect, types, envoi, signature, echeance in ENVELOPPES:
        if session.get(EnveloppeSignature, _id(n)) is not None:
            continue
        personne = session.get(Personne, _id(prospect))
        envoyee_le = maintenant - timedelta(days=envoi)
        signe_le = aujourd_hui - timedelta(days=signature) if signature is not None else None
        nom_client = f"{personne.prenom} {personne.nom.upper()}"
        session.add(
            EnveloppeSignature(
                id=_id(n), personne_id=personne.id, nom=f"Conformité client - {nom_client}",
                expire_le=aujourd_hui + timedelta(days=echeance) if echeance else None,
                statut="signee" if signe_le else "envoyee",
                envoyee_le=envoyee_le, envoyee_par=ID_UTILISATEUR,
            )
        )
        session.flush()
        for rang, type_document in enumerate(types):
            document_id = _id(n + 100 + rang * 10)
            session.add(
                DocumentGenere(
                    id=document_id, personne_id=personne.id, type=type_document,
                    contenu_html=f"<p>Document de démonstration ({type_document}).</p>",
                    statut="signe" if signe_le else "envoye_signature",
                    genere_par=ID_UTILISATEUR,
                    genere_le=envoyee_le - timedelta(hours=1),
                    finalise_le=envoyee_le - timedelta(minutes=30),
                    envoye_signature_le=envoyee_le, signe_le=signe_le,
                    date_limite_signature=(
                        aujourd_hui + timedelta(days=echeance) if echeance else None
                    ),
                )
            )
            session.flush()
            stockage_documents.enregistrer_pdf(document_id, PDF_FACTICE)
            session.add(
                EnveloppeDocument(enveloppe_id=_id(n), document_genere_id=document_id, ordre=rang)
            )
            session.add_all([
                SignataireDocument(
                    document_genere_id=document_id, ordre=0, nom=nom_conseiller,
                    email=EMAIL_DEMO, signe_le=envoyee_le.date(),
                ),
                SignataireDocument(
                    document_genere_id=document_id, ordre=1, personne_id=personne.id,
                    nom=nom_client, email=personne.email, signe_le=signe_le,
                ),
            ])
        session.flush()
        creees += 1
    return creees


# Une analyse IA de rendez-vous déjà faite sur le bilan de Pierre Martin : ce
# qui attend le conseiller (une valeur à confirmer, un conflit avec le bilan).
# Aucun appel à l'IA : l'analyse est posée telle qu'elle aurait été rendue.
TRANSCRIPT_DEMO = (
    "Conseiller : on fait le point sur vos revenus. Client : ma rémunération de "
    "gérance est passée à 130 000 euros cette année. On paie à peu près "
    "14 000 euros d'impôt sur le revenu. Ce qu'on veut, c'est préparer la "
    "retraite et aider les enfants pour leurs études."
)
RESUME_DEMO = (
    "Hausse de la rémunération de gérance (130 000 euros annoncés), impôt sur "
    "le revenu d'environ 14 000 euros. Objectifs : retraite, études des enfants."
)


def _analyse_rdv(session: SessionSql, maintenant: datetime) -> int:
    if session.get(AnalyseRdv, _id(700)) is not None:
        return 0
    personne_id = _id(50)
    rendez_vous = session.execute(
        sa.select(RendezVous)
        .join(Opportunite, Opportunite.id == RendezVous.opportunite_id)
        .where(Opportunite.personne_id == personne_id)
        .limit(1)
    ).scalar_one_or_none()
    fiche = session.get(FichePatrimoniale, personne_id)
    if rendez_vous is None or fiche is None:
        return 0
    session.add(
        AnalyseRdv(
            id=_id(700), rendez_vous_id=rendez_vous.id, personne_id=personne_id,
            transcript=TRANSCRIPT_DEMO, resume=RESUME_DEMO, cree_le=maintenant,
            cree_par=ID_UTILISATEUR,
        )
    )
    session.flush()
    # `a_confirmer` : le champ était vide, la valeur estimée y est écrite.
    fiche.donnees = {**fiche.donnees, "impotRevenu": "14000"}
    session.add_all([
        PropositionTranscript(
            id=_id(701), analyse_id=_id(700), personne_id=personne_id,
            champ="impotRevenu", valeur="14000", certitude="approximatif",
            statut="a_confirmer",
            citation="On paie à peu près 14 000 euros d'impôt sur le revenu.",
        ),
        PropositionTranscript(
            id=_id(702), analyse_id=_id(700), personne_id=personne_id,
            champ="personne1.revenuAnnuel", valeur="130000", certitude="affirme",
            statut="conflit", valeur_actuelle="120 000",
            citation="ma rémunération de gérance est passée à 130 000 euros cette année.",
        ),
    ])
    session.flush()
    return 1


def semer(session: SessionSql) -> dict[str, int]:
    maintenant = datetime.now(timezone.utc)
    _socle(session)
    return {
        "leads": _leads(session, maintenant),
        "prospects": _prospects(session, maintenant),
        "societes": _societes(session),
        "pieces_cabinet": _conformite_cabinet(session, maintenant),
        "enveloppes": _signatures(session, maintenant),
        "analyses_rdv": _analyse_rdv(session, maintenant),
    }


def main() -> None:
    exiger_base_locale()
    with Session() as session:
        bilan = semer(session)
        session.commit()
    print(
        f"Démo prête : {bilan['leads']} lead(s), {bilan['prospects']} prospect(s), "
        f"{bilan['societes']} société(s), {bilan['pieces_cabinet']} pièce(s) cabinet, "
        f"{bilan['enveloppes']} enveloppe(s) de signature, "
        f"{bilan['analyses_rdv']} analyse(s) de rendez-vous créés. "
        f"Connexion : {EMAIL_DEMO} / {MOT_DE_PASSE_DEMO}"
    )


if __name__ == "__main__":
    main()
