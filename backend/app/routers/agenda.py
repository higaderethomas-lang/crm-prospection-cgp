"""Lecture des créneaux de l'agenda Google du conseiller.

La modale d'avancement d'étape affiche les heures déjà prises,
pour que le conseiller pose son prochain rendez-vous sans ouvrir son agenda
ailleurs - geste qu'il fait DEVANT son client, d'où l'intérêt de ne pas le
faire sortir de l'outil.

LA SEMAINE ET NON LE JOUR : le conseiller voit l'agenda global de la
semaine pour choisir le jour et l'heure du rendez-vous client. La route
prend une PLAGE (`du`, `au`) et rend ses jours groupés. Un seul appel Google
la couvre entière ; sept appels pour une semaine coûteraient sept fois le
quota pour la même réponse.

DEUX RÈGLES, qui expliquent tout ce fichier :

- **la route rend toujours 200**, même sans boîte connectée, sans scope
d'agenda ou sur une panne Google. Voir ses créneaux est un confort ;
saisir sa date reste le geste. Un 4xx ferait clignoter un toast à chaque
ouverture de modale chez un conseiller qui n'a jamais branché sa boîte ;
- **l'intitulé sort** : l'heure et le nom du rendez-vous. Le coût reste
vrai : l'écran est tourné vers un client, et ce titre nomme quelqu'un
d'autre. Arbitrage rendu pour l'utilité - reconnaître ses propres
rendez-vous plutôt que lire des heures anonymes - en connaissance de ce
coût. Toujours borné en longueur, et nul quand l'événement n'a pas de
titre : on n'en fabrique pas.

Aucun scope de plus que `calendar.events`, déjà demandé pour l'invitation :
il couvre la lecture des événements. Un scope RESTREINT coûterait
un audit de sécurité externe annuel payant.
"""

import uuid
from datetime import date, timedelta

import sqlalchemy as sa

from fastapi import APIRouter

from app.auth import UtilisateurDep, cabinets_visibles
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import RendezVous
from app.models.crm import Opportunite, Personne
from app.models.emails import CompteGoogle
from app.models.organisation import UtilisateurCabinet
from app.routers.referentiels import ROLES_PORTEFEUILLE
from app.schemas.agenda import CreneauxDeLaPlage
from app.services import agenda_google
from app.services.emails import installation_configuree
from app.services.personnes import (
    conseiller_impose,
    nom_affichage_py,
    non_archivee,
    restreindre_au_perimetre,
)

router = APIRouter()

# La grille de l'écran montre sept jours ; le plafond laisse de la marge (un
# mois) sans ouvrir la porte à une année demandée d'un coup, qui dépasserait
# la page unique lue chez Google et rendrait un agenda faussement libre.
JOURS_MAX = 31


#: Motif servi quand l'agenda demandé est celui d'un confrère : son agenda
#: Google n'est pas lu (son jeton est le sien), seuls les rendez-vous du CRM
#: sortent.
MOTIF_AGENDA_D_UN_CONFRERE = "agenda_d_un_confrere"


@router.get("/agenda/creneaux", response_model=CreneauxDeLaPlage)
def creneaux_de_la_plage(
    du: date,
    au: date,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    conseiller_id: uuid.UUID | None = None,
) -> dict:
    """L'agenda lu est celui du conseiller AUTHENTIFIÉ, ou de
    `conseiller_id` quand on planifie POUR lui.

    `du` et `au` INCLUS. Un jour seul se demande avec les deux égaux.

    POUR UN CONFRÈRE : l'assistante qui planifie le rendez-vous de la
    conseillère doit voir la grille de celle-ci, sinon elle réserverait un
    créneau déjà pris. `conseiller_id` lit les rendez-vous du
    pipe de ce conseiller, bornés au périmètre de l'appelant ; un conseiller
    hors périmètre est un 404, comme un conseiller borné à son
    portefeuille qui demanderait celui d'un confrère. Son agenda GOOGLE ne
    se lit pas : le jeton est le sien.
    """
    if au < du:
        raise ErreurApi(
            "parametre_invalide",
            "au doit suivre du.",
            400,
            {"au": "doit suivre du"},
        )
    if (au - du).days + 1 > JOURS_MAX:
        raise ErreurApi(
            "parametre_invalide",
            f"Plage limitée à {JOURS_MAX} jours.",
            400,
            {"au": f"au plus {JOURS_MAX} jours après du"},
        )
    if conseiller_id is not None and conseiller_id != utilisateur.id:
        return {
            "disponible": False,
            "motif": MOTIF_AGENDA_D_UN_CONFRERE,
            "jours": _rendez_vous_du_crm(
                session, utilisateur, du, au,
                conseiller_id=_conseiller_du_perimetre(session, utilisateur, conseiller_id),
            ),
        }
    # LES RENDEZ-VOUS DU CRM D'ABORD : la grille n'ignore pas les rendez-vous
    # du CRM non poussés dans Google. Ils sortent toujours, Google ou pas : la grille de la
    # semaine montre ce que le pipe a planifié, et Google n'apporte que le
    # reste de l'agenda quand il est là.
    crm = _rendez_vous_du_crm(session, utilisateur, du, au)
    if not installation_configuree():
        # Le conseiller n'y peut rien (c'est un `.env` de serveur) : la
        # modale n'affiche simplement pas d'agenda Google. Même code qu'à l'envoi.
        return {"disponible": False, "motif": "google_non_configure", "jours": crm}
    compte = session.get(CompteGoogle, utilisateur.id)
    if compte is None or not compte.refresh_token:
        # Même ordre de contrôles qu'à l'envoi : tout ce qui se
        # vérifie sans sortir du serveur passe avant l'appel réseau.
        return {
            "disponible": False,
            "motif": agenda_google.MOTIF_BOITE_NON_CONNECTEE,
            "jours": crm,
        }
    lecture = agenda_google.plage(compte.refresh_token, du, au)
    if not lecture.disponible:
        return {"disponible": False, "motif": lecture.motif, "jours": crm}
    par_jour = {jour["jour"]: jour for jour in crm}
    for jour in lecture.jours:
        cible = par_jour.setdefault(jour.jour, {"jour": jour.jour, "creneaux": []})
        cible["creneaux"].extend(
            {
                "debut": creneau.debut,
                "fin": creneau.fin,
                "intitule": creneau.intitule,
                "source": "google",
            }
            for creneau in jour.creneaux
        )
    return {
        "disponible": True,
        "motif": lecture.motif,
        "jours": [par_jour[jour] for jour in sorted(par_jour)],
    }


