"""Relance de pièces PROPOSÉE au CGP.

Quand le lien de dépôt a été envoyé et que trois jours après aucune pièce
n'a été déposée, un mail de relance est PROPOSÉ dans le journal. PROPOSÉE,
jamais envoyée seule : le carnet de bord de la personne montre l'encart,
le CGP lit l'aperçu et déclenche l'envoi d'un clic. C'est l'inverse des
relances automatiques, qui partent sans personne.

Cadencement complet du dispositif : **J+3 proposée** (ici), **J+7
automatique**, plus rien après. L'envoi de la proposée annule la
J+7 encore en attente : jamais deux relances de pièces en 48 heures.

Le mail est celui de la relance automatique, mot pour mot
(`relances_pieces.rendre_relance`) : même sujet, même phrase générique
qui ne raconte rien du dossier, même lien. Ce qui change est le geste,
pas le texte.

La proposition est attachée AU LIEN VIVANT : elle disparaît dès que le
mail est posé dans la file, et ne peut renaître que sur un lien plus
récent (renouvellement, ou lien neuf après expiration ou
révocation). Deux clics ne font donc qu'un mail, et un CGP qui rouvre la
fiche trois jours plus tard ne se voit pas reproposer ce qu'il a déjà
envoyé.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Opportunite, Personne
from app.models.emails import EmailProgramme
from app.models.reglementaire import PieceDossier
from app.services import cadence_relance, lien_depot, relances_pieces
from app.services.horloge import aujourdhui_paris

# Trois jours PLEINS en jour métier Europe/Paris (app/services/horloge.py) :
# un lien créé lundi se propose jeudi, quelle que soit l'heure de la
# création et quel que soit le fuseau du serveur.
SEUIL_JOURS = cadence_relance.SEUIL_PROPOSITION_JOURS

TYPE_RELANCE_MANUELLE = "relance_pieces_manuelle"


@dataclass(frozen=True)
class EtatRelance:
    """Ce que la fiche a besoin de savoir : proposée ou non, depuis quand,
    et le mail prêt à partir. Tout est nul hors proposition : un encart qui
    ne s'affiche pas n'a pas d'aperçu à porter."""

    proposee: bool
    jours: int | None = None
    lien_cree_le: datetime | None = None
    destinataire: str | None = None
    sujet: str | None = None
    corps: str | None = None


def _hors_pipe(session: SessionSql, personne: Personne) -> bool:
    """Le prospect est-il sorti du pipe ? Même règle que la file de mails (perte,
    lapin, signature, archivage annulent les mails en attente), transposée
    à un calcul d'état : personne archivée, ou opportunité sortie du pipe.
    AUCUNE opportunité n'est pas une sortie : un lead hors pipe reçoit ses
    relances automatiques (population des requises), il peut donc aussi
    se voir proposer
    celle-ci."""
    if personne.archive:
        return True
    statuts = set(
        session.execute(
            sa.select(Opportunite.statut).where(
                Opportunite.personne_id == personne.id
            )
        ).scalars()
    )
    return bool(statuts) and "en_cours" not in statuts


