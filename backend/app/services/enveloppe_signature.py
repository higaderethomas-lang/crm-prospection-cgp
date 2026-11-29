"""L'enveloppe de signature : N documents, UNE demande chez le prestataire,
un mail par signataire.

UN SEUL CHEMIN D'ENVOI. L'envoi unitaire d'un document passe ici
avec une enveloppe d'un document : il n'y a plus de « N demandes pour N
documents », et il n'y a plus deux jeux de gardes à tenir d'accord.

LE CYCLE PAR DOCUMENT NE BOUGE PAS. Les signataires restent par document
(`signataire_document`) : c'est ce qui porte « pour chaque document, qui
signe ». Les transitions restent par ligne (UPDATE conditionnel), la
constatation reste par signataire. L'enveloppe regarde ses documents et se
conclut derrière eux (`cycle_signature.conclure_enveloppe`).

LE CONSEILLER SIGNE CHAQUE DOCUMENT, EN PREMIER, puis le client. Résolu ici, jamais
envoyé par l'écran : un corps forgé ne peut pas retirer le conseiller.

DEUX TRANSACTIONS : `envoyer` écrit et rend ce que
`expedier` enverra APRÈS le commit de l'appelant. Une panne du prestataire
laisse une enveloppe `envoyee` sans référence, qui se signe à la main.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.crm import Personne
from app.models.organisation import Cabinet, Utilisateur
from app.models.reglementaire import (
    DocumentGenere,
    EnveloppeDocument,
    EnveloppeSignature,
    SignataireDocument,
)
from app.services import (
    bilan_foyer,
    compte_signature,
    cycle_signature,
    fiche_cabinet,
    horloge,
    lcbft_controle,
    mentions_legales,
)
from app.services.adresses_du_cabinet import adresses_du_cabinet
from app.services.doublons import cle_email
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from app.services.signataire import signataire_de
from app.services.signature_electronique import (
    EXPEDITEUR_PAR_DEFAUT,
    DemandeSignature,
    DocumentASigner,
    service_signature_configure,
    titre_du_document,
)

# Les documents ATTENDUS de l'enveloppe de conformité client : le DER et le
# bilan patrimonial. La lettre de mission, quand elle est finalisée, se
# propose parmi les autres documents.
ATTENDUS = ("der", "bilan_patrimonial")

VALIDITE_PAR_DEFAUT_JOURS = 30


@dataclass(frozen=True)
class SignataireClient:
    """Un client signataire tel que l'écran le désigne : une personne du CRM
    (le client, un membre de son foyer, le signataire d'une société), ou un
    tiers sans fiche pour l'envoi unitaire."""

    personne_id: uuid.UUID | None
    nom: str
    email: str | None


@dataclass(frozen=True)
class DocumentDemande:
    """Un document de l'enveloppe et QUI le signe parmi les clients : des
    index dans la liste des clients de l'enveloppe. Vide = personne, ce que
    l'envoi refuse (422)."""

    document_id: uuid.UUID
    signataires: tuple[int, ...]


def _refuser(code: str, message: str, statut: int = 409, details=None) -> None:
    raise ErreurApi(code, message, statut, details)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


# JAMAIS DANS UNE ENVELOPPE CLIENT (même raison que le retrait de la
# vigilance du bilan) : un contrôle LCB-FT est un engagement interne du
# conseiller, le faire signer au client lui dirait son niveau de vigilance.
# Il se signe par le conseiller seul.
TYPES_HORS_ENVELOPPE_CLIENT = frozenset({"rapport_lcb_ft"})

# CE QUI, D'UN AUTRE MEMBRE DU FOYER, PART DANS L'ENVELOPPE DE LA PERSONNE :
# son DER. Le bilan est celui du foyer.
TYPES_CLIENT_D_UN_MEMBRE = frozenset({"der", "bilan_patrimonial"})

# Les pièces client propres à chaque membre, que `candidats` lui attribue.
TYPES_PAR_MEMBRE = ("der",)


def libelle_du_document(session: SessionSql, doc: DocumentGenere) -> str:
    """Le titre que lit le signataire."""
    return titre_du_document(doc.type)


# --- L'envoi ----------------------------------------------------------------


def _refuser_une_adresse_du_cabinet(
    session: SessionSql, utilisateur: Utilisateur, signataires: list[SignataireClient]
) -> None:
    """LE CLIENT SIGNE, PAS LE CABINET (sinon une lettre de mission peut être
    « signée » deux minutes après son envoi par l'adresse du conseiller).
    Un client signataire dont l'e-mail est celui
    d'un utilisateur ACTIF du cabinet de l'expéditeur (casse et espaces
    ignorés), ou l'adresse de contact ou de réclamation du cabinet
    (`adresses_du_cabinet`) : 422, rien n'est écrit. Une
    signature du client faite par un autre n'en est pas une."""
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    if cabinet is None:
        return
    adresses = adresses_du_cabinet(session, cabinet.id)
    for signataire in signataires:
        if cle_email(signataire.email) in adresses:
            _refuser(
                "signataire_adresse_du_cabinet",
                f"L'e-mail de {signataire.nom} est une adresse du cabinet : "
                "corrigez-le dans sa fiche avant l'envoi.",
                422,
            )


def _refuser_un_signataire_hors_du_dossier(
    session: SessionSql,
    personne: Personne,
    membres_ids: set[uuid.UUID],
    signataires: list[SignataireClient],
    documents: list[DocumentDemande],
) -> None:
    """UN CLIENT SIGNATAIRE EST DU DOSSIER : la
    personne, son représentant (`signataire_de`, une société signe par lui),
    ou un membre visible de son foyer, ceux que `_composition` propose. Un
    corps forgé qui nomme une autre fiche du cabinet : 422, rien n'est écrit.
    Un tiers sans fiche (`personne_id` nul, envoi unitaire)
    passe comme avant : le conseiller l'a nommé lui-même. Seuls comptent les
    signataires qu'un document désigne : un client de la liste qui ne signe
    rien ne reçoit rien (aucun `signataire_document`)."""
    permis = {personne.id, uuid.UUID(str(signataire_de(session, personne)["personne_id"]))}
    permis |= membres_ids
    designes = sorted({rang for demande in documents for rang in demande.signataires})
    for signataire in (signataires[rang] for rang in designes):
        if signataire.personne_id is None or signataire.personne_id in permis:
            continue
        fiche = session.get(Personne, signataire.personne_id)
        nom = nom_affichage_py(fiche.prenom, fiche.nom) if fiche is not None else signataire.nom
        _refuser(
            "signataire_hors_du_dossier",
            f"{nom} n'est ni le client, ni son représentant, ni un membre de "
            "son foyer : il ne signe pas ce dossier.",
            422,
        )


def _age(naissance: date | None, jour: date) -> int | None:
    if naissance is None or naissance > jour:
        return None
    return jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))


