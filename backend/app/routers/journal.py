"""Journal unifié de la personne : le carnet de bord du
prospect. Agrège interactions, rendez-vous, dérogations de conformité, liens
de dépôt, mails automatiques partis, dépôts de pièces, refus de pièces et
décisions de criblage en un seul flux antichronologique, paginé.

Les sources ont un volume borné par personne (une fiche, pas une liste
transverse) : elles sont chargées entières puis fusionnées et triées en
Python plutôt que par une union SQL à autant de branches alignées par
position, plus simple à lire et à faire évoluer.
"""

import csv
import io
import uuid
from datetime import date, datetime, time, timezone

import sqlalchemy as sa
from fastapi import APIRouter, Response
from sqlalchemy.orm import Session as SessionSql, aliased

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import introuvable
from app.routers.prospects import CODE_COURT_ETAPE, TYPE_RENDEZ_VOUS_PAR_ETAPE
from app.models.activite import Interaction, RendezVous
from app.models.conformite_etapes import DerogationConformite
from app.models.criblage import CriblageCorrespondance
from app.models.crm import Opportunite
from app.models.depot import LienDepot
from app.models.emails import EmailProgramme
from app.models.organisation import Utilisateur
from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.pagination import PaginationDep, enveloppe_paginee
from app.schemas.journal import DetailMailJournal, EntreeJournal, ListeJournal
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris
from app.services.personnes import nom_affichage_py, personne_du_perimetre
from app.services.pieces_depot import PIECES_PAR_ID
from app.services.rapports.formats import date_courte, nom_de_fichier
from app.services.securite_fichiers import entete_disposition

router = APIRouter()

# Début de cellule qu'Excel lirait comme une formule : neutralisé à l'export.
DEBUTS_DE_FORMULE = ("=", "+", "-", "@", "\t", "\r")


def cellule_csv(valeur: str | None) -> str:
    """Une valeur en cellule d'Excel. PAS DE FORMULE DANS UN EXPORT :
    « =HYPERLINK(...) » saisi dans une note s'exécuterait à l'ouverture."""
    if valeur is None:
        return ""
    texte = str(valeur)
    if texte.startswith(DEBUTS_DE_FORMULE):
        texte = "'" + texte
    return texte

# Vocabulaire canonique des étapes, dupliqué ici uniquement pour composer
# le libellé narratif du journal : partout ailleurs l'API expose des codes
# d'enum bruts et laisse le front rendre l'affichage, mais un journal
# est par nature un texte qui raconte, pas une liste que le front recolore.
LIBELLE_ETAPE = {
    "r_moins_1": "R-1 · Présentation",
    "r0": "R0 · Bilan patrimonial",
    "r1": "R1 · Stratégie d'investissement",
    "r2": "R2 · Mise en place",
    "r_sign": "Rsign · Souscription",
}
LIBELLE_TYPE_RDV = {
    "presentation": "Présentation",
    "bilan_patrimonial": "Bilan patrimonial",
    "strategie": "Stratégie d'investissement",
    "allocation": "Mise en place",
    "signature": "Souscription",
    "appel": "Appel",
    "autre": "Autre rendez-vous",
}
# Hors pipe : libellés sans le préfixe "Rendez-vous", qui n'a de sens
# que devant un nom d'étape ("Rendez-vous Autre rendez-vous" sinon).
TYPES_RDV_HORS_PIPE = {"appel", "autre"}

