"""Conformité du cabinet : agréments déclarés, pièces justificatives (lecture
par IA, facultative, puis validation du CGP), évaluation, archives.

Écriture : admin groupe, titulaire ou assistante du cabinet (comme la fiche
cabinet) ; un conseiller rattaché dépose et valide ses propres attestations
de formation. Lecture : `cabinets_visibles` (hors périmètre = 404, jamais
403).

L'IA est FACULTATIVE (`MISTRAL_API_KEY`) : sans clé, `ia_disponible` est faux,
la lecture d'une pièce rend `mode: "manuel"` et le dépôt groupé range au nom
du fichier et au texte du PDF seuls.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session as SessionSql

from app.auth import UtilisateurDep, cabinets_visibles, est_titulaire
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.conformite_cabinet import Assureur, PieceCabinet
from app.models.organisation import (
    ASSOCIATION_PROFESSIONNELLE,
    Cabinet,
    Utilisateur,
    UtilisateurCabinet,
)
from app.routers.cabinet import peut_ecrire_fiche as peut_ecrire_cabinet
from app.services import depot_fichier, mistral_ocr, stockage_documents
from app.services.cadre_conseil import CADRE_PAR_DEFAUT, controler_cadre, hors_cadre
from app.services.conformite_cabinet import lecture, rangement, validation
from app.services.conformite_cabinet.evaluation import (
    _partenaires,
    _personnes_detaillees,
    controles_legaux,
    evaluer,
)
from app.services.conformite_cabinet.mappage import PIECES, agrements_detenus, pieces_exigees
from app.services.horloge import aujourdhui_paris
from app.services.ia import fabrique, plafond
from app.services.securite_fichiers import (
    entete_disposition,
    nom_de_piece_sur,
    texte_pdf_borne,
)

router = APIRouter()

# Données d'infraction (RGPD art. 10) : le casier judiciaire ne part jamais
# à l'OCR ni à Mistral, saisie manuelle seule, aucun plafond IA compté.
PIECES_SANS_IA = frozenset({"casier_judiciaire"})
_journal = logging.getLogger(__name__)

_CHAMPS_CABINET = (
    "agrement_cif",
    "agrement_coa",
    "agrement_carte_t",
    "association_cif",
    "numero_adherent_cif",
    "conseil_cif_independant",
    "conditions_mission_cif",
    "rto_remuneration",
    "rto_bareme",
    "statuts_modifies_le",
    "categorie_orias_assurance",
    "association",
    "encaisse_des_fonds",
    "agrements_declares_le",
    "categorie_courtier",
    "niveau_conseil",
    "evaluation_periodique_souscrite",
    "assureurs_plus_33_pct",
)

#: Les champs dont le changement date `statuts_modifies_le`.
_CHAMPS_STATUT = (
    "agrement_cif", "agrement_coa", "agrement_carte_t", "association",
    "association_cif", "conseil_cif_independant",
)


class CorpsAgrements(BaseModel):
    # Pas d'IOBSP : les CGP de l'application n'en détiennent pas ; la carte T
    # est portée par la structure qui habilite. Le CIF se déclare ici.
    agrement_cif: bool = False
    association_cif: Literal["cncef", "cncgp", "anacofi", "compagnie_cgp_cif", "autre"] | None = None
    numero_adherent_cif: str | None = None
    conseil_cif_independant: bool | None = None
    agrement_coa: bool
    agrement_carte_t: bool
    categorie_orias_assurance: Literal["coa", "ma", "mia"] | None = None
    association: Literal[*ASSOCIATION_PROFESSIONNELLE.enums] | None = None
    encaisse_des_fonds: bool
    categorie_courtier: Literal["a", "b", "c"] | None = None
    niveau_conseil: Literal[1, 2, 3] | None = None
    evaluation_periodique_souscrite: bool
    assureurs_plus_33_pct: list[str] = []


# --- Portes ---------------------------------------------------------------


def _cabinet_visible(
    session: SessionSql, utilisateur: Utilisateur, cabinet_id: uuid.UUID
) -> Cabinet:
    visibles = cabinets_visibles(session, utilisateur)
    cabinet = session.get(Cabinet, cabinet_id)
    if cabinet is None or (visibles is not None and cabinet.id not in visibles):
        raise introuvable("Cabinet introuvable.")
    return cabinet


def _refus() -> ErreurApi:
    return ErreurApi(
        "acces_interdit",
        "Opération réservée au titulaire ou à l'assistante du cabinet.",
        403,
    )


def _exiger_ecriture(session: SessionSql, utilisateur: Utilisateur, cabinet: Cabinet) -> None:
    if not peut_ecrire_cabinet(session, utilisateur, cabinet.id):
        raise _refus()


def _rattache(session: SessionSql, utilisateur_id: uuid.UUID, cabinet_id: uuid.UUID) -> bool:
    return (
        session.execute(
            sa.select(UtilisateurCabinet.cabinet_id).where(
                UtilisateurCabinet.utilisateur_id == utilisateur_id,
                UtilisateurCabinet.cabinet_id == cabinet_id,
            )
        ).first()
        is not None
    )


def _exiger_droit_piece(
    session: SessionSql,
    utilisateur: Utilisateur,
    cabinet: Cabinet,
    code: str,
    utilisateur_id: uuid.UUID | None,
) -> None:
    """Admin, titulaire ou assistante pour toute pièce ; un conseiller
    rattaché seulement pour sa propre formation."""
    if peut_ecrire_cabinet(session, utilisateur, cabinet.id):
        return
    if (
        code == "formation"
        and utilisateur_id == utilisateur.id
        and _rattache(session, utilisateur.id, cabinet.id)
    ):
        return
    raise _refus()


def _piece_du_cabinet(
    session: SessionSql, cabinet: Cabinet, piece_id: uuid.UUID
) -> PieceCabinet:
    piece = session.get(PieceCabinet, piece_id)
    if piece is None or piece.cabinet_id != cabinet.id:
        raise introuvable("Pièce introuvable.")
    return piece


# --- Réponses -------------------------------------------------------------


def _reponse(session: SessionSql, cabinet: Cabinet) -> dict[str, Any]:
    evaluation = evaluer(session, cabinet, aujourdhui_paris())
    return {
        **asdict(evaluation),
        "cabinet": {champ: getattr(cabinet, champ) for champ in _CHAMPS_CABINET},
        # Le cadre que vaut un cabinet qui n'a rien déclaré. Aucun courtier
        # mandant n'est connu de l'application : `mandant` est nul.
        "cadre_par_defaut": CADRE_PAR_DEFAUT,
        "mandant": None,
        "hors_cadre": hors_cadre(cabinet),
        # La lecture par IA est-elle branchée ? Jamais la clé elle-même.
        "ia_disponible": mistral_ocr.configure(),
    }


@router.get("/cabinets/{id}/conformite")
def lire_conformite(id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    return _reponse(session, _cabinet_visible(session, utilisateur, id))


@router.put("/cabinets/{id}/agrements")
def declarer_agrements(
    id: uuid.UUID, corps: CorpsAgrements, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    cabinet = _cabinet_visible(session, utilisateur, id)
    # Les statuts engagent la responsabilité du cabinet : le titulaire (ou
    # l'admin groupe) les déclare, jamais l'assistante.
    if utilisateur.role_global != "admin_groupe" and not est_titulaire(
        session, utilisateur.id, cabinet.id
    ):
        raise ErreurApi(
            "acces_interdit", "Statuts réservés au titulaire du cabinet.", 403
        )
    refus: dict[str, str] = {}
    if corps.agrement_cif:
        if corps.association_cif is None:
            refus["association_cif"] = "requise avec l'agrément CIF"
        if corps.conseil_cif_independant is None:
            refus["conseil_cif_independant"] = "requis avec l'agrément CIF"
        if corps.encaisse_des_fonds:
            refus["encaisse_des_fonds"] = "un CIF ne peut pas recevoir de fonds de ses clients"
    elif not corps.agrement_coa:
        refus["agrement_cif"] = "au moins un statut principal (CIF ou COA) est requis"
    if corps.agrement_coa:
        if corps.categorie_orias_assurance is None:
            refus["categorie_orias_assurance"] = "requise avec l'agrément COA"
        if corps.categorie_courtier is None:
            refus["categorie_courtier"] = "requise avec l'agrément COA"
        if corps.niveau_conseil is None:
            refus["niveau_conseil"] = "requis avec l'agrément COA"
    if corps.agrement_coa:
        # Le cadre de conseil (catégorie, niveau) est celui de l'assurance :
        # sans COA, des valeurs restées en base ne bloquent pas.
        refus.update(
            controler_cadre(
                corps.categorie_orias_assurance,
                corps.categorie_courtier,
                corps.niveau_conseil,
                corps.evaluation_periodique_souscrite,
            )
        )
    if refus:
        raise ErreurApi(
            "champs_invalides", "Déclaration d'agréments incohérente.", 422, refus
        )
    nouveau = corps.model_dump()
    maintenant = datetime.now(timezone.utc)
    if any(getattr(cabinet, champ) != nouveau[champ] for champ in _CHAMPS_STATUT):
        cabinet.statuts_modifies_le = maintenant
    for champ, valeur in nouveau.items():
        setattr(cabinet, champ, valeur)
    cabinet.agrements_declares_le = maintenant
    session.commit()
    return _reponse(session, cabinet)


# --- Pièces ---------------------------------------------------------------


@router.post("/cabinets/{id}/pieces/lecture")
def lire_piece(
    id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    fichier: Annotated[UploadFile, File()],
    code: Annotated[str, Form()],
    utilisateur_id: Annotated[uuid.UUID | None, Form()] = None,
    assureur_id: Annotated[uuid.UUID | None, Form()] = None,
) -> dict:
    cabinet = _cabinet_visible(session, utilisateur, id)
    definition = next((p for p in PIECES if p.code == code), None)
    if definition is None:
        raise ErreurApi(
            "champs_invalides", "Type de pièce inconnu.", 422, {"code": "type de pièce inconnu"}
        )
    # La cible (personne, partenaire) ne se retient que si la pièce la porte.
    if not definition.par_personne:
        utilisateur_id = None
    if not definition.par_partenaire:
        assureur_id = None
    _exiger_droit_piece(session, utilisateur, cabinet, code, utilisateur_id)
    if definition.par_personne and utilisateur_id is None:
        raise ErreurApi(
            "champs_invalides", "La personne concernée est requise.", 422,
            {"utilisateur_id": "requis"},
        )
    if definition.par_personne and not _rattache(session, utilisateur_id, cabinet.id):
        raise ErreurApi(
            "champs_invalides", "Personne non rattachée au cabinet.", 422,
            {"utilisateur_id": "non rattachée au cabinet"},
        )
    if definition.par_partenaire:
        if assureur_id is None:
            raise ErreurApi(
                "champs_invalides", "Le partenaire est requis.", 422, {"assureur_id": "requis"}
            )
        partenaire = session.get(Assureur, assureur_id)
        if partenaire is None or partenaire.cabinet_id != cabinet.id:
            raise ErreurApi(
                "champs_invalides", "Partenaire inconnu.", 422, {"assureur_id": "inconnu"}
            )

    contenu, mime, extension = depot_fichier.controler_et_lire(fichier)
    # Nom sûr, même règle qu'aux pièces du dossier.
    return _deposer_brouillon(
        session, cabinet, utilisateur.id, code, utilisateur_id, assureur_id,
        contenu, mime, nom_de_piece_sur(fichier.filename, extension, repli=code),
        lambda: lecture.lire(contenu, mime, code),
    )


def _deposer_brouillon(
    session: SessionSql,
    cabinet: Cabinet,
    deposant_id: uuid.UUID,
    code: str,
    utilisateur_id: uuid.UUID | None,
    assureur_id: uuid.UUID | None,
    contenu: bytes,
    mime: str,
    nom_fichier: str,
    lire: Callable[[], lecture.Lecture],
) -> dict:
    """Le cœur commun de la lecture d'une pièce et du dépôt groupé : lecture
    (jamais pour le casier), fichier stocké, brouillon `lue`, contrôles
    légaux. Cible et droits déjà vérifiés par l'appelant."""
    cabinet_id = cabinet.id
    # Referme la transaction de lecture avant l'aller-retour OCR (plusieurs secondes).
    session.commit()
    try:
        if code in PIECES_SANS_IA:
            lu = lecture.Lecture({}, "manuel")
        else:
            plafond.noter_cabinet(cabinet_id)
            lu = lire()
    except mistral_ocr.ErreurMistral as exc:
        raise ErreurApi(
            "ocr_indisponible",
            "La lecture automatique est momentanément indisponible. Réessayez.",
            503,
        ) from exc
    except ValueError as exc:
        raise ErreurApi(
            "champs_invalides", "Type de pièce inconnu.", 422, {"code": "type de pièce inconnu"}
        ) from exc

    piece_id = uuid.uuid4()
    # Le fichier avant la ligne : une ligne n'annonce jamais un fichier absent.
    cle = stockage_documents.enregistrer_piece_cabinet(piece_id, contenu, mime)
    piece = PieceCabinet(
        id=piece_id,
        cabinet_id=cabinet_id,
        type_piece=code,
        utilisateur_id=utilisateur_id,
        assureur_id=assureur_id,
        etat="lue",
        fichier_cle=cle,
        nom_fichier=nom_fichier,
        mime=mime,
        taille_octets=len(contenu),
        depose_par=deposant_id,
        valeurs_lues=lu.valeurs,
    )
    session.add(piece)
    session.commit()

    controles: list[str] = []
    if lu.mode == "ocr":
        cabinet = session.get(Cabinet, cabinet_id)
        try:
            controles = controles_legaux(
                code,
                validation.normaliser_valeurs(lu.valeurs),
                cabinet,
                agrements_detenus(cabinet),
                aujourdhui_paris(),
                validation.lire_date(lu.valeurs.get("date_document")),
            )
        except ErreurApi:
            # Valeur lue illisible : rien d'opposable, le CGP corrigera à la validation.
            controles = []
    return {
        "piece_id": piece_id,
        "code": code,
        "mode": lu.mode,
        "valeurs_lues": lu.valeurs,
        "controles": controles,
    }


