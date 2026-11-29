"""Le mail de relance d'un signataire en retard.

L'échéance est passée : le conseiller peut relancer le signataire par mail.

GESTE HUMAIN, jamais automatique, comme la relance de pièces proposée :
le serveur dit que le document est en retard, le conseiller
décide de relancer. Un envoi automatique sur une échéance saisie à la main
enverrait des rappels à des clients qui ont signé sur papier la veille.

Le corps ne nomme NI le document NI le contrat (même doctrine que les
relances de pièces : un e-mail se lit par-dessus une épaule, se transfère,
se retrouve dans une boîte partagée). Il dit qu'une signature est attendue
et laisse le conseiller en interlocuteur.
"""

import uuid

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Utilisateur
from app.models.reglementaire import SignataireDocument
from app.services import templates_mails
from app.services.mails_rdv import bonjour_prenom

SUJET = "Votre signature électronique est attendue"

CORPS = (
    "{bonjour_prenom}\n\n"
    "Un document de votre dossier attend encore votre signature "
    "électronique.\n\n"
    "Si vous ne le retrouvez pas, répondez à ce message : je vous le "
    "renvoie.\n\n"
    "Bien cordialement,\n\n"
    "{signature}"
)


def _prenom_du_signataire(
    session: SessionSql, personne: Personne, signataire: SignataireDocument
) -> str | None:
    """Le prénom qui ouvre le mail. Celui du signataire quand c'est une
    personne du CRM (un conjoint n'est pas le titulaire de la fiche), sinon
    celui du titulaire, sinon rien : « Bonjour, » tout court."""
    if signataire.personne_id and signataire.personne_id != personne.id:
        autre = session.get(Personne, signataire.personne_id)
        if autre is not None:
            return autre.prenom
    if signataire.personne_id == personne.id or signataire.personne_id is None:
        return personne.prenom
    return None


def rendre(
    session: SessionSql,
    personne: Personne,
    signataire: SignataireDocument,
    expediteur_id: uuid.UUID | None,
) -> tuple[str, str]:
    """(sujet, corps) de la relance, signée par le CGP expéditeur - la même
    signature que ses autres mails (`signature_resolue`), sans quoi il
    signerait deux fois différemment selon le canal."""
    expediteur = (
        session.get(Utilisateur, expediteur_id) if expediteur_id else None
    )
    signature = templates_mails.signature_resolue(session, expediteur).texte
    corps = CORPS.replace(
        "{bonjour_prenom}",
        bonjour_prenom(_prenom_du_signataire(session, personne, signataire)),
    ).replace("{signature}", signature)
    return SUJET, corps
