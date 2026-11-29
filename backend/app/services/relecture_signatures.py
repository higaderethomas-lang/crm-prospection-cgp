"""Ce que le rappel Yousign et la relecture de secours partagent, et la
relecture elle-même (`python -m app.relire_signatures`, toutes les 10 min).

**Le rappel porte le temps réel, la relecture rattrape ce qu'il a perdu.**
Sans elle, un rappel perdu (webhook injoignable, retentatives épuisées)
laisserait une demande signée chez Yousign « en attente » chez nous, sans
PDF signé.
Elle conclut par la MÊME fonction que le rappel
(`cycle_signature.conclure_demande`) : le rappel qui arrive après elle ne
trouve plus rien à conclure.

**Une panne de Yousign n'est jamais un compte à reconnecter.** Au premier
429, 5xx ou échec réseau sur un compte, la passe s'arrête POUR CE COMPTE ;
le cron fait le recul (10 min). Sans cela, une maintenance de quelques
heures chez Yousign produirait des milliers de relectures refusées et de
sessions rouvertes.

Limite connue : pas de paliers de recul persistants (15, 30 puis 60 min par
exemple). Plafond : pendant une panne longue, une session ouverte par compte
toutes les 10 min, puis un seul appel refusé. Évolution possible : une
colonne `relecture_suspendue_jusqua` sur `compte_signature` (migration).

Limite connue : `EnveloppeSignature.updated_at` sert d'horodatage de dernière
relecture (« la moins récemment relue d'abord »), sans migration. Plafond :
une écriture métier sur l'enveloppe la repousse en fin de file, et une
demande refusée ou supprimée chez Yousign reste `envoyee` chez nous (c'est
au conseiller de trancher) : elle est relue à chaque tour de file.
Évolution possible : une colonne `relue_le`, et sortir de la file une
demande close chez Yousign dont la notification est posée.

Limite connue : seules les ENVELOPPES sont relues ; un document ancien envoyé
seul, référence sur le document, ne l'est pas (le rappel, lui, le
retrouve). Plafond : un rappel perdu sur un tel envoi se constate à la main.
Évolution possible : la même file sur
`DocumentGenere.reference_signature_externe`.

Non repris : un 429 ou un 5xx au téléchargement des PDF signés est avalé par
`telecharger_documents_signes` (contrat « ne lève jamais ») ; il n'arrête
donc pas le compte, l'appel suivant le fera.
"""

import logging
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.journalisation import journaliser_evenement
from app.models.compte_signature import CompteSignature
from app.models.notification import Notification
from app.models.crm import Personne
from app.models.organisation import Utilisateur, UtilisateurCabinet
from app.models.reglementaire import DocumentGenere, EnveloppeDocument, EnveloppeSignature
from app.services import compte_signature, cycle_signature, mentions_legales, stockage_documents
from app.services.horloge import aujourdhui_paris, date_paris
from app.services.personnes import nom_affichage_py
from app.services.signature_electronique import titre_du_document
from app.services.yousign_session import (
    ErreurSignature,
    PrestataireInjoignable,
    SessionExpiree,
    TropDeTentatives,
)

logger = logging.getLogger("crm.signature")

#: Les demandes relues au plus par compte et par passe, une requête chacune
#: chez Yousign. Même borne pour les PDF
#: signés à rapatrier.
LIMITE_PAR_COMPTE = 20
#: Un PDF signé manquant se rapatrie pendant 30 jours après la signature.
FENETRE_PDF_SIGNE = timedelta(days=30)
#: Une enveloppe signée ne se revérifie pas plus souvent (cf. la limite
#: de `_enveloppes_signees_recentes`).
RELECTURE_PDF_APRES = timedelta(hours=6)

TYPE_NOTIFICATION = "signature_yousign"
LIEN_CLIENT = "/prospect/{personne_id}/fiche"

