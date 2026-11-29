"""La sortie du pipe par la signature, décidée à UN seul endroit.

Le dossier arrive en Rsign avec son business potentiel saisi à la main. La
signature le marque signé (gagné) et le sort du pipe : l'opportunité passe
`signee`. Il n'y a ni base clients ni affaire dans cette application : la
personne reste `prospect`, et la liste des prospects la retrouve par son
filtre « signés » (`GET /prospects?signes=true`). Le business potentiel saisi
reste en base, tel qu'il était au moment de la signature, et le journal
d'estimations en garde la photographie.
"""

import uuid
from datetime import date

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import Opportunite, Personne
from app.services.emails_programmes import annuler_mails_en_attente
from app.services.potentiels import ecrire_estimation


def signer_et_sortir(
    session: SessionSql,
    personne: Personne,
    opportunite: Opportunite,
    date_signature: date,
    commentaire: str | None,
    auteur_id: uuid.UUID | None,
) -> None:
    """Ferme l'opportunité en `signee`. L'appelant a vérifié l'étape (Rsign)
    et la date ; ne commite pas.

    Trois gestes partent ensemble :

    1. la photographie du business au moment de la signature (journal
       d'estimations, transition r_sign vers r_sign) ;
    2. le rendez-vous de signature : celui qui était planifié est honoré à la
       date donnée, sinon une ligne honorée est posée, le commentaire y vit ;
    3. les mails automatiques encore en attente s'annulent : hors du pipe, le
       rappel de la veille du rendez-vous n'a plus d'objet.
    """
    ecrire_estimation(session, personne.id, opportunite.etape, opportunite.etape, auteur_id)
    rdv = session.execute(
        sa.select(RendezVous)
        .where(
            RendezVous.opportunite_id == opportunite.id,
            RendezVous.type == "signature",
            RendezVous.statut == "planifie",
        )
        .order_by(RendezVous.created_at.desc(), RendezVous.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if rdv is None:
        rdv = RendezVous(
            opportunite_id=opportunite.id,
            type="signature",
            date_prevue=date_signature,
            auteur_id=auteur_id,
        )
        session.add(rdv)
    rdv.statut = "honore"
    rdv.date_realisee = date_signature
    if commentaire:
        rdv.commentaire = commentaire
    opportunite.statut = "signee"
    opportunite.date_prochain_rdv = None
    opportunite.heure_prochain_rdv = None
    annuler_mails_en_attente(session, personne.id)
    session.flush()
