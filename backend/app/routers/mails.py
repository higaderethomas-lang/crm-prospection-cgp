"""Envoi immédiat d'un mail depuis la boîte Gmail du CGP.

La modale « Préparer le mail » ouvrait autrefois le client mail du poste
(`mailto:`) ; le connecteur Google étant branché, elle envoie maintenant
pour de bon. Le mail part DEPUIS la boîte du
CGP AUTHENTIFIÉ : il figure dans ses éléments envoyés, le client lui répond
directement.

Rien n'est recomposé ici : le sujet et le corps arrivent tels que la modale
les a rendus, édités compris. Le chemin d'envoi est celui du cron
(`EnvoyeurGmail`, `app/services/emails.py`), injecté en dépendance pour
rester substituable aux tests.

TROIS REFUS QUI NE SE CONFONDENT PAS, parce que le front en fait trois
écrans différents :

- **503 `google_non_configure`** : l'installation n'a pas ses identifiants
  Google. Le CGP ne peut rien y faire, c'est un `.env` de serveur.
- **409 `boite_non_connectee`** : l'installation est prête, ce CGP-ci n'a
  pas branché sa boîte. Actionnable : la carte des Réglages. Le
  front garde son repli `mailto:` dans ce cas précis.
- **502 `envoi_echoue`** : Google a refusé (jeton révoqué, quota, panne).
  Rien n'est tracé : le journal n'affirme jamais un mail qui n'est pas
  parti. Le CGP retente.

L'ordre des contrôles n'est pas décoratif : tout ce qui se vérifie sans
sortir du serveur passe AVANT l'appel réseau.

INVITATION GOOGLE AGENDA. Le mail peut créer
l'événement du rendez-vous, avec un Google Meet quand la case de visio est
cochée. Deux règles, dans cet ordre :

- **l'agenda passe AVANT l'envoi**, parce que le lien Meet doit figurer dans
  le corps du mail. Création de l'événement, puis substitution de l'ancre,
  puis envoi ;
- **l'agenda ne fait JAMAIS échouer le mail.** Un conseiller au jeton
  sans scope d'agenda voit son mail partir sans lien,
  et la réponse porte le motif que l'écran lui traduit. Un mail non parti
  parce qu'une invitation a échoué serait une régression bien pire que
  l'absence d'invitation.
"""

import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import RendezVous
from app.models.crm import Opportunite
from app.models.emails import EmailProgramme
from app.schemas.mails import DemandeEnvoiMail, MailEnvoye
from app.services import agenda_google, agenda_opportunite, mails_rdv
from app.services.emails import (
    EnvoyeurEmail,
    envoyeur_configure,
    exiger_envoi_immediat_possible,
)
from app.services.personnes import personne_du_perimetre

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)


def obtenir_envoyeur(session: SessionDep) -> EnvoyeurEmail:
    """L'adaptateur d'envoi, en dépendance : les tests le remplacent par un
    espion (`app.dependency_overrides`) au lieu de monkeypatcher httpx."""
    return envoyeur_configure(session)


EnvoyeurDep = Annotated[EnvoyeurEmail, Depends(obtenir_envoyeur)]


def _exiger_rendez_vous_de_la_personne(
    session: SessionDep, personne_id: uuid.UUID, rendez_vous_id: uuid.UUID
) -> None:
    """Un identifiant étranger rattacherait la trace au rendez-vous de
    quelqu'un d'autre, ou finirait en 500 de clé étrangère."""
    existe = session.execute(
        sa.select(RendezVous.id)
        .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
        .where(
            RendezVous.id == rendez_vous_id,
            Opportunite.personne_id == personne_id,
        )
    ).scalar_one_or_none()
    if existe is None:
        raise introuvable("Rendez-vous introuvable.")


