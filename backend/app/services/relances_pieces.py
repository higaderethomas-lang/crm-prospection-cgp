"""Relances automatiques de pièces du portail.

Un lien de dépôt vit 60 jours, mais l'entrée en relation se joue en
jours : UNE relance automatique (J+7 après la création du lien, à 9h
heure de Paris), puis plus rien d'automatique. Le CGP a déjà eu la main
avant elle, à J+3, par la relance PROPOSÉE dans le journal (geste
humain) ; au rendez-vous suivant, il relance de vive voix. Pas de palier
J+14 : J+3 en relance manuelle, une seule automatique à J+7.

Portées par la file existante des mails programmés (
`email_programme`, type `relance_pieces`) : RENDUES à la programmation
(corps figé, URL du lien comprise), envoyées par le déclencheur
`app/envoyer_emails.py`. Programmées à la PREMIÈRE création du lien
seulement : la réutilisation du lien vivant ne les
repousse jamais, et le renouvellement explicite conserve leurs échéances
en réécrivant seulement les corps
(`services/emails_programmes.remplacer_url_depot`). Annulées quand elles
n'ont plus d'objet :

- toutes les pièces attendues par le portail sont là (population par
  étape : union des étapes atteintes pour un pipe en cours, requises
  sinon ; dépôt client ou pièce typée par le CGP) : la campagne est finie
  pour lui, il ne reçoit pas un mail qui lui redemande ce qu'il vient
  d'envoyer ;
- le lien meurt (révocation, remplacement) : le corps porte un lien qui
  ne s'ouvre plus ;
- le prospect sort du pipe (perte, lapin, archivage).

Le corps ne raconte RIEN de la situation du client (un
e-mail peut être lu par-dessus une épaule, transféré, retrouvé dans une
boîte partagée) : il dit que des pièces sont attendues et porte le lien.
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Opportunite, Personne
from app.models.emails import EmailProgramme
from app.models.organisation import Utilisateur
from app.models.reglementaire import PieceDossier
from app.services import cadence_relance, conformite_pieces
from app.services import templates_mails
from app.services.mails_rdv import (
    MARQUEUR_LIEN_DEPOT,
    bonjour_prenom,
    nom_complet,
)
from app.services.pieces_depot import (
    ID_PIECE_IDENTITE,
    PIECES_PAR_ID,
    PieceReferentiel,
    pieces_par_defaut,
    situation_salariee,
)
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris

ID_AVIS_IMPOSITION = "avis_imposition"
ID_JUSTIFICATIF_DOMICILE = "justificatif_domicile"

# Palier unique depuis la création du lien, à 9h Europe/Paris (même
# doctrine que le rappel de la veille). Tuple et non scalaire : la
# programmation boucle dessus et le cadencement a déjà bougé une fois
# (J+14 retiré, migration 0056_retrait_palier_j14).
PALIERS_RELANCE_JOURS = cadence_relance.PALIERS_PIECES_JOURS
_HEURE_RELANCE = cadence_relance.HEURE_RELANCE

SUJET_RELANCE = "Les pièces de votre dossier"

# Une phrase générique, jamais la liste des pièces du client. La signature
# est celle du CGP expéditeur, comme tous
# les mails de la file.
CORPS_RELANCE = (
    "{bonjour_prenom}\n\n"
    "Pour compléter votre dossier, quelques pièces restent attendues "
    "(pièce d'identité, justificatif de domicile ou relevés, selon votre "
    "situation).\n\n"
    f"{MARQUEUR_LIEN_DEPOT}{{url}}\n\n"
    "Ce lien vous est personnel, merci de ne pas le transmettre.\n\n"
    "Bien cordialement,\n\n"
    "{signature}"
)


def _types_deposes(
    session: SessionSql, personne_ids: Sequence[uuid.UUID], au: date | None = None
) -> dict[uuid.UUID, set[str]]:
    """Les `type_piece` tenus pour déposés par personne. Définition UNIQUE du
    « déposé » : une pièce non supprimée portant le `type_piece`, quelle que
    soit son origine, éteint la demande. Deux exceptions, lues sur les
    lectures des pièces (`piece_dossier.lecture_json`) :

    - l'avis d'impôt de l'année à l'adresse de la fiche tient lieu de
      justificatif de domicile (`conformite_pieces.avis_tient_lieu_de_domicile`) ;
    - la pièce d'identité la plus récente qui expire dans 30 jours ou moins
      ne tient plus (`conformite_pieces.identite_a_renouveler`) : elle
      redevient attendue au portail, et la relance la redemande.

    Limite connue : « la plus récente » est la dernière pièce typée
    `piece_identite` arrivée, quelle que soit la face. Plafond : un recto non
    lu déposé après un verso qui expire éteint l'attente ; deux faces
    déposées dans la même transaction se départagent par identifiant.
    Évolution possible : regrouper les faces d'un même dépôt.

    `au` : le jour de Paris des comparaisons, aujourd'hui par défaut."""
    deposes: dict[uuid.UUID, set[str]] = {pid: set() for pid in personne_ids}
    if not deposes:
        return deposes
    jour = au or aujourdhui_paris()
    # Les plus récentes d'abord : la première pièce d'identité vue par
    # personne est la dernière arrivée, la seule qui compte.
    identite_vue: set[uuid.UUID] = set()
    for pid, type_piece, lecture, code_postal, nature in session.execute(
        sa.select(
            PieceDossier.personne_id,
            PieceDossier.type_piece,
            PieceDossier.lecture_json,
            Personne.code_postal,
            Personne.nature,
        )
        .join(Personne, Personne.id == PieceDossier.personne_id)
        .where(
            PieceDossier.personne_id.in_(list(deposes)),
            PieceDossier.supprime_le.is_(None),
            PieceDossier.type_piece.is_not(None),
        )
        .order_by(PieceDossier.televerse_le.desc(), PieceDossier.id.desc())
    ):
        if type_piece == ID_PIECE_IDENTITE:
            if pid in identite_vue:
                continue
            identite_vue.add(pid)
            if conformite_pieces.identite_a_renouveler(lecture, jour):
                continue
        deposes[pid].add(type_piece)
        if type_piece == ID_AVIS_IMPOSITION and conformite_pieces.avis_tient_lieu_de_domicile(
            lecture, code_postal, nature, jour
        ):
            deposes[pid].add(ID_JUSTIFICATIF_DOMICILE)
    return deposes


