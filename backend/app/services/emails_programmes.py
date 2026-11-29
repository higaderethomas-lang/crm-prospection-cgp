"""Programmation et cycle de vie des mails automatiques de rendez-vous.

Les mails sont RENDUS ici (destinataire, sujet, corps figés à la
programmation) et posés dans `email_programme` avec leur échéance. Le
déclencheur (`app/envoyer_emails.py`) n'a aucune logique métier : il envoie
ce qui est échu. La composition passe par `app/services/templates_mails.py`,
chemin unique : le modèle du CGP s'il l'a réécrit, le texte par défaut du
code sinon (`app/services/mails_rdv.py`).

Cycle de vie, le coeur :
- avancée d'étape : confirmation (tout de suite) + rappel (veille 9h,
  Europe/Paris) pour le rendez-vous cible ; le rappel du rendez-vous quitté
  est annulé, il est dépassé ;
- recul : le rappel devenu sans objet est annulé, rien n'est programmé
  (rien à confirmer au client) ;
- report : le rappel en attente est reprogrammé à la nouvelle veille, pas de
  nouvelle confirmation (la modale de report porte le bloc de mail manuel) ;
- perte, lapin, archivage : rappels en attente annulés ;
- personne sans email : rien n'est programmé, sans erreur.
"""

import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import FichePatrimoniale, Personne
from app.models.emails import EmailProgramme
from app.services import (
    invitation_ics,
    lien_depot,
    pieces_depot,
    relances_pieces,
    templates_mails,
)
from app.services.mails_rdv import (
    nom_complet,
    remplacer_url_depot_du_corps,
    retirer_fiche_de_paie,
    url_depot_du_corps,
)
from app.services.horloge import FUSEAU_PARIS

logger = logging.getLogger(__name__)

# Le rendez-vous d'un CGP et de son client se vit en heure de Paris : la
# veille à 9h se calcule dans ce fuseau, jamais en UTC (une heure d'écart
# l'hiver, deux l'été).
HEURE_RAPPEL = time(9, 0)


def moment_du_rappel(date_rdv: date, maintenant: datetime) -> datetime | None:
    """Échéance du rappel : la veille du rendez-vous à 9h,
    Europe/Paris. Rendez-vous demain et 9h déjà passées : au plus tôt utile,
    c'est-à-dire maintenant (on est encore la veille). Rendez-vous
    aujourd'hui ou passé : pas de rappel, la veille est derrière nous et la
    confirmation part déjà à l'instant, un second mail serait du bruit."""
    maintenant_paris = maintenant.astimezone(FUSEAU_PARIS)
    if date_rdv <= maintenant_paris.date():
        return None
    veille = datetime.combine(
        date_rdv - timedelta(days=1), HEURE_RAPPEL, tzinfo=FUSEAU_PARIS
    )
    return veille if veille > maintenant else maintenant


def _en_attente(
    session: SessionSql, personne_id: uuid.UUID, type: str
) -> list[EmailProgramme]:
    return list(
        session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne_id,
                EmailProgramme.type == type,
                EmailProgramme.statut == "en_attente",
            )
        ).scalars()
    )


def _sans_salaire(session: SessionSql, personne: Personne) -> bool:
    """La fiche dit-elle que cette personne ne touche pas de salaire
    (`pieces_depot.situation_salariee` faux) ? Même lecture que le défaut des
    pièces du portail (ligne propre de la fiche, `relances_pieces._defauts`)."""
    fiche = session.get(FichePatrimoniale, personne.id)
    return pieces_depot.situation_salariee(fiche.donnees if fiche else None) is False


# Ce qui suit le RENDEZ-VOUS : il ne tient plus, rien de ce qui le décrit ne
# doit partir. Vaut pour une sortie de pipe comme pour un simple recul.
#
# `relance_apres_rdv` y est parce qu'elle dit « je reviens vers vous
# et je reste disponible » : dès qu'un rendez-vous est reposé au calendrier
# - avancée, recul, réactivation - ou que le prospect sort du pipe, elle
# décrirait un suspens qui n'existe plus. Elle n'est jamais programmée à
# l'avance, seul un clic la pose : ce qui est annulé ici est donc toujours un
# mail que le CGP a demandé il y a moins de quelques minutes, avant de
# changer d'avis en replanifiant.
MAILS_DU_RENDEZ_VOUS = (
    "rappel_veille",
    "confirmation_rdv",
    "relance_apres_rdv",
)

