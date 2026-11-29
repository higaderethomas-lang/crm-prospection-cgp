"""Alertes d'échéance de la conformité du cabinet : notifications de la cloche
et un mail regroupé par destinataire.

Une ligne `a_renouveler`, `perime` ou `manquant` (ce dernier seulement quand le
cabinet a déclaré ses agréments, `agrements_declares_le` posé : avant, tout
manque et l'alerte n'aurait aucun sens) prévient les destinataires du cabinet.
Une ligne de formation `incomplet` ou `a_renouveler` prévient la personne
concernée (elle dépose son attestation) ET les destinataires du cabinet ;
la clé est celle de la ligne, un titulaire à la fois
personne et destinataire n'est prévenu qu'une fois.

Anti-doublon : même `cle` (`<cabinet>:<ligne>:<statut>`) et même destinataire
depuis moins de 25 jours = rien ;
après 25 jours une nouvelle ligne est posée, l'historique est conservé. Le
changement de statut (a_renouveler -> perime) change la clé et alerte aussitôt.

Le mail passe par `email_programme` (`personne_id` nul : il s'adresse à un
utilisateur, pas à un client) ; l'envoi est celui du déclencheur générique
`app/envoyer_emails.py`, sans rien savoir de ce type.
raccourci: l'expéditeur est la boîte Gmail du titulaire, faute d'envoi
système ; un titulaire sans envois actifs laisse le mail en attente, la
notification de la cloche, elle, est posée. Upgrade : un expéditeur système
(SMTP) quand l'application en aura un.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.emails import EmailProgramme
from app.models.notification import Notification
from app.models.organisation import (
    Cabinet,
    Reseau,
    Utilisateur,
    UtilisateurCabinet,
    porte_la_conformite,
)
from app.services import cadence_relance
from app.services.conformite_cabinet.evaluation import evaluer

FENETRE_ANTI_DOUBLON = timedelta(days=25)

TYPE_NOTIFICATION = "conformite_cabinet"
# Route front : le lien désigne LE cabinet. `/mon-cabinet` (`?cabinet=` le
# sélectionne parmi ceux que le lecteur voit, `?onglet=conformite` ouvre la
# conformité du cabinet). Il n'y a pas d'écran d'administration séparé : un
# responsable de réseau ouvre le même écran. Chaque notification ajoute
# `&ligne=<code de la ligne>` : l'écran amène cette ligne sous les yeux.
LIEN_MON_CABINET = "/mon-cabinet?onglet=conformite&cabinet={cabinet_id}"

_STATUTS_ALERTES = ("a_renouveler", "perime", "manquant")
# Formation : année jugée incomplète, ou année en cours à compléter (octobre).
_STATUTS_FORMATION = ("incomplet", "a_renouveler")
_TEXTE_FORMATION = {"incomplet": "incomplète", "a_renouveler": "à compléter"}
_TEXTE_STATUT = {
    "a_renouveler": "à renouveler",
    "perime": "périmé",
    "manquant": "manquant",
    "incomplet": "incomplet",
}


@dataclass
class _Alerte:
    code: str
    statut: str
    titre: str
    corps: str


def _titulaires(session: SessionSql, cabinet: Cabinet) -> list[Utilisateur]:
    return list(
        session.execute(
            sa.select(Utilisateur)
            .join(UtilisateurCabinet, UtilisateurCabinet.utilisateur_id == Utilisateur.id)
            .where(
                UtilisateurCabinet.cabinet_id == cabinet.id,
                UtilisateurCabinet.role == "titulaire",
                Utilisateur.actif.is_(True),
            )
            .order_by(Utilisateur.nom, Utilisateur.prenom, Utilisateur.id)
        ).scalars()
    )


def destinataires(session: SessionSql, cabinet: Cabinet) -> list[Utilisateur]:
    """Titulaire(s), responsable de conformité du cabinet (rôle dédié ou cumul),
    responsable du réseau du cabinet : actifs, sans doublon, dans cet ordre."""
    conformite = list(
        session.execute(
            sa.select(Utilisateur)
            .join(UtilisateurCabinet, UtilisateurCabinet.utilisateur_id == Utilisateur.id)
            .where(
                UtilisateurCabinet.cabinet_id == cabinet.id,
                porte_la_conformite(),
                Utilisateur.actif.is_(True),
            )
            .order_by(Utilisateur.nom, Utilisateur.prenom, Utilisateur.id)
        ).scalars()
    )
    reseau = session.get(Reseau, cabinet.reseau_id)
    responsable = (
        session.get(Utilisateur, reseau.responsable_id)
        if reseau is not None and reseau.responsable_id is not None
        else None
    )
    liste = _titulaires(session, cabinet) + conformite
    if responsable is not None and responsable.actif:
        liste.append(responsable)
    vus: set[uuid.UUID] = set()
    sans_doublon = []
    for u in liste:
        if u.id not in vus:
            vus.add(u.id)
            sans_doublon.append(u)
    return sans_doublon


def _deja_notifie(
    session: SessionSql, utilisateur_id: uuid.UUID, cle: str, maintenant: datetime
) -> bool:
    return (
        session.execute(
            sa.select(Notification.id)
            .where(
                Notification.utilisateur_id == utilisateur_id,
                Notification.cle == cle,
                Notification.created_at >= maintenant - FENETRE_ANTI_DOUBLON,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _alertes_du_cabinet(
    session: SessionSql, cabinet: Cabinet, aujourdhui: date
) -> tuple[list[_Alerte], dict[uuid.UUID, list[_Alerte]]]:
    """(alertes pour les destinataires, alertes de formation par personne)."""
    evaluation = evaluer(session, cabinet, aujourdhui)
    declare = cabinet.agrements_declares_le is not None
    generales: list[_Alerte] = []
    par_personne: dict[uuid.UUID, list[_Alerte]] = {}
    for bloc in evaluation.blocs:
        for ligne in bloc.lignes:
            if ligne.code.startswith("formation_"):
                # Même garde que « manquant » : tant que le cabinet n'a pas
                # déclaré ses agréments, zéro heure n'est pas un retard.
                if not declare:
                    continue
                intitule = ligne.libelle.split(":")[0].strip()
                if ligne.statut in _STATUTS_FORMATION:
                    # Les destinataires du cabinet aussi.
                    generales.append(
                        _Alerte(
                            ligne.code,
                            ligne.statut,
                            f"{intitule} {_TEXTE_FORMATION[ligne.statut]}",
                            f"{intitule} : " + " ; ".join(ligne.raisons) + ".",
                        )
                    )
                for d in ligne.detail:
                    if d["statut"] not in _STATUTS_FORMATION or d.get("utilisateur_id") is None:
                        continue
                    par_personne.setdefault(d["utilisateur_id"], []).append(
                        _Alerte(
                            ligne.code,
                            ligne.statut,
                            f"{intitule} {_TEXTE_FORMATION[ligne.statut]}",
                            f"{intitule} : "
                            + " ; ".join(d["raisons"] or ["heures insuffisantes"])
                            + ". Déposez votre attestation dans la conformité du cabinet.",
                        )
                    )
                continue
            if ligne.statut not in _STATUTS_ALERTES:
                continue
            if ligne.statut == "manquant" and not declare:
                continue
            quand = (
                f" (échéance le {ligne.date_expiration.strftime('%d/%m/%Y')})"
                if ligne.date_expiration is not None and ligne.statut != "manquant"
                else ""
            )
            generales.append(
                _Alerte(
                    ligne.code,
                    ligne.statut,
                    f"{ligne.libelle} : {_TEXTE_STATUT[ligne.statut]}",
                    f"{ligne.libelle} est {_TEXTE_STATUT[ligne.statut]}{quand}.",
                )
            )
    return generales, par_personne


def _corps_mail(cabinet: Cabinet, utilisateur: Utilisateur, alertes: list[_Alerte]) -> str:
    return (
        f"Bonjour {utilisateur.prenom},\n\n"
        f"Des éléments de la conformité du cabinet {cabinet.nom} demandent votre attention :\n\n"
        + "\n".join(f"- {a.corps}" for a in alertes)
        + "\n\nVous les retrouvez dans l'onglet Conformité de la page Mon cabinet "
        "du CRM Prospection.\n"
    )


def alerter_cabinet(session: SessionSql, cabinet: Cabinet, aujourdhui: date) -> int:
    """Pose les notifications dues et un mail regroupé par destinataire ayant
    au moins une nouvelle notification. Ne commite pas (l'appelant le fait,
    cabinet par cabinet). Renvoie le nombre de notifications posées."""
    maintenant = datetime.now(timezone.utc)
    generales, par_personne = _alertes_du_cabinet(session, cabinet, aujourdhui)
    liste = destinataires(session, cabinet)
    titulaires = _titulaires(session, cabinet)
    expediteur_id = titulaires[0].id if titulaires else None

    a_servir: dict[uuid.UUID, tuple[Utilisateur, list[_Alerte]]] = {
        u.id: (u, list(generales)) for u in liste
    }
    for uid, alertes in par_personne.items():
        u = session.get(Utilisateur, uid)
        if u is None or not u.actif:
            continue
        a_servir.setdefault(uid, (u, []))[1].extend(alertes)

    poses = 0
    for utilisateur, alertes in a_servir.values():
        modele = LIEN_MON_CABINET
        nouvelles = []
        for a in alertes:
            # `&ligne=` : l'écran fait défiler jusqu'à la ligne en cause.
            lien = f"{modele.format(cabinet_id=cabinet.id)}&ligne={a.code}"
            cle = f"{cabinet.id}:{a.code}:{a.statut}"
            if _deja_notifie(session, utilisateur.id, cle, maintenant):
                continue
            session.add(
                Notification(
                    utilisateur_id=utilisateur.id,
                    cabinet_id=cabinet.id,
                    type=TYPE_NOTIFICATION,
                    titre=a.titre,
                    corps=a.corps,
                    lien=lien,
                    cle=cle,
                )
            )
            session.flush()
            nouvelles.append(a)
        if not nouvelles:
            continue
        poses += len(nouvelles)
        session.add(
            EmailProgramme(
                personne_id=None,
                type="alerte_conformite_cabinet",
                destinataire=utilisateur.email,
                sujet=f"Conformité du cabinet {cabinet.nom} : points à traiter",
                corps=_corps_mail(cabinet, utilisateur, nouvelles),
                # 9h de Paris du jour examiné, jamais l'heure du cron (4h UTC) :
                # le mail ne réveille personne.
                envoyer_le=cadence_relance.a_l_heure_de_relance(aujourdhui),
                expediteur_id=expediteur_id,
            )
        )
    session.flush()
    return poses