def _defauts(
    session: SessionSql, personne_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[PieceReferentiel] | None]:
    """Ce que le portail attend de chaque personne : le choix figé du CGP
    s'il existe (`personne.pieces_demandees`, prioritaire), sinon le défaut
    par étape ajusté à la situation (`pieces_depot.pieces_par_defaut` :
    société, statut professionnel de la fiche). Trois requêtes par lot.

    Limite connue : le statut professionnel est lu sur la ligne PROPRE de la
    fiche (`fiche_patrimoniale.donnees.personne1`), pas sur le bilan composé
    du foyer (`lcbft_declenchement.bilan_lu_pour`, plusieurs requêtes par
    personne). Plafond : le second membre d'un foyer dont l'état civil est
    saisi chez le porteur lit None, et son bulletin reste demandé (le sens
    prudent). Évolution possible : lire `donnees_bilan.etats_civils_vus_de`
    si le cas remonte."""
    if not personne_ids:
        return {}
    etapes = dict(
        session.execute(
            sa.select(Opportunite.personne_id, Opportunite.etape).where(
                Opportunite.personne_id.in_(list(personne_ids)),
                Opportunite.statut == "en_cours",
            )
        ).all()
    )
    defauts: dict[uuid.UUID, list[PieceReferentiel] | None] = {}
    for pid, choix, nature, fiche in session.execute(
        sa.select(
            Personne.id, Personne.pieces_demandees, Personne.nature, FichePatrimoniale.donnees
        )
        .outerjoin(FichePatrimoniale, FichePatrimoniale.personne_id == Personne.id)
        .where(Personne.id.in_(list(personne_ids)))
    ):
        if choix is not None:
            # Ids inconnus du référentiel ignorés plutôt que 500 : un choix
            # posé avant le retrait d'une pièce du référentiel ne doit pas
            # faire tomber le portail.
            defauts[pid] = [PIECES_PAR_ID[p] for p in choix if p in PIECES_PAR_ID]
        else:
            defauts[pid] = pieces_par_defaut(
                etapes.get(pid),
                morale=nature == "morale",
                salariee=situation_salariee(fiche),
            )
    return defauts