# LA FIN D'UNE DEMANDE CHEZ YOUSIGN, par événement du rappel et par statut
# relu. Aucune ne change le statut du document : le refuser est une décision
# du conseiller. On le
# PRÉVIENT, c'est tout : ces événements n'allaient qu'au journal.
FIN_PAR_EVENEMENT = {
    "signer.declined": "refusee",
    "signature_request.declined": "refusee",
    "signature_request.expired": "expiree",
    "signature_request.canceled": "annulee",
}
FIN_PAR_STATUT = {
    "declined": "refusee",
    "rejected": "refusee",
    "expired": "expiree",
    "canceled": "annulee",
    "cancelled": "annulee",
    # Supprimée chez Yousign : personne ne la signera.
    "deleted": "annulee",
}
_TEXTES_FIN = {
    "refusee": ("Signature refusée", "refusée par un signataire"),
    "expiree": ("Signature expirée", "expirée"),
    "annulee": ("Signature annulée", "annulée ou supprimée"),
}
#: Les statuts où la demande attend encore une signature.
STATUTS_VIVANTS = frozenset({"ongoing", "approval"})


# --- partagé avec le rappel (routers/signature.py) ---------------------------


def cabinet_de_l_expediteur(session: SessionSql, utilisateur_id: uuid.UUID | None) -> uuid.UUID | None:
    """Le cabinet de CET utilisateur, résolu exactement comme à l'envoi
    (`mentions_legales.cabinet_de` sur l'expéditeur). `None` si
    l'utilisateur est absent ou n'est rattaché à aucun cabinet."""
    utilisateur = session.get(Utilisateur, utilisateur_id) if utilisateur_id else None
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    return cabinet.id if cabinet is not None else None


def appartient_au_cabinet(session: SessionSql, compte: CompteSignature, expediteur_id) -> bool:
    return cabinet_de_l_expediteur(session, expediteur_id) == compte.cabinet_id


def documents_de_la_demande(session: SessionSql, compte: CompteSignature, reference: str | None):
    """Les documents encore EN ATTENTE que la référence désigne, POUR LE
    CABINET DU COMPTE (le jeton du webhook désigne un compte, donc un
    cabinet ; un rappel dont l'enveloppe a été envoyée par un autre cabinet
    n'est pas de son ressort, même s'il porte sa référence).

    L'ENVELOPPE d'abord : c'est elle qui porte la
    référence depuis que N documents partent sur une demande. Un document
    seul en repli, pour les envois d'avant. `None` : référence inconnue, ou
    connue mais d'un autre cabinet ; liste vide : connue, du bon cabinet,
    mais plus rien n'attend.

    Limite connue : le cabinet de l'expéditeur se résout À LA VOLÉE à chaque
    rappel, rien n'est stocké sur l'enveloppe. Plafond : un expéditeur qui
    change de cabinet après l'envoi voit ses rappels ignorés. Évolution possible :
    `cabinet_id` posé sur l'enveloppe à l'envoi, lu ici sans résolution."""
    if not reference:
        return None
    enveloppe = session.execute(
        sa.select(EnveloppeSignature).where(
            EnveloppeSignature.reference_signature_externe == reference
        )
    ).scalar_one_or_none()
    if enveloppe is not None:
        if not appartient_au_cabinet(session, compte, enveloppe.envoyee_par):
            logger.warning(
                "Rappel Yousign refusé : la demande %s n'appartient pas au "
                "cabinet du compte %s.", reference, compte.id,
            )
            return None
        if enveloppe.statut != "envoyee":
            return []
        return [
            lien.document
            for lien in enveloppe.documents
            if lien.document.statut == "envoye_signature"
        ]
    document = session.execute(
        sa.select(DocumentGenere).where(
            DocumentGenere.reference_signature_externe == reference
        )
    ).scalar_one_or_none()
    if document is None:
        return None
    if not appartient_au_cabinet(session, compte, document.genere_par):
        logger.warning(
            "Rappel Yousign refusé : la demande %s n'appartient pas au "
            "cabinet du compte %s.", reference, compte.id,
        )
        return None
    return [document] if document.statut == "envoye_signature" else []