def _refuser_un_signataire_sans_capacite(
    session: SessionSql,
    signataires: list[SignataireClient],
    documents: list[DocumentDemande],
    lignes: dict[uuid.UUID, DocumentGenere],
) -> None:
    """UN MINEUR, UN MAJEUR PROTÉGÉ NE SIGNENT PAS SEULS (sinon un dossier
    de MINEUR enverrait l'enveloppe à l'enfant, un majeur sous tutelle
    signerait seul). Code civil : art. 382 et 414 (le mineur est
    représenté par ses parents jusqu'à dix-huit ans), 473 (le tuteur
    représente), 494-1 (la personne habilitée représente), 467 (le curateur
    assiste : les deux signent).

    Par document, 422 et rien n'est écrit :
    - `signataire_mineur` : tous ses signataires clients ont moins de 18 ans
      au jour de Paris ;
    - `signataire_protege` : un signataire sous tutelle ou habilitation
      familiale sans autre adulte qui signe, ou sous curatelle sans second
      signataire.

    L'âge vient de `personne.date_naissance`, la protection des cases de son
    état civil (`sousTutelle`, `sousCuratelle`, `habilitationFamiliale`, lues
    par `donnees_bilan.etats_civils_vus_de`). Un tiers sans fiche, ou une
    fiche sans date de naissance, compte comme un adulte : on ne refuse que
    sur un fait saisi. L'écran choisit les signataires ; on refuse
    seulement ce qui n'engage personne."""
    from app.services.rapports import donnees_bilan  # noqa: PLC0415

    jour = aujourdhui_paris()
    etats: dict[int, tuple[bool, str | None]] = {}
    for rang, signataire in enumerate(signataires):
        fiche = session.get(Personne, signataire.personne_id) if signataire.personne_id else None
        if fiche is None or fiche.nature == "morale":
            etats[rang] = (False, None)
            continue
        age = _age(fiche.date_naissance, jour)
        # `None` : la capacité se lit quel que soit le périmètre de
        # l'expéditeur (le signataire d'une société peut ne pas être le sien),
        # comme la civilité (`signataire.civilite_de`).
        etat_civil, _ = donnees_bilan.etats_civils_vus_de(session, None, fiche)
        protection = next(
            (
                cle
                for cle in ("sousTutelle", "habilitationFamiliale", "sousCuratelle")
                if etat_civil.get(cle) is True
            ),
            None,
        )
        etats[rang] = (age is not None and age < 18, protection)
    for demande in documents:
        doc = lignes[demande.document_id]
        rangs = list(demande.signataires)
        libelle = libelle_du_document(session, doc)
        if all(etats[r][0] for r in rangs):
            _refuser(
                "signataire_mineur",
                f"« {libelle} » : un mineur ne signe pas seul, ses parents signent "
                "pour lui (C. civ. art. 382 et 414). Ajoutez un représentant légal.",
                422,
            )
        for rang in rangs:
            protection = etats[rang][1]
            autres = [r for r in rangs if r != rang]
            adultes_libres = [r for r in autres if not etats[r][0] and etats[r][1] is None]
            if protection in ("sousTutelle", "habilitationFamiliale") and not adultes_libres:
                _refuser(
                    "signataire_protege",
                    f"« {libelle} » : {signataires[rang].nom} est représenté(e) par son "
                    "tuteur ou la personne habilitée, qui doit signer (C. civ. art. 473 "
                    "et 494-1).",
                    422,
                )
            if protection == "sousCuratelle" and not autres:
                _refuser(
                    "signataire_protege",
                    f"« {libelle} » : {signataires[rang].nom} signe assisté(e) de son "
                    "curateur, qui signe aussi (C. civ. art. 467).",
                    422,
                )


