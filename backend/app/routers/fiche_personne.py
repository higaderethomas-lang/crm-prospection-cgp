"""Fiche personne et fiche société : support de
communication, foyer (rattachement, conjoint, choix du bilan, séparation),
sociétés liées et bénéficiaires effectifs, signataire d'une société,
suppression ou archivage d'une fiche, pièces du dossier."""

import hashlib
import logging
import uuid
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Response, UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as SessionSql
from sqlalchemy.orm import aliased
from sqlalchemy.sql import Select

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep, exiger_ecriture_du_dossier
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import Interaction, RendezVous
from app.models.criblage import CriblageCorrespondance
from app.models.crm import (
    BeneficiaireEffectif,
    FichePatrimoniale,
    Foyer,
    Opportunite,
    Personne,
    QuestionnaireEnvoi,
)
from app.models.depot import LienDepot, SoumissionDepot
from app.models.emails import EmailProgramme
from app.models.organisation import Utilisateur
from app.models.reglementaire import (
    TYPE_PIECE_DOSSIER,
    DocumentGenere,
    PieceDossier,
    SignataireDocument,
)
from app.models.verdicts import VerdictPiece
from app.pagination import (
    condition_recherche_par_mots,
)
from app.services.montants import depuis_saisie
from app.schemas.fiche_personne import (
    ApercuSuppression,
    BeneficiaireLie,
    CorpsRattacherSociete,
    SocieteRattachable,
    CorpsChoixBilanFoyer,
    CorpsCreerBeneficiaire,
    CorpsCreerConjoint,
    CorpsCreerSociete,
    CorpsRenommerSociete,
    CorpsPatchBeneficiaire,
    CorpsRattacherBeneficiaire,
    CorpsRattacherFoyer,
    CorpsSignataire,
    ElementPiece,
    ListePieces,
    EtatFoyer,
    ReponseBeneficiaireCree,
    ReponseConjointCree,
    ReponseFoyer,
    ReponseSignataire,
    ReponseSocieteCreee,
    SocieteBeneficiaire,
    SocieteLiee,
)
from app.routers.depot import analyser_au_depot, analyser_en_fond
from app.services import (
    reglementaire,
    controle_depot,
    mistral_ocr,
    depot_fichier,
    bilan_foyer,
    conformite_pieces,
    lien_depot,
    relances_pieces,
    separation_foyer,
    stockage_documents,
    stockage_photos,
)
from app.services.adresses_du_cabinet import refuser_une_adresse_du_cabinet
from app.services.date_naissance import date_naissance_retenue
from app.services.horloge import date_paris
from app.services.securite_fichiers import (
    entete_disposition,
    lecture_pdf_bornee,
    nom_de_piece_sur,
)
from app.services.pieces_depot import PIECES_PAR_ID, libelle_affiche
from app.services.lcbft_controle import MODELES_LCBFT
from app.services.personnes import (
    nom_affichage,
    nom_affichage_py,
    non_archivee,
    personne_du_perimetre,
    restreindre_au_perimetre,
    perimetre_personnes,
    restreindre_aux_cabinets,
)


router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)
_journal = logging.getLogger(__name__)


# Convention de ce fichier (comme reglementaire.py, prospects.py) : les
# helpers internes prennent des types SQLAlchemy/Pydantic bruts (SessionSql,
# Utilisateur), jamais les alias SessionDep/UtilisateurDep réservés à
# l'injection de dépendances FastAPI des handlers de route.


# Jointure vers l'utilisateur qui a téléversé la pièce, distincte de
# `joindre_conseiller` (Personne.conseiller_id) : deux FK différentes vers
# `utilisateur`, deux alias.
Televerseur = aliased(Utilisateur, name="televerseur")
TELEVERSE_PAR_NOM = nom_affichage(Televerseur.prenom, Televerseur.nom).label(
    "televerse_par_nom"
)


#: Les situations d'un ménage, celles qui ouvrent le volet conjoint de la
#: fiche (`SITUATIONS_EN_COUPLE`, `frontend/src/pages/FicheClient.tsx`) : le
#: conjoint créé depuis un tel foyer en reçoit la même.
SITUATIONS_EN_COUPLE = frozenset({
    "Cohabitation", "Divorce en cours", "En couple", "Marié(e)", "Pacsé(e)",
    "Partenariat domestique", "Remarié(e)", "Union civile", "Union libre",
})


# --- Le filtre d'épargne de précaution --------------------------------------
#
# Il permet, dans la base client, de filtrer les personnes qui ont trop peu
# d'épargne de précaution. C'est un déclencheur commercial autant qu'un point
# de vigilance réglementaire.
#
# TOUT SE DÉCIDE EN SQL, sur les montants recopiés sur `personne`
# (migration 0115). Le VERDICT, lui, n'est pas stocké : il dépend du nombre
# de mois de charges, qui est un paramètre de cabinet, et une
# colonne figée deviendrait fausse le jour où un cabinet le change. Il se
# calcule ici, avec le paramètre en variable liée.


# --- Pièces justificatives du dossier -----------------------


# --- Foyer : rattachement manuel, jamais déduit ---------------------


def _nouveau_foyer(session: SessionSql) -> uuid.UUID:
    """Une ligne `foyer`, et non plus un simple `uuid4` posé sur la
    personne : `personne.foyer_id` est devenu une FK le jour où le
    foyer a porté une donnée propre, son bilan patrimonial de référence.
    L'identifiant est tiré ici plutôt que par le défaut serveur : les deux
    appelants en ont besoin dans la foulée, sans aller-retour."""
    foyer = Foyer(id=uuid.uuid4())
    session.add(foyer)
    session.flush()
    return foyer.id