def documents_ordonnes(session: SessionSql, reference: str) -> list[uuid.UUID]:
    """TOUS les documents de la demande, dans l'ordre du dépôt chez le
    prestataire : l'ordre de l'enveloppe (`EnveloppeDocument.ordre`, celui
    dans lequel `envoyer` a déposé les PDF), le document seul en repli pour
    les envois d'avant. C'est ce qui réapparie les PDF signés rendus par
    `telecharger_documents_signes` sans stocker les identifiants du
    prestataire. Sans filtre de statut, exprès : un document de l'enveloppe
    déjà constaté à la main compte dans l'ordre du dépôt, même s'il n'est
    plus à conclure."""
    enveloppe = session.execute(
        sa.select(EnveloppeSignature).where(
            EnveloppeSignature.reference_signature_externe == reference
        )
    ).scalar_one_or_none()
    if enveloppe is not None:
        return [lien.document_genere_id for lien in enveloppe.documents]
    document = session.execute(
        sa.select(DocumentGenere.id).where(
            DocumentGenere.reference_signature_externe == reference
        )
    ).scalar_one_or_none()
    return [document] if document is not None else []


def archiver_pdfs_signes(
    session: SessionSql,
    compte: CompteSignature,
    reference: str,
    vises: list[uuid.UUID],
    service=None,
) -> bool:
    """Télécharge les PDF signés chez le prestataire et écrit en Storage
    (`{id}-signe.pdf`) ceux des documents `vises`. Rend vrai si tous les
    visés sont écrits.

    AU MIEUX, DE BOUT EN BOUT : appelée après le commit, elle ne peut plus
    rien défaire, et rien de ce qu'elle rate ne se perd - le prestataire
    garde les originaux, la version de finalisation reste servie, un
    échec se journalise (`pdf_signe_non_recupere`) et la relecture de
    secours le reprend. `service` : celui de l'appelant (la relecture garde
    une session par compte) ; sans lui, une session est ouverte et fermée
    ici (le rappel)."""
    try:
        if service is not None:
            contenus = service.telecharger_documents_signes(reference)
        else:
            propre = compte_signature.service_du_compte(session, compte)
            if propre is None:
                contenus = None
            else:
                try:
                    contenus = propre.telecharger_documents_signes(reference)
                finally:
                    compte_signature._fermer_session(propre)
        ordonnes = documents_ordonnes(session, reference)
        if not contenus or len(contenus) != len(ordonnes):
            # Rien reçu, ou un compte qui ne colle pas : apparier au rang
            # écrirait le PDF d'un document sous la clé d'un autre. On ne
            # remplace rien, on le dit.
            journaliser_evenement(
                "pdf_signe_non_recupere",
                reference=reference,
                documents=[str(identifiant) for identifiant in vises],
                recus=len(contenus or []),
                attendus=len(ordonnes),
            )
            return False
        cibles = set(vises)
        cabinet_id = compte.cabinet_id
        ecrits = []
        for document_id, contenu in zip(ordonnes, contenus):
            if document_id in cibles:
                stockage_documents.enregistrer_pdf_signe(document_id, contenu)
                ecrits.append((document_id, contenu))
    except Exception:
        # Storage en panne comprise : la conclusion est déjà commitée, ce
        # filet tient la promesse « le statut passe signe quoi qu'il arrive ».
        logger.exception("PDF signés de la demande %s non archivés en Storage.", reference)
        journaliser_evenement(
            "pdf_signe_non_recupere",
            reference=reference,
            documents=[str(identifiant) for identifiant in vises],
        )
        return False
    for document_id, contenu in ecrits:
        signaler_un_trou_signe(session, document_id, contenu, cabinet_id)
    return True


TYPE_NOTIFICATION_TROU = "version_signee_avec_un_trou"