def envoyer(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
    *,
    nom: str,
    expire_le: date | None,
    signataires: list[SignataireClient],
    documents: list[DocumentDemande],
) -> tuple[EnveloppeSignature, DemandeSignature]:
    """Écrit l'enveloppe et rend ce que `expedier` enverra après le commit.

    Gardes AVANT toute écriture, une seule réponse qui nomme tout :
    422 `champs_invalides` (corps), 409 `documents_non_finalises`
    (`details.documents`), 409 `refus_lcbft`, 409 `bilan_vide`.
    Puis, dans la transaction de l'appelant : la ligne d'enveloppe, les
    liens, N transitions conditionnelles (une course perdue = 409, et
    l'exception annule tout), l'échéance et les signataires par document.
    """
    if not documents:
        _refuser("champs_invalides", "Une enveloppe porte au moins un document.", 422)
    if not signataires:
        _refuser(
            "champs_invalides", "Une enveloppe porte au moins un client signataire.", 422
        )
    # UNE ÉCHÉANCE SE POSE DANS L'AVENIR : sinon une enveloppe partirait
    # « valable jusqu'au 01/01/2020 », en retard dès sa création, et le
    # client recevrait une demande déjà échue. Le jour même
    # est refusé aussi : il expire avant que quiconque ait pu signer.
    if expire_le is not None and expire_le <= aujourdhui_paris():
        _refuser(
            "champs_invalides",
            "La date de validité de l'enveloppe doit être postérieure à "
            "aujourd'hui.",
            422,
            {"expire_le": "postérieure à aujourd'hui"},
        )
    identifiants = [d.document_id for d in documents]
    if len(set(identifiants)) != len(identifiants):
        _refuser("champs_invalides", "Un document ne figure qu'une fois.", 422)

    # Les documents de la personne, et LES PIÈCES CLIENT DE CHAQUE MEMBRE DU
    # FOYER (un DER par personne, une enveloppe pour le foyer), et le BILAN
    # du foyer, commun, quel que soit le membre qui le porte. D'un membre,
    # seulement `TYPES_CLIENT_D_UN_MEMBRE` :
    # son contrôle LCB-FT reste à son dossier.
    membres_ids: set[uuid.UUID] = set()
    if personne.nature != "morale" and personne.foyer_id is not None:
        membres_ids = {
            membre.id
            for membre in bilan_foyer.membres_visibles(session, utilisateur, personne.foyer_id)
            if membre.id != personne.id
        }
    lignes = {
        doc.id: doc
        for doc in session.execute(
            sa.select(DocumentGenere).where(
                DocumentGenere.id.in_(identifiants),
                sa.or_(
                    DocumentGenere.personne_id == personne.id,
                    sa.and_(
                        DocumentGenere.personne_id.in_(membres_ids),
                        DocumentGenere.type.in_(TYPES_CLIENT_D_UN_MEMBRE),
                    ) if membres_ids else sa.false(),
                ),
            )
        ).scalars()
    }
    manquants = [str(i) for i in identifiants if i not in lignes]
    if manquants:
        _refuser(
            "champs_invalides",
            "Document inconnu, ou d'une autre personne.",
            422,
            {"documents": ", ".join(manquants)},
        )
    # Le document se NOMME : un refus qui nomme un UUID ne dit rien.
    for demande in documents:
        if not demande.signataires or any(
            i < 0 or i >= len(signataires) for i in demande.signataires
        ):
            _refuser(
                "champs_invalides",
                "Chaque document désigne au moins un client signataire de "
                f"l'enveloppe : « {libelle_du_document(session, lignes[demande.document_id])} » "
                "n'en a aucun.",
                422,
            )
    _refuser_un_signataire_hors_du_dossier(
        session, personne, membres_ids, signataires, documents
    )
    _refuser_une_adresse_du_cabinet(session, utilisateur, signataires)
    _refuser_un_signataire_sans_capacite(session, signataires, documents, lignes)
    # --- Les gardes, avant toute écriture.
    non_finalises = [
        {"document_id": str(doc.id), "type": doc.type, "statut": doc.statut}
        for doc in (lignes[i] for i in identifiants)
        if doc.statut != "finalise"
    ]
    if non_finalises:
        _refuser(
            "documents_non_finalises",
            "Chaque document de l'enveloppe doit être finalisé avant l'envoi.",
            409,
            {"documents": non_finalises},
        )
    # LE REFUS LCB-FT DU CLIENT, ET CELUI DE CHAQUE TITULAIRE :
    # le DER de l'autre membre du foyer part dans cette enveloppe ; un refus
    # proposé sur lui le retient.
    motif_refus = lcbft_controle.refus_propose(session, personne.id)
    titulaires = {doc.personne_id for doc in lignes.values()} - {personne.id}
    for titulaire_id in sorted(titulaires, key=str):
        if motif_refus is not None:
            break
        motif_refus = lcbft_controle.refus_propose(session, titulaire_id)
        if motif_refus is not None:
            # Le refus vient de l'autre membre : l'enveloppe est au nom du
            # souscripteur, le message nomme donc celui qu'il vise.
            titulaire = session.get(Personne, titulaire_id)
            motif_refus = (
                f"{nom_affichage_py(titulaire.prenom, titulaire.nom)} : "
                f"{motif_refus}"
            )
    if motif_refus is not None:
        _refuser("refus_lcbft", motif_refus, 409)
    # UN BILAN VIDE NE PART PAS. Sur un dossier au bilan jamais rempli, le
    # PDF que le client signerait « lu et approuvé » porterait Patrimoine net
    # 0 EUR, Revenus 0 EUR et un tiret partout - alors
    # que son paragraphe d'engagement dit que ces informations fondent le
    # conseil délivré. La lecture du « vide » est celle du repo
    # (`bilan_commun_rempli` sur le bilan TEL QUE L'ÉCRAN LE MONTRE), jamais
    # un critère local ; la porte est l'ENVOI, comme le LCB-FT et le
    # générer un brouillon d'essai reste permis.
    if any(
        lignes[i].type == "bilan_patrimonial" for i in identifiants
    ) and not bilan_foyer.bilan_commun_rempli(
        bilan_foyer.lire_bilan(session, utilisateur, personne)
    ):
        _refuser(
            "bilan_vide",
            "Le bilan patrimonial est vide : le client signerait un document "
            "sans aucune donnée. Renseignez la fiche patrimoniale avant "
            "l'envoi en signature.",
            409,
        )
    # --- L'écriture.
    conseiller = cycle_signature.conseiller_de(session, personne, utilisateur)
    ligne_conseiller = {
        "personne_id": None,
        # « Prénom NOM », comme partout ailleurs : la ligne
        # écrite ici est celle que l'enveloppe et le prestataire affichent.
        "nom": nom_affichage_py(conseiller.prenom, conseiller.nom),
        "email": conseiller.email or None,
    }
    enveloppe = EnveloppeSignature(
        personne_id=personne.id,
        nom=nom,
        expire_le=expire_le,
        statut="envoyee",
        envoyee_le=_maintenant(),
        envoyee_par=utilisateur.id,
    )
    session.add(enveloppe)
    session.flush()

    a_signer: list[DocumentASigner] = []
    clients_presents: set[int] = set()
    for rang, demande in enumerate(documents):
        doc = lignes[demande.document_id]
        cycle_signature.transitionner(
            session,
            doc,
            "finalise",
            {
                "statut": "envoye_signature",
                # Point de départ du délai de 48 heures (`delai_reflexion`).
                "envoye_signature_le": sa.func.now(),
                "date_limite_signature": expire_le,
                "reference_signature_externe": None,
            },
            "Chaque document de l'enveloppe doit être finalisé avant l'envoi.",
            code="documents_non_finalises",
            details={"documents": [
                {"document_id": str(doc.id), "type": doc.type, "statut": doc.statut}
            ]},
        )
        session.add(
            EnveloppeDocument(
                enveloppe_id=enveloppe.id, document_genere_id=doc.id, ordre=rang
            )
        )
        clients = [signataires[i] for i in demande.signataires]
        clients_presents.update(demande.signataires)
        poses = cycle_signature.poser_signataires(
            session,
            doc.id,
            [ligne_conseiller]
            + [
                {"personne_id": c.personne_id, "nom": c.nom, "email": c.email}
                for c in clients
            ],
        )
        a_signer.append(
            DocumentASigner(
                document_id=doc.id,
                titre=libelle_du_document(session, doc),
                signataires=tuple(
                    (s.email or "").strip().lower() for s in poses if s.email
                ),
            )
        )
    session.flush()
    # Le nom que le client lit dans son e-mail : celui du cabinet du
    # conseiller, jamais celui de l'application.
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    expediteur = cabinet.nom if cabinet and cabinet.nom else EXPEDITEUR_PAR_DEFAUT
    demande = DemandeSignature(
        nom=enveloppe.nom,
        signataires=((ligne_conseiller["nom"], ligne_conseiller["email"]),)
        + tuple(
            (c.nom, c.email)
            for i, c in enumerate(signataires)
            if i in clients_presents
        ),
        documents=tuple(a_signer),
        pieces_jointes=(),
        expediteur=expediteur,
        expire_le=expire_le,
        cabinet_id=cabinet.id if cabinet else None,
    )
    return enveloppe, demande


