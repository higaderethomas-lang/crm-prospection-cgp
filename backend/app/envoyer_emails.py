"""Déclencheur d'envoi des mails programmés.

`python -m app.envoyer_emails` : prend les lignes `en_attente` échues
(`envoyer_le <= maintenant`), tente l'envoi par l'adaptateur configuré
(`app/services/emails.py`) et marque `envoye` ce qui est parti.

L'envoi part DEPUIS la boîte Google du CGP inscrit sur la ligne
(`expediteur_id`, figé à la programmation). Sans expéditeur, sans boîte
connectée ou sans configuration Google sur l'installation, rien ne part et
la ligne reste en attente : le backlog partira au branchement.

Concurrent-safe et resumable :

- **Lot limité** : au plus `LIMITE_LOT` lignes par passage, un backlog se
  résorbe cron après cron au lieu de tenir une exécution sans borne.
- **Verrou `FOR UPDATE SKIP LOCKED`** ligne à ligne : deux déclencheurs
  concurrents (cron qui déborde sur le suivant, relance à la main) ne
  prennent jamais la même ligne, sans s'attendre.
- **Commit par mail entre les phases du déclencheur** : la ligne est
  réclamée (`envoye`) et commitée AVANT l'appel de l'envoyeur, puis remise
  `en_attente` et commitée si l'envoi n'est pas parti. Ça n'empêche pas
  l'adaptateur Gmail (`app/services/emails.py`, `EnvoyeurGmail.envoyer`) de
  rouvrir une transaction en lisant le compte avant ses appels réseau : ce
  point est assumé, avec sa limite et son upgrade, par le commentaire
  `raccourci:` posé sur cette lecture.
- Sémantique **au plus une fois** : le crash entre la réclamation et
  l'envoi laisse la ligne `envoye` sans mail parti (fenêtre de quelques
  millisecondes) ; l'inverse (envoyer sous verrou) enverrait le même mail
  deux fois au client à chaque crash, pire pour un mail de rendez-vous.
- **Resumable** : une panne au milieu du lot propage l'exception, ce qui
  est parti reste `envoye`, la ligne en cours revient `en_attente`, le
  passage suivant reprend le reste.

Tourne en production par cron (à poser au déploiement). Pas de
`exiger_base_locale` : ce n'est pas un seed, c'est le
chemin d'exploitation normal ; aujourd'hui aucun envoi réel n'est possible,
et au branchement Gmail ce sera précisément son travail.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql, aliased

from app.db import Session
from app.battements import noter_passage
from app.journalisation import configurer_journalisation_cron
from app.models.crm import Personne
from app.models.emails import CompteGoogle, EmailProgramme
from app.rafraichir_google import effacer_connexion_revoquee
from app.services import cadence_relance, emails_programmes, relances_pieces
from app.services import emails as service_emails
from app.services.adresses_du_cabinet import est_une_adresse_du_cabinet
from app.services.emails import EnvoyeurEmail, envoyeur_configure

# Dimensionné large : le volume réel est de quelques mails par avancée
# d'étape, le cron passe toutes les quelques minutes.
LIMITE_LOT = 200

# LISTE FERMÉE des types de `type_email_programme`, en deux
# classes. Garde : `tests/test_envoyer_emails.py` échoue si un type neuf de
# l'énum n'est rangé dans aucune, ou dans les deux.
#
# Jamais retenus : un geste du conseiller (il a cliqué, il attend que ça parte)
# ou un mail de rendez-vous, dont l'heure est le contenu. Ni plafond ni
# fenêtre d'envoi : on ne bloque pas un geste humain, le fournisseur dira
# lui-même s'il refuse.
TYPES_JAMAIS_RETENUS = frozenset({
    "confirmation_rdv", "rappel_veille", "mail_manuel", "relance_signature",
    "relance_pieces_manuelle", "relance_apres_rdv",
})
# Automatiques : posés par la machine. Ils ne partent qu'entre 8h et 20h à
# Paris, et sous le plafond de leur expéditeur ; retenus, ils restent
# `en_attente` et partent au passage suivant.
TYPES_AUTOMATIQUES = frozenset({"relance_pieces", "alerte_conformite_cabinet"})

# Le plafond d'envoi par expéditeur, compté sur les lignes `envoye` de sa boîte
# en fenêtre GLISSANTE. Google Workspace refuse au-delà de 2 000 messages par
# jour et par utilisateur : au refus, la boîte se lit en panne et le reste du
# jour part en échecs (d'autres fournisseurs plafonnent plus bas, 1 200 par
# jour chez IONOS par exemple).
# raccourci: plafonds fixes pour toutes les boîtes, sous le quota Google ;
# upgrade = plafond par fournisseur le jour où une boîte n'est pas Google.
# raccourci: les deux comptes glissants n'ont pas d'index dédié
# (expediteur_id, statut, envoye_le) ; sans effet à quelques milliers de
# lignes, upgrade = cet index (migration) si la réclamation ralentit.
PLAFOND_ENVOIS_HEURE = 100
PLAFOND_ENVOIS_JOUR = 1500

logger = logging.getLogger(__name__)


def _sans_objet(session: SessionSql, ligne: EmailProgramme) -> bool:
    """Filet du dernier moment : une relance de pièces
    ne part JAMAIS sur un dossier complet. Pour relance_pieces et
    relance_pieces_manuelle (la relance proposée au CGP, envoyée d'un clic :
    le dossier peut se compléter entre le clic et le passage du cron),
    « complet » = plus rien d'attendu par le portail : annulée
    silencieusement. Les événements de complétion annulent déjà (dépôt public, typage CGP,
    révocation, sortie du pipe) ; cette re-vérification à l'envoi couvre le
    dépôt arrivé entre la programmation et l'échéance. Seule exception à
    « le déclencheur n'a aucune logique métier » : elle SUPPRIME un envoi,
    elle n'en compose jamais."""
    # Une fiche archivée par la suppression : ses mails en attente
    # ont été annulés au geste ; celui posé après (signature reçue, cron)
    # ne part pas davantage.
    if ligne.personne_id is not None and session.execute(
        sa.select(Personne.archivee_le).where(Personne.id == ligne.personne_id)
    ).scalar_one_or_none() is not None:
        return True
    return ligne.type in TYPES_DU_FILET and not relances_pieces.attendues_manquantes(
        session, ligne.personne_id
    )