def signaler_un_trou_signe(
    session: SessionSql,
    document_id: uuid.UUID,
    contenu: bytes,
    cabinet_id: uuid.UUID | None,
    destinataire: uuid.UUID | None = None,
) -> bool:
    """Lit le texte d'une VERSION SIGNÉE qui arrive (PDF rapatrié du
    prestataire, exemplaire déposé à la main) et prévient dans la cloche si
    elle porte un trou : « Version signée avec « None » : à refaire signer ».

    Un document signé peut porter « À compléter » ou un jeton de gabarit. Ce
    qui est signé ne se retouche pas : on le dit, on ne bloque rien. Une fois par
    document (`cle`), quel que soit le nombre de relectures. Destinataire :
    l'expéditeur de l'enveloppe, à défaut l'auteur du document. Commite ce
    qu'il pose ; ne lève jamais (la version signée est déjà archivée)."""
    try:
        from app.services.securite_fichiers import texte_pdf_borne
        from app.services.texte.trous import trou_du_document

        trou = trou_du_document(texte_pdf_borne(contenu))
        if trou is None:
            return False
        document = session.get(DocumentGenere, document_id)
        if document is None:
            return False
        if destinataire is None:
            destinataire = session.execute(
                sa.select(EnveloppeSignature.envoyee_par)
                .join(EnveloppeDocument, EnveloppeDocument.enveloppe_id == EnveloppeSignature.id)
                .where(EnveloppeDocument.document_genere_id == document_id)
                .order_by(EnveloppeSignature.created_at.desc())
                .limit(1)
            ).scalar_one_or_none() or document.genere_par
        if destinataire is None:
            return False
        mots = trou[0][:80]
        personne = session.get(Personne, document.personne_id)
        nom_client = nom_affichage_py(personne.prenom, personne.nom) if personne else ""
        titre_document = titre_du_document(document.type)
        pose = _poser_notification(
            session,
            destinataire=destinataire,
            cabinet_id=cabinet_id,
            type_notification=TYPE_NOTIFICATION_TROU,
            titre=f"Version signée avec « {mots} » : à refaire signer",
            corps=(
                f"{titre_document}{f' de {nom_client}' if nom_client else ''} : la "
                f"version signée porte « {mots} » dans son texte. « Régénérer » sur "
                "le document en refait une version à faire signer."
            ),
            lien=LIEN_CLIENT.format(personne_id=document.personne_id),
            cle=f"trou_signe:{document_id}",
        )
        if pose:
            journaliser_evenement(
                "version_signee_avec_un_trou", document_id=str(document_id), mots=mots
            )
        session.commit()
        return pose
    except Exception:
        session.rollback()
        logger.warning("Trou de la version signée %s non lu.", document_id, exc_info=True)
        return False


def _poser_notification(
    session: SessionSql,
    *,
    destinataire: uuid.UUID,
    cabinet_id: uuid.UUID | None,
    type_notification: str,
    titre: str,
    corps: str,
    lien: str,
    cle: str,
) -> bool:
    """Une notification de la cloche, une seule par destinataire et par `cle`.
    Ne commite pas ; rend vrai si elle est posée.

    Limite connue : le dédoublonnage est une lecture puis une écriture, sans
    contrainte unique. Plafond : deux écritures simultanées sur la même clé
    posent deux notifications. Évolution possible : index unique partiel sur
    `(utilisateur_id, cle)` pour ces types."""
    deja = session.execute(
        sa.select(Notification.id)
        .where(Notification.utilisateur_id == destinataire, Notification.cle == cle)
        .limit(1)
    ).scalar_one_or_none()
    if deja is not None:
        return False
    session.add(
        Notification(
            utilisateur_id=destinataire,
            cabinet_id=cabinet_id,
            type=type_notification,
            titre=titre,
            corps=corps,
            lien=lien,
            cle=cle,
        )
    )
    session.flush()
    return True


def notifier_fin(session: SessionSql, compte: CompteSignature, reference: str, fin: str) -> bool:
    """Prévient l'expéditeur, dans la cloche, qu'une demande est refusée,
    expirée ou annulée chez Yousign (`fin` : clé de `_TEXTES_FIN`). Lien vers
    la fiche du client. Une fois par référence et par fin, que l'information
    vienne du rappel ou de la relecture (`cle`). Aucun statut ne bouge. Ne
    commite pas ; rend vrai si une notification est posée.

    Limite connue : le dédoublonnage est une lecture puis une écriture, sans
    contrainte unique. Plafond : un rappel et la relecture simultanés sur la
    même demande posent deux notifications. Évolution possible : index unique partiel
    sur `(utilisateur_id, cle)` pour ce type."""
    enveloppe = session.execute(
        sa.select(EnveloppeSignature).where(
            EnveloppeSignature.reference_signature_externe == reference
        )
    ).scalar_one_or_none()
    if enveloppe is not None:
        destinataire, personne_id, nom_demande = (
            enveloppe.envoyee_par, enveloppe.personne_id, enveloppe.nom
        )
    else:
        document = session.execute(
            sa.select(DocumentGenere).where(
                DocumentGenere.reference_signature_externe == reference
            )
        ).scalar_one_or_none()
        if document is None:
            return False
        destinataire, personne_id, nom_demande = (
            document.genere_par, document.personne_id, "de signature"
        )
    if destinataire is None:
        return False
    personne = session.get(Personne, personne_id)
    nom_client = nom_affichage_py(personne.prenom, personne.nom) if personne else ""
    titre, etat = _TEXTES_FIN[fin]
    return _poser_notification(
        session,
        destinataire=destinataire,
        cabinet_id=compte.cabinet_id,
        type_notification=TYPE_NOTIFICATION,
        titre=f"{titre} : {nom_client}" if nom_client else titre,
        corps=(
            f"La demande « {nom_demande} » a été {etat} chez Youtrust (Yousign). "
            "Les documents restent en attente de signature ici : renvoyez-les "
            "à l'édition ou annulez l'enveloppe."
        ),
        lien=LIEN_CLIENT.format(personne_id=personne_id),
        cle=f"signature:{reference}:{fin}",
    )