def expedier(
    session: SessionSql,
    enveloppe: EnveloppeSignature,
    demande: DemandeSignature,
) -> None:
    """APRÈS le commit de l'envoi : le compte Yousign du cabinet, la demande
    (réseau), la référence dans une seconde transaction. Rien ici ne peut
    défaire l'envoi. Sans compte, rien ne part et l'enveloppe se signe à la
    main."""
    service = service_signature_configure(session, demande.cabinet_id)
    if service is None:
        return
    try:
        reference = service.envoyer(demande)
    finally:
        compte_signature._fermer_session(service)
    if reference is not None:
        enveloppe.reference_signature_externe = reference
        session.commit()


# LE REPLI SANS COMPTE SE DIT. Sans compte
# Yousign, l'envoi part en signature constatée à la main ; la
# réponse porte ce signal pour que l'écran invite à brancher Yousign.
# `destination` désigne l'entrée Signature électronique de l'onglet Compte
# des Réglages (posé côté front plus tard). Une PANNE de Yousign, compte
# présent, ne le porte pas.
SIGNAL_NON_CONFIGURE = {
    "code": "non_configure",
    "message": (
        "Aucune signature électronique configurée : les documents se signent "
        "hors outil. Le titulaire du cabinet peut brancher le compte Youtrust "
        "(Yousign) du cabinet dans Réglages, Compte, Signature électronique."
    ),
    "destination": "reglages_yousign",
}

# UN COMPTE À RECONNECTER SE DIT AUSSI : `service_signature_configure`
# ne l'utilise pas, l'envoi part donc en repli comme sans compte, mais
# le titulaire doit savoir QU'IL A un compte, cassé, plutôt que croire qu'il n'en
# a jamais branché.
SIGNAL_A_RECONNECTER = {
    "code": "a_reconnecter",
    "message": (
        "Le compte Youtrust (Yousign) du cabinet est à reconnecter : le titulaire doit "
        "vérifier ses identifiants dans Réglages, Compte, Signature "
        "électronique. En attendant, les documents se signent hors outil."
    ),
    "destination": "reglages_yousign",
}


def signal_signature(session: SessionSql, demande: DemandeSignature) -> dict | None:
    """`SIGNAL_NON_CONFIGURE` sans aucun compte, `SIGNAL_A_RECONNECTER` si le
    compte du cabinet expéditeur est `a_reconnecter`, `None` sinon (compte
    `connecte`, qu'une panne Yousign ponctuelle défasse l'envoi ou non)."""
    compte = (
        compte_signature.compte_du_cabinet(session, demande.cabinet_id)
        if demande.cabinet_id is not None
        else None
    )
    if compte is None:
        return dict(SIGNAL_NON_CONFIGURE)
    if compte.etat == "a_reconnecter":
        return dict(SIGNAL_A_RECONNECTER)
    return None


# --- Les candidats : ce que le wizard montre ------------------------------