def pieces_attendues_de(session: SessionSql, personne_id: uuid.UUID) -> list[PieceReferentiel]:
    """Ce que le portail attend de cette personne, déposé ou non (choix du
    CGP, sinon défaut par étape et situation). Sert la suggestion de
    l'écran de choix (`GET /personnes/{id}/pieces-demandees`)."""
    return _defauts(session, [personne_id]).get(personne_id) or []


def attendues_manquantes_par_personne(
    session: SessionSql, personne_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[PieceReferentiel]]:
    """Les pièces que le PORTAIL attend encore, pour un lot de
    personnes en trois requêtes. Population UNIQUE de la page publique, des
    relances, du filet d'annulation à l'envoi et du bloc « En
    attente de documents ».

    LE CGP A LA MAIN (`personne.pieces_demandees`,
    migration 0147) : posé, il remplace le calcul par étape pour cette
    personne - un dossier jamais ouvert sur l'écran qui le pose garde le
    calcul historique, une union des pièces des étapes du pipe atteintes
    (`pieces_jusqu_a_etape`) sans pipe en cours, les REQUISES, ajustées à la
    situation (`_defauts`). On ne relance jamais une
    pièce que le portail ne montre pas."""
    deposes = _types_deposes(session, personne_ids)
    defauts = _defauts(session, list(deposes))
    return {
        pid: [piece for piece in (defauts.get(pid) or []) if piece.id not in types]
        for pid, types in deposes.items()
    }


def attendues_manquantes(
    session: SessionSql, personne_id: uuid.UUID
) -> list[PieceReferentiel]:
    """Le même calcul pour UNE personne (page publique, relances,
    filet à l'envoi) : délègue au lot, une seule définition."""
    return attendues_manquantes_par_personne(session, [personne_id])[personne_id]


def annuler_relances(session: SessionSql, personne_id: uuid.UUID) -> None:
    """Les relances en attente n'ont plus d'objet. Une ligne déjà envoyée
    n'est jamais touchée."""
    for relance in session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.type == "relance_pieces",
            EmailProgramme.statut == "en_attente",
        )
    ).scalars():
        relance.statut = "annule"


def annuler_si_dossier_complet(
    session: SessionSql, personne_id: uuid.UUID
) -> None:
    """Après un dépôt ou un typage de pièce : plus aucune attendue du
    portail ne manque, la campagne est finie pour lui."""
    if not attendues_manquantes(session, personne_id):
        annuler_relances(session, personne_id)


#: Le répit après un dépôt du client : il vient d'envoyer des pièces, une
#: relance automatique qui tomberait le lendemain lui redemanderait ce qu'il
#: est en train de réunir.
#: Constante du produit, pas un réglage.
REPIT_APRES_DEPOT_JOURS = cadence_relance.REPIT_APRES_DEPOT_JOURS