# Ce qui suit le DOSSIER : les pièces restent attendues tant que la personne
# est dans le pipe, quelle que soit l'étape où elle s'y trouve.
MAILS_DU_DOSSIER = ("relance_pieces", "relance_pieces_manuelle")


def annuler_mails_en_attente(
    session: SessionSql, personne_id: uuid.UUID, *, sortie_de_pipe: bool = True
) -> None:
    """Perte, lapin, archivage, recul : le rendez-vous planifié ne
    tient plus, rien de ce qui n'est pas encore parti ne doit partir. Les
    confirmations `en_attente` sont annulées comme les rappels : le cron ne
    passe que toutes les quelques minutes, une confirmation envoyée après
    coup décrirait un rendez-vous qui ne tient plus. Une
    ligne déjà `envoye` n'est jamais touchée : elle ne se rattrape pas.

    **LE RECUL N'EST PAS UNE SORTIE DE PIPE**. Les
    relances de pièces partaient autrefois avec le reste, sur la
    justification « un prospect qui sort du pipe ne se fait pas relancer pour
    ses pièces » - vraie d'une perte, fausse d'un recul, où le dossier
    continue et où les pièces restent attendues. Or la relance J+7 n'est
    programmée qu'à la PREMIÈRE création du lien : une fois annulée, elle ne
    revient JAMAIS, pas même en ré-avançant. Sur un parcours complet, un
    recul d'étape éteignait donc définitivement toute la campagne de pièces
    d'un lien encore vivant, alors que le recul n'est pas une cause
    d'annulation des relances de pièces.

    `sortie_de_pipe=False` est donc le recul, et lui seul : les mails du
    rendez-vous quitté tombent, ceux du dossier survivent."""
    types = MAILS_DU_RENDEZ_VOUS + (MAILS_DU_DOSSIER if sortie_de_pipe else ())
    for type_mail in types:
        for mail in _en_attente(session, personne_id, type_mail):
            mail.statut = "annule"