# Les types destinés au CLIENT : tous, sauf l'alerte de conformité du cabinet,
# qui s'adresse à ses utilisateurs. Un type neuf est présumé destiné au client.
TYPES_VERS_LE_CLIENT = (TYPES_JAMAIS_RETENUS | TYPES_AUTOMATIQUES) - {"alerte_conformite_cabinet"}


def _vers_une_adresse_du_cabinet(session: SessionSql, ligne: EmailProgramme) -> bool:
    """UN MAIL DU CLIENT NE PART JAMAIS VERS LE CABINET (une adresse du
    cabinet saisie sur une fiche d'essai attirerait les mails des clients).
    Les
    écritures de `personne.email` refusent déjà ces adresses
    (`adresses_du_cabinet`) ; ce filet couvre le stock d'avant et les canaux
    qui ne passent pas par elles (import, enrichissement). Le cabinet est
    celui de la personne visée. Comme `_sans_objet`, il SUPPRIME un envoi,
    il n'en compose jamais : la ligne passe `annule`, sans nouveau statut."""
    if ligne.type not in TYPES_VERS_LE_CLIENT or ligne.personne_id is None:
        return False
    personne = session.get(Personne, ligne.personne_id)
    return personne is not None and est_une_adresse_du_cabinet(
        session, personne.cabinet_id, ligne.destinataire
    )


TYPES_DU_FILET = ("relance_pieces", "relance_pieces_manuelle")


def _envoi_actif():
    """Garde de l'interrupteur d'envoi, en SQL : la ligne n'est envoyable que
    si son expéditeur a activé ses envois ET si l'échéance suit l'activation.
    Deux cas l'écartent sans la consommer, elle reste `en_attente` et
    visible :
      - le CGP n'a pas activé ses envois (expéditeur absent compris) ;
      - l'échéance précède l'activation, donc le mail appartient à
        l'avant-branchement : le CGP le triera à la main plus tard, il ne
        part pas dans la rafale de l'activation.

    Posée dans la requête de réclamation et non après elle : écartée en
    Python, chaque ligne de cet arriéré consommerait une place du lot, servie
    en premier par le tri sur `envoyer_le`. Au-delà de `LIMITE_LOT` lignes
    figées, plus aucun mail d'un CGP actif ne partirait, à aucun passage.

    Le jeton fait partie de la garde : `rafraichir_google` l'efface sur
    `invalid_grant` sans toucher `envois_actifs_depuis`, et une boîte
    révoquée bloquait les autres par la même porte (l'envoyeur rend la ligne
    à chaque passage)."""
    return sa.exists().where(
        CompteGoogle.utilisateur_id == EmailProgramme.expediteur_id,
        CompteGoogle.refresh_token.is_not(None),
        CompteGoogle.envois_actifs_depuis.is_not(None),
        EmailProgramme.envoyer_le >= CompteGoogle.envois_actifs_depuis,
    )