def constater_par_adresse(
    session: SessionSql, documents: list[DocumentGenere], email: str, jour: date
) -> bool:
    """« Untel a signé » : constate la signature de CETTE adresse sur chacun
    des `documents` où elle est attendue et pas encore constatée (chez le
    prestataire, un signataire signe tous ses documents d'un coup). La
    dernière signature attendue conclut le document, par le point de passage
    du conseiller (`cycle_signature.constater_et_conclure`). Faux si rien ne
    bouge : adresse vide ou inconnue, signature déjà constatée (un rappel
    réémis ne lève pas). Ne commite pas.

    Deux appelants : le rappel `signer.done`
    (`routers/signature.py`) et la relecture d'une demande encore en cours
    (`_relire_envoyee`), pour que les compteurs « n/2 » avancent que le
    rappel arrive ou non."""
    email = (email or "").strip().lower()
    if not email:
        return False
    applique = False
    for document in documents:
        # VERROUILLÉ, DOCUMENT D'ABORD, comme `conclure_demande` : le rappel et
        # la relecture (un autre processus) peuvent constater la même demande
        # au même moment. Même ordre de verrous partout (pas d'interblocage),
        # et le second relit l'état que le premier a commité.
        session.refresh(document, with_for_update=True)
        if document.statut != "envoye_signature":
            continue
        ligne = next(
            (
                s
                for s in cycle_signature.signataires_de(session, document.id)
                if (s.email or "").strip().lower() == email and s.signe_le is None
            ),
            None,
        )
        if ligne is None:
            continue
        cycle_signature.constater_et_conclure(session, document, ligne, jour)
        applique = True
    return applique


def jour_du_geste(instant: datetime | None) -> date:
    """Le jour de Paris d'un horodatage du prestataire, borné à aujourd'hui ;
    aujourd'hui s'il manque."""
    aujourdhui = aujourdhui_paris()
    return min(date_paris(instant), aujourdhui) if instant is not None else aujourdhui


def statut_avant_relance(session: SessionSql, document: DocumentGenere) -> str | None:
    """Le statut chez Yousign de la demande qui porte ce document, relu juste
    avant une relance (sinon la relance partirait même sur une demande
    signée, refusée ou supprimée chez Yousign). `None` quand on ne
    peut pas savoir (pas de référence, pas de compte connecté, panne, 404) :
    la relance part alors comme avant, rien n'est inventé."""
    enveloppe = session.execute(
        sa.select(EnveloppeSignature)
        .join(EnveloppeDocument, EnveloppeDocument.enveloppe_id == EnveloppeSignature.id)
        .where(
            EnveloppeDocument.document_genere_id == document.id,
            EnveloppeSignature.statut == "envoyee",
            EnveloppeSignature.reference_signature_externe.is_not(None),
        )
        .limit(1)
    ).scalar_one_or_none()
    if enveloppe is not None:
        reference, expediteur = enveloppe.reference_signature_externe, enveloppe.envoyee_par
    else:
        reference, expediteur = document.reference_signature_externe, document.genere_par
    cabinet_id = cabinet_de_l_expediteur(session, expediteur)
    if not reference or cabinet_id is None:
        return None
    compte = compte_signature.compte_du_cabinet(session, cabinet_id)
    if compte is None or compte.etat != "connecte":
        return None
    service = compte_signature.service_du_compte(session, compte)
    if service is None:
        return None
    try:
        return service.statut(reference)
    except ErreurSignature as erreur:
        # 404 compris : un compte réenregistré sur un autre compte Yousign ne
        # voit plus la demande, ce n'est pas la preuve qu'elle est morte.
        logger.info(
            "Relance : statut de la demande %s illisible chez Yousign (%s), la relance part.",
            reference, type(erreur).__name__,
        )
        return None
    finally:
        compte_signature._fermer_session(service)


