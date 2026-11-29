"""Relance APRÈS un rendez-vous, PROPOSÉE au CGP.

**Le trou que ce module bouche.** Les mails de la file sont tous en AMONT
d'un rendez-vous - confirmation, rappel de la veille, pièces avant la
signature - ou hors pipe. Rien ne suivrait sinon le prospect vu en R1 et
resté muet : son rendez-vous passe `honore`, aucune suite n'est planifiée,
et il sort du champ de vision de l'outil sans qu'aucun écran ne le signale.
C'est le moment du parcours où le prospect coûte le plus cher (le
rendez-vous a été tenu) et où plus rien ne le rattrape.

**PROPOSÉE, jamais automatique.** Un mail
d'après-rendez-vous parle d'un échange que le conseiller seul a vécu : le
laisser partir sans relecture ferait écrire à la machine « je reviens vers
vous » sur un dossier qu'elle ne connaît pas. Le geste est donc celui de
la relance de pièces proposée : l'encart s'affiche sur la fiche, le CGP
lit l'aperçu et envoie d'un clic. Ce module ne programme RIEN de lui-même.

Proposée quand TOUT est vrai :

- une opportunité `en_cours` (un prospect perdu, en pause ou signé ne se
  relance pas ; même doctrine que `relance_proposee._hors_pipe`) ;
- son dernier rendez-vous est `honore` et date d'au moins `SEUIL_JOURS`
  jours métier Europe/Paris ;
- AUCUN rendez-vous à venir n'est planifié depuis : un prospect qui a déjà
  son prochain rendez-vous au calendrier n'est pas en suspens, il est suivi ;
- la personne a un email ;
- aucune relance de ce type n'a déjà été posée pour CE rendez-vous.

Le dernier point attache la proposition AU RENDEZ-VOUS (`rendez_vous_id` sur
la ligne posée), là où la relance de pièces l'attache au lien de dépôt. Conséquence
voulue : deux clics ne font qu'un mail, un CGP qui rouvre la fiche trois jours
plus tard ne se voit pas reproposer ce qu'il a déjà envoyé, et le rendez-vous
SUIVANT rouvre une proposition neuve.

**Le corps ne raconte rien du dossier** : un
e-mail peut être lu par-dessus une épaule ou retrouvé dans une boîte partagée.
Il dit qu'on revient vers le client après l'échange et propose d'en reparler.
Le conseiller qui veut écrire autre chose a le bloc de mail manuel,
qui n'est pas ce module.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import Opportunite, Personne
from app.models.emails import EmailProgramme
from app.models.organisation import Utilisateur
from app.services import cadence_relance, templates_mails
from app.services.horloge import aujourdhui_paris
from app.services.mails_rdv import bonjour_prenom, nom_complet

# Trois jours PLEINS en jour métier Europe/Paris, comme la relance de pièces : un
# rendez-vous tenu lundi se relance jeudi, quelle que soit l'heure. Assez
# court pour que la relance arrive tant que l'échange est frais, assez long
# pour laisser au client le temps de revenir de lui-même.
SEUIL_JOURS = cadence_relance.SEUIL_PROPOSITION_JOURS

TYPE_RELANCE_APRES_RDV = "relance_apres_rdv"

# Le sujet suit la convention des mails du parcours : « Prénom NOM
# client et Prénom NOM CGP - objet ». Sans CGP connu, la partie qui le nomme
# tombe plutôt que de laisser un « et  - » bancal.
OBJET = "Suite à notre rendez-vous"

CORPS = (
    "{bonjour_prenom}\n\n"
    "Je reviens vers vous à la suite de notre dernier rendez-vous.\n\n"
    "Avez-vous eu l'occasion d'avancer sur les points que nous avons "
    "évoqués ? Je reste à votre disposition pour en reparler et convenir "
    "d'un prochain échange.\n\n"
    "Bien cordialement,\n\n"
    "{signature}"
)


@dataclass(frozen=True)
class EtatRelanceApresRdv:
    """Ce que la fiche a besoin de savoir. Tout est nul hors proposition :
    un encart qui ne s'affiche pas n'a pas d'aperçu à porter."""

    proposee: bool
    jours: int | None = None
    rendez_vous_id: uuid.UUID | None = None
    rendez_vous_le: "datetime | None" = None
    destinataire: str | None = None
    sujet: str | None = None
    corps: str | None = None