def _piece_depuis(
    session: SessionSql, personne_id: uuid.UUID, depuis: datetime
) -> bool:
    """Une pièce non supprimée est-elle arrivée depuis la naissance du
    lien ? Le déclencheur est le SILENCE du client sur CE lien,
    pas la complétude du dossier : une pièce déposée, fût-elle inutile,
    éteint la proposition (le client a répondu, le CGP verra le reste au
    rendez-vous)."""
    return (
        session.execute(
            sa.select(PieceDossier.id)
            .where(
                PieceDossier.personne_id == personne_id,
                PieceDossier.supprime_le.is_(None),
                PieceDossier.televerse_le >= depuis,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _relance_manuelle_du_lien(
    session: SessionSql, personne_id: uuid.UUID, cree_le: datetime
) -> EmailProgramme | None:
    """La relance manuelle déjà posée pour le lien né à `cree_le`, ou None.

    Repérage par l'échéance (`envoyer_le`, posée en Python à l'instant du
    clic) et pas par `created_at` : celui-ci vaut `now()` Postgres, gelé à
    la durée de la transaction, et serait antérieur au lien dans la même
    transaction. Une ligne `annule` ne compte pas : la sortie du pipe qui
    l'a éteinte rend de toute façon la proposition impossible, et une
    réactivation a le droit de reproposer."""
    return session.execute(
        sa.select(EmailProgramme)
        .where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.type == TYPE_RELANCE_MANUELLE,
            EmailProgramme.statut != "annule",
            EmailProgramme.envoyer_le >= cree_le,
        )
        .order_by(EmailProgramme.envoyer_le.desc())
        .limit(1)
    ).scalar_one_or_none()


def annuler_relances_manuelles(
    session: SessionSql, personne_id: uuid.UUID
) -> None:
    """Révocation du lien : le corps de la relance manuelle pas
    encore partie promet une URL qui ne s'ouvre plus, elle ne part pas.
    Même règle que les relances automatiques. Une ligne déjà `envoye` n'est jamais
    touchée."""
    for ligne in session.execute(
        sa.select(EmailProgramme).where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.type == TYPE_RELANCE_MANUELLE,
            EmailProgramme.statut == "en_attente",
        )
    ).scalars():
        ligne.statut = "annule"


def etat(
    session: SessionSql,
    personne: Personne,
    expediteur_id: uuid.UUID | None,
    maintenant: datetime | None = None,
) -> EtatRelance:
    """L'état de la proposition pour cette personne.

    Proposée quand TOUT est vrai : un lien de dépôt vivant existe et son
    jeton est relisible (sans URL, pas de mail), il a au moins
    `SEUIL_JOURS` jours métier, aucune pièce n'est arrivée depuis sa
    naissance, la personne a un email, le portail attend encore une pièce
    (on ne relance jamais ce que le portail ne montre pas, comme la
    relance automatique), le prospect n'est pas sorti du pipe, et aucune relance
    manuelle n'a déjà été posée pour ce lien.

    `expediteur_id` : le CGP qui verra l'aperçu et l'enverra. Le mail est
    rendu à sa signature, comme tous ceux de la file."""
    lien = lien_depot.lien_vivant(session, personne.id)
    if lien is None:
        return EtatRelance(proposee=False)
    jeton = lien_depot.jeton_clair(lien)
    if jeton is None:
        return EtatRelance(proposee=False)
    # Deux jours MÉTIER comparés, jamais deux instants : `aujourdhui_paris`
    # rend le jour Europe/Paris de l'instant qu'on lui donne, ici celui du
    # jour et celui de la naissance du lien. Un lien créé lundi 23h se
    # propose donc jeudi, pas vendredi 23h.
    jours = (
        aujourdhui_paris(maintenant) - aujourdhui_paris(lien.cree_le)
    ).days
    if jours < SEUIL_JOURS:
        return EtatRelance(proposee=False)
    if not personne.email:
        return EtatRelance(proposee=False)
    if _piece_depuis(session, personne.id, lien.cree_le):
        return EtatRelance(proposee=False)
    if not relances_pieces.attendues_manquantes(session, personne.id):
        return EtatRelance(proposee=False)
    if _hors_pipe(session, personne):
        return EtatRelance(proposee=False)
    if _relance_manuelle_du_lien(session, personne.id, lien.cree_le):
        return EtatRelance(proposee=False)
    sujet, corps = relances_pieces.rendre_relance(
        session, personne, lien_depot.url_publique(jeton), expediteur_id
    )
    return EtatRelance(
        proposee=True,
        jours=jours,
        lien_cree_le=lien.cree_le,
        destinataire=personne.email,
        sujet=sujet,
        corps=corps,
    )


def poser_relance(
    session: SessionSql, personne: Personne, expediteur_id: uuid.UUID
) -> EmailProgramme | None:
    """Le clic « Envoyer la relance » : pose le mail dans la file
    avec une échéance IMMÉDIATE, du type `relance_pieces_manuelle`.
    Rend la ligne posée, ou None si la relance n'est pas proposée.

    Idempotente : un second clic retrouve la ligne du même lien et la rend
    telle quelle, sans poser de doublon. Rien n'est envoyé ici : le
    déclencheur (`app/envoyer_emails.py`) prend la ligne échue au passage
    suivant et l'envoie depuis la boîte Google du CGP, comme toute la file.

    Effet de bord assumé : la relance
    AUTOMATIQUE J+7 encore en attente est annulée. Le client ne reçoit pas
    deux fois le même mail à 48 heures d'écart. Une J+7 déjà partie n'est
    jamais touchée : l'envoi manuel part quand même, c'est
    le choix du CGP.

    Poser la ligne est un usage du lien : l'échéance
    est prolongée de 30 jours au moment où elle est posée, jamais dans
    `etat()` (le simple aperçu ne doit pas prolonger)."""
    lien = lien_depot.lien_vivant(session, personne.id)
    if lien is not None:
        deja = _relance_manuelle_du_lien(session, personne.id, lien.cree_le)
        if deja is not None:
            return deja
    etat_courant = etat(session, personne, expediteur_id)
    if not etat_courant.proposee:
        return None
    ligne = EmailProgramme(
        personne_id=personne.id,
        rendez_vous_id=None,
        type=TYPE_RELANCE_MANUELLE,
        destinataire=etat_courant.destinataire,
        sujet=etat_courant.sujet,
        corps=etat_courant.corps,
        envoyer_le=datetime.now(timezone.utc),
        expediteur_id=expediteur_id,
    )
    session.add(ligne)
    # `lien` fait foi : `etat_courant.proposee` est True, donc `etat()` a
    # trouvé ce même lien vivant (aucune écriture entre les deux lectures).
    lien_depot.prolonger(lien)
    # La J+7 en attente n'a plus lieu d'être : le CGP vient d'envoyer le
    # même mail. `annuler_relances` ne touche que les lignes `en_attente`.
    relances_pieces.annuler_relances(session, personne.id)
    session.flush()
    return ligne