def demande_morte(statut: str | None) -> bool:
    """Signée, refusée, expirée, annulée ou supprimée chez Yousign : plus
    personne n'y signera."""
    return statut == "done" or statut in FIN_PAR_STATUT


# --- la relecture de secours -------------------------------------------------


def panne_du_prestataire(erreur: Exception) -> bool:
    """429, 5xx, réseau, ou session impossible à ouvrir : le prestataire (ou
    le compte) est en cause, pas la demande. Un 404 parle d'UNE demande."""
    if isinstance(erreur, (PrestataireInjoignable, TropDeTentatives, SessionExpiree)):
        return True
    statut = getattr(erreur, "statut", None)
    if statut == 429 or (statut is not None and statut >= 500):
        return True
    return isinstance(erreur.__cause__, httpx.HTTPError)


def _du_cabinet(session: SessionSql, compte: CompteSignature, requete) -> list[EnveloppeSignature]:
    """Les enveloppes de la requête envoyées par un membre du cabinet du
    compte (préfiltre SQL), puis rattachées exactement comme le rappel
    (`appartient_au_cabinet` : le cabinet le plus ancien de l'expéditeur)."""
    membres = sa.select(UtilisateurCabinet.utilisateur_id).where(
        UtilisateurCabinet.cabinet_id == compte.cabinet_id
    )
    enveloppes = session.execute(
        requete.where(EnveloppeSignature.envoyee_par.in_(membres))
        .order_by(EnveloppeSignature.updated_at, EnveloppeSignature.id)
    ).scalars()
    gardees = []
    for enveloppe in enveloppes:
        if appartient_au_cabinet(session, compte, enveloppe.envoyee_par):
            gardees.append(enveloppe)
            if len(gardees) == LIMITE_PAR_COMPTE:
                break
    return gardees


def _enveloppes_envoyees(session: SessionSql, compte: CompteSignature) -> list[EnveloppeSignature]:
    return _du_cabinet(session, compte, sa.select(EnveloppeSignature).where(
        EnveloppeSignature.statut == "envoyee",
        EnveloppeSignature.reference_signature_externe.is_not(None),
    ))


def _enveloppes_signees_recentes(session: SessionSql, compte: CompteSignature) -> list[EnveloppeSignature]:
    """Limite connue : la présence du PDF signé se vérifie en le LISANT en Storage
    (pas de test d'existence dans `stockage_documents`), d'où une cadence
    bornée : une enveloppe relue il y a moins de `RELECTURE_PDF_APRES` est
    laissée. Plafond : un PDF raté par le rappel est rattrapé jusqu'à six
    heures plus tard, et chaque enveloppe signée est relue quatre fois par
    jour pendant 30 jours. Évolution possible : un HEAD Storage, ou une colonne qui sort
    de la file l'enveloppe dont tous les PDF sont là."""
    borne = aujourdhui_paris() - FENETRE_PDF_SIGNE
    recente = (
        sa.select(EnveloppeDocument.enveloppe_id)
        .join(DocumentGenere, DocumentGenere.id == EnveloppeDocument.document_genere_id)
        .where(
            EnveloppeDocument.enveloppe_id == EnveloppeSignature.id,
            DocumentGenere.statut == "signe",
            DocumentGenere.signe_le >= borne,
        )
        .exists()
    )
    return _du_cabinet(session, compte, sa.select(EnveloppeSignature).where(
        EnveloppeSignature.statut == "signee",
        EnveloppeSignature.reference_signature_externe.is_not(None),
        EnveloppeSignature.updated_at < datetime.now(timezone.utc) - RELECTURE_PDF_APRES,
        recente,
    ))