@router.post(
    "/personnes/{personne_id}/mails",
    response_model=MailEnvoye,
    status_code=201,
)
def envoyer_mail(
    personne_id: uuid.UUID,
    demande: DemandeEnvoiMail,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    envoyeur: EnvoyeurDep,
) -> dict[str, Any]:
    """Périmètre par la personne (hors périmètre = 404)."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if demande.rendez_vous_id is not None:
        _exiger_rendez_vous_de_la_personne(
            session, personne.id, demande.rendez_vous_id
        )

    # Les deux refus vivent dans le service : la relance de signature
    # part par le même chemin et doit rendre les mêmes.
    compte = exiger_envoi_immediat_possible(session, utilisateur.id)

    # L'AGENDA D'ABORD, parce que le lien Meet doit être dans le corps du
    # mail. `inviter` ne lève jamais : le mail part avec ou sans
    # invitation, et l'écran dit ce qui s'est passé. L'événement est GARDÉ
    # sur l'opportunité en cours : une seconde invitation pour
    # un rendez-vous à venir le corrige au lieu d'en poser un second.
    opportunite = None
    if demande.agenda is not None:
        opportunite = session.execute(
            sa.select(Opportunite).where(
                Opportunite.personne_id == personne.id,
                Opportunite.statut == "en_cours",
            )
        ).scalar_one_or_none()
    invitation = (
        agenda_opportunite.inviter(
            session,
            opportunite,
            compte.refresh_token,
            utilisateur.id,
            titre=demande.sujet,
            date_rdv=demande.agenda.date_rdv,
            heure_rdv=demande.agenda.heure_rdv,
            invite=demande.destinataire,
            avec_visio=demande.agenda.avec_visio,
            adresse=demande.agenda.adresse,
            etape=demande.agenda.etape,
        )
        if demande.agenda is not None
        else None
    )
    # Appelées même sans invitation demandée : une ancre restée dans le texte
    # (choix de lieu changé après coup) disparaît au lieu de partir en clair.
    # Présentiel OU visio : le schéma a déjà refusé les deux ensemble, ces
    # deux appels ne peuvent donc pas remplir les deux lignes.
    corps = mails_rdv.poser_lien_visio(
        demande.corps, invitation.lien_visio if invitation else None
    )
    corps = mails_rdv.poser_adresse(
        corps, demande.agenda.adresse if demande.agenda else None
    )

    parti = envoyeur.envoyer(
        utilisateur.id, demande.destinataire, demande.sujet, corps
    )
    if not parti:
        # L'événement est déjà chez le client quand l'envoi échoue. Il n'est
        # PAS supprimé : une annulation suivie d'une invitation identique
        # dans la minute est plus déroutante pour le client qu'un créneau
        # déjà posé. Le sens inverse (envoyer puis créer) est impossible, le
        # lien Meet doit être dans le corps. Il est GARDÉ avant le refus :
        # la nouvelle tentative le corrige au lieu
        # d'en créer un second. Seule écriture validée sur ce chemin, aucune
        # trace de mail n'existe encore.
        if invitation is not None and invitation.evenement_id:
            session.commit()
        raise ErreurApi(
            "envoi_echoue",
            "Gmail n'a pas accepté le message. Réessayez dans un instant ; "
            "si cela persiste, reconnectez votre boîte dans les Réglages.",
            502,
        )

    # Tracé APRÈS l'envoi, et seulement s'il est parti. L'inverse (tracer
    # puis envoyer) laisserait une ligne « envoyé » derrière chaque panne
    # Google, et le journal de la personne affirmerait un mail jamais reçu.
    # Le cas symétrique (le mail part, la base tombe avant le commit) laisse
    # un envoi non tracé : assumé, une trace en trop ment au CGP, une trace
    # en moins lui manque seulement.
    envoye_le = datetime.now(timezone.utc)
    trace = EmailProgramme(
        personne_id=personne.id,
        rendez_vous_id=demande.rendez_vous_id,
        type="mail_manuel",
        destinataire=demande.destinataire,
        sujet=demande.sujet,
        # Le corps TEL QU'IL EST PARTI, lien Meet compris : le journal
        # montre ce que le client a reçu, pas une ancre.
        corps=corps,
        # `envoyer_le` est l'échéance des mails programmés ; pour un envoi
        # immédiat, c'est l'instant de l'envoi. La colonne est NOT NULL et
        # porte la date que le journal affichera.
        envoyer_le=envoye_le,
        statut="envoye",
        # Daté comme un envoi du déclencheur : il compte dans le
        # plafond de la boîte et comme envoi récent (`envoyer_emails`).
        envoye_le=envoye_le,
        expediteur_id=utilisateur.id,
    )
    if opportunite is None and invitation is not None and invitation.evenement_id:
        # Aucune opportunité en cours pour le garder (PlanifierRDVModal :
        # le mail part avant la promotion du lead). Il attend sur la trace,
        # la création de l'opportunité l'adopte (`agenda_opportunite.adopter`).
        trace.evenement_agenda_id = invitation.evenement_id
        trace.evenement_agenda_le = agenda_google.creneau(
            demande.agenda.date_rdv, demande.agenda.heure_rdv
        )[0]
    session.add(trace)
    session.commit()
    return {
        "id": trace.id,
        "destinataire": trace.destinataire,
        "sujet": trace.sujet,
        "envoye_le": envoye_le,
        "agenda": (
            {
                "invitation_creee": invitation.creee,
                "lien_visio": invitation.lien_visio,
                "motif": invitation.motif,
            }
            if invitation is not None
            else None
        ),
    }
