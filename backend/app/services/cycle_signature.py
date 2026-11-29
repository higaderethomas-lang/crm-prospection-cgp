"""Le cycle de signature des documents de la conformité client (DER, lettre
de mission, bilan patrimonial, rapport LCB-FT) : signataires, constatation,
conclusion du document et de son enveloppe.

L'INVARIANT DU MODULE : un document n'est `signe` que quand TOUS les
signataires attendus ont signé. C'est réglementaire, pas ergonomique.
"""

import uuid
from datetime import date

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.organisation import Utilisateur
from app.models.crm import Personne
from app.models.reglementaire import DocumentGenere, EnveloppeDocument, EnveloppeSignature, SignataireDocument
from app.services.signataire import signataire_de
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py


def _refuser(code: str, message: str, statut: int = 409, details=None) -> None:
    raise ErreurApi(code, message, statut, details)


def signataires_de(
    session: SessionSql, document_id: uuid.UUID
) -> list[SignataireDocument]:
    """Dans l'ordre de SAISIE, porté par `ordre` : deux signataires posés
    dans la même transaction partagent le même `created_at`, l'ordre de
    l'écran deviendrait celui de leurs UUID et la liste danserait d'un rendu
    à l'autre. Départage par `id`, comme partout."""
    return list(
        session.execute(
            sa.select(SignataireDocument)
            .where(SignataireDocument.document_genere_id == document_id)
            .order_by(
                SignataireDocument.ordre.asc(), SignataireDocument.id.asc()
            )
        ).scalars()
    )


def signataires_par_defaut(
    session: SessionSql,
    personne: Personne,
    fiche: dict | None = None,
) -> list[dict]:
    """Sans désignation explicite, le CLIENT signataire est la personne
    elle-même. Un document réglementaire nominatif n'a pas d'autre
    signataire évident, et une liste vide empêcherait toute signature.

    LE CONSEILLER N'EST PAS ICI : l'enveloppe le pose elle-même, en
    premier, sur tout type de document (c'est d'abord le conseiller qui
    signe, puis le client). Les listes par type qui décidaient qui
    contresignait, et dans quel ordre, ont quitté ce module : plus d'appelant.

    Pour une SOCIÉTÉ, c'est le signataire DÉSIGNÉ sur sa
    fiche, sinon son DIRIGEANT : une personne morale ne tient pas un stylo.
    `fiche` n'apporte que la qualité imprimée sur le bulletin
    (`qualiteRepresentant`) ; l'identité vient de la personne reliée, jamais
    d'une chaîne de caractères."""
    signataire = signataire_de(session, personne, fiche)
    return [
        {
            # Toujours une PERSONNE du CRM, donc toujours un identifiant :
            # la chaîne de repli s'arrête sur la société elle-même.
            "personne_id": uuid.UUID(signataire["personne_id"]),
            "nom": nom_affichage_py(signataire["prenom"], signataire["nom"]),
            "email": signataire["email"] or None,
        }
    ]


def poser_signataires(
    session: SessionSql, document_id: uuid.UUID, demandes: list[dict]
) -> list[SignataireDocument]:
    """Remplace la liste des signataires du document. Remplace et ne
    complète pas : renvoyer un document en signature après un refus doit
    pouvoir corriger une adresse fausse, pas empiler un doublon."""
    session.execute(
        sa.delete(SignataireDocument).where(
            SignataireDocument.document_genere_id == document_id
        )
    )
    for rang, demande in enumerate(demandes):
        session.add(
            SignataireDocument(
                document_genere_id=document_id,
                ordre=rang,
                personne_id=demande.get("personne_id"),
                nom=demande["nom"],
                email=demande.get("email"),
            )
        )
    session.flush()
    return signataires_de(session, document_id)


def en_retard(document: DocumentGenere, signataires) -> bool:
    """L'échéance est passée et il manque au moins une signature. La règle
    est SERVEUR et pas navigateur : c'est elle qui déclenche la relance
    (la date est passée, il faut relancer), et une règle datée appliquée par
    deux onglets ouverts sur deux versions du front en donnerait deux
    lectures."""
    if document.date_limite_signature is None:
        return False
    if document.statut != "envoye_signature":
        return False
    if signataires and all(s.signe_le is not None for s in signataires):
        return False
    return document.date_limite_signature < aujourdhui_paris()


