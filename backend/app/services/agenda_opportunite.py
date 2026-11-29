"""L'événement Google Agenda suit le rendez-vous.

Sans ce module, l'invitation de la modale créait
l'événement puis l'oubliait : un report envoyé avec invitation en postait un
second chez le client, une perte ou une pause le laissait dans son agenda.

L'ÉVÉNEMENT VIT SUR L'OPPORTUNITÉ, comme le prochain rendez-vous
(`date_prochain_rdv`), et non sur une ligne `rendez_vous` : le mail de la
modale part AVANT le geste qui crée la ligne (« envoyer la confirmation EST
la décision de passer à l'étape »), et le report écrit une
ligne neuve. `evenement_agenda_le` (son début, tel que l'application l'a écrit) dit
s'il est à venir et à quel rendez-vous il appartient.

LES RÈGLES :
- une nouvelle invitation alors que l'événement gardé est à venir le corrige
  (PATCH), elle n'en pose pas un second ; un événement passé (rendez-vous
  honoré) ne se déplace pas, l'invitation en crée un neuf ;
- le report déplace l'événement gardé à venir ;
- annulation, perte, pause, rendez-vous quitté avant sa date : l'événement
  est retiré (DELETE), et un 404/410 vaut fait ;
- LE JETON DU CRÉATEUR, toujours : l'événement vit dans SA boîte. Une
  assistante qui reporte le rendez-vous de sa conseillère corrige l'agenda
  de la conseillère, jamais le sien. Sans jeton valide du créateur, rien
  n'est touché et le geste réussit ;
- UNE PANNE DE L'AGENDA NE REFUSE JAMAIS LE GESTE (même règle que
  `agenda_google.creer_invitation`) : rien ici ne lève.
"""

from datetime import date, datetime, time, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Opportunite
from app.models.emails import CompteGoogle, EmailProgramme
from app.services import agenda_google
from app.services.horloge import FUSEAU_PARIS


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _jeton_du_createur(session: SessionSql, opportunite: Opportunite) -> bytes | None:
    """Le jeton chiffré de la boîte qui porte l'événement, ou None."""
    if opportunite.evenement_agenda_utilisateur_id is None:
        return None
    compte = session.get(CompteGoogle, opportunite.evenement_agenda_utilisateur_id)
    return compte.refresh_token if compte is not None else None


def _debut_garde(opportunite: Opportunite) -> datetime | None:
    le = opportunite.evenement_agenda_le
    return le.astimezone(FUSEAU_PARIS) if le is not None else None


def _a_venir(opportunite: Opportunite) -> bool:
    """L'événement gardé n'a pas encore commencé. Sans début connu, rien ne
    dit qu'il est passé : il se corrige plutôt que de se doubler."""
    debut = _debut_garde(opportunite)
    return debut is None or debut > _maintenant()


def est_celui_du_rendez_vous(
    opportunite: Opportunite, date_rdv: date, heure_rdv: time | None
) -> bool:
    """L'événement gardé décrit-il ce rendez-vous ? Même jour, et même heure
    quand le rendez-vous en a une."""
    debut = _debut_garde(opportunite)
    if not opportunite.evenement_agenda_id or debut is None:
        return False
    return debut.date() == date_rdv and (
        heure_rdv is None or debut.time() == heure_rdv
    )


def _garder(
    opportunite: Opportunite,
    evenement_id: str,
    utilisateur_id: object,
    debut: datetime,
) -> None:
    opportunite.evenement_agenda_id = evenement_id
    opportunite.evenement_agenda_utilisateur_id = utilisateur_id
    opportunite.evenement_agenda_le = debut
    opportunite.agenda_modifie_le = _maintenant()


def oublier(opportunite: Opportunite) -> None:
    """L'événement n'est plus suivi : retiré, disparu, ou passé (l'histoire
    reste dans l'agenda, une prochaine invitation en posera un neuf)."""
    opportunite.evenement_agenda_id = None
    opportunite.evenement_agenda_utilisateur_id = None
    opportunite.evenement_agenda_le = None
    opportunite.agenda_modifie_le = _maintenant()


