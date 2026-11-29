"""Relecture des agendas : le rendez-vous suit son événement Google.

Sans elle, l'application inscrit l'événement, jamais l'inverse : un rendez-vous supprimé ou déplacé dans l'agenda du conseiller
resterait « planifié » à son ancienne date, et le rappel de la veille partirait
chez un client qui a annulé ou changé de jour.

LA PASSE (`relire`, cron `python -m app.relire_agendas`), une par conseiller
dont la boîte porte le scope d'agenda, ISOLÉE : un agenda en panne se saute,
la passe continue avec le suivant. Seuls les événements GARDÉS
(`opportunite.evenement_agenda_id`) dont le début tient dans la fenêtre
« hier à 90 jours » sont relus ; un événement inconnu n'est jamais importé.

- annulé (`cancelled`) ou disparu : l'identifiant est oublié (il ne désigne
  plus rien). Le rendez-vous passe `annule` et ses mails en attente sont
  annulés, MAIS SEULEMENT pour les types que l'application permet d'annuler
  (`TYPES_RENDEZ_VOUS_ANNULABLES`, appel et autre) : un rendez-vous d'étape
  se referme par report, lapin ou avancée, jamais par une annulation.
  Une annulation constatée dans Google vaut-elle pour lui ? Question
  ouverte ; d'ici là, il reste planifié et le journal le dit ;
- déplacé : le report est rejoué (ancienne ligne `reporte`, ligne
  neuve, rappel reprogrammé), seulement si Google a parlé APRÈS le dernier
  geste de l'application (`updated` > `agenda_modifie_le`) : une correction
  faite dans l'application n'est jamais écrasée par l'ancienne version de l'agenda.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import Opportunite, Personne
from app.models.emails import CompteGoogle, EmailProgramme
from app.services import agenda_google, agenda_opportunite
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris

logger = logging.getLogger(__name__)

FENETRE_PASSEE = timedelta(days=1)
FENETRE_A_VENIR = timedelta(days=90)


@dataclass
class Bilan:
    """Ce que la passe a fait, pour le journal du cron."""

    conseillers: int = 0
    relus: int = 0
    annules: int = 0
    deplaces: int = 0
    oublies: int = 0
    en_panne: int = 0


def _instant(texte: str) -> datetime:
    return datetime.fromisoformat(texte.replace("Z", "+00:00"))


def _debut_google(evenement: dict) -> tuple[date, time | None] | None:
    """Le début de l'événement, à Paris : (jour, heure), heure nulle pour
    une journée entière (on n'invente pas une heure que personne n'a dite)."""
    debut = evenement.get("start") or {}
    if debut.get("dateTime"):
        instant = _instant(debut["dateTime"]).astimezone(FUSEAU_PARIS)
        return instant.date(), instant.time()
    if debut.get("date"):
        return date.fromisoformat(debut["date"]), None
    return None


def _rendez_vous_de_l_evenement(
    session: SessionSql, opportunite: Opportunite
) -> RendezVous | None:
    """Le rendez-vous planifié que l'événement gardé décrit : même jour, même
    heure quand la ligne en a une. Le plus récent d'abord, comme partout
    (`ORDRE_DERNIER_RDV`)."""
    from app.routers.prospects import ORDRE_DERNIER_RDV

    debut = opportunite.evenement_agenda_le.astimezone(FUSEAU_PARIS)
    for rdv in session.execute(
        sa.select(RendezVous)
        .where(
            RendezVous.opportunite_id == opportunite.id,
            RendezVous.statut == "planifie",
            RendezVous.date_prevue == debut.date(),
        )
        .order_by(*ORDRE_DERNIER_RDV)
    ).scalars():
        if rdv.heure_prevue is None or rdv.heure_prevue == debut.time():
            return rdv
    return None


def _constater_annulation(
    session: SessionSql, opportunite: Opportunite, bilan: Bilan
) -> None:
    from app.routers.prospects import TYPES_RENDEZ_VOUS_ANNULABLES

    rdv = _rendez_vous_de_l_evenement(session, opportunite)
    agenda_opportunite.oublier(opportunite)
    bilan.oublies += 1
    if rdv is None:
        return
    if rdv.type not in TYPES_RENDEZ_VOUS_ANNULABLES:
        logger.info(
            "agenda_annulation_etape_non_appliquee",
            extra={
                "evenement": {
                    "type": "agenda_annulation_etape_non_appliquee",
                    "rendez_vous_id": str(rdv.id),
                }
            },
        )
        return
    rdv.statut = "annule"
    # Les mails DE CE RENDEZ-VOUS, et eux seuls : ceux du rendez-vous
    # d'étape de la même personne ne sont pas concernés.
    for mail in session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.rendez_vous_id == rdv.id,
            EmailProgramme.statut == "en_attente",
        )
    ).scalars():
        mail.statut = "annule"
    bilan.annules += 1


def _suivre_le_deplacement(
    session: SessionSql, opportunite: Opportunite, evenement: dict, bilan: Bilan,
    maintenant: datetime,
) -> None:
    from app.routers.prospects import TYPES_RDV_PIPE, reporter_le_rendez_vous

    # QUI A PARLÉ LE DERNIER : sans `updated`, ou avant le dernier geste
    # de l'application, l'agenda ne fait pas foi.
    if not evenement.get("updated"):
        return
    vu_ici = opportunite.agenda_modifie_le
    if vu_ici is not None and _instant(evenement["updated"]) <= vu_ici:
        return
    debut = _debut_google(evenement)
    if debut is None:
        return
    jour, heure = debut
    garde = opportunite.evenement_agenda_le.astimezone(FUSEAU_PARIS)
    if jour == garde.date() and heure == garde.time():
        # Rien n'a bougé (le client a répondu à l'invitation, le titre a
        # changé) : `updated` avance aussi pour ça.
        return
    rdv = _rendez_vous_de_l_evenement(session, opportunite)
    if (
        rdv is None
        or rdv.type not in TYPES_RDV_PIPE
        or opportunite.statut != "en_cours"
        or jour < aujourdhui_paris(maintenant)
    ):
        # Raccourci : seul le rendez-vous d'étape d'une opportunité en cours
        # suit un déplacement, vers une date à venir (le report refuse une
        # date passée). Plafond : un appel ou un « autre » déplacé dans
        # Google garde sa date dans l'application. Évolution possible :
        # déplacer la ligne elle-même. Le début gardé, lui, suit Google :
        # c'est lui qui dit si l'événement est à venir, et une invitation
        # suivante doit le corriger, pas en poser un second.
        opportunite.evenement_agenda_le = datetime.combine(
            jour, heure or garde.time(), tzinfo=FUSEAU_PARIS
        )
        return
    personne = session.get(Personne, opportunite.personne_id)
    reporter_le_rendez_vous(
        session,
        personne,
        opportunite,
        jour,
        heure,
        opportunite.evenement_agenda_utilisateur_id,
    )
    opportunite.evenement_agenda_le = datetime.combine(
        jour, heure or garde.time(), tzinfo=FUSEAU_PARIS
    )
    opportunite.agenda_modifie_le = datetime.now(timezone.utc)
    bilan.deplaces += 1


def _relire_un_conseiller(
    session: SessionSql,
    refresh_token: bytes,
    opportunites: list[Opportunite],
    debut: datetime,
    fin: datetime,
    bilan: Bilan,
    maintenant: datetime,
) -> None:
    evenements = agenda_google.relire_evenements(
        refresh_token, {o.evenement_agenda_id for o in opportunites}, debut, fin
    )
    for opportunite in opportunites:
        evenement = evenements.get(opportunite.evenement_agenda_id)
        bilan.relus += 1
        if evenement is None or evenement.get("status") == "cancelled":
            _constater_annulation(session, opportunite, bilan)
        else:
            _suivre_le_deplacement(session, opportunite, evenement, bilan, maintenant)


def relire(session: SessionSql, maintenant: datetime | None = None) -> dict[str, int]:
    """La passe du cron : chaque conseiller qui garde un événement dans la
    fenêtre, l'un après l'autre, validé conseiller par conseiller. Ne lève
    jamais."""
    maintenant = maintenant or datetime.now(timezone.utc)
    debut, fin = maintenant - FENETRE_PASSEE, maintenant + FENETRE_A_VENIR
    bilan = Bilan()
    gardes = session.execute(
        sa.select(Opportunite)
        .where(
            Opportunite.evenement_agenda_id.is_not(None),
            Opportunite.evenement_agenda_utilisateur_id.is_not(None),
            Opportunite.evenement_agenda_le >= debut,
            Opportunite.evenement_agenda_le <= fin,
        )
        .order_by(Opportunite.evenement_agenda_utilisateur_id, Opportunite.id)
    ).scalars().all()
    par_conseiller: dict = {}
    for opportunite in gardes:
        par_conseiller.setdefault(opportunite.evenement_agenda_utilisateur_id, []).append(
            opportunite.id
        )
    for utilisateur_id, ids in par_conseiller.items():
        compte = session.get(CompteGoogle, utilisateur_id)
        if compte is None or not compte.refresh_token:
            continue
        bilan.conseillers += 1
        # Compté à part, versé au bilan seulement une fois validé : un
        # conseiller défait par le retour en arrière ne gonfle pas le journal.
        du_conseiller = Bilan()
        try:
            opportunites = [session.get(Opportunite, i) for i in ids]
            _relire_un_conseiller(
                session, compte.refresh_token, opportunites, debut, fin,
                du_conseiller, maintenant,
            )
            session.commit()
            for champ in ("relus", "annules", "deplaces", "oublies"):
                setattr(bilan, champ, getattr(bilan, champ) + getattr(du_conseiller, champ))
        except agenda_google.ScopeAgendaManquant:
            # Une boîte connectée avant l'agenda : attendu, rien à relire.
            session.rollback()
        except Exception:
            # Un agenda fautif n'arrête pas la passe : ce conseiller attend
            # la suivante, les autres sont relus.
            session.rollback()
            bilan.en_panne += 1
            logger.exception(
                "relecture_agenda_echouee",
                extra={
                    "evenement": {
                        "type": "relecture_agenda_echouee",
                        "utilisateur_id": str(utilisateur_id),
                    }
                },
            )
    return asdict(bilan)