def programmer_mails_avancee(
    session: SessionSql,
    personne: Personne,
    rdv: RendezVous,
    etape: str,
    cree_par: uuid.UUID,
    confirmation_manuelle_envoyee: bool = False,
) -> None:
    """Avancée d'étape : confirmation tout de suite et rappel de la
    veille, pour le rendez-vous de l'étape CIBLE. Le rappel et la
    confirmation du rendez-vous quitté sont annulés d'abord : ils sont
    dépassés. Sans email : rien n'est programmé, sans erreur (le bloc
    manuel des modales est déjà grisé avec motif dans ce cas).

    `confirmation_manuelle_envoyee` : le conseiller vient d'envoyer son
    propre mail depuis la modale. La confirmation automatique n'est
    alors PAS programmée : c'est l'anti-double (voir plus bas). Le rappel
    de veille, lui, part toujours.

    Les deux corps portent le lien de dépôt :
    le lien VIVANT est réutilisé (jeton relisible), un lien neuf ne
    naît que s'il n'y en a aucun. Les relances de pièces ne sont
    programmées qu'à cette première création : une réutilisation ne les
    repousse jamais. `cree_par` : le CGP dont l'avancée compose le mail."""
    # Seuls les mails du rendez-vous quitté meurent ici : les relances de
    # pièces suivent le LIEN, pas le rendez-vous, et le lien vivant
    # survit à l'avancée. La relance
    # d'après-rendez-vous, elle, suit le rendez-vous : elle meurt
    # avec lui.
    for type_mail in MAILS_DU_RENDEZ_VOUS:
        for mail in _en_attente(session, personne.id, type_mail):
            mail.statut = "annule"
    if not personne.email:
        return
    maintenant = datetime.now(timezone.utc)
    # Calculé AVANT `obtenir_ou_creer` : le rappel de veille peut partir
    # jusqu'à six semaines plus tard ; sans ce plancher, le lien
    # réutilisé prolongé de 30 jours depuis maintenant serait mort avant cet
    # envoi.
    moment = moment_du_rappel(rdv.date_prevue, maintenant)
    lien, jeton, cree = lien_depot.obtenir_ou_creer(
        session, personne.id, cree_par, jusqu_a=moment
    )
    url_depot = lien_depot.url_publique(jeton)
    if cree:
        # Première création seulement : le lien neuf emporte ses relances
        # de pièces, rendues au moment où l'URL claire existe.
        relances_pieces.programmer_relances(
            session, personne, lien.cree_le, url_depot, cree_par
        )
    nom_client = nom_complet(personne.prenom, personne.nom)
    # L'ANTI-DOUBLE : **le mail du
    # conseiller gagne, l'automatique s'efface.** Le manuel est relu, il
    # porte ses mots, il peut annoncer une visio ou une adresse que
    # l'automatique ne connaît pas ; en envoyer un second qui dit la même
    # chose autrement ferait douter le client de ce qu'il vient de lire.
    #
    # LE FRONT L'ANNONCE, le serveur ne le devine pas. Le mail manuel part
    # AVANT le changement d'étape (« envoyer la confirmation EST la décision
    # de passer à l'étape ») : le rendez-vous cible
    # n'existe pas encore quand il part, sa trace ne peut donc porter aucun
    # `rendez_vous_id` à rapprocher ici. Le rattacher après coup demanderait
    # une fenêtre de temps arbitraire, qui se tromperait dans les deux sens.
    # Le front, lui, SAIT : il vient de recevoir le 201 de l'envoi manuel.
    #
    # Le RAPPEL DE VEILLE reste programmé : il ne double rien, il rappelle.
    if not confirmation_manuelle_envoyee:
        sujet, corps = templates_mails.composer(
            session,
            cree_par,
            etape,
            prenom=personne.prenom,
            date_rdv=rdv.date_prevue,
            heure=rdv.heure_prevue,
            lien_depot_url=url_depot,
            nom_client=nom_client,
        )
        if etape == "r0" and _sans_salaire(session, personne):
            corps = retirer_fiche_de_paie(corps)
        session.add(
            EmailProgramme(
                personne_id=personne.id,
                rendez_vous_id=rdv.id,
                type="confirmation_rdv",
                destinataire=personne.email,
                sujet=sujet,
                corps=corps,
                envoyer_le=maintenant,
                expediteur_id=cree_par,
            )
        )
    if moment is None:
        return
    sujet, corps = templates_mails.composer(
        session,
        cree_par,
        "rappel_veille",
        prenom=personne.prenom,
        date_rdv=rdv.date_prevue,
        heure=rdv.heure_prevue,
        lien_depot_url=url_depot,
        nom_client=nom_client,
    )
    session.add(
        EmailProgramme(
            personne_id=personne.id,
            rendez_vous_id=rdv.id,
            type="rappel_veille",
            destinataire=personne.email,
            sujet=sujet,
            corps=corps,
            envoyer_le=moment,
            expediteur_id=cree_par,
        )
    )


def remplacer_url_depot(
    session: SessionSql, personne_id: uuid.UUID, url_depot: str
) -> int:
    """Renouvellement explicite du lien (renouveler=true) : les
    corps EN ATTENTE qui promettent l'ancienne URL sont réécrits avec la
    nouvelle, échéances conservées à l'identique (jamais repoussées) :
    relances de pièces comme rappels et confirmations pas encore
    partis. Une ligne déjà `envoye` ne se rattrape pas. Rend le nombre de
    corps réécrits.

    La réécriture ne porte que sur l'URL, jamais sur la phrase qui la
    présente : celle d'un modèle personnalisé est celle du CGP."""
    reecrits = 0
    for mail in session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.statut == "en_attente",
        )
    ).scalars():
        corps = remplacer_url_depot_du_corps(mail.corps, url_depot)
        if corps != mail.corps:
            mail.corps = corps
            reecrits += 1
    return reecrits