def inviter(
    session: SessionSql,
    opportunite: Opportunite | None,
    refresh_token_expediteur: bytes | None,
    expediteur_id: object,
    *,
    titre: str,
    date_rdv: date,
    heure_rdv: time,
    invite: str,
    avec_visio: bool,
    adresse: str | None,
    etape: str | None = None,
) -> agenda_google.Invitation:
    """L'invitation demandée avec le mail. L'événement gardé à venir
    est corrigé avec le jeton de son créateur ; sinon un neuf est posé dans
    la boîte de l'expéditeur, et gardé. Sans opportunité (personne hors
    pipe), l'invitation est posée comme avant, sans suite."""
    debut, _ = agenda_google.creneau(date_rdv, heure_rdv)
    if opportunite is not None and opportunite.date_prochain_rdv == date_rdv:
        # Le lieu ou la visio du prochain rendez-vous, pour « Mes
        # rendez-vous » du tableau de bord.
        opportunite.lieu_prochain_rdv = None if avec_visio else adresse
        opportunite.visio_prochain_rdv = avec_visio
    if (
        opportunite is not None
        and opportunite.evenement_agenda_id
        and opportunite.evenement_agenda_utilisateur_id is None
    ):
        # Créateur supprimé (clé étrangère remise à nul) : personne ne peut
        # plus corriger cet événement, l'invitation en pose un neuf.
        oublier(opportunite)
    if opportunite is not None and opportunite.evenement_agenda_id and _a_venir(
        opportunite
    ):
        invitation = agenda_google.corriger_invitation(
            _jeton_du_createur(session, opportunite),
            opportunite.evenement_agenda_id,
            titre=titre,
            date_rdv=date_rdv,
            heure_rdv=heure_rdv,
            invite=invite,
            avec_visio=avec_visio,
            adresse=adresse,
            etape=etape,
        )
        if invitation.motif != agenda_google.MOTIF_DISPARU:
            if invitation.creee:
                opportunite.evenement_agenda_le = debut
                opportunite.agenda_modifie_le = _maintenant()
            return invitation
        # Supprimé dans l'agenda entre-temps : un neuf, comme s'il n'y en
        # avait jamais eu.
        oublier(opportunite)
    invitation = agenda_google.creer_invitation(
        refresh_token_expediteur,
        titre=titre,
        date_rdv=date_rdv,
        heure_rdv=heure_rdv,
        invite=invite,
        avec_visio=avec_visio,
        adresse=adresse,
        etape=etape,
    )
    if opportunite is not None and invitation.evenement_id:
        _garder(opportunite, invitation.evenement_id, expediteur_id, debut)
    return invitation


def deplacer(
    session: SessionSql, opportunite: Opportunite, date_rdv: date, heure_rdv: time | None
) -> None:
    """Le report : l'événement gardé à venir suit la nouvelle date.
    Sans heure saisie, il garde la sienne (le même créneau, un autre jour).
    Passé, il ne se déplace pas : il est oublié, l'invitation suivante en
    posera un neuf."""
    if not opportunite.evenement_agenda_id:
        return
    garde = _debut_garde(opportunite)
    if not _a_venir(opportunite):
        oublier(opportunite)
        return
    heure = heure_rdv or (garde.time() if garde else None)
    if heure is None:
        return
    debut = datetime.combine(date_rdv, heure, tzinfo=FUSEAU_PARIS)
    if garde == debut:
        # Déjà à cette date : le mail de la modale de report l'y a mis.
        return
    motif = agenda_google.deplacer_invitation(
        _jeton_du_createur(session, opportunite), opportunite.evenement_agenda_id, debut
    )
    if motif is None:
        opportunite.evenement_agenda_le = debut
        opportunite.agenda_modifie_le = _maintenant()
    elif motif == agenda_google.MOTIF_DISPARU:
        oublier(opportunite)


def retirer(session: SessionSql, opportunite: Opportunite) -> None:
    """Annulation, perte, pause : l'événement gardé à venir est retiré de
    l'agenda, le client prévenu par Google. Passé, il reste (c'est
    l'histoire) et n'est plus suivi. Sans jeton valide, rien n'est touché."""
    if not opportunite.evenement_agenda_id:
        return
    if not _a_venir(opportunite):
        oublier(opportunite)
        return
    if agenda_google.retirer_invitation(
        _jeton_du_createur(session, opportunite), opportunite.evenement_agenda_id
    ):
        oublier(opportunite)


def adopter(session: SessionSql, opportunite: Opportunite) -> None:
    """L'opportunité qui s'ouvre (promotion d'un lead, entrée dans le pipe,
    réactivation) adopte l'événement à venir que le mail de la modale vient
    de poser pour cette personne : PlanifierRDVModal envoie le mail AVANT la
    promotion, quand aucune opportunité ne pouvait le garder. Le plus récent
    l'emporte ; les autres traces en attente sont effacées, aucune ne doit
    être adoptée plus tard par une autre opportunité. Son créateur est
    l'expéditeur du mail, dont le jeton l'a posé."""
    if opportunite.evenement_agenda_id:
        return
    en_attente = session.execute(
        sa.select(EmailProgramme)
        .where(
            EmailProgramme.personne_id == opportunite.personne_id,
            EmailProgramme.evenement_agenda_id.is_not(None),
        )
        .order_by(EmailProgramme.envoye_le.desc().nulls_last())
    ).scalars().all()
    for rang, trace in enumerate(en_attente):
        if rang == 0 and trace.evenement_agenda_le > _maintenant():
            _garder(
                opportunite,
                trace.evenement_agenda_id,
                trace.expediteur_id,
                trace.evenement_agenda_le,
            )
        trace.evenement_agenda_id = None
        trace.evenement_agenda_le = None


def apres_changement_d_etape(
    session: SessionSql, opportunite: Opportunite, date_rdv: date, heure_rdv: time | None
) -> None:
    """Avancée ou recul : le rendez-vous de l'étape quittée ne se
    tiendra plus à sa date. Son événement, s'il est encore à venir, est
    retiré ; passé (rendez-vous honoré), il reste dans l'agenda et n'est plus
    suivi. Celui que le mail de la modale vient de poser ou de corriger pour
    le rendez-vous cible (même jour, même heure) reste, lui, gardé."""
    if est_celui_du_rendez_vous(opportunite, date_rdv, heure_rdv):
        return
    retirer(session, opportunite)