def _etat_du_document(document: DocumentGenere | None) -> tuple[str, str | None]:
    if document is None:
        return "a_generer", None
    return {
        "brouillon": ("a_finaliser", "Le document est en brouillon : à finaliser."),
        "finalise": ("pret", None),
        # Le mot du bouton qui le refait, à l'étape Documents de l'assistant :
        # « créer une nouvelle version » ne se trouve nulle part à l'écran.
        "refuse": (
            "refuse",
            "La signature a été refusée : « Nouvelle version » en refait un.",
        ),
        # TROIS ÉTATS ET PAS DEUX : généré = prêt, envoyé = en signature,
        # signé = signé. Les deux derniers statuts retombant sur « parti »,
        # un document SIGNÉ s'afficherait « Envoyé en signature », et l'étape
        # franchie ne se verrait nulle part. Le front les distingue
        # (`BadgeEtatDocument` rend les trois, teintes comprises).
        "envoye_signature": ("parti", "Déjà en signature."),
        "signe": ("signe", "Déjà signé."),
    }[document.statut]


def _dire_les_mentions(
    cabinet: Cabinet | None, type_document: str, doc: DocumentGenere | None, ligne: dict
) -> None:
    """Un document qui partirait sans une mention de son
    pied le dit en une ligne, sans rien bloquer, quand la ligne n'a pas déjà
    un motif plus urgent. Rien après l'envoi : le document est figé."""
    # « À faire » sans motif est voulu (le bouton dit le geste) : l'alerte
    # ne s'y glisse pas.
    if ligne.get("motif") or ligne.get("etat") == "a_faire":
        return
    if doc is not None and doc.statut not in ("brouillon", "finalise"):
        return
    manques = fiche_cabinet.mentions_manquantes(cabinet, type_document)
    if manques:
        # Les libellés en bas de casse au fil de la phrase, sauf un sigle en
        # tête (« SIREN », « N° de police ») : ils restent tels quels.
        en_phrase = [
            fiche_cabinet.Manque(
                m.champ,
                m.libelle
                if m.libelle.split(" ")[0].isupper()
                else m.libelle[0].lower() + m.libelle[1:],
            )
            for m in manques
        ]
        ligne["motif"] = f"Pied sans {fiche_cabinet.phrase(en_phrase)} (Mon cabinet)."


#: Les champs de la fiche cabinet que le DER composé imprime TELS QUELS
#: (échappés, `der._t`), quand ils sont renseignés. Pas le SIREN ni l'ORIAS
#: (regroupés en chiffres à l'impression), ni un montant ou une date (mis en
#: forme) : leur absence du texte ne prouverait rien. La garde
#: `test_portage_documents` compose un DER et vérifie que chacun y figure.
CHAMPS_DER_TELS_QUELS: tuple[str, ...] = (
    "nom_usage", "adresse", "telephone", "email", "rcp_assureur",
    "rcp_numero_police", "reclamation_email", "mediateur_nom",
)
#: La feuille de style d'un DER composé par `rapports/der.py` : un DER né d'un
#: ancien gabarit n'imprime pas forcément ces champs, il n'est pas lu.
_MARQUE_DER_COMPOSE = ".der-liste"
MOTIF_DER_PERIME = (
    "Fiche cabinet modifiée depuis la finalisation : ce DER en porte les "
    "anciennes mentions."
)


def _der_perime(cabinet: Cabinet | None, doc: DocumentGenere) -> bool:
    """Le DER figé imprime-t-il une fiche cabinet qui n'est plus la bonne ?

    Lu sur le TEXTE du document, sans colonne d'horodatage : une valeur
    renseignée de la fiche (`CHAMPS_DER_TELS_QUELS`) qui n'apparaît pas dans le
    contenu figé a changé depuis la composition. `Cabinet.updated_at` ne
    suffit pas : il bouge aussi pour les réglages du bilan, qui ne
    s'impriment pas sur le DER.

    Limite connue : un champ VIDÉ depuis la finalisation (valeur retirée de
    la fiche) ne se voit pas, et les champs mis en forme ne sont pas
    comparés. Plafond : huit champs, ceux qu'un cabinet corrige le plus
    (coordonnées, RC pro, réclamations, médiateur). Évolution possible : une
    empreinte des
    `notifier_modification_der.CHAMPS_DER` posée sur le document à la
    finalisation (migration)."""
    from html import escape

    from app.services.rapports import mentions as mentions_rapports

    contenu = doc.contenu_html or ""
    if cabinet is None or _MARQUE_DER_COMPOSE not in contenu:
        return False
    identite = mentions_rapports.depuis_cabinet(cabinet)
    return any(
        valeur and escape(valeur, quote=False) not in contenu
        for valeur in (getattr(identite, champ) for champ in CHAMPS_DER_TELS_QUELS)
    )


def _dire_le_texte_fige(
    cabinet: Cabinet | None, doc: DocumentGenere | None, ligne: dict
) -> None:
    """Un document FINALISÉ qui n'est pas encore parti dit, sur sa ligne, ce
    que son texte figé porte de faux, sans rien bloquer, quand la ligne n'a
    pas déjà un motif plus urgent (même mécanisme que `_dire_les_mentions`).

    - Un TROU (« À compléter » ou un jeton de gabarit) : « [À compléter] »
      resté dans un brouillon finalisé partirait tel quel chez le client.
    - Un DER dont la fiche cabinet a changé depuis la finalisation
      (`_der_perime`). Un finalisé ne se
      recompose pas et aucun geste ne le refait avant l'envoi : le
      motif dit le fait, il ne promet pas un bouton qui n'existe pas."""
    from app.services.texte import trous

    if doc is None or doc.statut != "finalise" or ligne.get("motif"):
        return
    trou = trous.trou_du_document(trous.texte_du_html(doc.contenu_html))
    if trou is not None:
        ligne["motif"] = f"Texte figé avec « {trou[0][:80]} » : il partirait tel quel."
        return
    if doc.type == "der" and _der_perime(cabinet, doc):
        ligne["motif"] = MOTIF_DER_PERIME