# Motifs d'un dépôt groupé non rangé, propres au routeur.
_RESERVEE = "Pièce réservée au titulaire du cabinet ou à l'administrateur"
_SCAN = "Document scanné sans texte : déposez-le depuis sa ligne de la checklist"


def _reponse_rangement(nom_fichier: str, rang: rangement.Rangement) -> dict[str, Any]:
    """La réponse « à ranger » (rien de stocké) ; le dépôt la complète."""
    return {
        "nom_fichier": nom_fichier,
        "statut": "a_ranger",
        "piece_id": None,
        "code": rang.code,
        "utilisateur_id": rang.utilisateur_id,
        "assureur_id": rang.assureur_id,
        "certitude": rang.certitude,
        "candidats": rang.candidats,
        "motif": rang.motif,
        "mode": None,
        "valeurs_lues": {},
        "controles": [],
    }


def _lire_ou_manuel(texte: str, code: str) -> lecture.Lecture:
    """Extraction en panne : le rangement trouvé n'est pas perdu, la pièce se
    dépose en lecture manuelle (sinon le rangement à la main referait l'OCR)."""
    try:
        return lecture.lire_depuis_texte(texte, code)
    except mistral_ocr.ErreurMistral:
        _journal.warning("Dépôt groupé : extraction indisponible, lecture manuelle")
        return lecture.Lecture({}, "manuel")


