"""Données de démonstration, entièrement inventées.

    uv run python -m app.seed_demo

Idempotent : identifiants fixes, ce qui existe déjà n'est pas recréé. Pose :

- un réseau et le cabinet « Cabinet Démo Patrimoine », fiche réglementaire
  remplie (le DER se génère) ;
- le compte `demo@exemple.fr`, mot de passe `Demo-CRM-2026`, titulaire du
  cabinet (le mot de passe est remis à cette valeur à chaque passage) ;
- une vingtaine de leads à différents statuts d'appel ;
- cinq prospects aux étapes R-1, R0 et R1, dont deux avec un bilan
  patrimonial partiellement rempli ;
- deux sociétés liées à leur dirigeant (bénéficiaire effectif).

Noms courants, téléphones en 06 00 00 00 xx, emails en @exemple.fr : aucune
donnée réelle. Refuse toute base non locale (`exiger_base_locale`).
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.auth import hacher_mot_de_passe
from app.db import Session, exiger_base_locale
from app.models.activite import AppelLead, RendezVous
from app.models.crm import BeneficiaireEffectif, FichePatrimoniale, Opportunite, Personne
from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet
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

# (n, prénom, nom, civilité, étape, bilan, profession)
PROSPECTS: list[tuple[int, str, str, str, str, dict | None, str]] = [
    (50, "Pierre", "Martin", "M.", "r1", BILAN_MARTIN, "Dirigeant de société"),
    (52, "Nathalie", "Lemaire", "Mme", "r1", BILAN_LEMAIRE, "Kinésithérapeute"),
    (53, "François", "Garnier", "M.", "r0", None, "Gérant"),
    (54, "Élise", "Faure", "Mme", "r0", None, "Notaire"),
    (55, "Vincent", "Rousseau", "M.", "r_moins_1", None, "Ingénieur"),
]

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
        prochain = aujourdhui_paris() + timedelta(days=n % 10 + 2)
        opportunite = Opportunite(
            personne_id=personne.id, conseiller_id=ID_UTILISATEUR,
            etape=etape, statut="en_cours", date_prochain_rdv=prochain,
        )
        session.add(opportunite)
        session.flush()
        session.add(
            RendezVous(
                opportunite_id=opportunite.id,
                type="bilan_patrimonial" if etape == "r1" else "presentation",
                date_prevue=prochain, statut="planifie", auteur_id=ID_UTILISATEUR,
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


def semer(session: SessionSql) -> dict[str, int]:
    maintenant = datetime.now(timezone.utc)
    _socle(session)
    return {
        "leads": _leads(session, maintenant),
        "prospects": _prospects(session, maintenant),
        "societes": _societes(session),
    }


def main() -> None:
    exiger_base_locale()
    with Session() as session:
        bilan = semer(session)
        session.commit()
    print(
        f"Démo prête : {bilan['leads']} lead(s), {bilan['prospects']} prospect(s), "
        f"{bilan['societes']} société(s) créés. Connexion : {EMAIL_DEMO} / {MOT_DE_PASSE_DEMO}"
    )


if __name__ == "__main__":
    main()