# Le rendez-vous du pipe nommé par son étape, comme les colonnes du kanban.
ETAPE_DU_TYPE_DE_RENDEZ_VOUS = {
    "presentation": "R-1",
    "bilan_patrimonial": "R0",
    "strategie": "R1",
    "allocation": "R2",
    "signature": "Rsign",
}
DUREE_RENDEZ_VOUS_CRM_MINUTES = 60


def _conseiller_du_perimetre(
    session, utilisateur, conseiller_id: uuid.UUID
) -> uuid.UUID:
    """Le conseiller dont on lit l'agenda, s'il est de ceux que l'appelant
    peut choisir (`/referentiel/conseillers` : rattaché comme conseiller ou
    titulaire à un cabinet visible) et que l'appelant n'est pas borné à son
    propre portefeuille ; 404 sinon, jamais 403."""
    if conseiller_impose(session, utilisateur) is not None:
        raise introuvable("Conseiller introuvable.")
    requete = sa.select(UtilisateurCabinet.utilisateur_id).where(
        UtilisateurCabinet.utilisateur_id == conseiller_id,
        UtilisateurCabinet.role.in_(ROLES_PORTEFEUILLE),
    )
    cabinets = cabinets_visibles(session, utilisateur)
    if cabinets is not None:
        requete = requete.where(UtilisateurCabinet.cabinet_id.in_(cabinets))
    if session.execute(requete.limit(1)).first() is None:
        raise introuvable("Conseiller introuvable.")
    return conseiller_id


def _rendez_vous_du_crm(
    session, utilisateur, du: date, au: date, conseiller_id: uuid.UUID | None = None
) -> list[dict]:
    """Les rendez-vous PLANIFIÉS du pipe du conseiller authentifié (ou de
    `conseiller_id`, déjà vérifié) sur la plage, groupés par jour, TOUS LES
    JOURS SORTANT même libres (la grille a besoin de ses sept colonnes). Un
    rendez-vous sans heure est servi en journée entière : on ne lui invente
    pas 00:00.

    Pour un confrère, la lecture est BORNÉE AU PÉRIMÈTRE de l'appelant : une
    assistante d'un cabinet ne lit pas les rendez-vous qu'un conseiller
    multi-cabinet tient dans un autre."""
    requete = (
        sa.select(
            RendezVous.date_prevue,
            RendezVous.heure_prevue,
            RendezVous.type,
            Personne.prenom,
            Personne.nom,
        )
        .join(Opportunite, Opportunite.id == RendezVous.opportunite_id)
        .join(Personne, Personne.id == Opportunite.personne_id)
        .where(
            Personne.conseiller_id == (conseiller_id or utilisateur.id),
            # Son propre agenda ne passe pas par le périmètre : la fiche
            # archivée s'y exclut ici.
            non_archivee(),
            RendezVous.statut == "planifie",
            RendezVous.date_prevue >= du,
            RendezVous.date_prevue <= au,
        )
        .order_by(RendezVous.date_prevue, RendezVous.heure_prevue)
    )
    if conseiller_id is not None:
        requete = restreindre_au_perimetre(session, requete, utilisateur)
    lignes = session.execute(requete).all()
    jours: dict[date, list[dict]] = {
        du + timedelta(days=rang): [] for rang in range((au - du).days + 1)
    }
    for ligne in lignes:
        debut = fin = None
        if ligne.heure_prevue is not None:
            minutes = ligne.heure_prevue.hour * 60 + ligne.heure_prevue.minute
            debut = f"{minutes // 60:02d}:{minutes % 60:02d}"
            apres = min(minutes + DUREE_RENDEZ_VOUS_CRM_MINUTES, 24 * 60)
            fin = f"{apres // 60:02d}:{apres % 60:02d}"
        etape = ETAPE_DU_TYPE_DE_RENDEZ_VOUS.get(ligne.type, ligne.type)
        jours[ligne.date_prevue].append(
            {
                "debut": debut,
                "fin": fin,
                "intitule": f"{etape} · {nom_affichage_py(ligne.prenom, ligne.nom)}",
                "source": "crm",
            }
        )
    return [{"jour": jour, "creneaux": creneaux} for jour, creneaux in sorted(jours.items())]