@router.post("/personnes/{personne_id}/foyer/rattacher", response_model=ReponseFoyer)
def rattacher_foyer(
    personne_id: uuid.UUID,
    corps: CorpsRattacherFoyer,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ReponseFoyer:
    """Rattache la personne au foyer de l'autre membre : son foyer existant
    s'il en a un, sinon un foyer créé et posé sur les deux. Une personne déjà
    rattachée ailleurs change de foyer (le geste est manuel et explicite).
    Les deux contrôles de périmètre passent avant toute écriture : un
    404 ne laisse jamais un foyer à moitié posé."""
    if corps.autre_personne_id == personne_id:
        raise ErreurApi(
            "champs_invalides",
            "Une personne ne se rattache pas à son propre foyer.",
            422,
            {"autre_personne_id": "identique à la personne"},
        )
    # Verrou sur les DEUX lignes, prises dans l'ordre déterministe des
    # identifiants. Sur l'autre membre : deux
    # rattachements simultanés au même membre sans foyer créeraient chacun le
    # leur. Sur la personne : le commit la met à jour de toute façon, la
    # verrouiller d'emblée et en ordre trié évite l'interblocage des
    # rattachements croisés (A vers B et B vers A), où chaque transaction
    # tiendrait la ligne que l'autre attend.
    verrouillees = {
        identifiant: personne_du_perimetre(
            session, utilisateur, identifiant, verrouiller=True
        )
        for identifiant in sorted((personne_id, corps.autre_personne_id))
    }
    personne = verrouillees[personne_id]
    autre = verrouillees[corps.autre_personne_id]
    ancien_foyer_id = personne.foyer_id
    if autre.foyer_id is None:
        autre.foyer_id = _nouveau_foyer(session)
    elif autre.foyer_id != ancien_foyer_id:
        # DEUX MEMBRES, PAS TROIS (même règle que la création du
        # conjoint) : le rattachement n'est pas une porte de
        # côté vers un foyer de trois. Foyer verrouillé, comptage sur tout
        # le foyer, périmètre ignoré.
        _refuser_si_foyer_complet(session, autre.foyer_id)
    personne.foyer_id = autre.foyer_id
    foyer_id = autre.foyer_id
    # L'ORDRE DU FOYER : la personne DEPUIS LAQUELLE on rattache
    # est la première, même si l'autre est plus ancien. Posé à CHAQUE arrivée
    # d'un second membre, sans égard à une valeur antérieure (un foyer
    # d'un seul membre peut en porter une, laissée par un départ). Un
    # rattachement au sein du même foyer ne change rien.
    if ancien_foyer_id != foyer_id:
        foyer = session.get(Foyer, foyer_id)
        if foyer is not None:
            foyer.premier_membre_id = personne.id
    if ancien_foyer_id is not None and ancien_foyer_id != foyer_id:
        # La personne quitte son ancien foyer : il suit la règle du
        # détachement, y compris le choix de bilan qu'elle
        # portait, et son rang de premier membre.
        ancien = session.get(Foyer, ancien_foyer_id)
        if ancien is not None and ancien.bilan_personne_id == personne.id:
            ancien.bilan_personne_id = None
        if ancien is not None and ancien.premier_membre_id == personne.id:
            ancien.premier_membre_id = None
        _dissoudre_si_un_seul_membre(session, ancien_foyer_id)
    session.commit()
    # Rien n'est écrit sur le bilan de référence ici, et c'est voulu :
    # tant que le choix n'est pas ambigu il se DÉDUIT (le seul bilan rempli,
    # ou le membre le plus ancien si aucun ne l'est). Seul le cas où les deux
    # membres ont déjà un bilan rempli se stocke, et il se demande au
    # conseiller : c'est ce que dit `choix_bilan_requis`.
    session.refresh(personne)
    reference = bilan_foyer.resoudre(session, utilisateur, personne)
    return ReponseFoyer(foyer_id=foyer_id, choix_bilan_requis=reference.choix_requis)


def _dirigeants_du_foyer(
    session: SessionSql, utilisateur: Utilisateur, personne: Personne
) -> list[uuid.UUID]:
    """Les personnes dont les sociétés se lisent sur CETTE fiche : elle, et
    les autres membres de son foyer.

    Le patrimoine professionnel est saisi une seule fois pour le foyer.
    Le lire au seul nom du dirigeant faisait répondre « aucune
    société » sur la fiche du conjoint, qui proposait alors d'en créer la
    fiche : deux fiches pour une société, et deux jeux de contrats derrière.

    Membres VISIBLES seulement (`bilan_foyer.membres_visibles`) : un
    foyer peut réunir des personnes de cabinets différents, et les sociétés
    d'un membre invisible n'ont pas à apparaître ici.
    """
    if personne.foyer_id is None:
        return [personne.id]
    membres = bilan_foyer.membres_visibles(session, utilisateur, personne.foyer_id)
    return [membre.id for membre in membres] or [personne.id]


@router.get(
    "/personnes/{personne_id}/societes",
    response_model=list[SocieteLiee],
)
def lister_societes(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> list[SocieteLiee]:
    """Les sociétés du FOYER de cette personne.

    C'est la moitié « retour » de la double liaison : la morale nomme son
    dirigeant par `dirigeant_id`, le dirigeant retrouve les siennes ici. Une
    seule colonne porte les deux sens, elles ne peuvent donc pas se
    contredire.

    Le foyer entier et pas le seul dirigeant, parce que le patrimoine
    professionnel est saisi dans un bilan COMMUN au foyer : la même
    société se lit des deux fiches, et la fiche du conjoint doit l'OUVRIR,
    pas en proposer une deuxième (sinon on crée des fiches en double).
    """
    dirigeant = personne_du_perimetre(session, utilisateur, personne_id)
    lignes = session.execute(
        sa.select(Personne)
        .where(
            Personne.dirigeant_id.in_(_dirigeants_du_foyer(session, utilisateur, dirigeant)),
            # Une société archivée ne se rouvre plus : pas de lien vers un 404.
            non_archivee(),
        )
        .order_by(Personne.nom)
    ).scalars()
    return [
        SocieteLiee(
            id=ligne.id, nom=ligne.nom, statut=ligne.statut,
            societe_origine_id=ligne.societe_origine_id,
        )
        for ligne in lignes
    ]


# Au-delà de ce seuil, un associé est bénéficiaire effectif (art. R. 561-1 CMF) :
# la conformité doit le voir. En dessous, il reste un lien du bilan, et un
# associé à 5 % ne s'invite pas dans une liste que le contrôle lit.
SEUIL_BENEFICIAIRE_EFFECTIF_PCT = 25


@router.get(
    "/personnes/{personne_id}/societes-rattachables",
    response_model=list[SocieteRattachable],
)
def lister_societes_rattachables(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    q: str = Query(default="", max_length=120),
) -> list[SocieteRattachable]:
    """Les sociétés déjà dans l'outil dont le nom ressemble à la saisie, hors
    celles que cette fiche connaît déjà. Vide sous deux caractères."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    terme = q.strip()
    if len(terme) < 2:
        return []
    cabinets, borne = perimetre_personnes(session, utilisateur)
    requete = restreindre_aux_cabinets(sa.select(Personne), cabinets, borne).where(
        Personne.nature == "morale",
        Personne.cabinet_id == personne.cabinet_id,
        condition_recherche_par_mots(terme, [Personne.nom]),
        sa.or_(
            Personne.dirigeant_id.is_(None),
            Personne.dirigeant_id.not_in(_dirigeants_du_foyer(session, utilisateur, personne)),
        ),
    )
    deja = {
        str(ligne.get("societeFicheId"))
        for ligne in bilan_foyer.lire_bilan(session, utilisateur, personne).get("societes") or []
        if isinstance(ligne, dict) and ligne.get("societeFicheId")
    }
    lignes = session.execute(requete.order_by(Personne.nom).limit(10)).scalars()
    return [
        SocieteRattachable(id=ligne.id, nom=ligne.nom, statut=ligne.statut)
        for ligne in lignes
        if str(ligne.id) not in deja
    ]


@router.post(
    "/personnes/{personne_id}/societes/rattacher",
    status_code=201,
)
def rattacher_societe_existante(
    personne_id: uuid.UUID,
    corps: CorpsRattacherSociete,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict[str, Any]:
    """Rattache une personne à une société DÉJÀ dans l'outil : deux
    associés, une société, une seule fiche.

    La ligne posée au bilan de la personne garde `societeFicheId` : nom, forme
    et valorisation se relisent à la source (`societes_rattachees_a_jour`), le
    pourcentage et le rôle restent les siens. Au-delà de 25 %, ou dirigeant, la
    personne entre aussi aux bénéficiaires effectifs de la société.

    UNE SOCIÉTÉ SANS DIRIGEANT, rattachée en dirigeant, le prend : sa fiche
    disait « Ajoutez cette
    société aux sociétés rattachées du dirigeant », et le geste ne la reliait
    à personne. La ligne posée devient alors sa ligne d'audit, comme celle
    d'une société créée depuis le bilan : pas de `societeFicheId`, elle ne se
    relit pas ailleurs, c'est elle qu'on relit.
    """
    personne = personne_du_perimetre(
        session, utilisateur, personne_id, verrouiller=True
    )
    if personne.nature != "physique":
        raise ErreurApi(
            "rattachement_invalide",
            "Seule une personne physique se rattache à une société.",
            409,
        )
    societe = _societe_du_perimetre(
        session, utilisateur, corps.societe_id, verrouiller=True
    )
    if societe.cabinet_id != personne.cabinet_id:
        raise ErreurApi(
            "rattachement_invalide",
            "La société et la personne doivent appartenir au même cabinet.",
            409,
        )
    if societe.dirigeant_id in _dirigeants_du_foyer(session, utilisateur, personne):
        raise ErreurApi(
            "societe_deja_rattachee", "Cette société est déjà rattachée à ce foyer.", 409
        )
    devient_dirigeant = corps.role == "dirigeant" and societe.dirigeant_id is None
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        if devient_dirigeant:
            _exiger_bilan_relu(session, personne, ecriture)
        lignes = list(ecriture.donnees.get("societes") or [])
        if any(
            isinstance(ligne, dict) and ligne.get("societeFicheId") == str(societe.id)
            for ligne in lignes
        ):
            raise ErreurApi(
                "societe_deja_rattachee", "Cette société est déjà rattachée à ce foyer.", 409
            )
        ligne = {
            "id": str(uuid.uuid4()),
            **({} if devient_dirigeant else {"societeFicheId": str(societe.id)}),
            "nom": societe.nom,
            "forme": "",
            "valorisation": "",
            "parts": corps.parts,
            "role": corps.role,
            "detenuPar": "",
            "attribution": bilan_foyer.cle_membre(personne.id)
            if personne.foyer_id else "personne1",
        }
        ecriture.donnees["societes"] = [*lignes, ligne]
    if devient_dirigeant:
        societe.dirigeant_id = personne.id
        societe.societe_origine_id = ligne["id"]
    part = depuis_saisie(corps.parts)
    est_beneficiaire = corps.role == "dirigeant" or part > SEUIL_BENEFICIAIRE_EFFECTIF_PCT
    if est_beneficiaire and session.execute(
        sa.select(BeneficiaireEffectif.id).where(
            BeneficiaireEffectif.societe_id == societe.id,
            BeneficiaireEffectif.personne_id == personne.id,
        )
    ).first() is None:
        session.add(BeneficiaireEffectif(
            societe_id=societe.id, personne_id=personne.id,
            part_detenue=Decimal(str(part)),
        ))
    session.commit()
    return ligne


def _exiger_bilan_relu(
    session: SessionSql, dirigeant: Personne, ecriture: Any
) -> None:
    """La ligne d'audit se pose sur le bilan que tout le monde RELIT : la
    lecture résout le foyer sans périmètre (`societes_rattachees_a_jour`,
    écriture à la source). Un porteur du bilan commun invisible au lecteur
    ferait tomber la ligne sur une copie que personne ne relit : 409, même
    garde que `PATCH /personnes/{id}/audit-societe`."""
    porteur_lu = bilan_foyer.resoudre(session, None, dirigeant).personne_id
    if ecriture.reference.personne_id != porteur_lu:
        raise ErreurApi(
            "societe_sans_audit",
            "Le bilan du dirigeant de cette société est porté par un membre "
            "de son foyer que vous ne pouvez pas modifier.",
            409,
        )


@router.post("/societes/{societe_id}/ligne-audit", status_code=201)
def remettre_ligne_audit(
    societe_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict[str, Any]:
    """Remet la société au bilan de son dirigeant.

    Qualification, exercices et objectifs de l'entreprise vivent sur la ligne
    d'audit du dirigeant. Une société dont la ligne a quitté ce bilan
    (retirée de ses sociétés, fiche d'avant sans ligne d'origine) montrait
    trois onglets vides, sans geste pour en sortir.

    Sans ligne d'origine, une ligne DÉJÀ au bilan qui la désigne est adoptée
    plutôt que doublée : celle qui la rattache (`societeFicheId`, qui devient
    alors sa ligne d'audit), ou une ligne libre au même nom qu'aucune autre
    fiche ne revendique. Sinon la ligne revient sous son identifiant
    d'origine, ou en reçoit un ; elle porte le nom de la fiche et le rôle de
    dirigeant, le reste se saisit ensuite.

    - 409 `sans_dirigeant` : la société n'a pas de dirigeant ; on la rattache
      depuis la fiche de celui-ci (`/societes/rattacher`, rôle dirigeant).
    - 409 `societe_deja_rattachee` : la ligne est déjà au bilan.
    - 409 `societe_sans_audit` : le bilan commun est porté par un membre du
      foyer que le lecteur ne peut pas modifier.
    """
    # Même ordre de verrous que le rattachement : la personne, puis la société.
    societe = _societe_du_perimetre(session, utilisateur, societe_id)
    if societe.dirigeant_id is None:
        raise ErreurApi(
            "sans_dirigeant",
            "Cette société n'a pas de dirigeant : rattachez-la depuis la fiche de son dirigeant.",
            409,
        )
    dirigeant = personne_du_perimetre(
        session, utilisateur, societe.dirigeant_id, verrouiller=True
    )
    societe = _societe_du_perimetre(session, utilisateur, societe_id, verrouiller=True)
    with bilan_foyer.ecrire_bilan(session, utilisateur, dirigeant) as ecriture:
        _exiger_bilan_relu(session, dirigeant, ecriture)
        lignes = list(ecriture.donnees.get("societes") or [])
        origine = societe.societe_origine_id
        if origine and any(
            isinstance(ligne, dict) and ligne.get("id") == origine for ligne in lignes
        ):
            raise ErreurApi(
                "societe_deja_rattachee",
                "Cette société est déjà au bilan de son dirigeant.",
                409,
            )
        adoptee = None if origine else _ligne_a_adopter(session, societe, lignes)
        if adoptee is not None:
            ligne = {
                cle: valeur for cle, valeur in lignes[adoptee].items()
                if cle != "societeFicheId"
            }
            ligne["id"] = ligne.get("id") or str(uuid.uuid4())
            lignes[adoptee] = ligne
            ecriture.donnees["societes"] = lignes
        else:
            ligne = {
                "id": origine or str(uuid.uuid4()),
                "nom": societe.nom,
                "forme": "",
                "valorisation": "",
                "parts": "",
                "role": "dirigeant",
                "detenuPar": "",
                "attribution": bilan_foyer.cle_membre(dirigeant.id)
                if dirigeant.foyer_id else "personne1",
            }
            ecriture.donnees["societes"] = [*lignes, ligne]
    societe.societe_origine_id = ligne["id"]
    session.commit()
    return ligne


def _ligne_a_adopter(
    session: SessionSql, societe: Personne, lignes: list[Any]
) -> int | None:
    """Le rang d'une ligne du bilan qui désigne déjà cette société : celle qui
    la rattache, sinon une ligne libre au même nom qu'aucune autre fiche
    société ne revendique comme ligne d'origine."""
    for rang, ligne in enumerate(lignes):
        if isinstance(ligne, dict) and ligne.get("societeFicheId") == str(societe.id):
            return rang
    nom = " ".join(societe.nom.split()).casefold()
    for rang, ligne in enumerate(lignes):
        if (
            isinstance(ligne, dict)
            and not ligne.get("societeFicheId")
            and " ".join(str(ligne.get("nom") or "").split()).casefold() == nom
            and (
                not ligne.get("id")
                or session.execute(
                    sa.select(Personne.id).where(
                        Personne.societe_origine_id == str(ligne["id"])
                    )
                ).first() is None
            )
        ):
            return rang
    return None


@router.get(
    "/personnes/{personne_id}/societes-beneficiaire",
    response_model=list[SocieteBeneficiaire],
)
def lister_societes_beneficiaire(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> list[SocieteBeneficiaire]:
    """Les sociétés dont cette personne est bénéficiaire effectif.

    La moitié « retour » de la liaison, comme `GET /societes` pour le
    dirigeant : une bascule entre fiches liées se lit des deux côtés, sinon
    on ne sort d'une fiche que par où l'on y est entré.

    Vide et non 404 quand il n'y en a aucune : ne pas être bénéficiaire
    effectif n'est pas une erreur.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    lignes = session.execute(
        sa.select(BeneficiaireEffectif, Personne)
        .join(Personne, Personne.id == BeneficiaireEffectif.societe_id)
        .where(BeneficiaireEffectif.personne_id == personne.id, non_archivee())
        .order_by(Personne.nom)
    ).all()
    return [
        SocieteBeneficiaire(
            id=societe.id,
            nom=societe.nom,
            statut=societe.statut,
            part_detenue=liaison.part_detenue,
            est_signataire=societe.signataire_id == personne.id,
        )
        for liaison, societe in lignes
    ]


@router.post(
    "/personnes/{personne_id}/societes",
    response_model=ReponseSocieteCreee,
    status_code=201,
)
def creer_societe(
    personne_id: uuid.UUID,
    corps: CorpsCreerSociete,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ReponseSocieteCreee:
    """Ouvre la fiche d'une SOCIÉTÉ à partir de l'audit de son dirigeant.

    Des clients ouvrent des contrats au nom de leur société et pas en nom
    propre : c'est sur la société que passent les ordres et les contrats,
    et sur elle que porte la conformité.

    La société naît PERSONNE MORALE et non dans une table à part : elle
    hérite ainsi du pipe, de la conformité et du dépôt de pièces sans une
    ligne de plus.

    Statut `prospect` et AUCUNE opportunité ouverte, même règle que le
    conjoint du foyer : la société existe, elle n'est pas encore une
    affaire qu'on travaille. Elle le devient au geste du conseiller.

    Cabinet et conseiller sont ceux du dirigeant : une société conseillée
    par quelqu'un d'autre que celui qui la saisit sortirait du périmètre de
    son auteur.

    Le dirigeant naît DÉJÀ bénéficiaire effectif de sa société, dans la
    MÊME transaction : il ne doit jamais y
    avoir zéro bénéficiaire effectif, et c'est lui la seule personne dont
    l'existence est garantie à cet instant. `part_detenue` reste nulle,
    faute de la connaître ici : un zéro affirmerait une absence de
    détention (commentaire de la colonne). L'identité ne se recopie pas,
    la liaison pointe la personne du dirigeant, donc civilité, nom, email
    et téléphone se lisent à la source et ne peuvent pas diverger.
    """
    dirigeant = personne_du_perimetre(
        session, utilisateur, personne_id, verrouiller=True
    )
    if dirigeant.nature != "physique":
        # Une société n'a pas de sociétés : la chaîne de participations se
        # décrit dans l'audit (« en direct ou via une holding »), elle ne
        # s'empile pas en fiches.
        raise ErreurApi(
            "dirigeant_invalide",
            "Une société ne peut pas être le dirigeant d'une autre.",
            409,
        )
    if corps.societe_origine_id:
        # Deux clics sur le même bouton ne font pas deux sociétés : la
        # seconde serait invisible du dirigeant et porterait ses propres
        # contrats.
        # Le foyer entier : la ligne d'audit est la MÊME des deux fiches,
        # celle du conjoint ne doit pas en ouvrir un double.
        existante = session.execute(
            sa.select(Personne).where(
                Personne.dirigeant_id.in_(_dirigeants_du_foyer(
                    session, utilisateur, dirigeant
                )),
                Personne.societe_origine_id == corps.societe_origine_id,
            ).limit(1)
        ).scalars().first()
        if existante is not None:
            raise ErreurApi(
                "societe_deja_creee",
                "Cette société a déjà sa fiche.",
                409,
            )
    societe = Personne(
        cabinet_id=dirigeant.cabinet_id,
        conseiller_id=dirigeant.conseiller_id,
        statut="prospect",
        nature="morale",
        nom=corps.nom.strip(),
        dirigeant_id=dirigeant.id,
        societe_origine_id=corps.societe_origine_id,
    )
    session.add(societe)
    session.flush()
    # Le dirigeant est DÉJÀ bénéficiaire effectif de sa société : la liste
    # ne doit jamais être vide. `part_detenue` reste nulle, non connue ici.
    session.add(BeneficiaireEffectif(
        societe_id=societe.id, personne_id=dirigeant.id,
    ))
    session.commit()
    return ReponseSocieteCreee(
        personne_id=societe.id, dirigeant_id=dirigeant.id
    )


@router.patch("/societes/{societe_id}", status_code=204)
def renommer_societe(
    societe_id: uuid.UUID,
    corps: CorpsRenommerSociete,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Response:
    """Corrige la raison sociale d'une fiche société.

    Sans cette route, la société se nommait à la création et jamais plus.

    UN GESTE, DEUX ÉCRITURES, et c'est tout l'objet de cette route. Le nom
    d'une société vit à deux endroits : la ligne CRM de la morale (l'entête
    de sa fiche, les listes, le pipe) et la ligne de l'audit du dirigeant
    dont elle est née (`societe_origine_id`), qui alimente sa carte
    Qualification. N'écrire que la première ferait diverger les deux au
    premier renommage, et la doctrine « toute correction se fait à la
    source » désignerait alors une source qui contredit l'écran.

    L'audit ne suit QUE si la société en vient : une fiche créée sans ligne
    d'origine (ou dont le dirigeant a disparu) se renomme seule, ce qui est
    exactement son état.
    """
    societe = _societe_du_perimetre(
        session, utilisateur, societe_id, verrouiller=True
    )
    nom = corps.nom.strip()
    societe.nom = nom
    dirigeant = (
        session.get(Personne, societe.dirigeant_id)
        if societe.dirigeant_id
        else None
    )
    if dirigeant is not None and societe.societe_origine_id:
        # Par le chemin d'écriture unique du bilan : il verrouille
        # et résout le foyer, là où un UPDATE du JSONB écraserait ce qu'un
        # écran ouvert est en train d'écrire.
        with bilan_foyer.ecrire_bilan(session, utilisateur, dirigeant) as ecriture:
            lignes = ecriture.donnees.get("societes")
            if isinstance(lignes, list):
                for ligne in lignes:
                    if (
                        isinstance(ligne, dict)
                        and ligne.get("id") == societe.societe_origine_id
                    ):
                        ligne["nom"] = nom
    session.commit()
    return Response(status_code=204)


def _tenue_par(personne: Personne) -> sa.ColumnElement[bool]:
    """Les sociétés que `personne` dirige ou pour lesquelles elle signe."""
    return sa.or_(
        Personne.dirigeant_id == personne.id,
        Personne.signataire_id == personne.id,
    )


def _refuser_si_elle_tient_une_societe(
    session: SessionSql, personne: Personne
) -> None:
    """Une physique qui dirige ou signe pour une société ne s'efface pas.

    Les deux clés étrangères passeraient à NULL : la fiche société
    survivrait, sans dirigeant ni signataire, et rien à l'écran ne dirait
    pourquoi. Le conseiller supprime la société d'abord, ou lui désigne
    quelqu'un d'autre."""
    societes = session.execute(
        sa.select(Personne.nom).where(
            _tenue_par(personne),
            # Une société archivée par la suppression ne se supprime
            # plus : elle ne refuse pas, elle archive (`societes_archivees`).
            non_archivee(),
        ).limit(5)
    ).scalars().all()
    if societes:
        raise ErreurApi(
            "dirige_une_societe",
            "Cette personne dirige ou signe pour une société : supprimez "
            "d'abord la fiche société, ou désignez quelqu'un d'autre.",
            409,
            details={"societes": ", ".join(societes)},
        )


def _nombre_de_membres(session: SessionSql, foyer_id: uuid.UUID | None) -> int:
    """Le nombre de membres du foyer, périmètre ignoré (0 hors foyer)."""
    if foyer_id is None:
        return 0
    return session.execute(
        sa.select(sa.func.count())
        .select_from(Personne)
        .where(Personne.foyer_id == foyer_id)
    ).scalar_one()


def _refuser_si_elle_porte_le_bilan_du_foyer(
    session: SessionSql, utilisateur: Utilisateur, personne: Personne
) -> None:
    """Le volet COMMUN du bilan vit sur la ligne de la référence.

    Supprimer cette ligne-là emporterait le patrimoine, les revenus, les
    charges et les coordonnées du MÉNAGE, pas seulement ceux de la personne -
    et l'autre membre découvrirait sa fiche vidée. On refuse tant qu'il
    reste quelqu'un pour porter le bilan ; seul dans son foyer, plus rien à
    protéger."""
    if personne.foyer_id is None:
        return
    membres = bilan_foyer.membres_visibles(session, utilisateur, personne.foyer_id)
    autres = [m for m in membres if m.id != personne.id]
    if not autres:
        return
    reference = bilan_foyer.resoudre(session, utilisateur, personne)
    if reference.personne_id != personne.id:
        return
    raise ErreurApi(
        "porte_le_bilan_du_foyer",
        "Cette fiche porte le bilan du foyer : le supprimer emporterait le "
        "patrimoine du ménage. Désignez d'abord l'autre membre comme "
        "référence du bilan.",
        409,
        details={"autre_membre": autres[0].nom},
    )


def _traces_opposables(session: SessionSql, personne: Personne) -> dict[str, int]:
    """Les traces opposables de la fiche, comptées (zéros compris) : ce qui
    fait d'une suppression un ARCHIVAGE. Partagé par le
    geste et par son aperçu."""
    return {
        "documents": _compter(
            session,
            sa.select(DocumentGenere.id).where(DocumentGenere.personne_id == personne.id),
        ),
        "pieces_deposees": _compter(
            session,
            sa.select(SoumissionDepot.id).where(SoumissionDepot.personne_id == personne.id),
        ),
        # LES CONTRÔLES LCB-FT FIGÉS. Ils partaient en
        # CASCADE avec la personne (`questionnaire_envoi.personne_id`,
        # ON DELETE CASCADE) sans jamais être comptés ici : une fiche portant
        # un RLAB validé mais aucun document généré se supprimait, et le RLAB
        # avec elle.
        #
        # La réglementation impose de CONSERVER les RLAB et leurs
        # justificatifs cinq ans après la fin de la relation. Un contrôle figé est donc, au sens
        # exact du mot, une trace opposable : il ne s'efface pas parce qu'on
        # range une fiche. Les questionnaires NON validés ne comptent pas -
        # un brouillon n'atteste rien.
        "controles_lcbft": _compter(
            session,
            sa.select(QuestionnaireEnvoi.id).where(
                QuestionnaireEnvoi.personne_id == personne.id,
                QuestionnaireEnvoi.modele.in_(tuple(MODELES_LCBFT)),
                QuestionnaireEnvoi.valide_le.is_not(None),
            ),
        ),
        # LA PREUVE DU CRIBLAGE DES GELS. Elle part en CASCADE
        # avec la personne (`criblage_correspondance.personne_id`) : une
        # correspondance encore à lever ou retenue s'effaçait avec la fiche,
        # et avec elle la trace du contrôle (L561-12, conservation cinq ans).
        # Une correspondance levée ne retient pas (point encore à confirmer
        # côté conformité).
        "criblage": _compter(
            session,
            sa.select(CriblageCorrespondance.id).where(
                CriblageCorrespondance.personne_id == personne.id,
                CriblageCorrespondance.statut.in_(("a_lever", "retenue")),
            ),
        ),
        # UNE SOCIÉTÉ ARCHIVÉE QU'ELLE DIRIGE. La
        # supprimer passerait `dirigeant_id` / `signataire_id` à NULL : la
        # société archivée, dont les traces se conservent, perdrait qui la
        # dirigeait. Elle s'archive donc avec elle.
        "societes_archivees": _compter(
            session,
            sa.select(Personne.id).where(_tenue_par(personne), Personne.archivee_le.is_not(None)),
        ),
    }


def _compter(session: SessionSql, requete: Select) -> int:
    return session.execute(
        sa.select(sa.func.count()).select_from(requete.subquery())
    ).scalar_one()


def _ce_qui_part(session: SessionSql, personne: Personne) -> dict[str, int]:
    """Ce que la suppression emporte, compté pour la confirmation :
    les familles qu'un conseiller reconnaît, pas chaque table que la
    suppression vide."""
    opportunites = sa.select(Opportunite.id).where(
        Opportunite.personne_id == personne.id
    )
    return {
        "rendez_vous": _compter(
            session, sa.select(RendezVous.id).where(RendezVous.opportunite_id.in_(opportunites))
        ),
        "opportunites": _compter(session, opportunites),
        "interactions": _compter(
            session, sa.select(Interaction.id).where(Interaction.personne_id == personne.id)
        ),
        "pieces": _compter(
            session,
            sa.select(PieceDossier.id).where(
                PieceDossier.personne_id == personne.id, PieceDossier.supprime_le.is_(None)
            ),
        ),
        "questionnaires": _compter(
            session,
            sa.select(QuestionnaireEnvoi.id).where(QuestionnaireEnvoi.personne_id == personne.id),
        ),
        "mails_programmes": _compter(
            session,
            sa.select(EmailProgramme.id).where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.statut == "en_attente",
            ),
        ),
    }


def _refuser_si_un_gel_reste_a_lever(session: SessionSql, personne: Personne) -> None:
    """Une correspondance au registre des gels encore `a_lever`. Archivée,
    la fiche sortirait de la conformité et
    plus personne ne lèverait le doute ; supprimée, la preuve du contrôle
    partirait en cascade. Le conseiller statue d'abord. Les deux natures :
    une société se crible comme une personne."""
    reste = session.execute(
        sa.select(CriblageCorrespondance.id)
        .where(
            CriblageCorrespondance.personne_id == personne.id,
            CriblageCorrespondance.statut == "a_lever",
        )
        .limit(1)
    ).scalar_one_or_none()
    if reste is not None:
        raise ErreurApi(
            "gel_a_lever",
            "Une correspondance au registre des gels reste à lever : levez-la "
            "ou retenez-la dans « Conformité client » avant de supprimer la "
            "fiche.",
            409,
        )


def _refuser_les_gardes_actionnables(
    session: SessionSql, utilisateur: Utilisateur, personne: Personne
) -> None:
    """Les refus qui demandent un geste au conseiller, valables pour
    la suppression comme pour l'archivage : le gel à lever (les deux
    natures), puis les deux propres aux physiques. Partagé par le geste et
    par son aperçu ; n'écrit rien. Un foyer de deux ne refuse pas : il se
    sépare d'abord (`_separer_du_foyer`)."""
    _refuser_si_un_gel_reste_a_lever(session, personne)
    if personne.nature != "physique":
        return
    _refuser_si_elle_tient_une_societe(session, personne)
    if _nombre_de_membres(session, personne.foyer_id) != 2:
        _refuser_si_elle_porte_le_bilan_du_foyer(session, utilisateur, personne)


@router.get("/personnes/{personne_id}/suppression", response_model=ApercuSuppression)
def apercu_suppression(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ApercuSuppression:
    """Ce que `DELETE /personnes/{id}` ferait, sans rien écrire : le mode,
    ce qui part ou ce qui est conservé, et le refus
    qui l'arrêterait. La confirmation le dit avant le clic. Même périmètre
    que le geste (celui d'ÉCRITURE) : un aperçu ouvert à qui ne peut pas
    supprimer annoncerait un geste qui finirait en 403 ou 404."""
    exiger_ecriture_du_dossier(session, utilisateur)
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    conserves = {c: n for c, n in _traces_opposables(session, personne).items() if n}
    refus = None
    try:
        _refuser_les_gardes_actionnables(session, utilisateur, personne)
    except ErreurApi as erreur:
        refus = {"code": erreur.code, "message": erreur.message, "details": erreur.details}
    if conserves:
        return ApercuSuppression(
            mode="archivage", supprimes={}, conserves=conserves, refus=refus
        )
    supprimes = {c: n for c, n in _ce_qui_part(session, personne).items() if n}
    return ApercuSuppression(
        mode="suppression", supprimes=supprimes, conserves={}, refus=refus
    )


def _archiver(session: SessionSql, utilisateur: Utilisateur, personne: Personne) -> None:
    """La fiche sort des outils, ses traces restent.
    Ne commite pas.

    - ce qui AGIRAIT dans le futur s'arrête, comme la suppression l'aurait
      retiré : les mails programmés en attente passent `annule` (les mails
      partis restent, c'est l'historique de la relation), les liens de dépôt
      vivants sont révoqués ;
    - elle quitte son foyer (le foyer de deux est déjà séparé) : un membre
      invisible compterait encore dans le plafond de deux et dans la
      résolution du bilan ;
    - TOUT LE RESTE RESTE TEL QUEL (opportunités, rendez-vous,
      interactions, pièces et leurs fichiers, questionnaires) : la ligne
      n'est plus lue par aucun outil (`personnes.non_archivee`), et ne rien
      effacer est le seul choix qui ne perde jamais une trace qu'on aurait
      mal classée.

    raccourci: ni désarchivage ni purge à cinq ans. Plafond : les fiches
    archivées s'accumulent en base. Upgrade : un écran de conformité qui
    les liste et purge celles dont la conservation est échue."""
    session.execute(
        sa.update(EmailProgramme)
        .where(
            EmailProgramme.personne_id == personne.id,
            EmailProgramme.statut == "en_attente",
        )
        .values(statut="annule")
        .execution_options(synchronize_session=False)
    )
    lien_depot.revoquer_liens(session, personne.id)
    if personne.foyer_id is not None:
        foyer = session.get(Foyer, personne.foyer_id)
        if foyer is not None and foyer.bilan_personne_id == personne.id:
            foyer.bilan_personne_id = None
        if foyer is not None and foyer.premier_membre_id == personne.id:
            foyer.premier_membre_id = None
        personne.foyer_id = None
        if foyer is not None:
            _dissoudre_si_un_seul_membre(session, foyer.id)
    personne.archivee_le = sa.func.now()
    personne.archivee_par = utilisateur.id


@router.delete("/personnes/{personne_id}", status_code=204)
def supprimer_societe(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Response:
    """Supprime une fiche créée par erreur (sans quoi une fiche société
    créée par erreur persistait hors pipe).

    LES DEUX NATURES, physiques comprises. Elle était réservée aux morales, au motif qu'une fiche physique porte un historique
    de relation. C'est vrai d'un CLIENT, pas d'un lead saisi deux fois ni
    d'un prospect créé sur un mauvais nom - et ceux-là restaient à vie.

    CE QUI PROTÈGE L'HISTORIQUE N'EST PAS LA NATURE, CE SONT LES TRACES.
    Une fiche qui porte un document réglementaire, une pièce déposée, un
    contrôle LCB-FT
    figé ou une correspondance au registre des gels ouverte ou retenue
    (`_traces_opposables`) est ARCHIVÉE, plus refusée (le conseiller n'est
    pas bloqué) : elle sort de tous les
    outils du conseiller et répond 404, ses traces restent en base
    (conservation cinq ans, L561-12). Le 409
    `fiche_utilisee` n'existe plus. Détail dans `_archiver`.

    TROIS REFUS, pour la suppression comme pour l'archivage, et chacun
    évite une perte silencieuse :

    - une correspondance au registre des gels reste À LEVER (409
      `gel_a_lever`, les deux natures) : archivée, la fiche
      sortirait de la conformité et personne ne lèverait plus le doute ;
    - elle DIRIGE ou SIGNE pour une société (409 `dirige_une_societe`) : la
      clé étrangère passerait à NULL et la fiche société se retrouverait
      sans dirigeant, sans que rien ne le dise ;
    - elle PORTE LE BILAN d'un foyer de plus de deux membres (409
      `porte_le_bilan_du_foyer`, foyers d'avant le plafond de deux) : le
      volet commun vit sur SA ligne, le supprimer emporterait le
      patrimoine du ménage. Le conseiller désigne d'abord un autre membre.

    UN FOYER DE DEUX SE SÉPARE D'ABORD (rien ne se perd) :
    même séquence que le détachement (`_separer_du_foyer`), puis la
    suppression ou l'archivage. Le membre restant repart avec ses éléments
    du bilan et les éléments communs en entier, que la personne supprimée
    ait porté le bilan ou non ; seule la part de la personne supprimée part
    avec elle.

    Ce qui part avec une fiche SUPPRIMÉE : opportunités, rendez-vous,
    interactions, liens de dépôt, mails
    programmés, pièces attendues et verdicts ; la fiche, les
    questionnaires, le dossier réglementaire, le criblage levé, les
    bénéficiaires effectifs suivent par cascade en base.
    Les fichiers des pièces quittent le Storage après le commit.

    `GET /personnes/{id}/suppression` (`apercu_suppression`) dit d'avance
    le mode, ce qui part ou reste, et le refus.
    """
    societe = personne_du_perimetre(
        session, utilisateur, personne_id, verrouiller=True
    )
    opportunites = sa.select(Opportunite.id).where(
        Opportunite.personne_id == societe.id
    )
    archiver = any(_traces_opposables(session, societe).values())
    _refuser_les_gardes_actionnables(session, utilisateur, societe)
    if societe.nature == "physique" and _nombre_de_membres(session, societe.foyer_id) == 2:
        _separer_du_foyer(session, societe)
    if archiver:
        _archiver(session, utilisateur, societe)
        session.commit()
        return Response(status_code=204)
    foyer_id = societe.foyer_id
    # Les fichiers des pièces, relevés avant que leurs lignes partent.
    chemins_pieces = list(
        session.execute(
            sa.select(PieceDossier.chemin_stockage).where(
                PieceDossier.personne_id == societe.id
            )
        ).scalars()
    )
    avait_une_photo = societe.photo_url is not None
    # Dans l'ordre des dépendances, pour les tables sans cascade en base.
    for modele, condition in (
        (RendezVous, RendezVous.opportunite_id.in_(opportunites)),
        (Opportunite, Opportunite.personne_id == societe.id),
        (Interaction, Interaction.personne_id == societe.id),
        (LienDepot, LienDepot.personne_id == societe.id),
        (EmailProgramme, EmailProgramme.personne_id == societe.id),
        (VerdictPiece, VerdictPiece.personne_id == societe.id),
        (PieceDossier, PieceDossier.personne_id == societe.id),
        (SignataireDocument, SignataireDocument.personne_id == societe.id),
    ):
        session.execute(sa.delete(modele).where(condition))
    session.delete(societe)
    if foyer_id is not None:
        _dissoudre_si_un_seul_membre(session, foyer_id)
    session.commit()
    # Les objets Storage ensuite, la ligne d'abord (même ordre que
    # `conformite_cabinet.retirer_brouillon`) : une panne laisse un déchet
    # balayable et journalisé, jamais une fiche à moitié supprimée.
    # `supprimer_piece` est idempotent. Sans ce retrait, les pièces
    # d'identité d'une fiche supprimée restaient à vie dans le bucket.
    # Tout échec est rattrapé, pas seulement le 503 relayé : après le commit,
    # une configuration Storage absente (RuntimeError) rendrait un 500 sur
    # une fiche déjà supprimée.
    for chemin in chemins_pieces:
        try:
            stockage_documents.supprimer_piece(chemin)
        except Exception:  # noqa: BLE001 - la suppression est déjà commitée
            _journal.exception(
                "Fiche supprimée, objet Storage resté en place (à balayer) : cle=%s",
                chemin,
            )
    if avait_une_photo:
        try:
            stockage_photos.supprimer_photo(personne_id)
        except Exception:  # noqa: BLE001 - la suppression est déjà commitée
            _journal.exception(
                "Fiche supprimée, photo restée en place (à balayer) : personne=%s",
                personne_id,
            )
    return Response(status_code=204)


def _refuser_si_foyer_complet(session: SessionSql, foyer_id: uuid.UUID) -> None:
    """UN CONJOINT, PAS DEUX : un double clic sur « Créer le conjoint »
    rendait deux 201 et un foyer de trois. Partagé par la création du conjoint
    et le rattachement.

    Le foyer est verrouillé pour que deux entrées lancées depuis deux fiches
    différentes se sérialisent ; celles lancées depuis la même fiche le sont
    déjà par le verrou de la personne. Le comptage porte sur tout le foyer,
    périmètre ignoré : un membre qu'on ne voit pas reste un membre."""
    session.get(Foyer, foyer_id, with_for_update=True)
    membres = session.execute(
        sa.select(sa.func.count())
        .select_from(Personne)
        .where(Personne.foyer_id == foyer_id)
    ).scalar_one()
    if membres >= 2:
        raise ErreurApi(
            "foyer_complet",
            "Ce foyer compte déjà deux membres : retirez-en un avant d'y "
            "ajouter quelqu'un.",
            409,
        )


def _dissoudre_si_un_seul_membre(session: SessionSql, foyer_id: uuid.UUID) -> None:
    """À une personne, ce n'est plus un foyer. Appelé par la suppression
    d'une fiche et par le
    détachement : l'un et l'autre laissaient le membre restant marqué
    « Dans un foyer » sans conjoint, et la modale lui proposait de se
    détacher de lui-même.

    Compté sur TOUT le foyer, pas sur le périmètre de l'utilisateur : la
    question est de savoir si le foyer existe encore, pas ce qu'on en voit.
    Ne touche pas au bilan : le détachement le sépare lui-même
    (`separation_foyer`), la suppression laisse au membre restant sa propre
    ligne."""
    session.flush()
    restants = session.execute(
        sa.select(Personne).where(Personne.foyer_id == foyer_id).limit(2)
    ).scalars().all()
    if len(restants) != 1:
        return
    foyer = session.get(Foyer, foyer_id)
    if foyer is not None:
        foyer.bilan_personne_id = None
        foyer.premier_membre_id = None
    restants[0].foyer_id = None


def _societe_du_perimetre(
    session: SessionSql,
    utilisateur: Utilisateur,
    societe_id: uuid.UUID,
    verrouiller: bool = False,
) -> Personne:
    """La personne MORALE visée, ou 409. Une physique n'a ni bénéficiaires
    effectifs ni signataire : la question ne se pose que d'une société.
    Partagée par la création, le rattachement, la liste et la désignation
    du signataire : le message reste générique aux deux, jamais au singulier
    « bénéficiaires effectifs » qui serait hors sujet sur `/signataire`."""
    societe = personne_du_perimetre(
        session, utilisateur, societe_id, verrouiller=verrouiller
    )
    if societe.nature != "morale":
        raise ErreurApi(
            "societe_invalide",
            "Seule une personne morale porte des bénéficiaires effectifs "
            "et un signataire.",
            409,
        )
    return societe


@router.post(
    "/personnes/{societe_id}/beneficiaires",
    response_model=ReponseBeneficiaireCree,
    status_code=201,
)
def creer_beneficiaire_effectif(
    societe_id: uuid.UUID,
    corps: CorpsCreerBeneficiaire,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ReponseBeneficiaireCree:
    """Crée un bénéficiaire effectif et sa fiche, HORS PIPE.

    La création d'un bénéficiaire effectif crée automatiquement une fiche
    prospect hors pipe, même logique que le rattachement du conjoint.

    Statut `prospect` et AUCUNE opportunité, même règle que le conjoint du
    foyer et que la société : c'est un contact de conformité,
    pas une affaire qu'on travaille. En ouvrir une poserait dans le kanban
    une carte que personne n'a décidé de travailler.

    Cabinet et conseiller sont ceux de la SOCIÉTÉ : un bénéficiaire effectif
    conseillé par quelqu'un d'autre sortirait du périmètre de son auteur.

    UNE SEULE TRANSACTION pour la personne et la liaison : deux appels
    laisseraient un contact orphelin le jour où le second échoue.
    """
    societe = _societe_du_perimetre(
        session, utilisateur, societe_id, verrouiller=True
    )
    # Une adresse du cabinet n'est jamais celle d'un client.
    refuser_une_adresse_du_cabinet(session, societe.cabinet_id, corps.email)
    beneficiaire = Personne(
        cabinet_id=societe.cabinet_id,
        conseiller_id=societe.conseiller_id,
        statut="prospect",
        nature="physique",
        civilite=corps.civilite,
        nom=corps.nom.strip(),
        prenom=(corps.prenom or "").strip() or None,
        email=(corps.email or "").strip() or None,
        telephone=(corps.telephone or "").strip() or None,
        date_naissance=corps.date_naissance,
    )
    session.add(beneficiaire)
    session.flush()
    pays = (corps.pays_naissance or "").strip()
    if pays:
        # Chemin d'écriture UNIQUE du bilan : `ecrire_bilan`, jamais
        # une `FichePatrimoniale` posée ici. `lieuNaissance` vit sous
        # `personne1`, clé PERSONNELLE : elle atterrit sur la ligne propre du
        # bénéficiaire, et c'est le chemin unique qui le garantit le jour où
        # il rejoint un foyer. Construire la ligne en direct la ferait, sur
        # un foyer, disparaître de son écran et compter en double dans les
        # agrégats.
        #
        # Pas de `materialiser` : ce canal est automatique, la ligne ne naît
        # que parce qu'on écrit vraiment quelque chose. Sans pays, le `if`
        # ci-dessus laisse le bénéficiaire sans aucun bilan.
        #
        # UNE SEULE CLÉ écrite, et c'est voulu : le pré-remplissage CRM
        # ne pose une valeur que sur une clé JAMAIS enregistrée.
        # Écrire `personne1` en entier priverait la fiche de son nom, de son
        # prénom et de ses coordonnées, qui sont déjà sur la personne. Poser
        # le bloc plutôt que le fusionner n'écrase rien : le bénéficiaire
        # vient d'être créé, son bilan est vide.
        with bilan_foyer.ecrire_bilan(
            session, utilisateur, beneficiaire
        ) as ecriture:
            ecriture.donnees["personne1"] = {"lieuNaissance": pays}
    liaison = BeneficiaireEffectif(
        societe_id=societe.id,
        personne_id=beneficiaire.id,
        part_detenue=corps.part_detenue,
    )
    session.add(liaison)
    session.commit()
    return ReponseBeneficiaireCree(
        personne_id=beneficiaire.id, beneficiaire_id=liaison.id
    )


@router.post(
    "/personnes/{societe_id}/beneficiaires/rattacher",
    response_model=ReponseBeneficiaireCree,
    status_code=201,
)
def rattacher_beneficiaire_effectif(
    societe_id: uuid.UUID,
    corps: CorpsRattacherBeneficiaire,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ReponseBeneficiaireCree:
    """Rattache une personne déjà connue comme bénéficiaire effectif.

    Chemin DISTINCT de la création, et non un corps à deux formes : deux
    gestes différents, deux refus différents (même doctrine que pour le
    conjoint).

    Le dirigeant y a sa place : il est souvent l'associé majoritaire, et
    l'exclure obligerait à saisir deux fois la même personne.

    Une personne MORALE y a sa place aussi : le document de référence le
    prévoit (« si un bénéficiaire est une personne morale, collecter aussi
    ses Kbis, statuts, bilan et bénéficiaires »). Seul le chemin de CRÉATION
    reste réservé aux physiques, ses champs étant ceux d'un individu.
    """
    societe = _societe_du_perimetre(
        session, utilisateur, societe_id, verrouiller=True
    )
    # Filtré par le périmètre comme tout le reste : on ne rattache que
    # ce que CE conseiller peut voir.
    beneficiaire = personne_du_perimetre(
        session, utilisateur, corps.personne_id
    )
    existante = session.execute(
        sa.select(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id,
            BeneficiaireEffectif.personne_id == beneficiaire.id,
        )
    ).scalar_one_or_none()
    if existante is not None:
        raise ErreurApi(
            "beneficiaire_deja_rattache",
            "Cette personne est déjà bénéficiaire effectif de la société.",
            409,
        )
    liaison = BeneficiaireEffectif(
        societe_id=societe.id,
        personne_id=beneficiaire.id,
        part_detenue=corps.part_detenue,
    )
    session.add(liaison)
    session.commit()
    return ReponseBeneficiaireCree(
        personne_id=beneficiaire.id, beneficiaire_id=liaison.id
    )


def _liaison_du_perimetre(
    session: SessionSql, utilisateur: Utilisateur, beneficiaire_id: uuid.UUID
) -> BeneficiaireEffectif:
    """La liaison visée, si sa SOCIÉTÉ est dans le périmètre. Le contrôle
    porte sur la société : c'est elle qu'on regarde quand on corrige un
    bénéficiaire effectif."""
    liaison = session.get(BeneficiaireEffectif, beneficiaire_id)
    if liaison is None:
        raise ErreurApi("introuvable", "Bénéficiaire effectif inconnu.", 404)
    personne_du_perimetre(session, utilisateur, liaison.societe_id)
    return liaison


def _beneficiaire_lie(
    session: SessionSql,
    utilisateur: Utilisateur,
    liaison: BeneficiaireEffectif,
    personne: Personne,
    societe: Personne,
) -> BeneficiaireLie:
    """Construit la réponse partagée par le `GET` (liste) et le `PATCH` :
    l'identité vient de `personne`, jamais d'une copie sur la liaison. La
    part SAISIE sur la liaison, et à côté la détention directe que l'audit
    du dirigeant lui donne : deux champs,
    pour que l'effacement de la saisie reste possible et que l'audit ne se
    recopie jamais par un enregistrement."""
    return BeneficiaireLie(
        id=liaison.id,
        personne_id=personne.id,
        civilite=personne.civilite,
        nom=personne.nom,
        prenom=personne.prenom,
        email=personne.email,
        telephone=personne.telephone,
        date_naissance=personne.date_naissance,
        statut=personne.statut,
        nature=personne.nature,
        part_detenue=liaison.part_detenue,
        part_auditee=reglementaire.part_directe_auditee(
            session, utilisateur, societe, personne
        ),
        est_signataire=societe.signataire_id == personne.id,
    )


@router.get(
    "/personnes/{societe_id}/beneficiaires",
    response_model=list[BeneficiaireLie],
)
def lister_beneficiaires_effectifs(
    societe_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> list[BeneficiaireLie]:
    """Les bénéficiaires effectifs d'une société.

    Triés par nom : une liste de conformité se relit, un ordre d'insertion
    ne se relit pas.
    """
    societe = _societe_du_perimetre(session, utilisateur, societe_id)
    lignes = session.execute(
        sa.select(BeneficiaireEffectif, Personne)
        .join(Personne, Personne.id == BeneficiaireEffectif.personne_id)
        .where(BeneficiaireEffectif.societe_id == societe.id)
        .order_by(Personne.nom, Personne.prenom)
    ).all()
    return [
        _beneficiaire_lie(session, utilisateur, liaison, personne, societe)
        for liaison, personne in lignes
    ]


@router.patch(
    "/beneficiaires/{beneficiaire_id}", response_model=BeneficiaireLie
)
def corriger_beneficiaire_effectif(
    beneficiaire_id: uuid.UUID,
    corps: CorpsPatchBeneficiaire,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> BeneficiaireLie:
    """La part détenue se corrige ; l'identité se corrige sur SA fiche.

    N'écrit `part_detenue` QUE si le corps l'a explicitement portée
    (`model_fields_set`) : un `PATCH {}` ne doit rien effacer, seul un champ
    absent-mais-explicite (`{"part_detenue": null}`) retire la valeur. Sans
    cette garde, tout défaut à `None` du schéma ferait de ce `PATCH` un
    `PUT` déguisé, et un corps partiel effacerait une donnée de conformité
    en silence."""
    liaison = _liaison_du_perimetre(session, utilisateur, beneficiaire_id)
    if "part_detenue" in corps.model_fields_set:
        liaison.part_detenue = corps.part_detenue
    session.commit()
    session.refresh(liaison)
    personne = session.get(Personne, liaison.personne_id)
    societe = session.get(Personne, liaison.societe_id)
    return _beneficiaire_lie(session, utilisateur, liaison, personne, societe)


@router.delete("/beneficiaires/{beneficiaire_id}", status_code=204)
def detacher_beneficiaire_effectif(
    beneficiaire_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> None:
    """Détache la LIAISON, jamais la personne.

    Elle porte peut-être déjà un dossier, des rendez-vous, un journal :
    retirer un lien de conformité n'est pas supprimer quelqu'un.

    Si le détaché était le SIGNATAIRE, la désignation part avec lui : sans
    quoi le bulletin de l'assureur nommerait quelqu'un que la fiche ne
    montre plus.

    Refusé (409 `dirigeant_indetachable`) si la personne visée est
    l'actuel dirigeant de cette société : il
    ne doit jamais y avoir zéro bénéficiaire effectif, et le dirigeant est
    la seule personne dont la présence est garantie à la création. La
    comparaison se fait sur `dirigeant_id` lu à l'instant de l'appel, pas
    sur un drapeau figé : `dirigeant_id` part en `NULL` si la société perd
    son dirigeant, et l'ancien dirigeant redevient alors un bénéficiaire
    effectif ordinaire, détachable comme un autre.
    """
    liaison = _liaison_du_perimetre(session, utilisateur, beneficiaire_id)
    societe = personne_du_perimetre(
        session, utilisateur, liaison.societe_id, verrouiller=True
    )
    if societe.dirigeant_id == liaison.personne_id:
        raise ErreurApi(
            "dirigeant_indetachable",
            "Le dirigeant de la société doit rester bénéficiaire effectif : "
            "il ne se détache qu'après avoir cessé de la diriger.",
            409,
        )
    if societe.signataire_id == liaison.personne_id:
        societe.signataire_id = None
    session.delete(liaison)
    session.commit()


@router.put(
    "/personnes/{societe_id}/signataire", response_model=ReponseSignataire
)
def designer_signataire(
    societe_id: uuid.UUID,
    corps: CorpsSignataire,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ReponseSignataire:
    """Désigne qui signe pour la société.

    La désignation du signataire (président) est explicite : le dirigeant
    n'est pas forcément le décisionnaire.

    LE CHOIX EST BORNÉ au dirigeant et aux bénéficiaires effectifs de CETTE
    société : désigner quelqu'un d'étranger à la fiche produirait un bulletin
    assureur faux, et personne ne le verrait avant la signature.

    ET À UNE PERSONNE PHYSIQUE (une société ne tient pas un stylo).
    Une holding se rattache comme bénéficiaire effectif : sans cette garde
    elle se désignait, et l'enveloppe partait sans personne pour signer.

    Un seul signataire par construction : c'est une colonne, pas une case à
    cocher par ligne.
    """
    societe = _societe_du_perimetre(
        session, utilisateur, societe_id, verrouiller=True
    )
    if corps.personne_id is not None:
        rattachees = {societe.dirigeant_id} | set(session.execute(
            sa.select(BeneficiaireEffectif.personne_id).where(
                BeneficiaireEffectif.societe_id == societe.id
            )
        ).scalars())
        if corps.personne_id not in rattachees:
            raise ErreurApi(
                "signataire_invalide",
                "Le signataire doit être le dirigeant ou un bénéficiaire "
                "effectif de la société.",
                409,
            )
        signataire = session.get(Personne, corps.personne_id)
        if signataire is None or signataire.nature != "physique":
            raise ErreurApi(
                "signataire_invalide",
                "Une société ne tient pas un stylo : le signataire est une "
                "personne physique, le dirigeant ou un bénéficiaire effectif.",
                409,
            )
    societe.signataire_id = corps.personne_id
    session.commit()
    return ReponseSignataire(signataire_id=societe.signataire_id)


@router.post(
    "/personnes/{personne_id}/foyer/conjoint",
    response_model=ReponseConjointCree,
    status_code=201,
)
def creer_conjoint_foyer(
    personne_id: uuid.UUID,
    corps: CorpsCreerConjoint,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> ReponseConjointCree:
    """Crée le conjoint comme NOUVEAU contact et le rattache au foyer, dans
    la même transaction.

    Le rattachement supposait le conjoint déjà dans la base. Il faut les
    deux chemins : un nouveau contact, ou un contact déjà existant. Sans
    cet endpoint, le premier chemin passait
    par une création de prospect suivie d'un rattachement, deux appels dont
    le second peut échouer : un contact orphelin resterait dans la base sans
    que personne l'ait voulu.

    **Aucune opportunité n'est ouverte**, contrairement à `POST /prospects` :
    le conjoint est un CONTACT du foyer, pas une affaire en cours.
    En ouvrir une poserait dans le kanban une carte à l'étape R-1 que
    personne n'a décidé de travailler. Il devient un prospect à part entière
    le jour où le conseiller le décide, par le geste normal.

    Cabinet et conseiller sont ceux de la personne d'origine : le foyer se
    suit d'un bloc (un entretien par an et par foyer), et
    demander un conseiller ici ouvrirait la porte à un conjoint créé hors du
    périmètre de celui qui le saisit.
    """
    # Verrou sur la personne d'origine : on lit son `foyer_id` puis on en
    # dépend pour écrire, exactement comme `rattacher_foyer`. Pas d'ordre à
    # tenir ici, la seconde ligne n'existe pas encore.
    personne = personne_du_perimetre(
        session, utilisateur, personne_id, verrouiller=True
    )
    # Une adresse du cabinet n'est jamais celle d'un client.
    refuser_une_adresse_du_cabinet(session, personne.cabinet_id, corps.email)
    if personne.foyer_id is None:
        personne.foyer_id = _nouveau_foyer(session)
    else:
        _refuser_si_foyer_complet(session, personne.foyer_id)
    # L'ORDRE DU FOYER : la personne d'origine est la première,
    # le conjoint créé depuis elle vient après. Le foyer reçoit ici son second
    # membre : le premier est posé quelle que soit la valeur antérieure.
    foyer = session.get(Foyer, personne.foyer_id)
    if foyer is not None:
        foyer.premier_membre_id = personne.id
    conjoint = Personne(
        cabinet_id=personne.cabinet_id,
        conseiller_id=personne.conseiller_id,
        statut="prospect",
        civilite=corps.civilite,
        nom=corps.nom.strip(),
        prenom=(corps.prenom or "").strip() or None,
        email=(corps.email or "").strip() or None,
        telephone=(corps.telephone or "").strip() or None,
        date_naissance=date_naissance_retenue(corps.date_naissance),
        foyer_id=personne.foyer_id,
    )
    session.add(conjoint)
    session.flush()
    # LE CONJOINT D'UN COUPLE EST EN COUPLE, AU MÊME RÉGIME : sans cela, le
    # conjoint créé depuis le foyer d'une personne mariée restait à
    # « Sélectionner ». L'état civil reste personnel : une
    # copie à la création, sur la ligne du seul conjoint, jamais une clé
    # commune ; la fiche d'origine n'est pas touchée.
    origine = _donnees_bilan(session, personne.id)
    situation = origine.get("situationMatrimoniale")
    etat_civil = _etat_civil_saisi_pour(origine.get("personne2"), conjoint)
    # Nationalité, résidence fiscale
    # et adresse du porteur pré-remplissent la fiche du conjoint, jamais
    # par-dessus ce que son onglet a saisi à son nom.
    etat_civil = {**etat_civil, **_etat_civil_repris_du_porteur(origine.get("personne1"), etat_civil)}
    _reprendre_l_adresse_du_porteur(conjoint, origine, personne)
    if situation in SITUATIONS_EN_COUPLE or etat_civil:
        # Par le chemin unique : clés personnelles, elles vont sur la
        # ligne du conjoint, et la ligne de référence ne bouge pas.
        with bilan_foyer.ecrire_bilan(session, utilisateur, conjoint) as ecriture:
            if situation in SITUATIONS_EN_COUPLE:
                ecriture.donnees["situationMatrimoniale"] = situation
                if origine.get("regimeMatrimonial"):
                    ecriture.donnees["regimeMatrimonial"] = origine["regimeMatrimonial"]
            if etat_civil:
                ecriture.donnees["personne1"] = {
                    **etat_civil, **(ecriture.donnees.get("personne1") or {})
                }
    session.commit()
    return ReponseConjointCree(personne_id=conjoint.id, foyer_id=personne.foyer_id)


@router.get("/personnes/{personne_id}/foyer", response_model=EtatFoyer)
def etat_foyer(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Le foyer de la personne : son identifiant et les AUTRES membres.

    Sans lui, la fiche pouvait rattacher un conjoint mais pas montrer à
    qui elle l'avait rattaché : le geste était aveugle une fois fait.

    La personne elle-même ne sort pas de la liste : l'écran qui appelle
    sait déjà de qui il parle, et l'y remettre l'aurait obligé à la
    filtrer. `foyer_id` nul = pas de foyer, `membres` est alors vide.

    Filtré par le périmètre comme tout le reste : un foyer peut
    réunir des personnes de cabinets différents si quelqu'un les a
    rattachées, et on ne rend que celles que CE conseiller peut voir."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if personne.foyer_id is None:
        return {
            "foyer_id": None,
            "membres": [],
            "bilan_personne_id": None,
            "choix_bilan_requis": False,
            "bilan_rempli": False,
            "ordre": [],
        }
    # Une seule résolution sert les deux réponses : la liste des membres et
    # l'état du bilan commun. Elle filtre déjà par le périmètre.
    reference = bilan_foyer.resoudre(session, utilisateur, personne)
    autres = sorted(
        (membre for membre in reference.membres if membre.id != personne.id),
        key=lambda membre: (membre.nom, str(membre.id)),
    )

    def _resume(membre: Personne) -> dict:
        return {
            "id": membre.id,
            "prenom": membre.prenom,
            "nom": membre.nom,
            "statut": membre.statut,
            "bilan_rempli": reference.remplis.get(membre.id, False),
        }

    return {
        "foyer_id": personne.foyer_id,
        "membres": [_resume(membre) for membre in autres],
        # Tous les membres visibles, la personne demandée comprise, dans
        # l'ordre du foyer (le premier membre, puis l'ancienneté).
        "ordre": [
            _resume(membre)
            for membre in bilan_foyer.ordre_du_foyer(
                session, personne.foyer_id, reference.membres
            )
        ],
        "bilan_personne_id": reference.personne_id,
        "choix_bilan_requis": reference.choix_requis,
        "bilan_rempli": reference.remplis.get(
            personne.id, bilan_foyer.bilan_commun_rempli(_donnees_bilan(session, personne.id))
        ),
    }


#: Les cases que la ligne CRM porte déjà (création du conjoint).
_IDENTITE_DE_LA_LIGNE_CRM = frozenset(
    {"nom", "prenom", "civilite", "email", "telephone", "dateNaissance"}
)


def _etat_civil_saisi_pour(saisi: object, conjoint: Personne) -> dict:
    """Ce que l'onglet du conjoint a saisi à son nom (`personne2` du membre
    d'origine), à recopier sur SA fiche à la création (sans quoi statut
    Dirigeant, profession, employeur, lieu de naissance, âge de départ
    disparaissaient de l'écran, le bilan les imprimait encore).
    Même garde que `donnees_bilan._completer_depuis_le_conjoint` : le bloc
    doit nommer ce conjoint (même prénom), sinon rien."""
    if not isinstance(saisi, dict):
        return {}
    prenom = str(saisi.get("prenom") or "").strip().casefold()
    if not prenom or prenom != (conjoint.prenom or "").strip().casefold():
        return {}
    return {
        cle: valeur
        for cle, valeur in saisi.items()
        if cle not in _IDENTITE_DE_LA_LIGNE_CRM
        and valeur not in (None, "", [], {})
    }


#: Ce que la fiche du conjoint reprend de l'état civil du porteur.
_ETAT_CIVIL_REPRIS_DU_PORTEUR = ("nationalite", "residenceFiscale")

#: Les valeurs par défaut de l'écran (`defaultPersonne`, `FicheClient.tsx`) :
#: tout bloc `personne2` jamais touché les porte, elles ne disent pas une
#: saisie et cèdent à la valeur du porteur.
_DEFAUTS_DE_L_ECRAN = {"nationalite": "Française", "residenceFiscale": "france"}


def _etat_civil_repris_du_porteur(porteur: object, saisi: dict) -> dict:
    """Nationalité et résidence fiscale du porteur, là où l'onglet du
    conjoint n'a rien saisi d'autre que la valeur par défaut.

    raccourci: « Française » ou « France » choisis exprès pour le conjoint ne
    se distinguent pas d'un champ jamais touché (le front envoie le bloc
    complet) ; celle du porteur les remplace. Upgrade : marquer les champs
    touchés dans `personne2` si un couple mixte le rend nécessaire."""
    if not isinstance(porteur, dict):
        return {}
    repris = {}
    for cle in _ETAT_CIVIL_REPRIS_DU_PORTEUR:
        valeur = porteur.get(cle)
        if valeur in (None, ""):
            continue
        if saisi.get(cle) in (None, "", _DEFAUTS_DE_L_ECRAN[cle]):
            repris[cle] = valeur
    return repris


def _reprendre_l_adresse_du_porteur(
    conjoint: Personne, origine: dict, porteur: Personne
) -> None:
    """L'adresse du foyer sur la ligne CRM du conjoint créé (ses
    documents la lisent là). Celle du bilan du porteur, sinon celle de sa
    ligne CRM, d'une seule source (jamais la rue de l'une et la ville de
    l'autre) ; un conjoint tout neuf n'en a aucune à écraser."""
    champs = (("adresse", "adresse"), ("codePostal", "code_postal"), ("ville", "ville"))
    du_bilan = {
        colonne: str(origine.get(cle) or "").strip() or None for cle, colonne in champs
    }
    source = (
        du_bilan
        if any(du_bilan.values())
        else {colonne: getattr(porteur, colonne) for _, colonne in champs}
    )
    for colonne, valeur in source.items():
        if valeur and not getattr(conjoint, colonne):
            setattr(conjoint, colonne, valeur)


def _donnees_bilan(session: SessionSql, personne_id: uuid.UUID) -> dict:
    """Le JSON du bilan d'une personne, vide s'il n'y a pas de ligne. Sert au
    seul cas que `resoudre` ne mesure pas : un foyer réduit à un membre
    visible, où il n'y a rien à comparer."""
    fiche = session.get(FichePatrimoniale, personne_id)
    return fiche.donnees if fiche is not None else {}


@router.put("/personnes/{personne_id}/foyer/bilan", response_model=EtatFoyer)
def choisir_bilan_foyer(
    personne_id: uuid.UUID,
    corps: CorpsChoixBilanFoyer,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> dict:
    """Désigne le membre dont le bilan devient celui du foyer.

    Le seul cas où la question se pose : les deux membres avaient chacun un
    bilan rempli avant d'être rattachés. Un seul rempli, ou aucun, se déduit
    et ne demande rien.

    **L'autre bilan n'est ni supprimé ni écrasé** : il reste sur sa propre
    ligne, plus jamais réécrit, relisible par `GET
    /personnes/{id}/fiche-patrimoniale?propre=true`. Changer d'avis se fait
    en rejouant cet appel, sans rien perdre dans un sens comme dans l'autre.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if personne.foyer_id is None:
        raise ErreurApi(
            "champs_invalides",
            "Cette personne n'appartient à aucun foyer.",
            422,
            {"bilan_personne_id": "aucun foyer"},
        )
    membres = {
        membre.id
        for membre in bilan_foyer.membres_visibles(
            session, utilisateur, personne.foyer_id
        )
    }
    if corps.bilan_personne_id not in membres:
        # 422 et non 404 : la ressource visée est le foyer, qui existe ; ce
        # qui est invalide, c'est la valeur envoyée. Même verdict pour un
        # membre hors périmètre, sans distinguer les deux cas.
        raise ErreurApi(
            "champs_invalides",
            "Ce bilan n'est pas celui d'un membre du foyer.",
            422,
            {"bilan_personne_id": "hors du foyer"},
        )
    foyer = session.get(Foyer, personne.foyer_id)
    if foyer is None:
        raise introuvable("Foyer introuvable.")
    foyer.bilan_personne_id = corps.bilan_personne_id
    session.commit()
    return etat_foyer(personne_id, session, utilisateur)


@router.delete("/personnes/{personne_id}/foyer", status_code=204)
def detacher_foyer(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    """Retire la personne de son foyer (`foyer_id` remis à nul). Idempotent :
    l'appartenance est un attribut, pas une ressource, détacher une personne
    déjà seule est un geste sans effet qui rend 204 et non 404 (à l'inverse
    du DELETE d'une pièce).

    LE DERNIER MEMBRE RESTANT EST DÉTACHÉ AUSSI : à une personne, ce n'est
    plus un foyer. Seule la fiche le
    faisait, par un second appel ; détacher depuis la Base client laissait
    l'autre membre marqué « Dans un foyer » sans conjoint. Le second appel de
    la fiche reste sans effet (idempotence).

    **CHACUN REPART AVEC UN BILAN COMPLET** : ses éléments et les éléments communs EN ENTIER, la situation et
    les coordonnées du foyer ; les éléments de l'autre ne le suivent pas
    (`separation_foyer.bilan_separe`). Le patrimoine commun compte donc deux
    fois dans la Base client, et c'est assumé : la règle d'avant (aucune
    copie, pour éviter ce double compte) laissait le non-porteur avec un
    bilan d'avant le foyer, invisible depuis. Ce bilan-là n'est pas perdu :
    il est archivé (`?avant_foyer=true`) avant d'être remplacé. Tout se lit
    AVANT de défaire le lien, sur tout le foyer et sans périmètre : le
    conjoint en sort aussi, même hors de la vue de celui qui sépare.

    Le choix explicite est effacé quand c'est la personne qui partait qui le
    portait : le laisser pointer hors du foyer ferait lire au membre restant
    le bilan de quelqu'un qui n'en fait plus partie."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    _separer_du_foyer(session, personne)
    session.commit()
    return Response(status_code=204)


def _separer_du_foyer(session: SessionSql, personne: Personne) -> None:
    """Sort `personne` de son foyer, chacun avec un bilan complet : partagé par le détachement et par la suppression d'un membre
    d'un foyer de deux, qui sépare d'abord pour que le membre restant garde
    ses éléments et les communs. Sans effet hors foyer. Ne commite pas."""
    foyer = (
        session.get(Foyer, personne.foyer_id)
        if personne.foyer_id is not None
        else None
    )
    lus = separation_foyer.lire_avant_separation(session, personne)
    if foyer is not None and foyer.bilan_personne_id == personne.id:
        foyer.bilan_personne_id = None
    if foyer is not None and foyer.premier_membre_id == personne.id:
        foyer.premier_membre_id = None
    personne.foyer_id = None
    if foyer is not None:
        _dissoudre_si_un_seul_membre(session, foyer.id)
        session.flush()
    separation_foyer.reposer_apres_separation(session, lus)


def _piece_du_perimetre(
    session: SessionSql, utilisateur: Utilisateur, piece_id: uuid.UUID
) -> PieceDossier:
    """Filtre aussi `supprime_le.is_(None)` : une pièce déjà retirée est
    introuvable pour la lecture comme pour un second DELETE (idempotence, pas
    de 500 à rejouer la suppression)."""
    requete = restreindre_au_perimetre(
        session,
        sa.select(PieceDossier)
        .join(Personne, PieceDossier.personne_id == Personne.id)
        .where(PieceDossier.id == piece_id, PieceDossier.supprime_le.is_(None)),
        utilisateur,
    )
    piece = session.execute(requete).scalar_one_or_none()
    if piece is None:
        raise introuvable("Pièce introuvable.")
    return piece


def _element_verdict(verdict: VerdictPiece) -> dict:
    return {
        "code": verdict.code,
        "gravite": verdict.gravite,
        "texte_cgp": verdict.texte_cgp,
        "texte_client": verdict.texte_client,
        "champ": verdict.champ,
        "calcule_le": verdict.calcule_le,
    }


def _element_piece(
    piece: PieceDossier,
    televerse_par_nom: str | None,
    verdicts: list[VerdictPiece] | None = None,
) -> dict:
    return {
        "id": piece.id,
        "type": piece.type,
        "nom_fichier": piece.nom_fichier,
        # Le nom métier : le référentiel décide du mot, jamais le
        # front. Le nom de fichier reste rendu tel quel juste au-dessus.
        "libelle_affiche": libelle_affiche(
            piece.type_piece, piece.type, piece.nom_fichier
        ),
        "taille_octets": piece.taille_octets,
        "mime": piece.mime,
        "televerse_le": piece.televerse_le,
        "televerse_par_nom": televerse_par_nom,
        "deposee_par_client": piece.deposee_par_client,
        "type_piece": piece.type_piece,
        # Conformité. Une pièce qu'on vient de téléverser n'a pas
        # encore été contrôlée : liste vide ET `analyse_le` nul, deux
        # choses distinctes que le front ne doit pas confondre.
        "verdicts": [_element_verdict(v) for v in (verdicts or [])],
        "analyse_le": piece.analyse_le,
    }


def _piece_deja_presente(piece: PieceDossier) -> ErreurApi:
    """Le refus d'un contenu déjà au dossier, dans les mots du conseiller :
    quelle pièce, et de quand. Sans `details` : l'écran les afficherait
    derrière la phrase."""
    depose_le = (
        f" le {date_paris(piece.televerse_le):%d/%m/%Y}"
        if piece.televerse_le
        else ""
    )
    return ErreurApi(
        "piece_deja_presente",
        f"Ce fichier est déjà au dossier : « {piece.nom_fichier} », "
        f"déposé{depose_le}.",
        409,
    )


@router.post(
    "/personnes/{personne_id}/pieces", response_model=ElementPiece, status_code=201
)
def televerser_piece(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    type: str = Form(...),
    fichier: UploadFile = File(...),
    type_piece: str | None = Form(None),
    taches: BackgroundTasks = None,  # type: ignore[assignment]
) -> dict:
    # Périmètre avant toute écriture (base ou Storage) : le 404 hors périmètre
    # sort sans écriture ni appel Storage. Ceci ne protège PAS contre
    # la réception du fichier : FastAPI parse tout le corps multipart (et le
    # spoule) avant de résoudre les dépendances, donc avant l'authentification
    # elle-même. Rien à faire ici contre ça : le plafond qui compte à ce
    # stade est celui du proxy en amont de ce process (taille maximale du
    # corps de requête). Ce qui suit borne seulement ce que
    # CE handler charge en mémoire.
    personne_du_perimetre(session, utilisateur, personne_id)

    if type not in TYPE_PIECE_DOSSIER.enums:
        raise ErreurApi(
            "champs_invalides",
            "Type de pièce invalide.",
            422,
            {"type": "valeur hors enum"},
        )

    # Type fin du référentiel des pièces, optionnel : sans lui, une CNI
    # déposée par le CGP restait non typée et le portail la redemandait au
    # client (le portail exclut sur `type_piece`).
    if type_piece is not None and type_piece not in PIECES_PAR_ID:
        raise ErreurApi(
            "champs_invalides",
            "Type de pièce invalide.",
            422,
            {"type_piece": "valeur hors référentiel"},
        )

    # Type sur liste blanche concordant avec l'extension, taille bornée,
    # lecture bornée : le contrôle est celui de toute porte de dépôt
    # (`services/depot_fichier`). La lecture bornée est celle d'ici, plus
    # bas : une pièce illisible dans la borne est acceptée sans lecture, pas
    # refusée (`lecture_bornee=False`).
    contenu, mime, extension = depot_fichier.controler_et_lire(fichier, lecture_bornee=False)

    # LA DÉDUP DU PORTAIL, ici aussi :
    # le même fichier déposé deux fois faisait deux pièces identiques au
    # Drive. Même empreinte, même index unique partiel : un contenu déjà au
    # dossier, déposé par le client ou par un conseiller, n'entre pas une
    # seconde fois, et le conseiller sait pourquoi.
    empreinte = hashlib.sha256(contenu).hexdigest()
    deja = session.execute(
        sa.select(PieceDossier)
        .where(
            PieceDossier.personne_id == personne_id,
            PieceDossier.sha256 == empreinte,
            PieceDossier.supprime_le.is_(None),
        )
        .limit(1)
    ).scalar_one_or_none()
    if deja is not None:
        raise _piece_deja_presente(deja)

    # Storage AVANT la ligne, même ordre que `finaliser_document` : une ligne sans objet est un dossier qui ment, un objet
    # sans ligne n'est qu'un déchet silencieux - on préfère le second.
    piece_id = uuid.uuid4()
    stockage_documents.enregistrer_piece(piece_id, contenu, mime, extension)

    piece = PieceDossier(
        id=piece_id,
        personne_id=personne_id,
        type=type,
        type_piece=type_piece,
        # Nom de fichier assaini avant d'écrire dans le Storage.
        nom_fichier=nom_de_piece_sur(fichier.filename, extension, repli=piece_id.hex),
        chemin_stockage=stockage_documents._cle_piece(piece_id, extension),
        taille_octets=len(contenu),
        mime=mime,
        sha256=empreinte,
        televerse_par=utilisateur.id,
    )
    session.add(piece)
    try:
        session.flush()
    except IntegrityError:
        # Deux dépôts simultanés du même contenu : l'index unique partiel
        # tranche, le second lit le premier. L'objet Storage du perdant
        # reste orphelin, déchet silencieux assumé.
        session.rollback()
        gagnante = session.execute(
            sa.select(PieceDossier).where(
                PieceDossier.personne_id == personne_id,
                PieceDossier.sha256 == empreinte,
                PieceDossier.supprime_le.is_(None),
            )
        ).scalar_one()
        raise _piece_deja_presente(gagnante)

    # Lecture bornée : même
    # borne que le portail public avant toute relecture en process
    # (`securite_fichiers.lecture_pdf_bornee`). Illisible dans la borne ->
    # ACCEPTÉE, aucune lecture en process, le contrôle s'abstient - même
    # doctrine de prudence que le dépôt du client.
    lisible = mime != "application/pdf" or lecture_pdf_bornee(contenu)

    # À partir d'ici, ce que le portail fait au dépôt du client
    # (`routers/depot.deposer_piece`) : la lecture déterministe CLASSE la
    # pièce et pose ses verdicts (sans refus : le conseiller tranche sur la
    # fiche), puis les relances, puis la lecture des champs de la pièce.
    if lisible:
        verdicts = controle_depot.persister_verdicts(session, piece, contenu)
    else:
        controle_depot.dire_l_abstention(session, piece, [])
        verdicts = []
    # Les relances, APRÈS les verdicts : la campagne se juge sur le type fin
    # de la pièce.
    relances_pieces.annuler_si_dossier_complet(session, personne_id)
    # La lecture, sans un octet de réseau : le conseiller attend sa réponse.
    # Ce que la règle a lu est déjà là quand la fiche se rafraîchit.
    deja_lue = lisible and analyser_au_depot(session, piece, contenu, utilisateur)
    session.commit()

    # Ce que la règle n'a pas lu part à l'OCR APRÈS la réponse, même régime
    # que le portail : le conseiller n'attend pas une passe qui dure des
    # dizaines de secondes, elle arrive dans la minute. Rien n'est programmé
    # sans clé Mistral, ni pour une pièce illisible dans la borne.
    if taches is not None and lisible and not deja_lue and mistral_ocr.configure():
        taches.add_task(analyser_en_fond, piece.id, contenu)

    return _element_piece(
        piece,
        nom_affichage_py(utilisateur.prenom, utilisateur.nom),
        conformite_pieces.verdicts_par_piece(session, [piece.id]).get(piece.id, [])
        if verdicts
        else [],
    )


@router.get("/personnes/{personne_id}/pieces", response_model=ListePieces)
def lister_pieces(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    personne_du_perimetre(session, utilisateur, personne_id)
    lignes = session.execute(
        sa.select(PieceDossier, TELEVERSE_PAR_NOM)
        .outerjoin(Televerseur, PieceDossier.televerse_par == Televerseur.id)
        .where(
            PieceDossier.personne_id == personne_id,
            PieceDossier.supprime_le.is_(None),
        )
        # Ordre total : `televerse_le` a pour défaut `now()` =
        # `transaction_timestamp()`, deux pièces téléversées dans la même
        # transaction partagent la même valeur. Départage sur `id`.
        .order_by(PieceDossier.televerse_le.desc(), PieceDossier.id.desc())
    ).all()
    # Les verdicts de toutes les pièces en UNE requête : la fiche
    # en liste une quinzaine, jamais une requête par ligne.
    verdicts = conformite_pieces.verdicts_par_piece(
        session, [ligne.PieceDossier.id for ligne in lignes]
    )
    return {
        "elements": [
            _element_piece(
                ligne.PieceDossier,
                ligne.televerse_par_nom,
                verdicts.get(ligne.PieceDossier.id),
            )
            for ligne in lignes
        ]
    }


@router.get("/pieces/{piece_id}/contenu")
def lire_contenu_piece(
    piece_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    piece = _piece_du_perimetre(session, utilisateur, piece_id)
    nom_fichier, mime, chemin = piece.nom_fichier, piece.mime, piece.chemin_stockage
    # Referme la transaction de lecture avant l'aller-retour Storage, même
    # geste que `telecharger_pdf` : rien n'est en attente d'écriture ici, ce
    # commit rend seulement la connexion au pool le temps de l'appel réseau.
    session.commit()
    contenu = stockage_documents.lire_piece(chemin)
    if contenu is None:
        raise introuvable("Pièce introuvable.")
    return Response(
        content=contenu,
        media_type=mime,
        # L'en-tête commun : chemin, contrôles et
        # bidirectionnels retirés, comme au portail (`telecharger_du_drive`).
        headers={"Content-Disposition": entete_disposition(nom_fichier)},
    )


@router.delete("/pieces/{piece_id}", status_code=204)
def retirer_piece(
    piece_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    """Soft delete (doctrine du repo, `PieceDossier.supprime_le`) : ne touche
    pas au Storage. Idempotent par construction : `_piece_du_perimetre`
    filtre déjà `supprime_le.is_(None)`, un second DELETE ne retrouve donc
    plus la pièce et rend 404, jamais un 500."""
    piece = _piece_du_perimetre(session, utilisateur, piece_id)
    session.execute(
        sa.update(PieceDossier)
        .where(PieceDossier.id == piece.id)
        .values(supprime_le=sa.func.now())
    )
    session.commit()
    return Response(status_code=204)