def _marquer_relue(session: SessionSql, enveloppe: EnveloppeSignature) -> None:
    enveloppe.updated_at = datetime.now(timezone.utc)
    session.commit()


def _relire_envoyee(session, compte, service, enveloppe, bilan) -> None:
    """Une demande en attente chez nous : son statut chez Yousign, puis ce
    qu'il en suit. LÈVE `ErreurSignature` (la boucle trie panne et refus)."""
    reference = enveloppe.reference_signature_externe
    statut = service.statut(reference)
    bilan["relues"] += 1
    if statut == "done":
        try:
            signes = [s["signe_le"] for s in service.signataires(reference) if s["signe_le"]]
        except ErreurSignature as erreur:
            if panne_du_prestataire(erreur):
                raise
            # La forme de `/recipients` n'est pas relevée au banc : sans date
            # lisible, la demande se conclut quand même, au jour de la relecture.
            signes = []
        jour = jour_du_geste(max(signes) if signes else None)
        conclus = cycle_signature.conclure_demande(
            session, documents_de_la_demande(session, compte, reference) or [], jour
        )
        session.commit()
        if conclus:
            bilan["conclues"] += 1
            archiver_pdfs_signes(session, compte, reference, conclus, service=service)
        else:
            # Plus rien à conclure (enveloppe sans document en attente) : elle
            # ne doit pas rester en tête de file.
            _marquer_relue(session, enveloppe)
        return
    if statut in STATUTS_VIVANTS:
        # LES SIGNATURES DÉJÀ DONNÉES D'UNE DEMANDE EN COURS : sans elles, un
        # `signer.done` perdu laisserait le conseiller qui a signé à « 0/2 »
        # jusqu'à la fin de la demande.
        # Même point de passage que le rappel ; la dernière signature conclut
        # le document. Le PDF signé n'est pas téléchargé ici : Yousign dit
        # encore la demande en cours. Une enveloppe qui vient de se conclure
        # est datée de façon à entrer dès la passe suivante dans la file des
        # PDF à rapatrier (`_rapatrier`, qui attend `done`), au lieu
        # d'attendre `RELECTURE_PDF_APRES`.
        #
        # Limite connue : une requête de plus chez Yousign par demande en
        # cours et par passe, et l'appariement se fait par l'adresse de
        # `/recipients`, jamais relevée au banc (voir `signataires`).
        # Plafond : adresse absente, rien ne bouge. Évolution possible :
        # relever la forme réelle sur le compte d'un cabinet.
        documents = documents_de_la_demande(session, compte, reference) or []
        for signataire in service.signataires(reference):
            if signataire["signe_le"] is not None and constater_par_adresse(
                session, documents, signataire["email"], jour_du_geste(signataire["signe_le"])
            ):
                bilan["signatures_constatees"] += 1
        session.commit()
        if enveloppe.statut == "signee":
            enveloppe.updated_at = datetime.now(timezone.utc) - RELECTURE_PDF_APRES - timedelta(minutes=1)
            session.commit()
        else:
            _marquer_relue(session, enveloppe)
        return
    if statut in FIN_PAR_STATUT and notifier_fin(session, compte, reference, FIN_PAR_STATUT[statut]):
        bilan["notifiees"] += 1
    _marquer_relue(session, enveloppe)


def _pdf_manquants(session: SessionSql, enveloppe: EnveloppeSignature) -> list[uuid.UUID]:
    """Les documents signés depuis moins de 30 jours dont le PDF signé manque
    en Storage. Lit Storage, pas Yousign : une enveloppe complète est marquée
    relue ici, sans ouvrir de session."""
    borne = aujourdhui_paris() - FENETRE_PDF_SIGNE
    manquants = [
        lien.document_genere_id
        for lien in enveloppe.documents
        if lien.document.statut == "signe"
        and lien.document.signe_le is not None
        and lien.document.signe_le >= borne
        and stockage_documents.lire_pdf_signe(lien.document_genere_id) is None
    ]
    if not manquants:
        _marquer_relue(session, enveloppe)
    return manquants