def reprogrammer_rappel_apres_report(
    session: SessionSql,
    personne: Personne,
    rdv: RendezVous,
    expediteur_id: uuid.UUID,
    report: bool = False,
) -> None:
    """Report : le rappel en attente est reprogrammé à la veille de la
    nouvelle date (même ligne, re-rendue : un seul rappel en attente par
    rendez-vous). Pas de nouvelle confirmation : la modale de report porte le
    bloc de mail manuel. Sans rappel en attente (chemin post-lapin) :
    recréé. Nouvelle date sans veille possible (aujourd'hui), ou
    email effacé entre-temps : annulé plutôt que laissé sur l'ancienne
    échéance. Sert aussi la réactivation : le rendez-vous planifié
    revit avec le pipe, son rappel revit avec lui.

    `expediteur_id` sert au seul chemin de RE-CRÉATION (post-lapin) : quand
    le rappel existe déjà, il est re-rendu et garde l'expéditeur de la ligne
    d'origine, celui qui a composé le mail déjà parti chez le client.

    `report` : le rendez-vous a changé de date. Si la
    confirmation de ce rendez-vous d'étape est partie avec un .ics, le rappel
    en porte un à son tour (même UID, SEQUENCE plus grande) : l'agenda du
    client déplace l'événement qu'il a ajouté. Sans .ics à la confirmation,
    le rappel n'en porte pas : on ne pose pas chez le client un événement
    qu'il n'a jamais demandé."""
    sequence_ics = _sequence_ics_de_la_confirmation(session, rdv) if report else None
    maintenant = datetime.now(timezone.utc)
    # La confirmation de l'ancienne date pas encore partie est annulée : elle
    # décrirait une date qui ne tient plus.
    for confirmation in _en_attente(session, personne.id, "confirmation_rdv"):
        confirmation.statut = "annule"
    moment = moment_du_rappel(rdv.date_prevue, maintenant)
    rappels = _en_attente(session, personne.id, "rappel_veille")
    if moment is None or not personne.email:
        for rappel in rappels:
            rappel.statut = "annule"
        return
    # Le rappel re-rendu porte le lien VIVANT (il est
    # relisible, et c'est lui qui fait foi, y compris après un Renouveler
    # de la fiche entre-temps). Sans lien vivant relisible : l'URL déjà
    # promise par le corps est conservée (jamais un lien neuf créé ici, le
    # report ne crée rien). Recréé de zéro (chemin post-lapin) sans lien
    # vivant : corps sans lien. `jusqu_a=moment` : le rappel reprogrammé
    # peut lui aussi partir loin devant.
    url_depot = lien_depot.url_lien_vivant(session, personne.id, jusqu_a=moment) or (
        url_depot_du_corps(rappels[0].corps) if rappels else None
    )
    # Le rappel re-rendu garde l'expéditeur de la ligne d'origine : sa
    # signature ET son modèle aussi. Recréé de zéro : ceux
    # d'`expediteur_id`.
    sujet, corps = templates_mails.composer(
        session,
        rappels[0].expediteur_id if rappels else expediteur_id,
        "rappel_veille",
        prenom=personne.prenom,
        date_rdv=rdv.date_prevue,
        heure=rdv.heure_prevue,
        lien_depot_url=url_depot,
        nom_client=nom_complet(personne.prenom, personne.nom),
    )
    if rappels:
        premier, *doublons = rappels
        premier.rendez_vous_id = rdv.id
        premier.destinataire = personne.email
        premier.sujet = sujet
        premier.corps = corps
        premier.envoyer_le = moment
        if sequence_ics is not None:
            premier.ics_sequence = sequence_ics + 1
        for doublon in doublons:
            doublon.statut = "annule"
        return
    session.add(
        EmailProgramme(
            personne_id=personne.id,
            rendez_vous_id=rdv.id,
            type="rappel_veille",
            destinataire=personne.email,
            sujet=sujet,
            corps=corps,
            envoyer_le=moment,
            expediteur_id=expediteur_id,
            ics_sequence=sequence_ics + 1 if sequence_ics is not None else None,
        )
    )