def constater_signature(
    session: SessionSql,
    document: DocumentGenere,
    signataire: SignataireDocument,
    jour: date,
) -> None:
    """Marque UNE signature. Mode « signature constatée » : le conseiller
    dit qu'untel a signé, et le cycle tourne sans prestataire branché. Le
    jour où un prestataire existe, son rappel appellera cette même fonction.

    Ne conclut rien à elle seule : c'est `contre_signature_complete` qui dit
    si la dernière manquait."""
    if document.statut != "envoye_signature":
        _refuser(
            "statut_invalide",
            "Le document doit être envoyé en signature avant d'y constater "
            "une signature.",
        )
    if signataire.signe_le is not None:
        _refuser(
            "deja_signe",
            "Cette signature est déjà constatée.",
            409,
            {"signe_le": signataire.signe_le.isoformat()},
        )
    if jour > aujourdhui_paris():
        raise ErreurApi(
            "champs_invalides",
            "Une signature ne peut pas être datée du futur.",
            422,
            {"date": "date future"},
        )
    signataire.signe_le = jour
    session.flush()


def transitionner(
    session: SessionSql,
    document: DocumentGenere,
    statut_attendu: str,
    valeurs: dict,
    message: str,
    code: str = "statut_invalide",
    details: dict | None = None,
) -> DocumentGenere:
    """UPDATE conditionnel (optimiste) au lieu de lecture-puis-écriture.
    La précondition de statut vit dans le `WHERE`
    et Postgres l'évalue au moment de l'écriture, dans la même instruction :
    il n'y a plus de fenêtre entre le check et l'UPDATE. La seconde requête
    concurrente voit `rowcount == 0` et sort en 409.

    SANS COMMIT : l'enveloppe enchaîne N transitions dans UNE
    transaction, et une course perdue sur la dernière doit annuler les
    autres. Le routeur unitaire commite derrière."""
    resultat = session.execute(
        sa.update(DocumentGenere)
        .where(
            DocumentGenere.id == document.id,
            DocumentGenere.statut == statut_attendu,
        )
        .values(**valeurs)
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount == 0:
        raise ErreurApi(code, message, 409, details)
    session.flush()
    session.refresh(document)
    return document


def conseiller_de(
    session: SessionSql, personne: Personne, utilisateur: Utilisateur
) -> Utilisateur:
    """Le conseiller QUI SUIT ce client, et non celui qui clique.

    Le périmètre est le CABINET, pas le conseiller : un associé, un
    assistant ou un manager de réseau voit la fiche et peut donc lancer
    l'envoi. Prendre l'utilisateur courant le poserait en contresignataire
    d'un document opposable qui n'est pas le sien, sans trace du vrai
    conseiller.

    Repli sur l'utilisateur courant si la personne n'a pas de conseiller
    rattaché, ou si son conseiller est DÉSACTIVÉ : un parti dont les clients
    n'ont pas été réaffectés ne peut plus se connecter, et le poser en
    premier signataire lui enverrait la demande à son ancienne adresse."""
    if personne.conseiller_id is None or personne.conseiller_id == utilisateur.id:
        return utilisateur
    conseiller = session.get(Utilisateur, personne.conseiller_id)
    if conseiller is None or not conseiller.actif:
        return utilisateur
    return conseiller


def conclure_enveloppe(session: SessionSql, document: DocumentGenere) -> None:
    """L'enveloppe regarde ses documents et se conclut derrière eux, au
    seul endroit qui le sait : tant qu'un document attend,
    elle attend ; tous signés, elle est signée ; un refusé et plus rien en
    attente, refusée ; sinon (tout annulé), annulée. Appelée après CHAQUE
    changement d'état d'un document en signature, constatation comprise."""
    enveloppes = session.execute(
        sa.select(EnveloppeSignature)
        .join(
            EnveloppeDocument,
            EnveloppeDocument.enveloppe_id == EnveloppeSignature.id,
        )
        .where(
            EnveloppeDocument.document_genere_id == document.id,
            EnveloppeSignature.statut == "envoyee",
        )
    ).scalars().all()
    for enveloppe in enveloppes:
        statuts = list(
            session.execute(
                sa.select(DocumentGenere.statut)
                .join(
                    EnveloppeDocument,
                    EnveloppeDocument.document_genere_id == DocumentGenere.id,
                )
                .where(EnveloppeDocument.enveloppe_id == enveloppe.id)
            ).scalars()
        )
        if any(statut == "envoye_signature" for statut in statuts):
            continue
        if all(statut == "signe" for statut in statuts):
            enveloppe.statut = "signee"
        elif any(statut == "refuse" for statut in statuts):
            enveloppe.statut = "refusee"
        else:
            enveloppe.statut = "annulee"
    session.flush()


def constater_et_conclure(
    session: SessionSql,
    document: DocumentGenere,
    signataire: SignataireDocument,
    jour: date,
    acteur_id: uuid.UUID | None = None,
) -> list[SignataireDocument]:
    """Constate UNE signature et, si c'était la dernière attendue, conclut :
    le document passe `signe` et son enveloppe se conclut.

    Deux appelants, et c'est la raison d'être de cette fonction : le
    conseiller (`POST /signataires/{id}/signature`) et le rappel du
    prestataire (`routers/signature.py`). Écrite deux fois, la règle « la
    dernière signature conclut » finirait par diverger selon que le webhook
    est joignable ou non.

    `acteur_id` : l'utilisateur qui constate (nul pour le prestataire). La
    signature qui conclut s'inscrit à son nom."""
    constater_signature(session, document, signataire, jour)
    signataires = signataires_de(session, document.id)
    complet = contre_signature_complete(signataires)
    if complet is not None:
        document.statut = "signe"
        document.signe_le = complet
        document.signature_constatee_par = acteur_id
        conclure_enveloppe(session, document)
    return signataires


def conclure_demande(
    session: SessionSql, documents: list[DocumentGenere], jour: date
) -> list[uuid.UUID]:
    """Le prestataire affirme que TOUS ont signé la demande : même geste que
    la confirmation en bloc du conseiller, pour chaque document
    encore en attente. Rend les documents conclus.

    Deux appelants, une seule écriture : le
    rappel `signature_request.done` (`routers/signature.py`) et la relecture
    de secours (`relecture_signatures.relire`), pour qu'une demande signée
    chez Yousign conclue de la même façon que son rappel arrive ou non.
    IDEMPOTENTE : un document qui n'est plus `envoye_signature` est laissé,
    un second passage ne conclut rien.
    VERROUILLÉE : le rappel et la relecture peuvent tomber sur la même demande
    au même moment ; la ligne du document est relue sous `FOR UPDATE`, le
    second attend le premier et trouve `signe`."""
    conclus: list[uuid.UUID] = []
    for document in documents:
        session.refresh(document, with_for_update=True)
        if document.statut != "envoye_signature":
            continue
        constater_le_reste(session, document.id, jour)
        document.statut = "signe"
        document.signe_le = jour
        conclure_enveloppe(session, document)
        conclus.append(document.id)
    return conclus


def contre_signature_complete(signataires) -> date | None:
    """La date de la contre-signature : celle de la DERNIÈRE signature
    attendue, ou `None` s'il en manque."""
    if not signataires:
        return None
    if any(s.signe_le is None for s in signataires):
        return None
    return max(s.signe_le for s in signataires)


def constater_le_reste(session: SessionSql, document_id: uuid.UUID, jour: date) -> None:
    """Marque d'un coup toutes les signatures encore manquantes.

    C'est le repli manuel : le conseiller déclare que le document
    a été signé, en bloc, à cette date. Il n'y a pas de trou dans
    l'invariant : après ce geste, plus personne n'est en attente, l'état dit
    exactement ce que le conseiller a affirmé. La voie fine (une signature à
    la fois) reste celle du compteur « un sur deux »."""
    session.execute(
        sa.update(SignataireDocument)
        .where(
            SignataireDocument.document_genere_id == document_id,
            SignataireDocument.signe_le.is_(None),
        )
        .values(signe_le=jour)
    )
    session.flush()
