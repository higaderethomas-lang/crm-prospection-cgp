"""Référentiels : l'utilisateur connecté, conseillers, cabinets, réseaux,
pièces du dépôt, vocabulaire du bilan et du LCB-FT."""

import sqlalchemy as sa
from fastapi import APIRouter

from app.auth import UtilisateurDep, cabinets_visibles, ecrit_les_dossiers, peut_regler_ia
from app.db import SessionDep
from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet
from app.schemas.referentiels import (
    Conseiller,
    ListeCabinets,
    ListeConseillers,
    ListePiecesDepot,
    ListeReseaux,
    Moi,
)
from app.services import (
    bilan_credits,
    bilan_retraite,
    bilan_precaution,
    bilan_revenus,
    conformite,
    lcbft,
    mentions_legales,
    parametres_bilan,
    parametres_plateforme,
)
from app.services.personnes import (
    condition_reseau_visible,
    conseiller_impose,
    niveau_d_ecriture,
    perimetre_d_ecriture,
)
from app.services import mistral_ocr
from app.services.pieces_depot import PIECES
from app.services.reglages_personnels import photo_du_cgp

router = APIRouter()

#: Les rôles de rattachement qui portent un portefeuille de personnes.
ROLES_PORTEFEUILLE = ("conseiller", "titulaire")


@router.get("/moi")
def moi(session: SessionDep, utilisateur: UtilisateurDep) -> Moi:
    """L'utilisateur du jeton, avec son rôle groupe.

    Sert au front à décider ce qu'il montre, jamais à décider ce qu'il
    autorise : les gardes restent au serveur, endpoint par endpoint.
    """
    moi = Moi.model_validate(utilisateur)
    moi.photo_url = photo_du_cgp(utilisateur)
    moi.borne_au_portefeuille = conseiller_impose(session, utilisateur) is not None
    moi.ecrit_les_dossiers = ecrit_les_dossiers(session, utilisateur)
    moi.porte_un_portefeuille = (
        session.execute(
            sa.select(UtilisateurCabinet.cabinet_id).where(
                UtilisateurCabinet.utilisateur_id == utilisateur.id,
                UtilisateurCabinet.role.in_(ROLES_PORTEFEUILLE),
            ).limit(1)
        ).first()
        is not None
    )
    moi.ia_disponible = mistral_ocr.configure()
    moi.peut_regler_ia = peut_regler_ia(session, utilisateur)
    return moi


@router.get("/referentiel/conseillers")
def lister_conseillers(
    session: SessionDep, utilisateur: UtilisateurDep
) -> ListeConseillers:
    """Rattachés aux cabinets visibles. `cabinet_ids` porte les
    cabinets visibles auxquels le conseiller est rattaché, pour la cascade de
    la barre de filtres.

    Rattachés COMME CONSEILLER OU TITULAIRE seulement :
    une assistante ou un responsable conformité ne porte pas de portefeuille,
    et apparaissait pourtant dans la barre de filtres et dans les sélecteurs
    d'affectation du CRM."""
    cabinets = cabinets_visibles(session, utilisateur)
    requete = (
        sa.select(
            Utilisateur.id,
            Utilisateur.nom,
            Utilisateur.prenom,
            sa.func.array_agg(UtilisateurCabinet.cabinet_id).label("cabinet_ids"),
        )
        .join(
            UtilisateurCabinet, UtilisateurCabinet.utilisateur_id == Utilisateur.id
        )
        .where(
            Utilisateur.actif.is_(True),
            # Le titulaire se lit sur son rattachement (`role = titulaire`,
            # `auth.est_titulaire`) : la clause qui relisait
            # `cabinet.titulaire_id` a été retirée : elle maintenait une
            # double source.
            UtilisateurCabinet.role.in_(ROLES_PORTEFEUILLE),
        )
    )
    if cabinets is not None:
        requete = requete.where(UtilisateurCabinet.cabinet_id.in_(cabinets))
    # UN CONSEILLER BORNÉ À SON PORTEFEUILLE NE SE VOIT PROPOSER QUE LUI.
    # Ses confrères de cabinet étaient dans la barre de filtres, et choisir
    # l'un d'eux rendait 0 partout : le périmètre ne lui montre que ses
    # clients. Offrir un choix qui ne
    # peut rien rendre est un faux geste.
    impose = conseiller_impose(session, utilisateur)
    if impose is not None:
        requete = requete.where(Utilisateur.id == impose)
    requete = requete.group_by(Utilisateur.id, Utilisateur.nom, Utilisateur.prenom)
    requete = requete.order_by(Utilisateur.nom, Utilisateur.prenom)
    lignes = session.execute(requete).all()
    conseillers = [
        Conseiller(
            id=ligne.id,
            nom=ligne.nom,
            prenom=ligne.prenom,
            cabinet_ids=list(ligne.cabinet_ids),
        )
        for ligne in lignes
    ]
    return ListeConseillers(elements=conseillers)


