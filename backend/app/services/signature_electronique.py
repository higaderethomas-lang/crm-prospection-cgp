"""L'adaptateur de signature électronique : l'interface, son implémentation
nulle, et le choix du prestataire.

DOCTRINE : on construit contre une interface, pas contre un prestataire.
C'est elle qui fait que le choix du prestataire ne coûte rien.

**Yousign par cabinet** : chaque cabinet apporte son compte, posé par son
titulaire ; l'implémentation
vit dans `signature_yousign.py` (mode session), la résolution dans
`services/compte_signature.py`. Sans compte, aucune demande ne part chez un
prestataire.

Une seule méthode, et c'est délibéré : le sens montant ne passe pas par cette
interface. Le retour du prestataire (« untel a signé ») arrive par un rappel
HTTP public (`app/routers/signature.py`) qui appelle
`cycle_signature.constater_et_conclure`, le même point de passage que le
conseiller. Il n'a donc rien à faire d'un adaptateur : il ne parle à personne,
il est appelé.

Le patron est celui de `app/services/emails.py` (`EnvoyeurEmail` /
`NonBranche` / `EnvoyeurGmail`), qui a déjà survécu au branchement réel de
Gmail sans que ses appelants changent.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Protocol



# Ce que le signataire lit dans l'objet de son e-mail : un libellé, jamais la
# valeur stockée. Un type inconnu retombe sur un titre neutre plutôt que
# d'exposer une valeur d'enum à un signataire.
#
# Ici et non chez le prestataire : le titre est ce que l'interface promet, il
# ne change pas avec le fournisseur.
LIBELLES_DOCUMENT = {
    "der": "Document d'entrée en relation (DER)",
    "lettre_mission": "Lettre de mission",
    "convention_rto": "Convention de réception-transmission d'ordres",
    "rapport_lcb_ft": "Contrôle LCB-FT client",
    "bilan_patrimonial": "Bilan patrimonial",
}
TITRE_NEUTRE = "Document à signer"

# Le nom au nom duquel part l'e-mail quand le conseiller n'est rattaché à aucun
# cabinet. Le prestataire met sinon celui de NOTRE organisation : le client
# d'un CGP recevrait un message signé d'un nom qu'il n'a jamais entendu.
EXPEDITEUR_PAR_DEFAUT = "Votre conseiller"


def titre_du_document(type_document: str) -> str:
    """Le titre lu par le signataire."""
    return LIBELLES_DOCUMENT.get(type_document, TITRE_NEUTRE)


class ServiceSignature(Protocol):
    """Envoie un document à signer et rend la référence du prestataire, ou
    `None` s'il n'y en a pas.

    `signataires` est la liste des (nom, email) attendus, dans l'ordre
    d'affichage. `titre` est ce que le signataire lit dans l'objet de son
    e-mail : le libellé du document, jamais sa valeur d'enum. `expediteur` est
    la raison sociale du cabinet du conseiller, le nom au nom duquel le client
    reçoit le message. La référence rendue est stockée telle quelle dans
    `document_genere.reference_signature_externe` : c'est par elle que le
    rappel du prestataire retrouve le document (`routers/signature.py`).

    `pieces_jointes` : des (nom de fichier, octets) qui VOYAGENT avec la
    demande sans être signés (l'annexe de frais). Elles entrent dans
    le dossier de preuve du prestataire, ce qui est exactement ce que
    « prouver la communication au client » demande. Une pièce jointe qui
    échoue ne retient jamais le document : la demande part sans elle.

    `telecharger_documents_signes` rend les PDF signés de la demande, dans
    l'ordre du dépôt, ou `None` si le prestataire ne les rend pas ; AU MIEUX,
    jamais d'exception : la conclusion de la signature n'en dépend pas (le
    signé remplace ensuite l'original, c'est la version la plus officielle)."""

    def envoyer(self, demande: "DemandeSignature") -> str | None: ...

    def annuler(self, reference: str) -> None: ...

    def telecharger_documents_signes(self, reference: str) -> list[bytes] | None: ...


@dataclass(frozen=True)
class DocumentASigner:
    """Un document de l'enveloppe : son PDF finalise (`document_id`, lu au
    stockage), son titre lu par le signataire, et les e-mails de CEUX QUI LE
    SIGNENT. Un signataire de l'enveloppe absent de cette liste n'a pas de
    champ de signature sur ce document : c'est ce qui porte « pour chaque
    document, qui signe »."""

    document_id: uuid.UUID
    titre: str
    signataires: tuple[str, ...] = ()


@dataclass(frozen=True)
class DemandeSignature:
    """UNE demande chez le prestataire = une enveloppe = un mail par
    signataire. `signataires` dans l'ORDRE de signature
    (le conseiller d'abord), `documents` dans l'ordre d'envoi."""

    nom: str
    signataires: tuple[tuple[str, str | None], ...]
    documents: tuple[DocumentASigner, ...]
    pieces_jointes: tuple[tuple[str, bytes], ...] = ()
    expediteur: str | None = None
    expire_le: date | None = None
    # Le cabinet dont le compte Yousign expédie, celui de `cabinet_de`.
    cabinet_id: uuid.UUID | None = None


def service_signature_configure(
    session, cabinet_id: uuid.UUID | None
) -> "ServiceSignature | None":
    """L'adaptateur du compte Yousign de CE cabinet, ou `None` : pas de
    cabinet, pas de compte, compte à reconnecter, ou des accès illisibles.

    UN COMPTE `a_reconnecter` NE PART PLUS EN SIGNATURE : ses
    accès sont déjà connus refusés ou son webhook/espace perdu, retenter ne
    fait que consommer des tentatives chez Yousign pour un échec certain.
    Sert les 3 appelants qui émettent réellement (`enveloppe_signature.expedier`,
    l'annulation du routeur) ; `compte_signature.tester()` passe par
    `service_du_compte` directement, pas par ici, pour pouvoir reconnecter un
    compte `a_reconnecter` avec ses accès stockés.

    Import local : `compte_signature` tire `signature_yousign`, qui importe
    ce module (`DemandeSignature`)."""
    if cabinet_id is None:
        return None
    from app.services import compte_signature

    compte = compte_signature.compte_du_cabinet(session, cabinet_id)
    if compte is None or compte.etat == "a_reconnecter":
        return None
    return compte_signature.service_du_compte(session, compte)