def accorder_repit_apres_depot(
    session: SessionSql, personne_id: uuid.UUID, depose_le: datetime
) -> None:
    """Après un dépôt du client qui ne complète pas le dossier : la relance
    automatique encore en attente recule à J+7 du dépôt, 9h Europe/Paris.
    Jamais avancée, jamais annulée (il en reste une seule) ; une
    ligne envoyée n'est pas touchée. La relance PROPOSÉE au CGP n'est pas
    concernée : elle part de son clic, il en décide."""
    plus_tot = datetime.combine(
        (depose_le.astimezone(FUSEAU_PARIS) + timedelta(days=REPIT_APRES_DEPOT_JOURS)).date(),
        _HEURE_RELANCE,
        tzinfo=FUSEAU_PARIS,
    ).astimezone(timezone.utc)
    for relance in session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.type == "relance_pieces",
            EmailProgramme.statut == "en_attente",
            EmailProgramme.envoyer_le < plus_tot,
        )
    ).scalars():
        relance.envoyer_le = plus_tot


def _signature_de(
    session: SessionSql, expediteur_id: uuid.UUID | None
) -> tuple[str, str]:
    """(« Prénom NOM », signature rendue) du CGP expéditeur. Inconnu :
    l'objet se compose sans lui, la signature garde le titre seul.

    Passe par `templates_mails.signature_resolue` : un CGP qui a écrit sa
    signature libre dans les Réglages la voit sur ses confirmations ET sur
    ses relances de pièces. Sans ce chemin partagé, il signerait deux fois
    différemment selon le mail."""
    expediteur = (
        session.get(Utilisateur, expediteur_id) if expediteur_id else None
    )
    nom = nom_complet(expediteur.prenom, expediteur.nom) if expediteur else ""
    return nom, templates_mails.signature_resolue(session, expediteur).texte


def rendre_relance(
    session: SessionSql,
    personne: Personne,
    url_depot: str,
    expediteur_id: uuid.UUID | None,
) -> tuple[str, str]:
    """(sujet, corps) de LA relance de pièces, rendue pour ce lien et ce
    CGP. Source unique du texte : la relance automatique et la
    relance proposée au CGP envoient exactement le même mail,
    seul le geste qui le déclenche diffère."""
    _, signature = _signature_de(session, expediteur_id)
    corps = (
        CORPS_RELANCE.replace("{bonjour_prenom}", bonjour_prenom(personne.prenom))
        .replace("{url}", url_depot)
        .replace("{signature}", signature)
    )
    return SUJET_RELANCE, corps


def programmer_relances(
    session: SessionSql,
    personne: Personne,
    cree_le: datetime,
    url_depot: str,
    expediteur_id: uuid.UUID,
) -> None:
    """Programme les paliers pour un lien qui vient d'être créé.

    À la PREMIÈRE création seulement : la
    réutilisation du lien vivant n'y repasse pas, le renouvellement
    explicite conserve les échéances en réécrivant les corps. Remplace les
    relances encore en attente d'un lien précédent (cas du lien remplacé
    faute de jeton relisible). Sans email, ou sans pièce ATTENDUE par le
    portail (population par étape) : rien n'est programmé.

    `expediteur_id` : le CGP qui a fait naître le lien. Comme la confirmation
    et le rappel, la relance part de SA boîte Google et le client lui répond
    directement."""
    annuler_relances(session, personne.id)
    if not personne.email or not attendues_manquantes(session, personne.id):
        return
    sujet, corps = rendre_relance(session, personne, url_depot, expediteur_id)
    for palier in PALIERS_RELANCE_JOURS:
        echeance = datetime.combine(
            (cree_le.astimezone(FUSEAU_PARIS) + timedelta(days=palier)).date(),
            _HEURE_RELANCE,
            tzinfo=FUSEAU_PARIS,
        )
        session.add(
            EmailProgramme(
                personne_id=personne.id,
                rendez_vous_id=None,
                type="relance_pieces",
                destinataire=personne.email,
                sujet=sujet,
                corps=corps,
                envoyer_le=echeance.astimezone(timezone.utc),
                expediteur_id=expediteur_id,
            )
        )