def _dire_la_fiche_cabinet(
    session: SessionSql, personne: Personne, doc: DocumentGenere | None, ligne: dict
) -> None:
    """Le DER est bloqué tant que la fiche du cabinet est incomplète : le
    wizard le dit avant que « Générer » ou « Régénérer » n'échoue en 409
    `cabinet_incomplet`. Sur un brouillon existant, l'état reste « à finaliser »
    mais le motif dit ce qui retient vraiment."""
    if doc is not None and doc.statut != "brouillon":
        return
    manques = fiche_cabinet.manquants_du_cabinet(
        session, session.get(Cabinet, personne.cabinet_id)
    )
    if manques:
        if doc is None:
            ligne["etat"] = "a_faire"
        ligne["motif"] = (
            "Fiche cabinet incomplète : "
            f"{fiche_cabinet.phrase(manques)} (Mon cabinet)."
        )


def _dire_le_bilan_vide(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
    doc: DocumentGenere | None,
    ligne: dict,
) -> None:
    """Un bilan vide ne part pas en signature (garde `bilan_vide` de
    `envoyer`) : la ligne le dit AVANT le clic, comme la fiche
    cabinet le fait pour le DER. Y compris sur un document FINALISÉ - un
    bilan généré sur une fiche jamais remplie - parce
    que « pret » promettrait un envoi que la garde refuse. Un document déjà
    parti, signé ou refusé garde son état : il dit une histoire, pas un
    geste possible."""
    if doc is not None and doc.statut in ("envoye_signature", "signe", "refuse"):
        return
    if bilan_foyer.bilan_commun_rempli(
        bilan_foyer.lire_bilan(session, utilisateur, personne)
    ):
        return
    ligne["etat"] = "a_faire"
    ligne["motif"] = (
        "Bilan patrimonial vide : renseignez la fiche patrimoniale avant de "
        "le faire signer."
    )


def _dernier(documents: list[DocumentGenere], **criteres) -> DocumentGenere | None:
    """Le plus récent des documents de la personne qui répond aux critères
    (liste servie du plus récent au plus ancien)."""
    for doc in documents:
        if all(getattr(doc, cle) == valeur for cle, valeur in criteres.items()):
            return doc
    return None


def _ligne_attendue(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
    type_document: str,
    *,
    documents: list[DocumentGenere],
    cabinet_du_dossier: Cabinet | None,
) -> dict:
    """La ligne d'un document attendu de `personne`, le titulaire de la
    ligne : la personne du dossier, ou un autre membre de son foyer
    (`TYPES_PAR_MEMBRE`). `documents` sont les siens, servis du plus récent au
    plus ancien."""
    ligne = {
        "type": type_document,
        "personne_id": personne.id,
        "libelle": titre_du_document(type_document),
        "document_id": None,
        "etat": "a_generer",
        "motif": None,
    }
    doc = _dernier(documents, type=type_document)
    ligne["document_id"] = doc.id if doc else None
    ligne["etat"], ligne["motif"] = _etat_du_document(doc)
    if type_document == "der":
        _dire_la_fiche_cabinet(session, personne, doc, ligne)
    if type_document == "bilan_patrimonial":
        _dire_le_bilan_vide(session, utilisateur, personne, doc, ligne)
    _dire_le_texte_fige(cabinet_du_dossier, doc, ligne)
    _dire_les_mentions(cabinet_du_dossier, type_document, doc, ligne)
    return ligne


def candidats(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
) -> dict:
    """La vérité du serveur sur ce que l'enveloppe PEUT porter : chaque
    document attendu avec son état et le geste qui le fait avancer, les
    autres documents finalisés, les signataires possibles. Le wizard ne
    décide de rien."""
    # Le bilan du foyer, porté par un autre membre, est celui de la personne
    # aussi : même lecture que la liste des documents.
    membres_du_bilan = bilan_foyer.autres_membres_du_bilan(session, utilisateur, personne)
    documents = list(
        session.execute(
            sa.select(DocumentGenere)
            .where(sa.or_(
                DocumentGenere.personne_id == personne.id,
                sa.and_(
                    DocumentGenere.personne_id.in_(membres_du_bilan),
                    DocumentGenere.type == "bilan_patrimonial",
                ) if membres_du_bilan else sa.false(),
            ))
            .order_by(DocumentGenere.genere_le.desc(), DocumentGenere.id.desc())
        ).scalars()
    )

    attendus: list[dict] = []
    retenus: set[uuid.UUID] = set()
    cabinet_du_dossier = session.get(Cabinet, personne.cabinet_id)
    for type_document in ATTENDUS:
        if type_document == "bilan_patrimonial" and personne.nature == "morale":
            # Une société n'a pas de bilan patrimonial (409 `personne_morale`
            # au serveur) : l'écran ne propose pas un geste qui échoue.
            continue
        ligne = _ligne_attendue(
            session, utilisateur, personne, type_document,
            documents=documents, cabinet_du_dossier=cabinet_du_dossier,
        )
        if ligne["document_id"] is not None:
            retenus.add(ligne["document_id"])
        attendus.append(ligne)

    # LE DER DE CHAQUE MEMBRE DU FOYER : un DER par personne. L'enveloppe est
    # celle du foyer, chaque pièce est remise
    # à son titulaire et se signe par l'un, l'autre ou les deux. Elle vit dans
    # SON dossier (`personne_id` de la ligne) et se génère depuis là ; le
    # wizard la montre ici pour que rien ne parte sans elle.
    if personne.nature != "morale" and personne.foyer_id is not None:
        for membre in bilan_foyer.membres_visibles(session, utilisateur, personne.foyer_id):
            if membre.id == personne.id or membre.nature == "morale":
                continue
            documents_membre = list(
                session.execute(
                    sa.select(DocumentGenere)
                    .where(
                        DocumentGenere.personne_id == membre.id,
                        DocumentGenere.type.in_(TYPES_PAR_MEMBRE),
                    )
                    .order_by(DocumentGenere.genere_le.desc(), DocumentGenere.id.desc())
                ).scalars()
            )
            for type_document in TYPES_PAR_MEMBRE:
                ligne = _ligne_attendue(
                    session, utilisateur, membre, type_document,
                    documents=documents_membre, cabinet_du_dossier=cabinet_du_dossier,
                )
                ligne["libelle"] = (
                    f"{ligne['libelle']} · {nom_affichage_py(membre.prenom, membre.nom)}"
                )
                if ligne["document_id"] is not None:
                    retenus.add(ligne["document_id"])
                attendus.append(ligne)

    autres = [
        {
            "type": doc.type,
            "libelle": libelle_du_document(session, doc),
            "document_id": doc.id,
            "etat": "pret",
            "motif": None,
        }
        for doc in documents
        if doc.statut == "finalise" and doc.id not in retenus
        # Un seul bilan du foyer, l'attendu : un second,
        # créé avant la garde entre membres, ne se propose pas à côté.
        and doc.type != "bilan_patrimonial"
        and doc.type not in TYPES_HORS_ENVELOPPE_CLIENT
    ]
    for ligne in autres:
        _dire_le_texte_fige(
            cabinet_du_dossier, session.get(DocumentGenere, ligne["document_id"]), ligne
        )

    return _composition(session, utilisateur, personne, attendus, autres)