@router.get("/referentiel/cabinets")
def lister_cabinets(session: SessionDep, utilisateur: UtilisateurDep) -> ListeCabinets:
    cabinets = cabinets_visibles(session, utilisateur)
    requete = sa.select(Cabinet).where(Cabinet.statut == "actif")
    if cabinets is not None:
        requete = requete.where(Cabinet.id.in_(cabinets))
    requete = requete.order_by(Cabinet.nom)
    resultat = session.execute(requete).scalars().all()
    # Ce que la garde de création accepterait, cabinet par cabinet : le
    # menu des modales ne propose plus un cabinet visible où
    # l'on ne crée pas (responsable conformité de A, titulaire de B).
    entiers, portefeuille = perimetre_d_ecriture(session, utilisateur)
    return ListeCabinets(
        elements=[
            {
                "id": c.id, "nom": c.nom, "reseau_id": c.reseau_id,
                "ecriture": niveau_d_ecriture(entiers, portefeuille, c.id),
            }
            for c in resultat
        ]
    )


@router.get("/referentiel/reseaux")
def lister_reseaux(session: SessionDep, utilisateur: UtilisateurDep) -> ListeReseaux:
    """Réseaux des cabinets visibles, UNION le(s) réseau(x) dont l'utilisateur
    est responsable (un réseau sans cabinet resterait sinon invisible pour son
    propre responsable)."""
    cabinets = cabinets_visibles(session, utilisateur)
    requete = sa.select(Reseau).where(condition_reseau_visible(cabinets, utilisateur))
    requete = requete.order_by(Reseau.nom)
    resultat = session.execute(requete).scalars().all()
    return ListeReseaux(elements=list(resultat))


@router.get("/referentiel/pieces-depot")
def lister_pieces_depot(utilisateur: UtilisateurDep) -> ListePiecesDepot:
    """Le référentiel des 25 pièces du dossier client, dans
    l'ordre d'affichage. Source unique côté CGP : la fiche s'en sert pour
    nommer le `type_piece` des pièces reçues et les futurs mails de relance
    y liront leurs formulations client. Statique : aucune requête."""
    return ListePiecesDepot(elements=[vars(p) for p in PIECES])


@router.get("/referentiel/bilan")
def referentiel_bilan(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    """Le vocabulaire et les HYPOTHÈSES du bilan patrimonial.

    Deux choses en un appel, et c'est voulu : le front pose des champs dont
    la liste est fermée (catégories fiscales, régimes, périodicités) et
    affiche des totaux dont les taux sont paramétrables. S'il recopiait les
    uns ou les autres, deux jeux de règles cohabiteraient et le bilan dirait
    deux choses selon l'écran qui le regarde.

    Les paramètres sont ceux du CABINET du conseiller, défauts compris
    (`services/parametres_bilan.py`). Ils s'affichent, ils ne se cachent
    pas : une projection dont personne ne voit les hypothèses n'est pas
    opposable, et les documents générés les reprennent en pied de page.
    """
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    effectifs = parametres_bilan.fusionner(
        cabinet.parametres_bilan if cabinet is not None else None,
        parametres_plateforme.lire_surcharges(session),
    )
    return {
        "revenus": bilan_revenus.definition_formulaire(),
        "liquidites": bilan_precaution.definition_formulaire(),
        "credits": bilan_credits.definition_formulaire(),
        "retraite": bilan_retraite.definition_formulaire(),
        "parametres": effectifs,
        "hypotheses": parametres_bilan.hypotheses_de_rendu(effectifs),
        # Le cabinet réglé, nommé : un utilisateur rattaché à
        # plusieurs cabinets doit savoir lequel le PUT écrirait.
        "cabinet_nom": cabinet.nom if cabinet is not None else None,
        # Le front en gate ses gestes, la garde
        # reste sur le PUT. Scopé au cabinet que le PUT écrirait.
        "modifiable": (
            cabinet is not None
            and conformite.peut_regler_le_cabinet(session, utilisateur, cabinet.id)
        ),
    }


@router.get("/referentiel/questionnaire-lcbft")
def definition_questionnaire_lcbft(utilisateur: UtilisateurDep) -> dict:
    """Le questionnaire LCB-FT du conseiller.

    SANS SON BARÈME ni son seuil, comme les trois autres : le front
    pose les questions, il ne sait pas ce qu'elles pèsent. Ici la raison est
    plus forte encore qu'ailleurs - un barème lisible dans l'onglet réseau se
    contourne, et ce qu'il décide est un niveau de vigilance réglementaire."""
    return lcbft.definition_formulaire()