# L'ÉTAPE devant le libellé : le journal précise si un rendez-vous est en
# R-1, R0 ou R1. Trois lignes qui se suivaient
# dans le journal - Présentation, Bilan, Stratégie - ne disaient pas où en
# était le prospect, alors que tout le reste de l'outil parle en R.
#
# DÉRIVÉ de la table du pipe (`prospects.TYPE_RENDEZ_VOUS_PAR_ETAPE`) et
# jamais recopié : deux tables finiraient par ne plus dire la même chose, et
# c'est le journal qui mentirait. Les types hors pipe n'y figurent pas, ils
# n'ont pas d'étape.
ETAPE_PAR_TYPE_RDV = {
    type_rdv: etape
    for etape, type_rdv in TYPE_RENDEZ_VOUS_PAR_ETAPE.items()
}
# Le code court (`CODE_COURT_ETAPE`) vient de la même table du pipe.
LIBELLE_STATUT_RDV = {
    "planifie": "planifié",
    "honore": "honoré",
    "reporte": "reporté",
    "non_honore": "manqué",
    # Migration 0083 : la relance refermée par la reprise. Elle reste
    # au carnet de bord, c'est la seule trace que le prospect a été mis en
    # pause pour cette date ; le libellé dit qu'elle n'aura pas lieu.
    "annule": "annulé",
}
# Enum CGP des pièces, repli quand la pièce n'est pas typée avec le
# référentiel fin du portail (`type_piece`, nul sur l'historique).
LIBELLE_TYPE_PIECE_CGP = {
    "piece_identite": "Pièce d'identité",
    "justificatif_domicile": "Justificatif de domicile",
    "rib": "RIB",
    "avis_imposition": "Avis d'imposition",
    "autre": "Pièce",
}
# Le client n'a pas de compte : aucune ligne `utilisateur` ne porte un
# dépôt de portail, `deposee_par_client` est le seul témoin de son origine.
AUTEUR_CLIENT = "le client"
# Les mails automatiques, nommés en clair : le carnet de bord
# ne fait pas décoder un code d'enum au conseiller. Un type inconnu (ajouté
# par une migration qui aurait oublié cette table) s'affiche tel quel plutôt
# que de faire tomber le journal entier, même règle que le référentiel de
# pièces côté front.
LIBELLE_TYPE_EMAIL = {
    "confirmation_rdv": "Confirmation de rendez-vous",
    "rappel_veille": "Rappel de la veille",
    "relance_pieces": "Relance de pièces",
    # La relance envoyée d'un clic par le CGP depuis le journal.
    # Sans cette entrée, sa ligne sortirait au code brut.
    "relance_pieces_manuelle": "Relance de pièces (envoyée par le conseiller)",
    # Le mail composé dans la modale et envoyé depuis la boîte
    # Gmail du CGP. Déjà parti quand sa ligne naît.
    "mail_manuel": "Mail écrit par le conseiller",
    "relance_apres_rdv": "Relance après rendez-vous",
    "relance_signature": "Relance de signature",
}

# Rang de départage à date égale. `rdv` n'a qu'une date métier (pas
# d'heure) : deux entrées de nature différente le même jour y sont à
# égalité, l'ordre du cycle de vie lève cette égalité sans dépendre d'un
# horodatage serveur, gelé à la durée de la transaction (`now()` Postgres).
# `piece_deposee` et `verdict_piece` naissent dans la MÊME transaction quand
# le contrôle de conformité suit le dépôt : le rang place le refus
# au-dessus de la pièce qu'il juge, comme la dérogation au-dessus du passage.
RANG_TYPE = {
    "interaction": 0,
    "rdv": 1,
    "derogation_conformite": 3,
    # `lien_depot` naît souvent dans la même transaction que le changement
    # d'étape qui compose le mail le portant : il se lit au-dessus.
    "lien_depot": 6,
    "email_envoye": 7,
    "piece_deposee": 8,
    "verdict_piece": 9,
    "criblage": 10,
}


def _debut_de_jour(valeur: date) -> datetime:
    return datetime.combine(valeur, time.min, tzinfo=timezone.utc)


def _nom_utilisateur(prenom: str | None, nom: str | None) -> str | None:
    if not prenom and not nom:
        return None
    return nom_affichage_py(prenom, nom)