def _non_retenu(maintenant: datetime):
    """La ligne n'est pas retenue : type jamais retenu, ou type
    automatique dans la fenêtre d'envoi (`cadence_relance.fenetre_envoi_ouverte`)
    ET sous le plafond de son expéditeur. Retenue, elle reste `en_attente`,
    aucun statut ne change : elle part au premier passage qui la permet.

    En SQL, dans la requête de réclamation, pour la même raison que
    `_envoi_actif` : écartée en Python, une ligne retenue consommerait une
    place du lot. Le compte est relu à chaque réclamation, donc juste au mail
    près dans la passe même."""
    envoyes = aliased(EmailProgramme)

    def envoyes_depuis(depuis: datetime):
        return (
            sa.select(sa.func.count())
            .select_from(envoyes)
            .where(
                envoyes.expediteur_id == EmailProgramme.expediteur_id,
                envoyes.statut == "envoye",
                envoyes.envoye_le >= depuis,
            )
            .correlate(EmailProgramme)
            .scalar_subquery()
        )

    automatique_permis = (
        sa.and_(
            envoyes_depuis(maintenant - timedelta(hours=1)) < PLAFOND_ENVOIS_HEURE,
            envoyes_depuis(maintenant - timedelta(days=1)) < PLAFOND_ENVOIS_JOUR,
        )
        if cadence_relance.fenetre_envoi_ouverte(maintenant)
        else sa.false()
    )
    return sa.or_(EmailProgramme.type.in_(TYPES_JAMAIS_RETENUS), automatique_permis)


