"""Réglages d'un utilisateur connecté : signature et modèles
de mails, hypothèses du bilan (cabinet et plateforme), clé Mistral de
l'installation et consommation de l'IA."""

import logging
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from fastapi import APIRouter, Response
from sqlalchemy.orm import Session as SessionSql

from app.auth import (
    UtilisateurDep,
    cabinets_visibles,
    est_titulaire,
    exiger_master,
    exiger_reglage_ia,
)
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.emails import ImageSignature
from app.models.organisation import Cabinet, Utilisateur
from app.models.plateforme import ParametrePlateforme
from app.schemas.reglages import (
    ConsommationIA,
    EtatCleMistral,
    PoserCleMistralCorps,
    ModeleMail,
    PoserModeleCorps,
    PoserSignatureCorps,
    ReglagesMailsRdv,
    SignatureMail,
    SignatureStructureeCorps,
)
from app.services import (
    chiffrement,
    cle_mistral,
    conformite,
    mentions_legales,
    parametres_bilan,
    parametres_plateforme,
    seuils_lcbft,
    stockage_signatures,
    templates_mails,
)

from app.services.horloge import maintenant_paris
from app.services.ia import consommation as consommation_ia

logger = logging.getLogger("crm.reglages")

router = APIRouter()


# --- Clé Mistral de l'installation : admin groupe ou titulaire --------------


def _ligne_mistral(session):
    ligne = cle_mistral.lire_ligne(session)
    if ligne is None:
        ligne = ParametrePlateforme(service=cle_mistral.SERVICE)
        session.add(ligne)
    return ligne


def _verifier_ou_503(cle: str) -> bool:
    try:
        return cle_mistral.verifier_cle(cle)
    except cle_mistral.MistralIndisponible:
        raise ErreurApi(
            "mistral_indisponible",
            "Mistral est momentanément indisponible. Réessayez plus tard.",
            503,
        )


def _etat_mistral(session: SessionSql) -> dict:
    return {**cle_mistral.etat_cle(session), "repli_env": cle_mistral.repli_env_actif(session)}