def _entrees_interactions(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    Auteur = aliased(Utilisateur, name="auteur_interaction")
    lignes = session.execute(
        sa.select(
            Interaction.id, Interaction.date, Interaction.texte,
            Auteur.prenom.label("auteur_prenom"), Auteur.nom.label("auteur_nom"),
        )
        .outerjoin(Auteur, Interaction.auteur_id == Auteur.id)
        .where(Interaction.personne_id == personne_id)
    ).all()
    return [
        {
            "id": ligne.id, "type": "interaction", "date": ligne.date,
            "libelle": ligne.texte,
            "auteur": _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in lignes
    ]


def _libelle_rdv(type_rdv: str, statut: str) -> str:
    """« Rendez-vous R0 · Bilan patrimonial (honoré) ».

    Le code d'étape en tête, comme partout ailleurs dans l'outil. Un type
    hors pipe n'en a pas : il garde son libellé nu."""
    etape = ETAPE_PAR_TYPE_RDV.get(type_rdv)
    code = CODE_COURT_ETAPE.get(etape or "")
    prefixe = "" if type_rdv in TYPES_RDV_HORS_PIPE else "Rendez-vous "
    nom = LIBELLE_TYPE_RDV[type_rdv]
    if code:
        nom = f"{code} · {nom}"
    return f"{prefixe}{nom} ({LIBELLE_STATUT_RDV[statut]})"


def _entrees_rdv(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """L'auteur est qui a PLANIFIÉ le rendez-vous :
    l'assistante qui le pose dans l'agenda du conseiller. Nul pour un
    rendez-vous d'avant la colonne ou posé par un automatisme."""
    Auteur = aliased(Utilisateur, name="auteur_rdv")
    lignes = session.execute(
        sa.select(
            RendezVous.id, RendezVous.date_prevue, RendezVous.type, RendezVous.statut,
            Auteur.prenom.label("auteur_prenom"), Auteur.nom.label("auteur_nom"),
        )
        .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
        .outerjoin(Auteur, RendezVous.auteur_id == Auteur.id)
        .where(Opportunite.personne_id == personne_id)
    ).all()
    return [
        {
            "id": ligne.id, "type": "rdv", "date": _debut_de_jour(ligne.date_prevue),
            "libelle": _libelle_rdv(ligne.type, ligne.statut),
            "auteur": _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in lignes
    ]


def _entrees_derogations(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """Un passage d'étape forcé malgré un parcours
    réglementaire incomplet se raconte dans le journal, documents manquants
    nommés. C'est la moitié « ça se voit » de la traçabilité."""
    Forceur = aliased(Utilisateur, name="forceur_derogation")
    lignes = session.execute(
        sa.select(
            DerogationConformite.id, DerogationConformite.force_le,
            DerogationConformite.etape_cible,
            DerogationConformite.documents_manquants,
            Forceur.prenom.label("auteur_prenom"), Forceur.nom.label("auteur_nom"),
        )
        .outerjoin(Forceur, DerogationConformite.force_par == Forceur.id)
        .where(DerogationConformite.personne_id == personne_id)
    ).all()
    return [
        {
            "id": ligne.id, "type": "derogation_conformite",
            "date": ligne.force_le,
            "libelle": (
                f"Passage forcé en {LIBELLE_ETAPE[ligne.etape_cible]} : "
                f"{', '.join(ligne.documents_manquants)} "
                f"manquant{'s' if len(ligne.documents_manquants) > 1 else ''}"
            ),
            "auteur": _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in lignes
    ]


def _libelle_type_piece(type_cgp: str, type_piece: str | None) -> str:
    """Le référentiel du portail nomme la pièce dès qu'il la type ;
    l'enum CGP prend le relais sur les pièces non typées."""
    referentiel = PIECES_PAR_ID.get(type_piece or "")
    if referentiel is not None:
        return referentiel.libelle
    return LIBELLE_TYPE_PIECE_CGP[type_cgp]


def _entrees_pieces(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """Chaque pièce reçue au dossier, qu'elle vienne du CGP ou
    du portail. Les pièces supprimées depuis (soft delete) gardent
    leur ligne : elles sortent du dossier, pas de l'histoire."""
    Televerseur = aliased(Utilisateur, name="televerseur_piece")
    lignes = session.execute(
        sa.select(
            PieceDossier.id, PieceDossier.televerse_le, PieceDossier.type,
            PieceDossier.type_piece, PieceDossier.nom_fichier,
            PieceDossier.deposee_par_client,
            Televerseur.prenom.label("auteur_prenom"),
            Televerseur.nom.label("auteur_nom"),
        )
        .outerjoin(Televerseur, PieceDossier.televerse_par == Televerseur.id)
        .where(PieceDossier.personne_id == personne_id)
    ).all()
    return [
        {
            "id": ligne.id, "type": "piece_deposee", "date": ligne.televerse_le,
            "libelle": (
                f"Pièce déposée : "
                f"{_libelle_type_piece(ligne.type, ligne.type_piece)} "
                f"({ligne.nom_fichier})"
            ),
            "auteur": (
                AUTEUR_CLIENT
                if ligne.deposee_par_client
                else _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom)
            ),
        }
        for ligne in lignes
    ]


def _entrees_refus_pieces(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """Un document REFUSÉ (verdict bloquant) doit se voir dans le
    carnet de bord. Les avertissements et les informations n'y entrent pas :
    ils appellent l'arbitrage du CGP, ils ne rejettent rien.

    `verdict_piece` est une table d'ÉTAT, remplacée à chaque recalcul : la
    ligne porte donc le refus TEL QU'IL EST AUJOURD'HUI, daté du dernier
    contrôle, et disparaît quand une nouvelle pièce éteint le verdict.
    Aucun auteur : c'est un contrôle automatique, pas un geste humain."""
    lignes = session.execute(
        sa.select(VerdictPiece.id, VerdictPiece.calcule_le, VerdictPiece.texte_cgp)
        .where(
            VerdictPiece.personne_id == personne_id,
            VerdictPiece.gravite == "bloquant",
        )
    ).all()
    return [
        {
            "id": ligne.id, "type": "verdict_piece", "date": ligne.calcule_le,
            "libelle": f"Pièce refusée : {ligne.texte_cgp}",
            "auteur": None,
        }
        for ligne in lignes
    ]


def _entrees_emails(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """Les mails automatiques RÉELLEMENT partis. Ni les `en_attente`
    ni les `annule` : le carnet de bord dit ce qui s'est passé, pas ce qui
    était prévu, et une relance annulée parce que le dossier s'est complété
    n'est jamais arrivée chez le client.

    Date : `envoye_le`, quand le mail est parti. `envoyer_le` (l'échéance)
    ne sert que de repli pour les lignes `envoye` d'avant la migration 0056
    - un backlog part longtemps après son échéance."""
    Expediteur = aliased(Utilisateur, name="expediteur_email")
    lignes = session.execute(
        sa.select(
            EmailProgramme.id,
            sa.func.coalesce(
                EmailProgramme.envoye_le, EmailProgramme.envoyer_le
            ).label("date"),
            EmailProgramme.type, EmailProgramme.sujet,
            Expediteur.prenom.label("auteur_prenom"),
            Expediteur.nom.label("auteur_nom"),
        )
        .outerjoin(Expediteur, EmailProgramme.expediteur_id == Expediteur.id)
        .where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.statut == "envoye",
        )
    ).all()
    return [
        {
            "id": ligne.id, "type": "email_envoye", "date": ligne.date,
            "libelle": (
                f"Mail envoyé · {LIBELLE_TYPE_EMAIL.get(ligne.type, ligne.type)} "
                f": {ligne.sujet}"
            ),
            "auteur": _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in lignes
    ]


def _entrees_liens_depot(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """Le lien ouvert pour le client ouvre l'attente des pièces. C'est
    le point de départ qui dit s'il faut relancer.

    SA CRÉATION NE VAUT PAS ENVOI. Un libellé « envoyé au client » au motif
    que le lien n'existe que pour être remis serait faux : « Copier le lien »
    le crée sans qu'aucun mail parte, et le carnet affirmerait un envoi
    jamais fait. Le mail qui l'annonce, quand il part, a
    sa propre ligne (`_entrees_emails`) : armer n'est pas envoyer.

    Tous les liens, y compris révoqués, expirés ou remplacés : chaque lien
    a été ouvert une fois, et c'est cette ouverture que le carnet raconte."""
    Createur = aliased(Utilisateur, name="createur_lien")
    lignes = session.execute(
        sa.select(
            LienDepot.id, LienDepot.cree_le,
            Createur.prenom.label("auteur_prenom"),
            Createur.nom.label("auteur_nom"),
        )
        .outerjoin(Createur, LienDepot.cree_par == Createur.id)
        .where(LienDepot.personne_id == personne_id)
    ).all()
    return [
        {
            "id": ligne.id, "type": "lien_depot", "date": ligne.cree_le,
            "libelle": "Lien de dépôt créé",
            "auteur": _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in lignes
    ]


def _entrees_criblage(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """La levée de doute d'un gel est une pièce que le contrôle vient
    lire. Lue seulement par `GET /personnes/{id}/criblage`, la fiche la
    perdrait dès que le contrôle LCB-FT cesse d'être dû.

    `criblage_correspondance` est une table d'ÉTAT, comme `verdict_piece` :
    une correspondance se corrige en statuant autrement, et la ligne porte
    la décision TELLE QU'ELLE EST AUJOURD'HUI. Une correspondance encore à
    lever n'est pas un geste humain : elle n'entre pas."""
    Decideur = aliased(Utilisateur, name="decideur_criblage")
    lignes = session.execute(
        sa.select(
            CriblageCorrespondance.id, CriblageCorrespondance.statue_le,
            CriblageCorrespondance.statut, CriblageCorrespondance.nom_registre,
            CriblageCorrespondance.motif,
            Decideur.prenom.label("auteur_prenom"), Decideur.nom.label("auteur_nom"),
        )
        .outerjoin(Decideur, CriblageCorrespondance.statue_par == Decideur.id)
        .where(
            CriblageCorrespondance.personne_id == personne_id,
            CriblageCorrespondance.statut != "a_lever",
            CriblageCorrespondance.statue_le.is_not(None),
        )
    ).all()
    return [
        {
            "id": ligne.id, "type": "criblage", "date": ligne.statue_le,
            "libelle": (
                f"Gel {'levé' if ligne.statut == 'levee' else 'retenu'} "
                f"({ligne.nom_registre}) : {ligne.motif}"
            ),
            "auteur": _nom_utilisateur(ligne.auteur_prenom, ligne.auteur_nom),
        }
        for ligne in lignes
    ]


def _entrees_triees(session: SessionSql, personne_id: uuid.UUID) -> list[dict]:
    """Tout le journal de la personne, du plus récent au plus ancien. Lu par
    la liste paginée ET par l'export : les deux disent le même carnet."""
    entrees = (
        _entrees_interactions(session, personne_id)
        + _entrees_rdv(session, personne_id)
        + _entrees_derogations(session, personne_id)
        + _entrees_liens_depot(session, personne_id)
        + _entrees_pieces(session, personne_id)
        + _entrees_refus_pieces(session, personne_id)
        + _entrees_emails(session, personne_id)
        + _entrees_criblage(session, personne_id)
    )
    entrees.sort(
        key=lambda e: (e["date"], RANG_TYPE[e["type"]], str(e["id"])), reverse=True
    )
    return entrees


@router.get("/personnes/{personne_id}/journal", response_model=ListeJournal)
def lire_journal(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    pages: PaginationDep,
) -> dict:
    personne_du_perimetre(session, utilisateur, personne_id)

    entrees = _entrees_triees(session, personne_id)
    total = len(entrees)
    elements_page = entrees[pages.offset : pages.offset + pages.par_page]
    return enveloppe_paginee(
        [EntreeJournal(**entree) for entree in elements_page], total, pages
    )


# Le type d'une ligne, dans les mots qu'un contrôleur lit sans le code.
LIBELLE_TYPE_ENTREE = {
    "interaction": "Note",
    "rdv": "Rendez-vous",
    "derogation_conformite": "Dérogation de conformité",
    "lien_depot": "Lien de dépôt",
    "email_envoye": "Mail envoyé",
    "piece_deposee": "Pièce déposée",
    "verdict_piece": "Pièce refusée",
    "criblage": "Criblage",
}

# Les types qui portent un vrai horodatage (même liste que `TYPES_HORODATES`
# de `JournalSection.tsx`). Les rendez-vous sont datés au jour, à minuit
# UTC : ils s'exportent sans heure plutôt qu'avec un « 01:00 » inventé.
TYPES_HORODATES = {
    "interaction", "derogation_conformite",
    "piece_deposee", "verdict_piece", "email_envoye", "lien_depot", "criblage",
}


def _date_et_heure_export(entree: dict) -> tuple[str, str]:
    instant = entree["date"]
    sans_heure = instant.astimezone(timezone.utc).time() == time.min
    if entree["type"] not in TYPES_HORODATES and sans_heure:
        return date_courte(instant), ""
    local = instant.astimezone(FUSEAU_PARIS)
    return date_courte(local), local.strftime("%H:%M")


@router.get("/personnes/{personne_id}/journal/export")
def exporter_journal(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Response:
    """Le journal ENTIER en CSV, exportable en cas de contrôle. Pas de
    pagination : un contrôle demande tout le carnet.

    Point-virgule et BOM UTF-8, ce qu'Excel en français ouvre sans écran d'import. Heure de Paris. Le
    corps des mails n'y est pas : la ligne dit le mail parti, son contenu se
    relit à l'écran."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    tampon = io.StringIO()
    ecrivain = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    ecrivain.writerow(["Date", "Heure", "Type", "Libellé", "Auteur"])
    for entree in _entrees_triees(session, personne_id):
        jour, heure = _date_et_heure_export(entree)
        ecrivain.writerow([
            jour,
            heure,
            LIBELLE_TYPE_ENTREE[entree["type"]],
            # Une note « =HYPERLINK(...) » ne s'exécute pas dans Excel.
            cellule_csv(entree["libelle"]),
            cellule_csv(entree["auteur"]),
        ])
    fichier = nom_de_fichier(
        "journal", nom_affichage_py(personne.prenom, personne.nom),
        aujourdhui_paris(), extension="csv",
    )
    return Response(
        content="\ufeff" + tampon.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": entete_disposition(fichier)},
    )


@router.get(
    "/personnes/{personne_id}/journal/mails/{mail_id}",
    response_model=DetailMailJournal,
)
def lire_mail_du_journal(
    personne_id: uuid.UUID,
    mail_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """Le contenu réellement envoyé d'une ligne `email_envoye` du journal :
    un clic sur le mail en montre le détail.

    GARDE DE DISCRÉTION. Le mail servi est celui du DOSSIER CONSULTÉ, jamais
    une boîte. L'identifiant du mail ne suffit pas : il est recoupé avec la
    personne de l'URL, elle-même bornée au périmètre du lecteur. Un
    mail d'un autre dossier répond 404 avec le même message qu'un mail
    inexistant.

    Et seulement les mails `envoye`, comme le journal : le détail explique
    une ligne du carnet de bord, il n'ouvre pas la file d'envoi.
    """
    personne_du_perimetre(session, utilisateur, personne_id)
    mail = session.execute(
        sa.select(
            EmailProgramme.id, EmailProgramme.sujet,
            EmailProgramme.corps, EmailProgramme.destinataire,
        ).where(
            EmailProgramme.id == mail_id,
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.statut == "envoye",
        )
    ).one_or_none()
    if mail is None:
        raise introuvable("Mail introuvable.")
    return {
        "id": mail.id, "sujet": mail.sujet,
        "corps": mail.corps, "destinataire": mail.destinataire,
    }