@router.post("/cabinets/{id}/pieces/rangement")
def ranger_piece(
    id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    fichier: Annotated[UploadFile, File()],
) -> dict:
    """Dépôt groupé, un fichier par appel : le front boucle, ce
    qui donne la progression et évite les requêtes de plusieurs minutes.
    Rangé (type et cible trouvés, droit acquis) : même chemin que
    `lire_piece`, brouillon `lue`. Sinon : **rien n'est stocké**, le CGP
    range à la main depuis le récapitulatif."""
    cabinet = _cabinet_visible(session, utilisateur, id)
    # Qui peut déposer quelque chose : qui écrit, ou un conseiller rattaché
    # (sa formation). Le droit sur la pièce se juge une fois rangée.
    if not peut_ecrire_cabinet(session, utilisateur, cabinet.id) and not _rattache(
        session, utilisateur.id, cabinet.id
    ):
        raise _refus()
    contenu, mime, extension = depot_fichier.controler_et_lire(fichier)
    nom_fichier = nom_de_piece_sur(fichier.filename, extension)
    exiges = [p.code for p, _ in pieces_exigees(cabinet)]
    personnes = _personnes_detaillees(session, cabinet.id)
    partenaires = _partenaires(session, cabinet.id)
    cabinet_id = cabinet.id
    # Referme la transaction de lecture avant l'aller-retour OCR.
    session.commit()

    texte = texte_pdf_borne(contenu) if mime == "application/pdf" else ""
    plafond.noter_cabinet(cabinet_id)
    if not texte.strip():
        # Sans couche texte, rien ne dit ce qu'est le fichier avant l'OCR : il
        # ne part à Mistral que si son NOM le range déjà hors casier (RGPD
        # art. 10). Sinon,
        # à déposer depuis sa ligne, où la garde casier de `lire_piece` joue.
        au_nom = rangement.code_au_nom(nom_fichier, exiges)
        if au_nom is None or au_nom == "casier_judiciaire":
            return _reponse_rangement(nom_fichier, rangement.Rangement(code=None, motif=_SCAN))
        if mistral_ocr.configure():
            try:
                with fabrique.appels_bornes(*fabrique.BUDGET_OCR_DE_RANGEMENT):
                    texte = mistral_ocr.ClientMistral().ocr(contenu, mime)
            except mistral_ocr.ErreurMistral:
                # Une panne d'OCR n'arrête pas le dépôt : le nom range seul.
                _journal.warning("Dépôt groupé : OCR indisponible pour %s", nom_fichier)
                texte = ""
    rang = rangement.ranger(nom_fichier, texte, exiges, personnes, partenaires)

    reponse = _reponse_rangement(nom_fichier, rang)
    definition = next((p for p in PIECES if p.code == rang.code), None)
    if definition is None:
        return reponse
    if (definition.par_personne and rang.utilisateur_id is None) or (
        definition.par_partenaire and rang.assureur_id is None
    ):
        return reponse
    cabinet = session.get(Cabinet, cabinet_id)
    try:
        _exiger_droit_piece(session, utilisateur, cabinet, rang.code, rang.utilisateur_id)
    except ErreurApi:
        reponse["motif"] = _RESERVEE
        return reponse
    lu = _deposer_brouillon(
        session, cabinet, utilisateur.id, rang.code, rang.utilisateur_id, rang.assureur_id,
        contenu, mime, nom_fichier,
        lambda: _lire_ou_manuel(texte, rang.code),
    )
    return {**reponse, **lu, "statut": "range"}