@router.get("/reglages/mistral", response_model=EtatCleMistral)
def lire_cle_mistral(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    exiger_reglage_ia(session, utilisateur)
    return _etat_mistral(session)


@router.put("/reglages/mistral", response_model=EtatCleMistral)
def poser_cle_mistral(
    corps: PoserCleMistralCorps, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Vérifiée avant d'être écrite : jamais de clé fausse stockée."""
    exiger_reglage_ia(session, utilisateur)
    if not _verifier_ou_503(corps.cle_api):
        raise ErreurApi(
            "cle_mistral_invalide",
            "Cette clé Mistral a été refusée. Vérifiez qu'elle est correcte.",
            422,
        )
    ligne = _ligne_mistral(session)
    ligne.valeur_chiffree = chiffrement.chiffrer(corps.cle_api)
    ligne.pose_le = datetime.now(timezone.utc)
    ligne.erreur_le = None
    session.commit()
    return _etat_mistral(session)


@router.delete("/reglages/mistral", status_code=204)
def supprimer_cle_mistral(session: SessionDep, utilisateur: UtilisateurDep) -> Response:
    """Vide la ligne sans la retirer : une ligne vidée coupe Mistral, sans
    repli sur l'environnement (« supprimer = débrancher »)."""
    exiger_reglage_ia(session, utilisateur)
    ligne = _ligne_mistral(session)
    ligne.valeur_chiffree = None
    ligne.pose_le = None
    ligne.erreur_le = None
    session.commit()
    return Response(status_code=204)


@router.post("/reglages/mistral/test", response_model=EtatCleMistral)
def tester_cle_mistral(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    """Appel réel et léger (liste des modèles). Un refus se garde : la clé
    passe « en erreur » jusqu'au prochain test réussi ou à son remplacement."""
    exiger_reglage_ia(session, utilisateur)
    ligne = cle_mistral.lire_ligne(session)
    cle = cle_mistral.dechiffrer_cle(ligne)
    if cle is None:
        raise ErreurApi("mistral_non_configure", "Aucune clé Mistral enregistrée.", 409)
    if _verifier_ou_503(cle):
        ligne.erreur_le = None
        session.commit()
    else:
        cle_mistral._marquer_refusee_dans(session, cle)
    return _etat_mistral(session)


@router.get("/reglages/mistral/valeur")
def reveler_cle_mistral(
    response: Response, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """L'œil de l'écran : jamais en cache, et chaque révélation se trace :
    qui et quand, jamais la valeur."""
    exiger_reglage_ia(session, utilisateur)
    cle = cle_mistral.dechiffrer_cle(cle_mistral.lire_ligne(session))
    if cle is None:
        raise ErreurApi("mistral_non_configure", "Aucune clé Mistral enregistrée.", 409)
    response.headers["Cache-Control"] = "no-store"
    logger.info("cle_mistral_revelee par %s", utilisateur.email)
    return {"cle_api": cle}


def _administre_le_cabinet(
    session: SessionSql, utilisateur: Utilisateur, cabinet_id: uuid.UUID
) -> bool:
    """L'admin groupe, ou le titulaire de CE cabinet."""
    return utilisateur.role_global == "admin_groupe" or est_titulaire(
        session, utilisateur.id, cabinet_id
    )


@router.get("/reglages/ia/consommation", response_model=ConsommationIA)
def lire_consommation_ia(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    cabinet_id: uuid.UUID | None = None,
) -> dict:
    """Consommation Mistral estimée. Un conseiller voit ses cabinets, le
    responsable de réseau ceux de son réseau, l'admin groupe tous (sans
    `cabinet_id` : tous les appels, hors cabinet compris). Un cabinet hors
    périmètre ou inexistant : 404, jamais 403.

    Sans `cabinet_id`, un autre lecteur lit aussi SES appels « hors cabinet » :
    rattaché à plusieurs cabinets, ses appels n'ont pas de cabinet sûr
    (`plafond._cabinet_unique`). Ceux des autres, jamais. Un seul cabinet
    visible : `cabinet_id` rendu est le sien.

    Qui voit quoi : la vue du cabinet, ventilation par conseiller comprise, à
    qui administre le cabinet lu (l'admin groupe, le titulaire de CE
    cabinet). Tout autre lecteur : ses seuls appels."""
    visibles = cabinets_visibles(session, utilisateur)
    requete_cabinets = sa.select(Cabinet.id, Cabinet.nom).order_by(Cabinet.nom)
    if visibles is not None:
        requete_cabinets = requete_cabinets.where(Cabinet.id.in_(visibles))
    cabinets = [{"id": i, "nom": nom} for i, nom in session.execute(requete_cabinets)]
    if cabinet_id is not None and cabinet_id not in {c["id"] for c in cabinets}:
        raise introuvable("Ce cabinet n'existe pas.")
    if cabinet_id is None and visibles is not None and len(visibles) == 1:
        cabinet_id = visibles[0]
    vue_cabinet = (cabinet_id is None and visibles is None) or (
        cabinet_id is not None and _administre_le_cabinet(session, utilisateur, cabinet_id)
    )
    rendu = consommation_ia.consommation(
        session,
        cabinets=[cabinet_id] if cabinet_id is not None else visibles,
        hors_cabinet_de=utilisateur.id if cabinet_id is None and visibles is not None else None,
        seulement_de=None if vue_cabinet else utilisateur.id,
        maintenant=maintenant_paris(),
    )
    return {
        "cabinet_id": cabinet_id,
        "vue": "cabinet" if vue_cabinet else "personnelle",
        "cabinets": cabinets,
        **rendu,
    }


# --- Mails de rendez-vous : signature et modèles ---------------------


def _cle_connue(cle: str) -> str:
    """404 sur une clé hors liste : elle désigne un modèle qui n'existe
    pas, comme un identifiant inconnu dans un chemin."""
    if cle not in templates_mails.CLES:
        raise introuvable("Ce modèle de mail n'existe pas.")
    return cle


def _refus_variables(exc: templates_mails.VariablesInconnues) -> ErreurApi:
    """422 explicite : sans lui, le texte partirait tel quel et le client
    lirait « {dat} » dans son mail."""
    return ErreurApi(
        "variable_inconnue",
        "Ce texte contient des variables que l'application ne sait pas "
        f"remplacer : {', '.join(exc.inconnues)}.",
        422,
        {"inconnues": exc.inconnues},
    )


@router.put("/reglages/parametres-bilan")
def enregistrer_parametres_bilan(
    corps: dict, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Les hypothèses de calcul du bilan, réglées pour le CABINET.

    Toutes les hypothèses de calcul doivent être affichées et modifiables,
    jamais cachées dans le code : sans cet endpoint, elles
    seraient affichées mais figées, ce qui revient à les cacher derrière un
    déploiement.

    ON N'ENREGISTRE QUE LES SURCHARGES, jamais le jeu complet : une valeur
    de loi de finances corrigée dans le code doit rattraper les cabinets qui
    ne l'ont pas explicitement changée. `fusionner` ignore les clés
    inconnues, un réglage périmé n'entre donc pas dans un calcul sous un nom
    que plus personne ne lit.
    """
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    if cabinet is None:
        raise ErreurApi(
            "cabinet_requis",
            "Aucun cabinet rattaché : les hypothèses se règlent par cabinet.",
            409,
        )
    # GARDÉE : ce réglage engage
    # tous les documents du cabinet ; titulaire ou pilotage conformité.
    conformite.exiger_pilotage_ou_titulaire(session, utilisateur, cabinet.id)
    surcharges = corps.get("parametres")
    if not isinstance(surcharges, dict):
        raise ErreurApi(
            "champs_invalides", "Corps attendu : {\"parametres\": {...}}.", 422
        )
    # VALIDÉ À L'ÉCRITURE, jamais au moment où l'on s'en sert : un scalaire sous un chapitre écrasait le dict stocké
    # puis était ignoré de `fusionner` (réglage perdu sans un mot), et une
    # chaîne stockée levait dans chaque calcul à la lecture.
    try:
        surcharges = parametres_bilan.valider_surcharges(surcharges)
    except parametres_bilan.ValeurInvalide as exc:
        raise ErreurApi(
            "champs_invalides",
            "Paramètre invalide.",
            422,
            details=exc.motifs,
        )
    # FUSION SUR DEUX NIVEAUX, la profondeur que `fusionner` lit : écraser le chapitre entier ferait
    # qu'un taux réglé aujourd'hui renverrait à son défaut le taux voisin
    # réglé hier, sans que rien ne le dise, l'écran n'envoyant que ce qui a
    # bougé.
    #
    # `None` EFFACE la surcharge au lieu de s'enregistrer : c'est le chemin
    # de retour au défaut du produit, une clé absente du JSONB valant défaut.
    # Un chapitre vidé de ses surcharges disparaît.
    #
    # Réaffectation, jamais une mutation en place : le JSONB n'est pas suivi
    # en mutation par SQLAlchemy (même piège que pour le bilan).
    fusionnees = {**(cabinet.parametres_bilan or {})}
    for cle, valeur in surcharges.items():
        if valeur is None:
            fusionnees.pop(cle, None)
            continue
        if not isinstance(valeur, dict):
            # Les clés scalaires du jeu (`millesime`) s'écrasent telles
            # quelles, comme `fusionner` les lit.
            fusionnees[cle] = valeur
            continue
        existant = fusionnees.get(cle)
        courant = {**existant} if isinstance(existant, dict) else {}
        for sous_cle, sous_valeur in valeur.items():
            if sous_valeur is None:
                courant.pop(sous_cle, None)
            else:
                courant[sous_cle] = sous_valeur
        if courant:
            fusionnees[cle] = courant
        else:
            fusionnees.pop(cle, None)
    cabinet.parametres_bilan = fusionnees
    session.commit()
    effectifs = parametres_bilan.fusionner(
        cabinet.parametres_bilan, parametres_plateforme.lire_surcharges(session)
    )
    return {
        "parametres": effectifs,
        "hypotheses": parametres_bilan.hypotheses_de_rendu(effectifs),
        # La garde est passée ; le front écrit cette réponse dans le cache du GET.
        "modifiable": True,
    }


@router.get("/reglages/parametres-bilan-plateforme")
def lire_parametres_bilan_plateforme(
    session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Le réglage CENTRAL des hypothèses de calcul, Master seul : défauts et
    réglage central, sans la couche
    d'un cabinet. Il s'applique à tous les cabinets qui n'ont pas posé leur
    propre valeur."""
    exiger_master(utilisateur)
    effectifs = parametres_bilan.fusionner(None, parametres_plateforme.lire_surcharges(session))
    return {
        "parametres": effectifs,
        "hypotheses": parametres_bilan.hypotheses_de_rendu(effectifs),
        "modifiable": True,
    }


@router.put("/reglages/parametres-bilan-plateforme")
def enregistrer_parametres_bilan_plateforme(
    corps: dict, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Pose le réglage central. Même validation que le PUT d'un cabinet, même
    règle : on ne stocke que les valeurs réglées, `None` revient au défaut."""
    exiger_master(utilisateur)
    surcharges = corps.get("parametres")
    if not isinstance(surcharges, dict):
        raise ErreurApi(
            "champs_invalides", "Corps attendu : {\"parametres\": {...}}.", 422
        )
    try:
        # Le barème de l'impôt et son année ne se règlent qu'ici.
        valides = parametres_bilan.valider_surcharges(surcharges, plateforme=True)
    except parametres_bilan.ValeurInvalide as exc:
        raise ErreurApi("champs_invalides", "Paramètre invalide.", 422, details=exc.motifs)
    parametres_plateforme.ecrire_surcharges(session, valides)
    session.commit()
    effectifs = parametres_bilan.fusionner(None, parametres_plateforme.lire_surcharges(session))
    return {
        "parametres": effectifs,
        "hypotheses": parametres_bilan.hypotheses_de_rendu(effectifs),
        "modifiable": True,
    }


@router.get("/reglages/mails-rdv", response_model=ReglagesMailsRdv)
def lire_reglages_mails_rdv(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    """Tout ce dont l'écran de réglage ET la modale « Préparer le mail »
    ont besoin, en un appel : la signature effective, les variables avec
    leur sens, et les six modèles effectifs (personnalisés ou non)."""
    return {
        "signature": templates_mails.signature_resolue(session, utilisateur),
        "variables": [
            {"cle": cle, "description": description}
            for cle, description in templates_mails.VARIABLES.items()
        ],
        "modeles": templates_mails.resoudre_tous(session, utilisateur.id),
    }


@router.put("/reglages/mails-rdv/signature", response_model=SignatureMail)
def poser_signature_mail(
    corps: PoserSignatureCorps, session: SessionDep, utilisateur: UtilisateurDep
) -> templates_mails.SignatureResolue:
    try:
        templates_mails.verifier_signature(corps.signature)
    except templates_mails.VariablesInconnues as exc:
        raise _refus_variables(exc) from exc
    utilisateur.signature_mail = corps.signature
    session.commit()
    return templates_mails.signature_resolue(session, utilisateur)


@router.delete("/reglages/mails-rdv/signature", response_model=SignatureMail)
def reinitialiser_signature_mail(
    session: SessionDep, utilisateur: UtilisateurDep
) -> templates_mails.SignatureResolue:
    """Retour à la signature calculée du PROCESS DE VENTE. Idempotent, et
    rend l'état résultant : l'écran n'a pas de second aller-retour à faire
    pour afficher ce qui signera désormais les mails."""
    utilisateur.signature_mail = None
    session.commit()
    return templates_mails.signature_resolue(session, utilisateur)


# --- Images qui sortent de la signature ---------------------------
#
# Une photo ou un logo qui sort de la signature ENREGISTRÉE (remplacé, retiré,
# signature supprimée) est supprimé, ligne et objet. Seule l'image actuelle
# doit fonctionner ; une image cassée dans un mail déjà reçu est acceptée.
# Sans cela, rien ne supprimait jamais une image et Storage grossissait d'une
# photo à chaque changement, pour des centaines de CGP.
#
# raccourci: une image déposée puis jamais enregistrée (formulaire abandonné)
# n'entre jamais dans la signature, donc n'en sort jamais, et reste ; plafond :
# un objet de 2 Mo au plus par dépôt abandonné ; upgrade : un ménage périodique
# des images de plus d'un jour qu'aucune signature ne cite.

CHAMPS_IMAGE = ("photo_url", "logo_url")


def _images_citees(signature: dict | None) -> set[uuid.UUID]:
    return {
        image_id
        for champ in CHAMPS_IMAGE
        if (image_id := stockage_signatures.id_de_l_url((signature or {}).get(champ) or ""))
    }


def _images_retirees(avant: dict | None, apres: dict | None) -> set[uuid.UUID]:
    return _images_citees(avant) - _images_citees(apres)


def _supprimer_images(
    session: SessionSql, utilisateur: Utilisateur, retirees: set[uuid.UUID]
) -> None:
    """Commit de la signature et des lignes retirées, PUIS les objets.

    Les lignes d'abord, dans la même transaction que la signature : une
    ligne sans objet rend un 404 propre, un objet sans ligne n'est qu'un
    déchet silencieux (même ordre que le dépôt, à l'envers). Seules les
    images de CET utilisateur partent : l'URL est publique, un confrère qui
    l'aurait recopiée ne doit pas pouvoir faire effacer l'image d'un autre.
    Une panne Storage au nettoyage ne refuse rien au CGP : sa signature est
    enregistrée, l'objet resté se journalise."""
    images = (
        session.execute(
            sa.select(ImageSignature).where(
                ImageSignature.id.in_(retirees),
                ImageSignature.utilisateur_id == utilisateur.id,
            )
        ).scalars().all()
        if retirees
        else []
    )
    objets = [(image.id, image.extension) for image in images]
    for image in images:
        session.delete(image)
    session.commit()
    for image_id, extension in objets:
        try:
            stockage_signatures.supprimer(image_id, extension)
        except ErreurApi:
            logger.warning("image_signature_objet_reste %s", image_id)


@router.put("/reglages/mails-rdv/signature-structuree", response_model=SignatureMail)
def poser_signature_structuree(
    corps: SignatureStructureeCorps, session: SessionDep, utilisateur: UtilisateurDep
) -> templates_mails.SignatureResolue:
    """Enregistre les CHAMPS de la signature. Le HTML n'est jamais
    stocké : il est assemblé à chaque lecture, et le repli texte s'en dérive.
    Écrire du HTML en base l'aurait figé au moment de l'enregistrement, donc
    hors d'atteinte de toute correction du gabarit."""
    retirees = _images_retirees(utilisateur.signature_structuree, corps.model_dump())
    utilisateur.signature_structuree = corps.model_dump()
    _supprimer_images(session, utilisateur, retirees)
    return templates_mails.signature_resolue(session, utilisateur)


@router.delete("/reglages/mails-rdv/signature-structuree", response_model=SignatureMail)
def supprimer_signature_structuree(
    session: SessionDep, utilisateur: UtilisateurDep
) -> templates_mails.SignatureResolue:
    """Retire la signature structurée. Le CGP retombe sur sa signature libre
    en texte si elle existe, sur la signature calculée sinon : les trois
    étages de repli dans l'autre sens. Idempotent, et rend l'état résultant
    pour que l'écran affiche ce qui signera désormais."""
    retirees = _images_retirees(utilisateur.signature_structuree, None)
    utilisateur.signature_structuree = None
    _supprimer_images(session, utilisateur, retirees)
    return templates_mails.signature_resolue(session, utilisateur)


@router.put("/reglages/mails-rdv/modeles/{cle}", response_model=ModeleMail)
def poser_modele_mail(
    cle: str,
    corps: PoserModeleCorps,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> templates_mails.ModeleResolu:
    _cle_connue(cle)
    try:
        modele = templates_mails.enregistrer(
            session, utilisateur.id, cle, corps.objet, corps.corps
        )
    except templates_mails.VariablesInconnues as exc:
        raise _refus_variables(exc) from exc
    session.commit()
    return modele


@router.delete("/reglages/mails-rdv/modeles/{cle}", response_model=ModeleMail)
def reinitialiser_modele_mail(
    cle: str, session: SessionDep, utilisateur: UtilisateurDep
) -> templates_mails.ModeleResolu:
    """Retour au texte du code. Idempotent, et rend le modèle résultant."""
    _cle_connue(cle)
    modele = templates_mails.reinitialiser(session, utilisateur.id, cle)
    session.commit()
    return modele


# --- Seuils LCB-FT du cabinet (conformité client) ---------------------------


def _seuils_rendus(session: SessionSql, utilisateur: Utilisateur, cabinet) -> dict:
    """La liste affichable, le cabinet réglé, et le droit de modifier
    (titulaire ou pilotage de la conformité)."""
    return {
        "seuils": seuils_lcbft.pour_ecran(cabinet.parametres_lcbft),
        "cabinet_nom": cabinet.nom,
        "modifiable": conformite.peut_regler_le_cabinet(session, utilisateur, cabinet.id),
    }


@router.get("/reglages/parametres-lcbft")
def lire_parametres_lcbft(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    """Les seuils LCB-FT du cabinet, défauts compris, pour l'écran de réglage."""
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    if cabinet is None:
        raise ErreurApi("cabinet_requis", "Aucun cabinet rattaché.", 409)
    return _seuils_rendus(session, utilisateur, cabinet)


@router.put("/reglages/parametres-lcbft")
def enregistrer_parametres_lcbft(
    corps: dict, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Les seuils LCB-FT, réglés par la conformité du cabinet (ils
    évoluent). Corps : {"parametres": {seuil:
    montant | null}}, `null` revenant au défaut. Pilotage conformité ou
    titulaire seulement."""
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    if cabinet is None:
        raise ErreurApi(
            "cabinet_requis", "Aucun cabinet rattaché : les seuils se règlent par cabinet.", 409
        )
    conformite.exiger_pilotage_ou_titulaire(session, utilisateur, cabinet.id)
    surcharges = corps.get("parametres")
    if not isinstance(surcharges, dict):
        raise ErreurApi("champs_invalides", "Corps attendu : {\"parametres\": {...}}.", 422)
    try:
        retenues = seuils_lcbft.valider_surcharges(surcharges)
    except seuils_lcbft.SeuilInvalide as exc:
        raise ErreurApi("champs_invalides", "Seuil invalide.", 422, details=exc.motifs)
    fusionnees = {**(cabinet.parametres_lcbft or {})}
    for cle, valeur in retenues.items():
        if valeur is None:
            fusionnees.pop(cle, None)
        else:
            fusionnees[cle] = valeur
    # Réaffectation : le JSONB n'est pas suivi en mutation par SQLAlchemy.
    cabinet.parametres_lcbft = fusionnees or None
    session.commit()
    return _seuils_rendus(session, utilisateur, cabinet)
