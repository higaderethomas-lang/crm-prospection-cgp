"""Journal d'appels des leads (migration 0212).

Un appel par ligne ; le statut du lead (`statut_lead`, `statut_lead_depuis`,
`date_relance`, `archive`) en découle toujours : `appliquer_dernier_appel`
le recalcule depuis le dernier appel, à l'écriture comme à l'annulation.
"""

import calendar
import uuid
from datetime import date, datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi, introuvable
from app.models.activite import AppelLead
from app.models.crm import Personne
from app.services.emails_programmes import annuler_mails_en_attente
from app.services.horloge import FUSEAU_PARIS, aujourdhui_paris
from app.services.rapports.formats import date_courte

#: Le statut que pose chaque résultat.
STATUT_PAR_RESULTAT: dict[str, str] = {
    "rdv": "rdv_pris",
    "a_relancer": "a_rappeler",
    "pas_interesse": "pas_interesse",
    "hors_cible": "hors_cible",
    "opposition": "opposition",
    "pas_de_reponse": "injoignable",
    "messagerie": "injoignable",
    "faux_numero": "injoignable",
}

#: Les résultats d'un appel décroché ; les trois autres ne le sont pas.
DECROCHES = frozenset(
    {"rdv", "a_relancer", "pas_interesse", "hors_cible", "opposition"}
)

#: Les résultats qui archivent le lead (statuts terminaux).
ARCHIVANTS = frozenset({"hors_cible", "opposition"})

#: Pas intéressé : le lead ne se rappelle pas avant deux mois calendaires.
MOIS_DE_BLOCAGE = 2


def _ajouter_mois(jour: date, mois: int) -> date:
    """Le même quantième `mois` mois plus tard, ramené au dernier jour du
    mois d'arrivée s'il n'existe pas (31 octobre + 4 mois = 28 février)."""
    rang = jour.year * 12 + (jour.month - 1) + mois
    annee, mois_cible = divmod(rang, 12)
    mois_cible += 1
    dernier = calendar.monthrange(annee, mois_cible)[1]
    return date(annee, mois_cible, min(jour.day, dernier))


def _jour_de_paris(instant: datetime) -> date:
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(FUSEAU_PARIS).date()


def bloque_jusqu_au(
    statut_lead: str | None, dernier_appele_le: datetime | None
) -> date | None:
    """Le jour dès lequel un lead `pas_interesse` peut être rappelé, ou nul
    (pas bloqué, ou échéance atteinte). `opposition` ne passe pas ici : elle
    est définitive et se lit sur le booléen `opposition` du lead."""
    if statut_lead != "pas_interesse" or dernier_appele_le is None:
        return None
    echeance = _ajouter_mois(_jour_de_paris(dernier_appele_le), MOIS_DE_BLOCAGE)
    return echeance if echeance > aujourdhui_paris() else None


def _dernier_appel(session: SessionSql, personne_id: uuid.UUID) -> AppelLead | None:
    return session.execute(
        sa.select(AppelLead)
        .where(AppelLead.personne_id == personne_id)
        .order_by(
            AppelLead.appele_le.desc(),
            AppelLead.created_at.desc(),
            AppelLead.id.desc(),
        )
        .limit(1)
    ).scalar_one_or_none()


def verifier_non_bloque(session: SessionSql, personne: Personne) -> None:
    """409 `lead_bloque` si le lead ne peut pas être rappelé : opposition
    (définitive) ou pas intéressé depuis moins de deux mois."""
    if personne.statut_lead == "opposition":
        raise ErreurApi(
            "lead_bloque",
            "Opposition : ce lead ne peut plus être contacté.",
            409,
        )
    if personne.statut_lead != "pas_interesse":
        return
    dernier = _dernier_appel(session, personne.id)
    jusqu_au = bloque_jusqu_au(
        personne.statut_lead, dernier.appele_le if dernier else None
    )
    if jusqu_au is not None:
        raise ErreurApi(
            "lead_bloque",
            f"Ce lead ne peut pas être rappelé avant le {date_courte(jusqu_au)}.",
            409,
            {"bloque_jusqu_au": jusqu_au.isoformat()},
        )