@router.post("/cabinets/{id}/pieces/{piece_id}/validation")
def valider_piece(
    id: uuid.UUID,
    piece_id: uuid.UUID,
    corps: validation.CorpsValidation,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    cabinet = _cabinet_visible(session, utilisateur, id)
    piece = _piece_du_cabinet(session, cabinet, piece_id)
    _exiger_droit_piece(session, utilisateur, cabinet, piece.type_piece, piece.utilisateur_id)
    validation.valider(session, cabinet, piece, corps, utilisateur, aujourdhui_paris())
    session.commit()
    return _reponse(session, cabinet)


@router.delete("/cabinets/{id}/pieces/{piece_id}", status_code=204)
def retirer_brouillon(
    id: uuid.UUID, piece_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    cabinet = _cabinet_visible(session, utilisateur, id)
    piece = _piece_du_cabinet(session, cabinet, piece_id)
    _exiger_droit_piece(session, utilisateur, cabinet, piece.type_piece, piece.utilisateur_id)
    if piece.etat != "lue":
        raise ErreurApi(
            "etat_invalide", "Seul un brouillon (pièce lue) peut être retiré.", 409
        )
    cle = piece.fichier_cle
    # La ligne d'abord, l'objet ensuite : une panne du stockage laisse un déchet
    # balayable, jamais une fiche qui annonce une pièce introuvable.
    session.delete(piece)
    session.commit()
    try:
        stockage_documents.supprimer_piece(cle)
    except ErreurApi:
        _journal.error(
            "Pièce cabinet retirée, fichier resté en place (à balayer) : cle=%s", cle
        )
    return Response(status_code=204)


@router.get("/cabinets/{id}/pieces")
def lister_pieces(
    id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    etat: Annotated[Literal["lue", "validee", "archivee"] | None, Query()] = None,
) -> dict:
    cabinet = _cabinet_visible(session, utilisateur, id)
    requete = (
        sa.select(PieceCabinet, Utilisateur.prenom, Utilisateur.nom)
        .join(Utilisateur, Utilisateur.id == PieceCabinet.utilisateur_id, isouter=True)
        .where(PieceCabinet.cabinet_id == cabinet.id)
        .order_by(PieceCabinet.depose_le.desc())
    )
    if etat is not None:
        requete = requete.where(PieceCabinet.etat == etat)
    libelles = {p.code: p.libelle for p in PIECES}
    elements = [
        {
            "piece_id": p.id,
            "code": p.type_piece,
            "libelle": libelles.get(p.type_piece, p.type_piece),
            "nom_fichier": p.nom_fichier,
            "depose_le": p.depose_le,
            "date_expiration": p.date_expiration,
            "archivee_le": p.archivee_le,
            "utilisateur_nom": " ".join(x for x in (prenom, nom) if x) or None,
        }
        for p, prenom, nom in session.execute(requete).all()
    ]
    return {"elements": elements}


@router.get("/cabinets/{id}/pieces/{piece_id}/fichier")
def telecharger_piece(
    id: uuid.UUID, piece_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    cabinet = _cabinet_visible(session, utilisateur, id)
    piece = _piece_du_cabinet(session, cabinet, piece_id)
    # Donnée sensible : le casier ne se télécharge que par l'admin groupe, le
    # titulaire et la personne concernée. Son statut reste visible (évaluation).
    if (
        piece.type_piece == "casier_judiciaire"
        and piece.utilisateur_id != utilisateur.id
        and not peut_ecrire_cabinet(session, utilisateur, cabinet.id)
    ):
        raise _refus()
    cle, nom, mime = piece.fichier_cle, piece.nom_fichier, piece.mime
    # Referme la transaction de lecture avant la lecture du fichier.
    session.commit()
    contenu = stockage_documents.lire_piece(cle)
    if contenu is None:
        raise introuvable("Fichier introuvable.")
    return Response(
        content=contenu,
        media_type=mime,
        headers={"Content-Disposition": entete_disposition(nom)},
    )