def _rapatrier(session, compte, service, enveloppe, bilan, manquants) -> None:
    """Une demande signée dont un PDF signé manque en Storage (rapatriement
    du rappel raté) : retéléchargé et apparié avec la même garde que le
    rappel (`archiver_pdfs_signes`), si Yousign la dit `done`."""
    reference = enveloppe.reference_signature_externe
    if service.statut(reference) == "done":
        if archiver_pdfs_signes(session, compte, reference, manquants, service=service):
            bilan["pdf_rapatries"] += len(manquants)
    _marquer_relue(session, enveloppe)


def relire_compte(session: SessionSql, compte: CompteSignature, bilan: dict) -> None:
    """Les demandes d'UN compte : au plus `LIMITE_PAR_COMPTE` en attente, la
    moins récemment relue d'abord, puis au plus autant de PDF signés à
    rapatrier. Une session pour tout le compte, ouverte seulement s'il y a
    quelque chose à relire. Au premier signe de panne, le compte s'arrête là
    pour cette passe, et rien ne le marque « à reconnecter »."""
    taches = [(_relire_envoyee, enveloppe, ()) for enveloppe in _enveloppes_envoyees(session, compte)]
    try:
        for enveloppe in _enveloppes_signees_recentes(session, compte):
            if manquants := _pdf_manquants(session, enveloppe):
                taches.append((_rapatrier, enveloppe, (manquants,)))
    except ErreurApi as erreur:
        # Storage indisponible : les PDF attendront la passe suivante.
        session.rollback()
        logger.warning("Relecture Yousign : %s, PDF signés du compte %s non vérifiés.", erreur.code, compte.id)
    if not taches:
        return
    service = compte_signature.service_du_compte(session, compte)
    if service is None:
        return
    bilan["comptes"] += 1
    try:
        for etape, enveloppe, extra in taches:
            reference = enveloppe.reference_signature_externe
            try:
                etape(session, compte, service, enveloppe, bilan, *extra)
            except ErreurSignature as erreur:
                session.rollback()
                if panne_du_prestataire(erreur):
                    bilan["comptes_en_panne"] += 1
                    logger.warning(
                        "Relecture Yousign : compte %s arrêté pour cette passe (%s %s).",
                        compte.id, type(erreur).__name__, getattr(erreur, "statut", None),
                    )
                    return
                logger.info(
                    "Relecture Yousign : demande %s illisible (%s %s).",
                    reference, type(erreur).__name__, getattr(erreur, "statut", None),
                )
                _marquer_relue(session, enveloppe)
            except ErreurApi as erreur:
                session.rollback()
                if erreur.code == "stockage_indisponible":
                    # Storage indisponible : le reste du compte attendra.
                    logger.warning("Relecture Yousign : Storage indisponible, compte %s arrêté.", compte.id)
                    return
                # Un refus MÉTIER de la conclusion (`pas_de_pipe`...) : le
                # rappel rendrait le même 409. La demande passe en fin de file,
                # elle ne bloque pas les autres.
                logger.warning(
                    "Relecture Yousign : demande %s non conclue (%s).", reference, erreur.code
                )
                _marquer_relue(session, enveloppe)
            except Exception:
                session.rollback()
                logger.exception("Relecture Yousign : demande %s en échec.", reference)
                _marquer_relue(session, enveloppe)
    finally:
        compte_signature._fermer_session(service)


def relire(session: SessionSql) -> dict[str, int]:
    """Une passe : chaque compte `connecte`, commit par demande. Un compte en
    échec n'arrête pas les autres."""
    bilan = {
        "comptes": 0, "relues": 0, "conclues": 0, "notifiees": 0,
        "signatures_constatees": 0, "pdf_rapatries": 0, "comptes_en_panne": 0,
    }
    comptes = list(session.execute(
        sa.select(CompteSignature)
        .where(CompteSignature.etat == "connecte")
        .order_by(CompteSignature.id)
    ).scalars())
    for compte in comptes:
        try:
            relire_compte(session, compte, bilan)
        except Exception:
            logger.exception("Relecture Yousign : compte %s en échec.", compte.id)
            session.rollback()
    return bilan