def _composition(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
    attendus: list[dict],
    autres: list[dict],
) -> dict:
    """La réponse des candidats : signataires, conseiller, nom proposé."""
    signataire = signataire_de(session, personne)
    possibles = [{
        "personne_id": uuid.UUID(signataire["personne_id"]),
        "nom": nom_affichage_py(signataire["prenom"], signataire["nom"]),
        "email": signataire["email"] or None,
        "role": "representant" if personne.nature == "morale" else "client",
    }]
    if personne.nature != "morale" and personne.foyer_id is not None:
        for membre in bilan_foyer.membres_visibles(session, utilisateur, personne.foyer_id):
            if membre.id == personne.id:
                continue
            possibles.append({
                "personne_id": membre.id,
                "nom": nom_affichage_py(membre.prenom, membre.nom),
                "email": membre.email or None,
                "role": "conjoint",
            })
    conseiller = cycle_signature.conseiller_de(session, personne, utilisateur)
    nom_client = nom_affichage_py(personne.prenom, personne.nom)
    jour = aujourdhui_paris()
    nom_propose = f"Conformité client - {nom_client} - {jour.strftime('%d/%m/%Y')}"
    return {
        "nom_propose": nom_propose[:120],
        "expire_le_propose": jour + timedelta(days=VALIDITE_PAR_DEFAUT_JOURS),
        "attendus": attendus,
        "autres": autres,
        "signataires_possibles": possibles,
        "conseiller": {
            "nom": nom_affichage_py(conseiller.prenom, conseiller.nom),
            "email": conseiller.email or None,
        },
    }


# --- La lecture --------------------------------------------------------------


def lister(
    session: SessionSql,
    personne_id: uuid.UUID,
    titulaires_visibles: sa.Select | None = None,
) -> list[EnveloppeSignature]:
    """`titulaires_visibles` : les `personne.id` du périmètre de l'appelant
    (`restreindre_au_perimetre`). Une enveloppe signée par la personne mais
    portée par quelqu'un hors de ce périmètre ne se liste pas : son détail
    rendrait 404 au clic."""
    # Les enveloppes que la personne a SIGNEES comptent comme les siennes :
    # après la séparation d'un foyer, le KYC signé par les deux reste porté
    # par un seul. EXISTS et non JOIN : un seul tour par enveloppe, même avec
    # plusieurs documents signés par elle.
    signee_par_elle = (
        sa.select(sa.literal(1))
        .select_from(EnveloppeDocument)
        .join(
            SignataireDocument,
            SignataireDocument.document_genere_id
            == EnveloppeDocument.document_genere_id,
        )
        .where(
            EnveloppeDocument.enveloppe_id == EnveloppeSignature.id,
            SignataireDocument.personne_id == personne_id,
        )
        .exists()
    )
    if titulaires_visibles is not None:
        signee_par_elle = sa.and_(
            signee_par_elle, EnveloppeSignature.personne_id.in_(titulaires_visibles)
        )
    requete = sa.select(EnveloppeSignature).where(
        sa.or_(EnveloppeSignature.personne_id == personne_id, signee_par_elle)
    )
    return list(
        session.execute(
            requete.order_by(
                EnveloppeSignature.envoyee_le.desc(), EnveloppeSignature.id.desc()
            )
        ).scalars()
    )


def element(session: SessionSql, enveloppe: EnveloppeSignature) -> dict:
    """L'enveloppe et ses documents, chacun avec ses signataires, plus
    l'union des signataires (« n sur m documents signés »)."""
    documents = []
    union: dict[str, dict] = {}
    for lien in enveloppe.documents:
        doc = lien.document
        signataires = cycle_signature.signataires_de(session, doc.id)
        libelle = libelle_du_document(session, doc)
        # Le document d'un AUTRE membre du foyer (son DER) porte son nom,
        # comme dans l'assistant : sinon la carte afficherait deux DER qu'on
        # ne distingue pas.
        if doc.personne_id != enveloppe.personne_id:
            membre = session.get(Personne, doc.personne_id)
            if membre is not None:
                libelle = f"{libelle} · {nom_affichage_py(membre.prenom, membre.nom)}"
        documents.append({
            "document_id": doc.id,
            "type": doc.type,
            "libelle": libelle,
            "ordre": lien.ordre,
            "statut": doc.statut,
            "signe_le": doc.signe_le,
            "signataires": [
                {
                    "id": s.id,
                    "personne_id": s.personne_id,
                    "nom": s.nom,
                    "email": s.email,
                    "signe_le": s.signe_le,
                }
                for s in signataires
            ],
        })
        for s in signataires:
            cle = (s.email or "").strip().lower() or f"nom:{s.nom}"
            entree = union.setdefault(cle, {
                "personne_id": s.personne_id,
                "nom": s.nom,
                "email": s.email,
                "documents": 0,
                "signes": 0,
            })
            entree["documents"] += 1
            if s.signe_le is not None:
                entree["signes"] += 1
    en_attente = any(d["statut"] == "envoye_signature" for d in documents)
    return {
        "id": enveloppe.id,
        "personne_id": enveloppe.personne_id,
        "nom": enveloppe.nom,
        "statut": enveloppe.statut,
        "expire_le": enveloppe.expire_le,
        "envoyee_le": enveloppe.envoyee_le,
        "reference_signature_externe": enveloppe.reference_signature_externe,
        "documents": documents,
        "signataires": list(union.values()),
        "en_retard": bool(
            enveloppe.statut == "envoyee"
            and en_attente
            and enveloppe.expire_le is not None
            and enveloppe.expire_le < aujourdhui_paris()
        ),
        # La date de signature la plus ancienne que « Confirmer » accepte :
        # le jour de génération du plus récent document. L'écran en
        # fait le `min` de son champ.
        "date_signature_min": max(
            (horloge.date_paris(lien.document.genere_le) for lien in enveloppe.documents),
            default=None,
        ),
    }