def _opportunite_en_cours(
    session: SessionSql, personne_id: uuid.UUID
) -> Opportunite | None:
    return session.execute(
        sa.select(Opportunite).where(
            Opportunite.personne_id == personne_id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()


def _dernier_honore(
    session: SessionSql, opportunite_id: uuid.UUID
) -> RendezVous | None:
    """Le rendez-vous honoré le plus récent, par sa date de réalisation.

    `date_realisee` et non `date_prevue` : un rendez-vous reporté trois fois
    se relance depuis le jour où il a EU LIEU. Elle est posée en même temps
    que le statut (`routers/prospects.py`), elle ne peut pas manquer sur une
    ligne honorée ; le repli sur `date_prevue` couvre les lignes d'avant
    cette règle."""
    return session.execute(
        sa.select(RendezVous)
        .where(
            RendezVous.opportunite_id == opportunite_id,
            RendezVous.statut == "honore",
        )
        .order_by(
            sa.func.coalesce(RendezVous.date_realisee, RendezVous.date_prevue).desc(),
            RendezVous.created_at.desc(),
        )
        .limit(1)
    ).scalar_one_or_none()


def _rendez_vous_a_venir(session: SessionSql, opportunite_id: uuid.UUID) -> bool:
    """Un rendez-vous encore planifié ? Alors le prospect est suivi, et il
    n'y a rien à relancer. La date ne compte pas : une ligne `planifie`
    veut dire que le conseiller a repris la main."""
    return (
        session.execute(
            sa.select(RendezVous.id)
            .where(
                RendezVous.opportunite_id == opportunite_id,
                RendezVous.statut == "planifie",
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _relance_du_rendez_vous(
    session: SessionSql, rendez_vous_id: uuid.UUID
) -> EmailProgramme | None:
    """La relance déjà posée pour ce rendez-vous, ou None.

    Une ligne `annule` ne compte pas : la sortie de pipe qui l'a éteinte rend
    de toute façon la proposition impossible, et une réactivation a le droit
    de reproposer. Même règle que la relance de pièces."""
    return session.execute(
        sa.select(EmailProgramme)
        .where(
            EmailProgramme.rendez_vous_id == rendez_vous_id,
            EmailProgramme.type == TYPE_RELANCE_APRES_RDV,
            EmailProgramme.statut != "annule",
        )
        .limit(1)
    ).scalar_one_or_none()


def rendre(
    session: SessionSql, personne: Personne, expediteur_id: uuid.UUID | None
) -> tuple[str, str]:
    """(sujet, corps) de la relance, à la signature du CGP expéditeur.

    Passe par `templates_mails.signature_resolue`, chemin unique : un CGP qui
    a écrit sa signature libre dans les Réglages la voit ici comme sur ses
    confirmations."""
    expediteur = session.get(Utilisateur, expediteur_id) if expediteur_id else None
    signature = templates_mails.signature_resolue(session, expediteur).texte
    client = nom_complet(personne.prenom, personne.nom)
    conseiller = (
        nom_complet(expediteur.prenom, expediteur.nom) if expediteur else ""
    )
    sujet = f"{client} et {conseiller} - {OBJET}" if conseiller else f"{client} - {OBJET}"
    corps = CORPS.replace(
        "{bonjour_prenom}", bonjour_prenom(personne.prenom)
    ).replace("{signature}", signature)
    return sujet, corps


def etat(
    session: SessionSql,
    personne: Personne,
    expediteur_id: uuid.UUID | None,
    maintenant: datetime | None = None,
) -> EtatRelanceApresRdv:
    """L'état de la proposition pour cette personne.

    `expediteur_id` : le CGP qui verra l'aperçu et l'enverra. Le mail est
    rendu à sa signature, comme tous ceux de la file."""
    if personne.archive or not personne.email:
        return EtatRelanceApresRdv(proposee=False)
    opportunite = _opportunite_en_cours(session, personne.id)
    if opportunite is None:
        return EtatRelanceApresRdv(proposee=False)
    if _rendez_vous_a_venir(session, opportunite.id):
        return EtatRelanceApresRdv(proposee=False)
    dernier = _dernier_honore(session, opportunite.id)
    if dernier is None:
        return EtatRelanceApresRdv(proposee=False)
    tenu_le = dernier.date_realisee or dernier.date_prevue
    # Deux jours MÉTIER comparés, jamais deux instants (même règle que la
    # relance de pièces) : `date_realisee` est déjà un jour, `aujourdhui_paris` rend
    # celui de maintenant dans le fuseau du conseiller.
    jours = (aujourdhui_paris(maintenant) - tenu_le).days
    if jours < SEUIL_JOURS:
        return EtatRelanceApresRdv(proposee=False)
    if _relance_du_rendez_vous(session, dernier.id) is not None:
        return EtatRelanceApresRdv(proposee=False)
    sujet, corps = rendre(session, personne, expediteur_id)
    return EtatRelanceApresRdv(
        proposee=True,
        jours=jours,
        rendez_vous_id=dernier.id,
        rendez_vous_le=tenu_le,
        destinataire=personne.email,
        sujet=sujet,
        corps=corps,
    )


def poser_relance(
    session: SessionSql, personne: Personne, expediteur_id: uuid.UUID
) -> EmailProgramme | None:
    """Le clic « Envoyer la relance » : pose le mail dans la file
    avec une échéance IMMÉDIATE. Rend la ligne posée, ou None si la
    relance n'est pas proposée.

    Idempotente : un second clic retrouve la ligne du même rendez-vous et la
    rend telle quelle, sans poser de doublon. Rien n'est envoyé ici : le
    déclencheur (`app/envoyer_emails.py`) prend la ligne échue au passage
    suivant et l'envoie depuis la boîte Google du CGP, comme toute la file."""
    etat_courant = etat(session, personne, expediteur_id)
    if not etat_courant.proposee:
        # Le second clic tombe ici : `etat` refuse dès qu'une ligne existe.
        # On la rend plutôt qu'un None qui ferait croire à un échec.
        opportunite = _opportunite_en_cours(session, personne.id)
        if opportunite is None:
            return None
        dernier = _dernier_honore(session, opportunite.id)
        return _relance_du_rendez_vous(session, dernier.id) if dernier else None
    ligne = EmailProgramme(
        personne_id=personne.id,
        rendez_vous_id=etat_courant.rendez_vous_id,
        type=TYPE_RELANCE_APRES_RDV,
        destinataire=etat_courant.destinataire,
        sujet=etat_courant.sujet,
        corps=etat_courant.corps,
        envoyer_le=datetime.now(timezone.utc),
        expediteur_id=expediteur_id,
    )
    session.add(ligne)
    session.flush()
    return ligne