def appliquer_dernier_appel(session: SessionSql, personne: Personne) -> None:
    """Pose sur la personne l'état que dit son dernier appel ; sans appel,
    elle redevient un lead `nouveau`."""
    dernier = _dernier_appel(session, personne.id)
    if dernier is None:
        personne.statut_lead = "nouveau"
        personne.statut_lead_depuis = None
        personne.date_relance = None
        personne.archive = False
        return
    personne.statut_lead = STATUT_PAR_RESULTAT[dernier.resultat]
    personne.statut_lead_depuis = dernier.appele_le
    personne.date_relance = (
        _jour_de_paris(dernier.date_prevue)
        if dernier.resultat == "a_relancer" and dernier.date_prevue is not None
        else None
    )
    personne.archive = dernier.resultat in ARCHIVANTS
    if personne.archive:
        annuler_mails_en_attente(session, personne.id)


def _exigences(
    resultat: str, date_prevue: datetime | None, commentaire: str | None
) -> dict[str, str]:
    manques: dict[str, str] = {}
    if resultat in ("rdv", "a_relancer"):
        if date_prevue is None:
            manques["date_prevue"] = "valeur requise"
        elif _jour_de_paris(date_prevue) < aujourdhui_paris():
            manques["date_prevue"] = "ne peut pas être passée"
    if resultat in ("a_relancer", "pas_interesse") and not commentaire:
        manques["commentaire"] = "valeur requise"
    return manques


def enregistrer_appel(
    session: SessionSql,
    personne: Personne,
    auteur_id: uuid.UUID | None,
    resultat: str,
    date_prevue: datetime | None,
    commentaire: str | None,
    info_donnee: bool = False,
) -> AppelLead:
    """Écrit l'appel puis recalcule le statut du lead. Ne commit pas.

    Règles du phoning (`services/pot_commun`) : un lead du
    pot commun entre dans le portefeuille de l'appelant sur un RDV ou une
    relance à moins de trois mois ; une opposition garde l'empreinte du
    numéro ; `info_donnee` date l'information RGPD du premier contact."""
    from app.services import pot_commun
    commentaire = (commentaire or "").strip() or None
    manques = _exigences(resultat, date_prevue, commentaire)
    if manques:
        raise ErreurApi(
            "champs_invalides", "Corps de requête invalide.", 422, manques
        )
    # Opposition : toujours enregistrable, même sur un « pas intéressé » récent
    # (droit d'opposition, RGPD) ; seul le statut `opposition` déjà posé
    # bloque pour de bon.
    if resultat != "opposition" or personne.statut_lead == "opposition":
        verifier_non_bloque(session, personne)
    # Horodatage posé côté appli : `now()` de la base est celui du début de
    # transaction, deux appels d'une même transaction se départageraient mal.
    appel = AppelLead(
        personne_id=personne.id,
        auteur_id=auteur_id,
        appele_le=datetime.now(timezone.utc),
        resultat=resultat,
        decroche=resultat in DECROCHES,
        date_prevue=date_prevue if resultat in ("rdv", "a_relancer") else None,
        commentaire=commentaire,
    )
    session.add(appel)
    session.flush()
    appliquer_dernier_appel(session, personne)
    pot_commun.reprendre_depuis_le_pot(
        session, personne, auteur_id, resultat, appel.date_prevue, aujourdhui_paris()
    )
    if resultat == "opposition":
        pot_commun.enregistrer_opposition(session, personne.telephone)
    if info_donnee and resultat in DECROCHES and personne.info_donnee_le is None:
        personne.info_donnee_le = appel.appele_le
    return appel


def annuler_dernier_appel(session: SessionSql, personne: Personne) -> None:
    """Supprime l'appel le plus récent et revient à l'état du précédent.
    Marche aussi sur `opposition` et `hors_cible` (corriger une erreur de
    clic). Ne commit pas."""
    from app.services import pot_commun

    dernier = _dernier_appel(session, personne.id)
    if dernier is None:
        raise introuvable("Aucun appel à annuler.")
    etait_opposition = dernier.resultat == "opposition"
    session.delete(dernier)
    session.flush()
    appliquer_dernier_appel(session, personne)
    # Une opposition cliquée par erreur ne bloque pas le numéro pour toujours.
    if etait_opposition and personne.statut_lead != "opposition":
        session.flush()
        pot_commun.retirer_opposition(session, personne.telephone)