# --- Les gestes de lot -------------------------------------------------------


def _exiger_envoyee(enveloppe: EnveloppeSignature) -> None:
    if enveloppe.statut != "envoyee":
        _refuser(
            "statut_invalide",
            "Seule une enveloppe en attente de signature accepte ce geste.",
            409,
            {"statut": enveloppe.statut},
        )


def _documents_en_attente(enveloppe: EnveloppeSignature) -> list[DocumentGenere]:
    return [
        lien.document
        for lien in enveloppe.documents
        if lien.document.statut == "envoye_signature"
    ]


def confirmer(
    session: SessionSql,
    enveloppe: EnveloppeSignature,
    jour: date,
    acteur_id: uuid.UUID | None = None,
) -> None:
    """Confirmation EN BLOC de chaque document encore en attente :
    le conseiller déclare tout signé à cette date. La conclusion de chaque
    document conclut ; l'enveloppe conclut derrière. `acteur_id` : qui confirme, au nom de qui la signature
    s'inscrit."""
    _exiger_envoyee(enveloppe)
    horloge.refuser_signature_avant_generation(
        jour,
        [document.genere_le for document in _documents_en_attente(enveloppe)],
        "date_signature",
    )
    for document in _documents_en_attente(enveloppe):
        cycle_signature.transitionner(
            session, document, "envoye_signature",
            {"statut": "signe", "signe_le": jour, "signature_constatee_par": acteur_id},
            "Le document doit être envoyé en signature avant confirmation.",
        )
        cycle_signature.constater_le_reste(session, document.id, jour)
        cycle_signature.conclure_enveloppe(session, document)
    session.flush()


def refuser(session: SessionSql, enveloppe: EnveloppeSignature) -> None:
    """Un refus sur l'enveloppe refuse chaque document en attente : le
    conseiller en refait une nouvelle version."""
    _exiger_envoyee(enveloppe)
    for document in _documents_en_attente(enveloppe):
        cycle_signature.transitionner(
            session, document, "envoye_signature", {"statut": "refuse"},
            "Le document doit être envoyé en signature avant refus.",
        )
    enveloppe.statut = "refusee"
    session.flush()


def annuler(session: SessionSql, enveloppe: EnveloppeSignature) -> str | None:
    """Chaque document REDEVIENT FINALISÉ (il n'a pas changé, il
    peut repartir), échéance et signataires effacés.
    Rend la référence du prestataire pour que l'appelant l'annule chez lui
    APRÈS le commit."""
    _exiger_envoyee(enveloppe)
    for document in _documents_en_attente(enveloppe):
        cycle_signature.transitionner(
            session, document, "envoye_signature",
            {
                "statut": "finalise",
                "reference_signature_externe": None,
                "date_limite_signature": None,
            },
            "Seul un document envoyé en signature peut voir son envoi annulé.",
        )
        session.execute(
            sa.delete(SignataireDocument).where(
                SignataireDocument.document_genere_id == document.id
            )
        )
    enveloppe.statut = "annulee"
    session.flush()
    return enveloppe.reference_signature_externe


def annuler_chez_le_prestataire(
    session: SessionSql, utilisateur: Utilisateur, references: list[str]
) -> None:
    """Annule chez Yousign les demandes dont l'annulation est ACQUISE chez
    nous (commit fait), au mieux : l'adaptateur ne lève jamais.

    Une seule écriture pour les deux gestes d'annulation, l'enveloppe et le
    document seul : sans elle, le client pourrait encore signer chez Yousign
    un document retiré.

    Limite connue : le compte est celui du cabinet de QUI annule. Plafond :
    un utilisateur de plusieurs cabinets qui annule l'envoi d'un autre
    cabinet parle au mauvais compte, et l'annulation chez Yousign échoue (au
    mieux, sans effet chez nous). Évolution possible : stocker le cabinet
    expéditeur sur l'enveloppe."""
    references = [r for r in references if r]
    if not references:
        return
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    service = service_signature_configure(session, cabinet.id if cabinet else None)
    if service is None:
        return
    try:
        for reference in references:
            service.annuler(reference)
    finally:
        compte_signature._fermer_session(service)


def premier_document_a_relancer(enveloppe: EnveloppeSignature, session: SessionSql):
    """Le premier document de l'enveloppe dont un signataire avec adresse
    attend encore : c'est lui que la relance nomme."""
    _exiger_envoyee(enveloppe)
    for document in _documents_en_attente(enveloppe):
        for s in cycle_signature.signataires_de(session, document.id):
            if s.signe_le is None and s.email:
                return document
    return None