def envoyer_emails_dus(
    session: SessionSql,
    envoyeur: EnvoyeurEmail,
    limite: int = LIMITE_LOT,
    maintenant: datetime | None = None,
) -> dict[str, int]:
    """Tente l'envoi des lignes en attente échues, au plus `limite` par
    passage, une tentative par ligne. Commite elle-même, mail par mail (les
    tests roulent en savepoint, rien ne persiste). Renvoie le bilan
    (`echus`, `envoyes`, `laisses`, `annules`, `non_actifs`, `retenus`) :
    `non_actifs` compte TOUTES les lignes échues écartées par la garde
    d'activation (CGP non activé, boîte révoquée, arriéré antérieur
    à l'activation, expéditeur absent), `retenus` celles d'une boîte active
    que la passe n'a pas tentées (fenêtre d'envoi, plafond, boîte coupée),
    `laisses` ce qui reste en attente parmi les lignes vues par le passage,
    ces deux familles comprises. Les lignes envoyables au-delà de `limite`
    n'y figurent pas : elles attendent le passage suivant.

    Boîte coupée : au premier échec qui vaut pour toute la
    boîte (`MOTIFS_QUI_COUPENT` : révoquée, au quota, injoignable), les
    autres lignes de cet expéditeur ne sont plus réclamées de la passe ; une
    boîte révoquée perd aussitôt son jeton, comme au passage de
    `rafraichir_google`. Un échec se journalise une fois par expéditeur et
    par passe."""
    maintenant = maintenant or datetime.now(timezone.utc)
    tentees: set[uuid.UUID] = set()
    expediteurs_coupes: set[uuid.UUID] = set()
    journalises: set[uuid.UUID | None] = set()
    envoyes = 0
    annules = 0
    while len(tentees) < limite:
        # Réclamation : une ligne échue ET envoyable, la plus ancienne
        # d'abord (un backlog part dans l'ordre), verrouillée en SKIP LOCKED
        # puis marquée `envoye` et commitée avant tout appel réseau
        # (doctrine du module).
        ligne = session.execute(
            sa.select(EmailProgramme)
            .where(
                EmailProgramme.statut == "en_attente",
                EmailProgramme.envoyer_le <= maintenant,
                EmailProgramme.id.not_in(tentees),
                EmailProgramme.expediteur_id.not_in(expediteurs_coupes),
                _envoi_actif(),
                _non_retenu(maintenant),
            )
            .order_by(EmailProgramme.envoyer_le)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        if ligne is None:
            break
        if _sans_objet(session, ligne):
            tentees.add(ligne.id)
            annules += 1
            ligne.statut = "annule"
            session.commit()
            continue
        if _vers_une_adresse_du_cabinet(session, ligne):
            tentees.add(ligne.id)
            annules += 1
            ligne.statut = "annule"
            # L'identifiant et le type, jamais l'adresse ni le contenu.
            logger.warning(
                "email_vers_adresse_du_cabinet",
                extra={"evenement": {
                    "type": "email_vers_adresse_du_cabinet",
                    "email_programme_id": str(ligne.id),
                    "type_email": ligne.type,
                    "motif": "destinataire_adresse_du_cabinet",
                }},
            )
            session.commit()
            continue
        # Champs capturés avant le commit : il expire l'objet ORM, chaque
        # relecture repartirait en SELECT.
        ligne_id = ligne.id
        destinataire, sujet, corps = ligne.destinataire, ligne.sujet, ligne.corps
        expediteur_id = ligne.expediteur_id
        tentees.add(ligne_id)
        # Le .ics de la confirmation de rendez-vous, composé
        # avant le commit de réclamation : sa SEQUENCE se pose sur la ligne
        # avec le statut, et dit ensuite au report qu'un .ics est parti.
        pieces_jointes, sequence_ics = emails_programmes.invitation_jointe(
            session, ligne, datetime.now(timezone.utc)
        )
        if sequence_ics is not None:
            ligne.ics_sequence = sequence_ics
        ligne.statut = "envoye"
        # Datée à la RÉCLAMATION, pas au retour de l'envoyeur : la ligne est
        # commitée avant l'appel réseau (doctrine du module) et la sémantique
        # « au plus une fois » fait que ce commit vaut envoi. Le journal
        # lit cette date, pas l'échéance : un backlog part longtemps
        # après `envoyer_le`.
        ligne.envoye_le = datetime.now(timezone.utc)
        session.commit()

        motif = service_emails.REFUS
        try:
            motif = service_emails.remettre(
                envoyeur, expediteur_id, destinataire, sujet, corps, pieces_jointes
            )
        finally:
            if motif != service_emails.PARTI:
                # Pas parti (refus de l'adaptateur ou exception) : la ligne
                # redevient en attente pour le prochain passage, et rend la
                # date d'envoi qu'elle avait prise à la réclamation.
                session.execute(
                    sa.update(EmailProgramme)
                    .where(EmailProgramme.id == ligne_id)
                    .values(statut="en_attente", envoye_le=None)
                )
                session.commit()
        if motif == service_emails.PARTI:
            envoyes += 1
            continue
        # Une fois par expéditeur et par passe ; le motif qui coupe la boîte
        # se dit toujours, même après un refus (il n'arrive qu'une fois).
        if (
            expediteur_id not in journalises
            or motif in service_emails.MOTIFS_QUI_COUPENT
        ):
            journalises.add(expediteur_id)
            service_emails.journaliser_echec(expediteur_id, motif)
        if motif in service_emails.MOTIFS_QUI_COUPENT:
            expediteurs_coupes.add(expediteur_id)
        if motif == service_emails.REVOQUE:
            compte = session.get(CompteGoogle, expediteur_id)
            if compte is not None:
                effacer_connexion_revoquee(compte)
                session.commit()

    # Passage séparé, borné au même `limite` : le filet ne dépend pas de
    # l'activation (la pertinence du contenu se juge avant tout envoi), il
    # purge donc aussi l'arriéré des CGP non actifs. Seuls les types qu'il
    # vise sont lus. raccourci: le passage relit chaque fois les `limite`
    # plus anciennes relances non actives ; au-delà, les suivantes ne sont
    # purgées que par les événements de complétion (dépôt, typage, sortie du
    # pipe). Sans conséquence d'envoi : une ligne non active ne part jamais
    # par ce cron. Upgrade si l'arriéré dépasse le lot : curseur sur `id`.
    # Commit ligne par ligne : le verrou de chaque ligne ne dure que son
    # contrôle, et une ligne dont le contrôle lève ne prive pas les autres
    # (ni le bilan) de leur passage. Les lignes RETENUES (fenêtre, plafond)
    # y passent aussi : une relance devenue sans objet pendant la
    # nuit est annulée sans attendre 8h.
    annules_hors_lot = 0
    lignes_du_filet = list(
        session.execute(
            sa.select(EmailProgramme)
            .where(
                EmailProgramme.statut == "en_attente",
                EmailProgramme.envoyer_le <= maintenant,
                EmailProgramme.type.in_(TYPES_DU_FILET),
                ~sa.and_(_envoi_actif(), _non_retenu(maintenant)),
            )
            .order_by(EmailProgramme.envoyer_le)
            .limit(limite)
            .with_for_update(skip_locked=True)
        ).scalars()
    )
    for ligne in lignes_du_filet:
        ligne_id = ligne.id
        try:
            annulee = _sans_objet(session, ligne)
            if annulee:
                ligne.statut = "annule"
            session.commit()
            annules_hors_lot += annulee
        except Exception:
            logger.exception("Filet des relances : contrôle de %s impossible", ligne_id)
            session.rollback()

    # Ce qui reste écarté, compté sans être réclamé : le bilan le dit à
    # chaque passage, l'arriéré n'est jamais muet.
    non_actifs = session.execute(
        sa.select(sa.func.count())
        .select_from(EmailProgramme)
        .where(
            EmailProgramme.statut == "en_attente",
            EmailProgramme.envoyer_le <= maintenant,
            # Une ligne tentée puis rendue inactive par la passe (boîte
            # révoquée) est déjà comptée dans `tentees`.
            EmailProgramme.id.not_in(tentees),
            ~_envoi_actif(),
        )
    ).scalar_one()
    retenus = session.execute(
        sa.select(sa.func.count())
        .select_from(EmailProgramme)
        .where(
            EmailProgramme.statut == "en_attente",
            EmailProgramme.envoyer_le <= maintenant,
            EmailProgramme.id.not_in(tentees),
            _envoi_actif(),
            sa.or_(
                ~_non_retenu(maintenant),
                EmailProgramme.expediteur_id.in_(expediteurs_coupes),
            ),
        )
    ).scalar_one()
    return {
        "echus": len(tentees) + annules_hors_lot + non_actifs + retenus,
        "envoyes": envoyes,
        "annules": annules + annules_hors_lot,
        "non_actifs": non_actifs,
        "retenus": retenus,
        "laisses": len(tentees) - envoyes - annules + non_actifs + retenus,
    }


#: Un retard ne dit « cron mort ou Gmail en panne » qu'à partir de deux
#: destinataires distincts : un seul est le plus souvent une adresse refusée.
DESTINATAIRES_EN_RETARD_MIN = 2


def lignes_en_retard(session: SessionSql, maintenant: datetime, retard: timedelta) -> int:
    """Les lignes qu'un passage aurait dû envoyer depuis plus de `retard` :
    échues avant `maintenant - retard`, d'une boîte active, et non retenues
    (fenêtre d'envoi ouverte maintenant ET au début du retard, plafond non
    atteint). Une ligne retenue la nuit n'est pas en retard à 8h01. Lu par
    `controle_configuration.anomalies_exploitation` : cron mort
    ou Gmail en panne générale, rien d'autre ne le dit.

    Rend 0 dès qu'un mail est parti pendant le retard (le cron tourne et
    Gmail répond), et tant que le retard ne touche pas au moins
    `DESTINATAIRES_EN_RETARD_MIN` destinataires distincts. Un message refusé
    pour de bon (adresse invalide, 400) reste en attente et retenté à chaque
    passe : seul, la nuit ou le week-end où rien d'autre ne part, il
    tiendrait la supervision en échec à chaque creux et masquerait une
    vraie panne. raccourci: un refus ne laisse aucune trace sur
    sa ligne (elle revient `en_attente`, `envoye_le` nul), on ne peut donc pas
    l'écarter lui-même ; deux refus définitifs vers deux destinataires
    pendant un creux lèvent encore l'anomalie. Upgrade = une colonne de
    dernière tentative et son motif (migration)."""
    depuis = maintenant - retard
    un_envoi_recent = session.execute(
        sa.select(EmailProgramme.id)
        .where(EmailProgramme.statut == "envoye", EmailProgramme.envoye_le >= depuis)
        .limit(1)
    ).scalar_one_or_none()
    if un_envoi_recent is not None:
        return 0
    condition = sa.and_(
        EmailProgramme.statut == "en_attente",
        EmailProgramme.envoyer_le < depuis,
        _envoi_actif(),
        _non_retenu(maintenant),
    )
    if not cadence_relance.fenetre_envoi_ouverte(depuis):
        condition = sa.and_(condition, EmailProgramme.type.in_(TYPES_JAMAIS_RETENUS))
    lignes, destinataires = session.execute(
        sa.select(
            sa.func.count(), sa.func.count(sa.distinct(EmailProgramme.destinataire))
        )
        .select_from(EmailProgramme)
        .where(condition)
    ).one()
    return lignes if destinataires >= DESTINATAIRES_EN_RETARD_MIN else 0


def principal() -> None:
    configurer_journalisation_cron()
    with Session() as session:
        bilan = envoyer_emails_dus(session, envoyeur_configure(session))
    # Pas de mention « non branché » ici : le jour où un vrai adaptateur
    # échoue, elle deviendrait mensongère.
    print(
        f"emails programmés : {bilan['echus']} échus, {bilan['envoyes']} "
        f"envoyés, {bilan['laisses']} laissés en attente "
        f"({bilan['non_actifs']} non actifs, {bilan['retenus']} retenus)"
    )
    noter_passage("envoyer_emails")


if __name__ == "__main__":
    principal()
