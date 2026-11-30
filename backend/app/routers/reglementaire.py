"""Dossier réglementaire : DER, lettre de mission, KYC et documents
composés du client."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import sqlalchemy as sa
from fastapi import APIRouter, File, Response, UploadFile
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session as SessionSql

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.crm import Personne
from app.models.emails import EmailProgramme
from app.models.organisation import Cabinet, Utilisateur
from app.models.reglementaire import DocumentGenere as DocumentGenereModele
from app.models.reglementaire import DossierReglementaire as DossierReglementaireModele
from app.models.reglementaire import (
    EnveloppeDocument,
    EnveloppeSignature,
    SignataireDocument,
)
from app.schemas.cabinet import ConditionsMissionCif, conditions_valides
from app.schemas.reglementaire import (
    ConfirmerSignatureCorps,
    CreerDocumentGenereCorps,
    DossierReglementaireCorps,
    EditerContenuCorps,
    ElementDocumentGenere,
    ListeDocumentsGeneres,
    MissionCifClient,
)
from app.routers.mails import EnvoyeurDep
from app.services import (
    documents_a_mettre_a_jour,
    depot_fichier,
    relance_signature,
    relecture_signatures,
    securite_fichiers,
    enveloppe_signature,
    bilan_foyer,
    cycle_signature,
    stockage_documents,
)
from app.services import horloge
from app.services.personnes import nom_affichage_py, personne_du_perimetre, restreindre_au_perimetre
from app.services.rapports import (
    bilan, convention_rto, der, donnees_bilan, donnees_convention_rto, donnees_der,
    donnees_lcb_ft, donnees_lettre_mission, formats, lettre_mission, rapport_lcb_ft,
)
from app.services.reglementaire import (
    creer_document_genere,
    exiger_fiche_cabinet_complete,
    finaliser_document,
)
from app.services.emails import exiger_envoi_immediat_possible
from app.services.securite_fichiers import entete_disposition
router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

# Même plafond que la fiche patrimoniale (`fiche_patrimoniale.py`) : les deux
# JSONB à forme fermée du repo suivent la même doctrine.
TAILLE_MAX_OCTETS = 500 * 1024

# Convention de ce fichier (comme prospects.py) : les
# helpers internes prennent des types SQLAlchemy/Pydantic bruts
# (SessionSql, Utilisateur), jamais les alias `SessionDep`/`UtilisateurDep`
# réservés à l'injection de dépendances FastAPI des handlers de route.


def _refuser_si_dossier_perime(
    session: SessionSql, personne_id: uuid.UUID, corps: DossierReglementaireCorps
) -> None:
    """Verrou optimiste du dossier réglementaire.

    Même patron que la fiche patrimoniale (`fiche_patrimoniale.py`), pour
    la même raison : le `PUT` remplace le document ENTIER.
    Un écran qui écrit sur une version qu'il n'a pas lue n'écrase pas des
    champs, il écrase un document. Deux onglets ouverts, deux
    enregistrements, et la première saisie disparaissait sans un mot - alors
    que le `GET` rendait déjà `updated_at`.

    La version servie est l'horodatage de la ligne, ou `None` quand il n'y a
    pas encore de ligne : exactement ce que la lecture rend, sinon le verrou
    refuserait des écritures légitimes. Un seul champ ici, là où la fiche en
    compare deux : le dossier n'a pas de ligne de référence qui se déplace,
    il vit sur la personne et sur elle seule.

    Optimiste, et pas un verrou de transaction : la ligne n'est pas prise en
    `for update`. Deux enregistrements qui se croisent à la milliseconde
    passent donc tous les deux (l'upsert plus bas les tient sans 500) et le
    second gagne, comme avant. Ce que cette garde ferme est l'écran PÉRIMÉ,
    qui écrit des minutes après avoir lu - le cas des deux onglets, et le
    seul qui faisait perdre une saisie.
    """
    dossier = session.get(DossierReglementaireModele, personne_id)
    servie = dossier.updated_at if dossier is not None else None
    if corps.updated_at == servie:
        return
    raise ErreurApi(
        "dossier_perime",
        "Ce dossier a changé depuis son chargement. Rechargez-le avant "
        "d'enregistrer : en l'état, cet enregistrement effacerait ce qui a "
        "été saisi entre-temps.",
        409,
    )


def _document_du_perimetre(
    session: SessionSql, utilisateur: Utilisateur, document_id: uuid.UUID
) -> DocumentGenereModele:
    requete = restreindre_au_perimetre(
        session,
        sa.select(DocumentGenereModele)
        .join(Personne, DocumentGenereModele.personne_id == Personne.id)
        .where(DocumentGenereModele.id == document_id),
        utilisateur,
    )
    document = session.execute(requete).scalar_one_or_none()
    if document is None:
        raise introuvable("Document introuvable.")
    return document


def _transition_document(
    session: SessionSql,
    document: DocumentGenereModele,
    statut_attendu: str,
    valeurs: dict,
    message: str,
) -> DocumentGenereModele:
    """L'UPDATE conditionnel vit dans `cycle_signature.transitionner`
    (pour que l'enveloppe le partage, sans commit).
    Ici, le geste unitaire : la transition puis son commit."""
    cycle_signature.transitionner(session, document, statut_attendu, valeurs, message)
    session.commit()
    session.refresh(document)
    return document


def element_document(
    session: SessionSql,
    document: DocumentGenereModele,
    signataires: list[SignataireDocument] | None = None,
    avec_contenu: bool = True,
) -> dict:
    """Comme partout ailleurs dans ce repo (`fiche_patrimoniale.py`,
    `prospects.py`), un routeur ne retourne jamais un objet ORM sous un
    `response_model` Pydantic : `ElementDocumentGenere` n'a pas
    `from_attributes`, la sérialisation échouerait. On construit le dict à
    la main, ici une seule fois pour toutes les routes de ce fichier.

    `signataires` se passe quand l'appelant les a déjà chargés (liste de
    documents : une requête pour tous, jamais une par ligne)."""
    lignes = (
        cycle_signature.signataires_de(session, document.id)
        if signataires is None
        else signataires
    )
    return {
        "id": document.id,
        "personne_id": document.personne_id,
        "type": document.type,
        # Nul dans la LISTE (`avec_contenu=False`) : chaque document
        # composé pèse environ 580 Ko de HTML
        # (polices en base64), et la liste d'une fiche en transportait autant
        # que de documents à chaque ouverture. Le contenu se lit document par
        # document (`GET /documents-reglementaires/{id}`).
        "contenu_html": document.contenu_html if avec_contenu else None,
        "statut": document.statut,
        "genere_le": document.genere_le,
        "finalise_le": document.finalise_le,
        "signe_le": document.signe_le,
        "date_limite_signature": document.date_limite_signature,
        "exemplaire_signe_depose_le": document.exemplaire_signe_depose_le,
        # Le dépôt de l'exemplaire signé se propose sur une signature
        # CONSTATÉE À LA MAIN (`signature_constatee_par`) qui n'a pas encore
        # le sien : une signature rapatriée du prestataire a déjà le PDF signé.
        # Limite connue : une signature constatée avant la migration 0174 n'a
        # pas d'auteur et ne se voit pas proposer le dépôt (la route
        # l'accepte). Évolution possible : lire la présence du PDF signé au
        # coffre si le cas se pose.
        "depot_exemplaire_possible": (
            document.statut == "signe"
            and document.exemplaire_signe_depose_le is None
            and document.signature_constatee_par is not None
        ),
        "signataires": [
            {
                "id": ligne.id,
                "personne_id": ligne.personne_id,
                "nom": ligne.nom,
                "email": ligne.email,
                "signe_le": ligne.signe_le,
            }
            for ligne in lignes
        ],
        "nb_signes": sum(1 for ligne in lignes if ligne.signe_le is not None),
        "nb_signataires": len(lignes),
        "en_retard": cycle_signature.en_retard(document, lignes),
        "a_mettre_a_jour": documents_a_mettre_a_jour.document_a_mettre_a_jour(
            session, document
        ),
    }


TYPE_BILAN = "bilan_patrimonial"

MESSAGE_BILAN_MORALE = (
    "Le bilan patrimonial est un document de personne physique : état civil, "
    "foyer, retraite, objectifs de vie. Une société a son bilan d'entreprise "
    "sur sa fiche."
)


def _bilan_compose(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> str:
    """Le bilan patrimonial mis en page, composé ici et non rendu d'un
    gabarit.

    **Pourquoi il sort du chemin des gabarits** : le document fait huit à
    douze feuilles selon le client, et sa longueur dépend de ses données -
    quatre biens ou zéro, dix lignes de revenu ou deux.
    `services/rapports/pagination.py` mesure les blocs dans Chromium et les
    répartit ; un gabarit Jinja rendu dans une page shell n'a aucune
    pagination, et le navigateur couperait au milieu d'un tableau, jusqu'à
    tronquer des pages.

    Le moteur de documents, lui, n'est pas touché : `creer_document_genere`
    accepte un `contenu_html` fourni et saute alors la recherche de gabarit.
    Aucune `template_version` n'est
    attachée, ce qui est honnête - ce document ne descend d'aucune version
    publiée.

    Le bloc « ce qui reste à compléter » n'y entre JAMAIS : c'est ce
    contenu-là qui est figé, imprimé et signé.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    # UNE SOCIÉTÉ N'A PAS DE BILAN PATRIMONIAL : le document parle de
    # retraite, de foyer et d'objectifs de vie. Même refus que l'aperçu, et
    # pour la même raison - celui-ci
    # se fige et se signe.
    if personne.nature == "morale":
        raise ErreurApi("personne_morale", MESSAGE_BILAN_MORALE, 409)
    return bilan.construire_html(
        donnees_bilan.rassembler(session, utilisateur, personne)
    )


TYPE_DER = "der"


def _der_compose(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> str:
    """Le document d'entrée en relation mis en page, composé en code
    comme le bilan patrimonial.

    Sa matière est la fiche réglementaire du cabinet : la garde de
    complétude tombe ICI, avant de composer, parce que composer un DER à
    trous pour le refuser ensuite coûterait un rendu Chromium pour rien
    (`creer_document_genere` la rejoue, c'est elle qui fait foi).
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    exiger_fiche_cabinet_complete(session, personne)
    return der.construire_html(
        donnees_der.rassembler(session, utilisateur, personne)
    )


TYPE_LETTRE_MISSION = "lettre_mission"
TYPE_CONVENTION_RTO = "convention_rto"
TYPE_RAPPORT_LCB_FT = "rapport_lcb_ft"

# DEUX DOCUMENTS DE PLUS SORTENT DU CHEMIN DES GABARITS : la
# lettre de mission et le rapport LCB-FT naissaient d'un gabarit
# creux de démonstration (90 à 100 caractères) alors qu'ils partent en
# signature. Même doctrine que le DER : composés en code.


def _lettre_mission_compose(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> str:
    """La lettre de mission mise en page. Sa matière est
    la fiche réglementaire du cabinet : même garde de complétude que le
    DER, ICI, avant de composer - une lettre de mission qui imprimerait un
    blanc à la place de l'ORIAS ou du médiateur n'en est pas une."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    exiger_fiche_cabinet_complete(session, personne)
    return lettre_mission.construire_html(
        donnees_lettre_mission.rassembler(session, utilisateur, personne)
    )


def _convention_rto_compose(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> str:
    """La convention de réception-transmission d'ordres. Réservée aux
    cabinets CIF (422 `statut_cif_requis`, avant tout), puis même garde de
    complétude que la lettre de mission."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    donnees_convention_rto.exiger_statut_cif(session, personne)
    exiger_fiche_cabinet_complete(session, personne)
    return convention_rto.construire_html(
        donnees_convention_rto.rassembler(session, utilisateur, personne)
    )


def _rapport_lcb_ft_compose(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> str:
    """Le rapport de vigilance LCB-FT du client. AUCUNE
    garde de complétude : ce document CONSTATE l'état du dossier, et ce qui
    manque (contrôle jamais figé, criblage impossible) s'y dit en toutes
    lettres plutôt que de bloquer le constat."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    return rapport_lcb_ft.construire_html(
        donnees_lcb_ft.rassembler_client(session, utilisateur, personne)
    )


@dataclass(frozen=True)
class DocumentCompose:
    """LA DÉCLARATION D'UN DOCUMENT COMPOSÉ : son
    composeur. Les composeurs se lisent au moment de l'appel, les tests
    peuvent les doubler."""

    composer: Callable[..., str]


DOCUMENTS_COMPOSES: dict[str, DocumentCompose] = {
    TYPE_BILAN: DocumentCompose(lambda s, u, p: _bilan_compose(s, u, p)),
    TYPE_DER: DocumentCompose(lambda s, u, p: _der_compose(s, u, p)),
    TYPE_LETTRE_MISSION: DocumentCompose(lambda s, u, p: _lettre_mission_compose(s, u, p)),
    TYPE_CONVENTION_RTO: DocumentCompose(lambda s, u, p: _convention_rto_compose(s, u, p)),
    TYPE_RAPPORT_LCB_FT: DocumentCompose(lambda s, u, p: _rapport_lcb_ft_compose(s, u, p)),
}
TYPES_COMPOSES = tuple(DOCUMENTS_COMPOSES)


def _contenu_compose(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne_id: uuid.UUID,
    type_document: str,
) -> str | None:
    """Les documents COMPOSÉS partent de leur mise en page, jamais d'un
    gabarit ; les autres rendent le gabarit publié ou démarrent vides."""
    declaration = DOCUMENTS_COMPOSES.get(type_document)
    if declaration is None:
        return None
    return declaration.composer(session, utilisateur, personne_id)


@router.get("/personnes/{personne_id}/der/apercu")
def apercu_du_der(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Le DER tel qu'il sera généré, en HTML, sans rien créer : le
    conseiller le relit avant de le figer. 409 `cabinet_incomplet` tant que
    la fiche du cabinet ne permet pas de l'imprimer. La transaction est
    refermée AVANT la mise en page : la mesure des feuilles passe par
    Chromium, la composition ne lit plus la base."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    exiger_fiche_cabinet_complete(session, personne)
    donnees = donnees_der.rassembler(session, utilisateur, personne)
    session.commit()
    return {"contenu_html": der.construire_html(donnees)}


def _mission_cif(session: SessionSql, personne: Personne) -> dict:
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    dossier = session.get(DossierReglementaireModele, personne.id)
    cif = cabinet is not None and cabinet.agrement_cif
    return {
        "cabinet_cif": cif,
        "conseil_cif_independant": cabinet.conseil_cif_independant if cif else None,
        # Une valeur stockée invalide vaut absente (`conditions_valides`) :
        # l'écran repart des conditions du cabinet, sans 500.
        "conditions_cabinet": conditions_valides(cabinet.conditions_mission_cif) if cif else None,
        "conditions_client": (
            conditions_valides((dossier.donnees or {}).get("mission_cif")) if dossier else None
        ),
    }


@router.get("/personnes/{personne_id}/mission-cif", response_model=MissionCifClient)
def lire_mission_cif(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Les conditions de la mission CIF du client et celles du cabinet, qui
    pré-remplissent l'écran avant la génération de la lettre de mission."""
    return _mission_cif(session, personne_du_perimetre(session, utilisateur, personne_id))


@router.put("/personnes/{personne_id}/mission-cif", response_model=MissionCifClient)
def ecrire_mission_cif(
    personne_id: uuid.UUID,
    corps: ConditionsMissionCif,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """Les conditions retenues pour CE client, conservées dans son dossier
    (`donnees["mission_cif"]`) : la lettre de mission les préfère à celles
    du cabinet. Seule cette clé est écrite, le reste du dossier ne bouge pas."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    if cabinet is None or not cabinet.agrement_cif:
        raise ErreurApi(
            "statut_cif_requis",
            "Les conditions de la mission CIF sont réservées aux cabinets CIF.",
            422,
        )
    # Article L. 541-8-1 du Code monétaire et financier, même règle qu'à la
    # composition de la lettre (`donnees_lettre_mission.conditions_mission`).
    if cabinet.conseil_cif_independant is True and corps.mode_remuneration != "honoraires":
        raise ErreurApi(
            "champs_invalides",
            "Un conseil indépendant n'est rémunéré que par honoraires.",
            422,
            {"mode_remuneration": "un conseil indépendant n'est rémunéré que par honoraires"},
        )
    # La ligne créée si elle manque, sans conflit possible (deux premières
    # écritures simultanées ne tombent pas en IntegrityError), puis
    # verrouillée : l'écriture concurrente d'une autre clé du dossier attend
    # au lieu d'être écrasée par la copie lue ici.
    session.execute(
        pg_insert(DossierReglementaireModele)
        .values(personne_id=personne.id, donnees={})
        .on_conflict_do_nothing(index_elements=["personne_id"])
    )
    dossier = session.execute(
        sa.select(DossierReglementaireModele)
        .where(DossierReglementaireModele.personne_id == personne.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    # Nouveau dict : la mutation en place d'un JSONB ne se détecte pas.
    dossier.donnees = {**(dossier.donnees or {}), "mission_cif": corps.model_dump()}
    session.commit()
    return _mission_cif(session, personne)


@router.post(
    "/personnes/{personne_id}/documents-reglementaires",
    response_model=ElementDocumentGenere,
    status_code=201,
)
def creer_document(
    personne_id: uuid.UUID,
    corps: CreerDocumentGenereCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    personne_du_perimetre(session, utilisateur, personne_id)
    document = creer_document_genere(
        session, utilisateur, personne_id, corps.type, utilisateur.id,
        composer=(
            (lambda: _contenu_compose(session, utilisateur, personne_id, corps.type))
            if corps.type in TYPES_COMPOSES
            else None
        ),
    )
    return element_document(session, document)


@router.get(
    "/personnes/{personne_id}/documents-reglementaires",
    response_model=ListeDocumentsGeneres,
)
def lister_documents(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    # LE BILAN DU FOYER SE LIT DEPUIS CHAQUE MEMBRE : finalisé
    # depuis la fiche du conjoint, il n'apparaissait pas ici, et la carte
    # proposait d'en générer un second.
    membres = bilan_foyer.autres_membres_du_bilan(session, utilisateur, personne)
    elements = session.execute(
        sa.select(DocumentGenereModele)
        .where(sa.or_(
            DocumentGenereModele.personne_id == personne_id,
            sa.and_(
                DocumentGenereModele.personne_id.in_(membres),
                DocumentGenereModele.type == "bilan_patrimonial",
            ) if membres else sa.false(),
            # Ce que la personne a SIGNE (un bilan à deux, porté par
            # l'autre après la séparation du foyer). IN et non JOIN : pas de
            # doublon quand elle est aussi titulaire.
            DocumentGenereModele.id.in_(
                sa.select(SignataireDocument.document_genere_id).where(
                    SignataireDocument.personne_id == personne_id
                )
            ),
        ))
        # Départage sur `id` : `genere_le` a pour
        # défaut `now()` = `transaction_timestamp()`, deux documents créés
        # dans la même transaction partagent donc la même valeur et l'ordre
        # promis deviendrait celui du plan Postgres.
        .order_by(
            DocumentGenereModele.genere_le.desc(), DocumentGenereModele.id.desc()
        )
    ).scalars().all()
    # Les signataires en UNE requête pour toute la liste : un appel par ligne
    # ferait N+1 sur l'écran qui les affiche justement tous.
    signataires: dict[uuid.UUID, list[SignataireDocument]] = {}
    if elements:
        for ligne in session.execute(
            sa.select(SignataireDocument)
            .where(
                SignataireDocument.document_genere_id.in_([d.id for d in elements])
            )
            .order_by(
                SignataireDocument.created_at.asc(), SignataireDocument.id.asc()
            )
        ).scalars():
            signataires.setdefault(ligne.document_genere_id, []).append(ligne)
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    return {
        "elements": [
            element_document(session, d, signataires.get(d.id, []), avec_contenu=False)
            for d in elements
        ],
        # L'écran des documents ne propose la lettre CIF et la convention RTO
        # qu'à un cabinet CIF : il le lit ici, sans requête de plus.
        "cabinet_cif": bool(cabinet and cabinet.agrement_cif),
    }


@router.get(
    "/documents-reglementaires/{document_id}", response_model=ElementDocumentGenere
)
def lire_document(
    document_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    document = _document_du_perimetre(session, utilisateur, document_id)
    return element_document(session, document)


@router.patch(
    "/documents-reglementaires/{document_id}", response_model=ElementDocumentGenere
)
def editer_document(
    document_id: uuid.UUID,
    corps: EditerContenuCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    document = _document_du_perimetre(session, utilisateur, document_id)
    return element_document(
        session,
        _transition_document(
            session,
            document,
            "brouillon",
            {"contenu_html": corps.contenu_html},
            "Le document ne peut plus être édité (déjà finalisé).",
        ),
    )


@router.post(
    "/documents-reglementaires/{document_id}/finaliser",
    response_model=ElementDocumentGenere,
)
def finaliser(
    document_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    document = _document_du_perimetre(session, utilisateur, document_id)
    return element_document(session, finaliser_document(session, document))


@router.post(
    "/documents-reglementaires/{document_id}/recomposer",
    response_model=ElementDocumentGenere,
)
def recomposer(
    document_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Recompose un BROUILLON de document COMPOSÉ (DER, bilan) depuis les
    données du moment.

    Vu au navigateur : un brouillon de DER né vide avant le composeur ne se
    finalisait pas (« aucun texte à rendre ») et rien ne le régénérait, le
    wizard d'enveloppe ne proposant que « Finaliser ». Un brouillon n'engage
    rien : on le réécrit. Un document finalisé, lui, ne se recompose jamais
    (valeur probante)."""
    document = _document_du_perimetre(session, utilisateur, document_id)
    if document.statut != "brouillon":
        raise ErreurApi(
            "statut_invalide",
            "Seul un brouillon se recompose : ce document est figé.",
            409,
            {"statut": document.statut},
        )
    if document.type not in TYPES_COMPOSES:
        raise ErreurApi(
            "champs_invalides",
            "Ce document n'est pas composé : il se rédige dans l'éditeur.",
            422,
            {"type": document.type},
        )
    document.contenu_html = _contenu_compose(
        session, utilisateur, document.personne_id, document.type
    )
    session.commit()
    return element_document(session, document)


@router.get("/documents-reglementaires/{document_id}/pdf")
def telecharger_pdf(
    document_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    document = _document_du_perimetre(session, utilisateur, document_id)
    # Même geste que `finaliser_document` : la transaction de lecture ouverte
    # par le contrôle de périmètre est refermée avant l'aller-retour Storage,
    # sinon une connexion du pool reste immobilisée sur un appel réseau (pool
    # par défaut : 5 + 10 overflow, et un PDF est plus souvent téléchargé
    # qu'il n'est finalisé). Rien n'est en attente d'écriture ici : ce commit
    # ne valide rien, il ferme une lecture.
    # Le nom du fichier est composé AVANT la fermeture de la lecture : après le
    # commit, lire la personne rouvrirait une transaction pour un libellé.
    nom_fichier = _nom_pdf(session, document)
    # Relevé pour la même raison, et pas lu plus bas : après le commit,
    # `document.finalise_le` rouvrirait une transaction pour un booléen.
    finalise = document.finalise_le is not None
    session.commit()
    # LA VERSION LA PLUS OFFICIELLE : le PDF signé rapatrié du
    # prestataire quand il existe, la finalisation sinon. Le nom l'annonce
    # (suffixe `-signe`) : dans un dossier de téléchargement, les deux
    # versions du même document doivent se distinguer.
    lecture = stockage_documents.lire_pdf_officiel(document_id)
    if lecture is None:
        # DEUX CAUSES, ET ELLES NE SE DISENT PAS PAREIL.
        # `lire_pdf_officiel` rend `None` pour « aucun PDF n'a encore été
        # produit » ET pour « l'objet Storage a disparu », et l'appelant ne
        # retenait que la première : une ligne affichée « DER - Signé le
        # 09 août 2026 » rendait « document pas encore finalisé » au clic.
        # Un document signé est nécessairement finalisé, et le conseiller
        # partait chercher un brouillon qui n'existe pas. Le statut de la
        # ligne, lui, dit laquelle des deux causes il a devant lui.
        if not finalise:
            raise introuvable("PDF non disponible : document pas encore finalisé.")
        raise introuvable(
            "PDF introuvable : ce document est finalisé, mais son fichier "
            "n'est plus dans le coffre. Signalez-le, il ne se régénère pas."
        )
    contenu, signe = lecture
    if signe:
        nom_fichier = nom_fichier.removesuffix(".pdf") + "-signe.pdf"
    return Response(
        content=contenu,
        media_type="application/pdf",
        headers={"Content-Disposition": entete_disposition(nom_fichier)},
    )


@router.post(
    "/documents-reglementaires/{document_id}/exemplaire-signe",
    response_model=ElementDocumentGenere,
)
def deposer_exemplaire_signe(
    document_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    fichier: UploadFile = File(...),
) -> dict:
    """L'EXEMPLAIRE SIGNÉ D'UNE SIGNATURE HORS OUTIL : la version signée
    fait foi dès qu'elle existe.

    Sans compte Yousign, le document se signe sur papier et la signature se
    confirme à la main : le seul dépôt possible était le Drive, « Sans
    type », sans lien avec le document, et « Signé » servait le PDF non signé.
    Le scan rejoint ici la clé du PDF rapatrié du prestataire
    (`stockage_documents.enregistrer_pdf_signe`) : `GET .../pdf`, le Drive du
    client et l'archive du contrat le servent dès lors comme la version
    officielle, sans autre changement.

    UNE FOIS, ET SUR UN DOCUMENT SIGNÉ SEULEMENT : un document signé ne se
    modifie plus, son exemplaire non plus. Un second dépôt, ou un dépôt sur
    un document dont le prestataire a déjà rapatrié l'exemplaire, sort en
    409. Qui a déposé et quand se gardent (`exemplaire_signe_depose_par`)."""
    document = _document_du_perimetre(session, utilisateur, document_id)
    if document.statut != "signe":
        raise ErreurApi(
            "statut_invalide",
            "Seul un document signé reçoit son exemplaire signé.",
            409,
        )
    # Sans aplatissement : il détruirait la signature ; le refus ci-dessous
    # tient lieu de contrôle.
    contenu, mime, _extension = depot_fichier.controler_et_lire(
        fichier, aplatir_pdf_actif=False
    )
    if mime != "application/pdf":
        raise ErreurApi(
            "champs_invalides",
            "L'exemplaire signé se dépose en PDF.",
            422,
            {"fichier": "PDF attendu"},
        )
    # LE MÊME CONTRÔLE QU'AU PORTAIL : cet exemplaire devient le PDF
    # que le Drive du client lui sert. Un script, un lancement ou un fichier
    # embarqué s'ouvriraient chez lui ; un PDF qui ne se laisse pas inspecter
    # se refuse par prudence. Sous-processus borné, hors de la requête.
    verdict = securite_fichiers.verdict_pdf_borne(contenu)
    if verdict != securite_fichiers.VERDICT_SAIN:
        raise ErreurApi(
            "champs_invalides",
            "Ce PDF embarque un programme ou un fichier, ou ne se laisse pas "
            "vérifier : enregistrez-le de nouveau en "
            "PDF (Imprimer, puis Enregistrer au format PDF) et déposez cette copie.",
            422,
            {"fichier": "PDF non vérifiable"},
        )
    # Ligne verrouillée : deux dépôts simultanés ne passent pas tous les deux
    # la garde ci-dessous (le second attend, puis lit le dépôt du premier).
    session.refresh(document, with_for_update=True)
    if (
        document.exemplaire_signe_depose_le is not None
        or stockage_documents.lire_pdf_signe(document.id) is not None
    ):
        raise ErreurApi(
            "exemplaire_deja_depose",
            "Ce document a déjà son exemplaire signé : un document signé ne "
            "se modifie plus.",
            409,
        )
    # Storage AVANT la ligne, même ordre que les pièces du dossier : un objet
    # sans ligne n'est qu'un déchet, une ligne sans objet mentirait.
    stockage_documents.enregistrer_pdf_signe(document.id, contenu)
    document.exemplaire_signe_depose_par = utilisateur.id
    document.exemplaire_signe_depose_le = datetime.now(timezone.utc)
    session.commit()
    # Le texte de l'exemplaire est lu comme celui d'un PDF rapatrié : un trou
    # se dit dans la cloche de qui dépose, sans rien refuser.
    from app.services.relecture_signatures import signaler_un_trou_signe

    personne = session.get(Personne, document.personne_id)
    signaler_un_trou_signe(
        session, document.id, contenu,
        personne.cabinet_id if personne is not None else None,
        destinataire=utilisateur.id,
    )
    return element_document(session, document)


def _nom_pdf(session: SessionSql, document: DocumentGenereModele) -> str:
    """« bilan-patrimonial-camille-roux-2026-08-25.pdf ».

    La route servait son PDF sans `Content-Disposition` : le front ouvrait un
    onglet, le nom n'existait nulle part, et depuis qu'il télécharge
    (`lib/telechargement.ts`) tous les documents d'un client tomberaient sous
    le même repli. Le type est déjà un identifiant lisible, la date est celle
    qui a figé le document.
    """
    # Le jour de PARIS : `.date()` rendait le jour UTC.
    jour = horloge.date_paris(document.finalise_le or document.genere_le)
    personne = session.get(Personne, document.personne_id)
    client = (
        nom_affichage_py(personne.prenom, personne.nom) if personne is not None else None
    )
    return formats.nom_de_fichier(
        document.type.replace("_", "-"), client, jour
    )


@router.post(
    "/documents-reglementaires/{document_id}/signature/confirmer",
    response_model=ElementDocumentGenere,
)
def confirmer_signature(
    document_id: uuid.UUID,
    corps: ConfirmerSignatureCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    document = _document_du_perimetre(session, utilisateur, document_id)
    horloge.refuser_date_future(corps.date_signature, "date_signature")
    if document.statut == "envoye_signature":
        # Sur un document qui n'est pas en signature, le refus est celui du
        # statut (409, ci-dessous), pas celui de la date.
        horloge.refuser_signature_avant_generation(
            corps.date_signature, [document.genere_le], "date_signature"
        )
    document = _transition_document(
        session,
        document,
        "envoye_signature",
        {
            "statut": "signe",
            "signe_le": corps.date_signature,
            # Qui atteste la signature.
            "signature_constatee_par": utilisateur.id,
        },
        "Le document doit être envoyé en signature avant confirmation.",
    )
    # Repli manuel EN BLOC : le conseiller déclare le document signé,
    # donc toutes les signatures attendues le sont, à cette date. Le compteur
    # ne ment pas. La voie fine reste la confirmation signataire par
    # signataire.
    cycle_signature.constater_le_reste(session, document.id, corps.date_signature)
    cycle_signature.conclure_enveloppe(session, document)
    session.commit()
    return element_document(session, document)


@router.post(
    "/documents-reglementaires/{document_id}/signature/refuser",
    response_model=ElementDocumentGenere,
)
def refuser_signature(
    document_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    document = _document_du_perimetre(session, utilisateur, document_id)
    document = _transition_document(
        session,
        document,
        "envoye_signature",
        {"statut": "refuse"},
        "Le document doit être envoyé en signature avant refus.",
    )
    cycle_signature.conclure_enveloppe(session, document)
    session.commit()
    return element_document(session, document)


@router.post(
    "/documents-reglementaires/{document_id}/signature/annuler",
    response_model=ElementDocumentGenere,
)
def annuler_envoi_en_signature(
    document_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """ANNULER un envoi en signature. Une adresse fausse,
    un signataire qui change, un contenu à reprendre : sans ce geste, le
    seul chemin était d'attendre un refus ou l'échéance.

    Le document REDEVIENT FINALISÉ : il n'a pas changé, il peut repartir
    tel quel après correction des signataires (chaque envoi remplace la
    liste). La référence du prestataire et l'échéance s'effacent, les
    signataires attendus aussi : plus rien n'est en attente.

    LA DEMANDE S'ANNULE AUSSI CHEZ YOUSIGN : le
    client pouvait encore signer un document retiré. La demande est celle de
    l'enveloppe (une par envoi) : elle ne s'annule que si plus rien n'y
    attend, sans quoi retirer un document arrêterait la signature des autres.
    Limite connue : un document retiré d'une enveloppe dont d'autres
    attendent reste signable chez Yousign jusqu'à leur conclusion ; le
    rappel du prestataire tombe alors sur un document qui n'est plus
    `envoye_signature` et l'ignore. Évolution possible : retirer le document
    de la demande Yousign quand un cas réel se présente.
    """
    document = _document_du_perimetre(session, utilisateur, document_id)
    # Les demandes qui portent ce document, relevées AVANT la transition qui
    # efface la référence du document (envoi d'avant l'enveloppe).
    references_avant = [document.reference_signature_externe]
    enveloppes_en_cours = list(
        session.execute(
            sa.select(EnveloppeSignature.id, EnveloppeSignature.reference_signature_externe)
            .join(EnveloppeDocument, EnveloppeDocument.enveloppe_id == EnveloppeSignature.id)
            .where(
                EnveloppeDocument.document_genere_id == document.id,
                EnveloppeSignature.statut == "envoyee",
            )
        ).all()
    )
    document = _transition_document(
        session,
        document,
        "envoye_signature",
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
    cycle_signature.conclure_enveloppe(session, document)
    closes = [
        reference
        for enveloppe_id, reference in enveloppes_en_cours
        if session.get(EnveloppeSignature, enveloppe_id).statut != "envoyee"
    ]
    session.commit()
    enveloppe_signature.annuler_chez_le_prestataire(
        session, utilisateur, references_avant + closes
    )
    return element_document(session, document, [])


def relancer_signataires(
    document_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    envoyeur: EnvoyeurDep,
) -> dict:
    """Relance les signataires en attente d'un document (servie par la
    relance d'une enveloppe, `POST /enveloppes-signature/{id}/relancer`).

    Une signature dont la date est passée se relance, par mail.

    Geste HUMAIN, jamais automatique : c'est le serveur qui dit que le
    document est en retard (`en_retard`), le conseiller qui décide de
    relancer. Même doctrine que la relance de pièces proposée.

    Un seul mail, adressé au premier signataire en attente qui a une
    adresse : le corps ne raconte rien du dossier (doctrine des mails du
    repo), il rappelle qu'une signature est attendue."""
    document = _document_du_perimetre(session, utilisateur, document_id)
    if document.statut != "envoye_signature":
        raise ErreurApi(
            "statut_invalide",
            "Seul un document en attente de signature se relance.",
            409,
        )
    attente = [
        ligne
        for ligne in cycle_signature.signataires_de(session, document.id)
        if ligne.signe_le is None and ligne.email
    ]
    if not attente:
        raise ErreurApi(
            "aucun_signataire_en_attente",
            "Aucun signataire en attente avec une adresse e-mail.",
            409,
        )
    # UNE DEMANDE MORTE NE SE RELANCE PAS : le
    # client recevait « votre signature est attendue » pour une demande déjà
    # signée, refusée ou supprimée chez Yousign. Relue juste avant ; sans
    # réponse sûre, la relance part comme avant.
    statut_yousign = relecture_signatures.statut_avant_relance(session, document)
    if relecture_signatures.demande_morte(statut_yousign):
        raise ErreurApi(
            "demande_close_chez_prestataire",
            "Cette demande n'attend plus de signature chez Youtrust (Yousign) : "
            "elle y est signée, refusée, expirée ou supprimée. Aucune relance "
            "n'est partie.",
            409,
            {"statut_prestataire": statut_yousign},
        )
    personne = session.get(Personne, document.personne_id)
    exiger_envoi_immediat_possible(session, utilisateur.id)
    sujet, corps = relance_signature.rendre(
        session, personne, attente[0], utilisateur.id
    )
    if not envoyeur.envoyer(utilisateur.id, attente[0].email, sujet, corps):
        raise ErreurApi(
            "envoi_echoue",
            "Gmail n'a pas accepté le message. Réessayez dans un instant ; "
            "si cela persiste, reconnectez votre boîte dans les Réglages.",
            502,
        )
    # Tracé APRÈS l'envoi et seulement s'il est parti : une trace
    # posée d'avance ferait affirmer au journal de la personne un mail
    # jamais reçu.
    envoye_le = datetime.now(timezone.utc)
    trace = EmailProgramme(
        personne_id=personne.id,
        type="relance_signature",
        destinataire=attente[0].email,
        sujet=sujet,
        corps=corps,
        envoyer_le=envoye_le,
        statut="envoye",
        # Compte dans le plafond de la boîte et comme envoi récent
        # (`envoyer_emails`).
        envoye_le=envoye_le,
        expediteur_id=utilisateur.id,
    )
    session.add(trace)
    session.commit()
    return {
        "id": trace.id,
        "destinataire": trace.destinataire,
        "sujet": trace.sujet,
        "envoye_le": envoye_le,
        "agenda": None,
    }