def _sequence_ics_de_la_confirmation(session: SessionSql, rdv: RendezVous) -> int | None:
    """La SEQUENCE du .ics porté par la dernière confirmation PARTIE de ce
    rendez-vous d'étape (même opportunité, même type : le même UID), ou None
    si aucune n'en portait."""
    return session.execute(
        sa.select(sa.func.max(EmailProgramme.ics_sequence))
        .join(RendezVous, EmailProgramme.rendez_vous_id == RendezVous.id)
        .where(
            RendezVous.opportunite_id == rdv.opportunite_id,
            RendezVous.type == rdv.type,
            EmailProgramme.type == "confirmation_rdv",
            EmailProgramme.statut == "envoye",
        )
    ).scalar_one_or_none()


def invitation_jointe(
    session: SessionSql, ligne: EmailProgramme, maintenant: datetime
) -> tuple[list[tuple[str, bytes, str]], int | None]:
    """Le .ics à joindre à cette ligne au moment de son envoi, et sa SEQUENCE
    (que le déclencheur pose sur la ligne : c'est elle qui dit ensuite qu'un
    .ics est parti).

    Deux lignes en portent un : la confirmation automatique, et le
    rappel qu'un report a marqué (`ics_sequence`, cf.
    `reprogrammer_rappel_apres_report`). Composé à l'envoi, jamais à la
    programmation : la date est celle du rendez-vous tel qu'il est quand le
    mail part. Une invitation qui ne se compose pas n'empêche pas le mail de
    partir."""
    if ligne.rendez_vous_id is None:
        return [], None
    if ligne.type == "confirmation_rdv":
        sequence = invitation_ics.sequence_a(maintenant)
    elif ligne.type == "rappel_veille" and ligne.ics_sequence is not None:
        sequence = max(invitation_ics.sequence_a(maintenant), ligne.ics_sequence)
    else:
        return [], None
    try:
        rdv = session.get(RendezVous, ligne.rendez_vous_id)
        if rdv is None:
            return [], None
        contenu = invitation_ics.invitation_ics(
            uid=invitation_ics.uid_du_rendez_vous(rdv.opportunite_id, rdv.type),
            date_rdv=rdv.date_prevue,
            heure_rdv=rdv.heure_prevue,
            resume=ligne.sujet,
            sequence=sequence,
            maintenant=maintenant,
        )
    except Exception:
        logger.warning(
            "invitation_ics_non_composee",
            exc_info=True,
            extra={"evenement": {"type": "invitation_ics_non_composee"}},
        )
        return [], None
    return [(invitation_ics.NOM_FICHIER_ICS, contenu, invitation_ics.MIME_ICS)], sequence


def reparer_file_apres_email(
    session: SessionSql,
    personne: Personne,
    expediteur_id: uuid.UUID,
) -> None:
    """L'email qui APPARAÎT répare la file du rendez-vous déjà planifié
    (cas constaté : prospect R-1 sans email, RDV
    planifié, donc rien en file par doctrine ; l'email ajouté ensuite au
    bilan ne déclenchait rien, le client n'aurait jamais reçu son rappel).

    À appeler UNIQUEMENT quand l'email passe de vide à posé : la mécanique
    du report est réutilisée (rappel recréé s'il manque), elle annule aussi les confirmations en attente, ce qui
    est sans objet ici puisque rien n'a pu être programmé sans email.

    Le rendez-vous visé est le DERNIER RDV DU PIPE : la
    même sélection que le report et le no-show (`_dernier_rdv_planifie`,
    types de `TYPES_RDV_PIPE`), jamais un rendez-vous libre. Sans ce
    filtre, un appel consigné à J+2 absorbait le rappel du bilan à J+10.
    Un dernier RDV du pipe passé ou déjà quitté : rien à réparer (le
    report réutilisé annule ce qui n'a plus d'objet, il ne crée rien)."""
    if not personne.email:
        return
    # Imports différés : les routeurs importent ce service, jamais l'inverse
    # au niveau module (même mécanique que l'import d'Opportunite).
    from app.models.crm import Opportunite
    from app.routers.prospects import _dernier_rdv_planifie

    opportunite = session.execute(
        sa.select(Opportunite).where(
            Opportunite.personne_id == personne.id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()
    if opportunite is None:
        return
    rdv = _dernier_rdv_planifie(session, opportunite.id)
    if rdv is None:
        return
    reprogrammer_rappel_apres_report(session, personne, rdv, expediteur_id)
