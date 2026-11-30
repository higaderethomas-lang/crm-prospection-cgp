"""Portail de dépôt de pièces client.

Seules routes de l'application accessibles sans compte (`router_public`,
monté SANS la dépendance d'authentification dans `app/main.py`). Elles ne
sont pas ouvertes : elles sont gardées par un jeton non devinable, valable
un temps limité, qui n'ouvre que la page d'UNE personne
(`app/services/lien_depot.py`).

Ce qui sort : le prénom, les pièces attendues, les noms des fichiers
déposés via ce lien, l'état du formulaire (soumis le X, ou jamais) et les cinq
coordonnées de la personne du lien (email, téléphone, adresse, ville, code postal)
pour qu'elle les relise au lieu de les ressaisir. Jamais le contenu d'une pièce,
jamais une donnée patrimoniale, jamais les réponses déjà données, jamais le profil
calculé, jamais rien d'une autre personne.

CE QUE LE PRÉ-REMPLISSAGE COÛTE, dit et accepté (le formulaire ne démarre pas
vide) : ce portail est la seule surface non authentifiée du produit, et un lien
volé (mail transféré, boîte partagée, téléphone déverrouillé) rend ces cinq
champs en clair. Un récapitulatif masqué n'est pas retenu : le but est justement
que le client n'ait rien à retaper. Ce n'est donc pas un défaut, et personne
n'a à le « corriger » en rendant le formulaire vide. Ce qui reste intact : les
gardes du jeton (404 unique sur lien inconnu, expiré ou révoqué, rate
limiting). Le pré-remplissage augmente ce qu'un jeton VALIDE donne, il
n'élargit pas qui obtient un jeton valide.

Rate limiting, deux étages : une garde par IP en mémoire process (coupe le
balayage de jetons, qui ne touche aucune ligne en base) et un compteur par jeton
en base (survit au redémarrage, coupe le martèlement d'un lien volé).
"""

import hashlib
import logging
import math
import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi import (
    APIRouter, BackgroundTasks, File, Form, Request, Response, UploadFile,
)
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as SessionSql
from starlette.concurrency import run_in_threadpool

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import Session, SessionDep
from app.erreurs import MESSAGE_LIEN_MORT, ErreurApi, ErreurDepot, introuvable
from app.models.activite import Interaction
from app.models.crm import Personne
from app.models.depot import LienDepot, PropositionExtraction, SoumissionDepot
from app.models.organisation import Utilisateur
from app.models.reglementaire import PieceDossier
from app.schemas.depot import (
    CoordonneesDepot,
    CorpsFormulaireDepot,
    CorpsTypePiece,
    ElementProposition,
    EtatLienDepot,
    FormulaireDepot,
    LienDepotCree,
    ListePropositions,
    MailLienDepot,
    PageDepot,
    PieceDuReferentiel,
    PieceManquanteCgp,
    PiecesDemandees,
    PiecesDemandeesEcriture,
    PieceRecue,
    ReponseDepotPiece,
    ReponseFormulaireDepot,
)
from app.services import (
    bilan_foyer,
    conformite_pieces,
    controle_depot,
    drive_client,
    emails_programmes,
    lien_depot,
    mail_lien_depot,
    mistral_ocr,
    relance_proposee,
    relances_pieces,
    stockage_documents,
)
from app.schemas.texte import NomPersonne
from app.services.analyse_rdv.application import (
    CHAMPS_SOCIETE,
    appliquer_societe,
    avec_anciens_noms,
    champ_vise,
    ecrire_champ,
    fusionner_ligne_societe,
    ligne_societe,
    ligne_societe_apporte,
    lire_champ,
    valeur_typee,
)
from app.services.coordonnees import coordonnee_inexploitable, lecture_invraisemblable
from app.services.date_naissance import date_naissance_retenue
from app.services.horloge import date_paris
from app.services.rapports import formats
from app.services.ia import fabrique
from app.services.texte.fausses_contradictions import ecrits_equivalents
from app.services.personnes import (
    personne_du_perimetre,
    restreindre_au_perimetre,
)
from app.services.pieces_depot import (
    ID_PIECE_IDENTITE,
    LIBELLE_CLIENT_FACE_MANQUANTE,
    PIECES,
    PIECES_PAR_ID,
    libelle_affiche,
    pieces_par_defaut,
)
from app.schemas.prospects import ORDRE_DES_ETAPES
from app.services.adresses_du_cabinet import est_une_adresse_du_cabinet
from app.services.securite_fichiers import (
    VERDICT_ILLISIBLE,
    VERDICT_PROTEGE,
    detecter_type,
    entete_disposition,
    lecture_pdf_bornee,
    nom_de_piece_sur,
    recevoir_pdf_borne,
)

# Le bloc coordonnées du formulaire public : les champs de `personne` que le
# client peut corriger. Le client fait foi (il vient de déménager ou de changer de
# numéro, aucune pièce ne le sait encore). JAMAIS l'état civil : nom, prénom et
# date de naissance exigeraient une mécanique de conflit « la pièce fait foi » que
# l'application n'a pas. `adresse` (ligne de voie) est dans la liste : un dossier
# d'entrée en relation sans adresse n'est pas un dossier. L'ordre est celui de
# l'affichage. Ces mêmes champs se RELISENT (`CoordonneesDepot`, schémas) : ce qui
# se corrige est exactement ce qui s'affiche, une seule liste blanche pour les
# deux sens.
CHAMPS_COORDONNEES = ("email", "telephone", "adresse", "ville", "code_postal")

# Ce que le CLIENT lit quand une de ces valeurs ne se pose pas. Un refus générique
# rendait « Demande mal formée. », affiché tel quel sous le formulaire : un code
# d'erreur récité au client final, qui ne dit ni lequel des cinq champs partis
# ensemble est en cause, ni quoi faire. Une phrase par champ, à la deuxième
# personne, comme tous les textes du portail. Le front pose la même phrase À CÔTÉ
# du champ avant même d'envoyer ; celle-ci reste le filet du corps qui arrive
# quand même (page en cache, envoi hors navigateur).
MESSAGES_COORDONNEE = {
    "email": "Cette adresse e-mail ne semble pas valide.",
    "telephone": "Ce numéro de téléphone ne semble pas valide.",
    "adresse": "Cette adresse ne semble pas valide.",
    "ville": "Ce nom de ville ne semble pas valide.",
    "code_postal": "Ce code postal ne semble pas valide.",
}
# Le client a saisi l'adresse de son conseiller ou du cabinet.
MESSAGE_ADRESSE_DU_CABINET_CLIENT = (
    "Cette adresse e-mail est celle de votre conseiller : indiquez la vôtre."
)


logger = logging.getLogger(__name__)

# Côté client final : monté SANS authentification (app/main.py).
router_public = APIRouter(prefix="/depot")

# Côté CGP : monté comme tous les autres routeurs, authentification et
# périmètre cabinet.
router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

# Volumétrie : une photo de pièce d'identité pèse couramment 5 à 8 Mo, un PDF
# scanné rarement plus de 15. Au-delà de 25 Mo, c'est une erreur de manipulation
# (vidéo, archive).
TAILLE_MAX_OCTETS = 25 * 1024 * 1024

# Taille d'un bloc de lecture : un envoi normal tient en quelques blocs ;
# l'intérêt est de ne PAS matérialiser en mémoire ce qu'on va refuser.
_BLOC_OCTETS = 1024 * 1024

# Combien de pièces le client peut déposer, et sur quelle durée. Un plafond
# définitif de 15 par lien, compté depuis `lien.cree_le` alors que le lien se
# prolonge à chaque usage : une entrée en relation et deux revues fermaient le
# portail, sans autre issue qu'un lien neuf. La borne GLISSANTE borne le débit
# (empêcher qu'un lien volé remplisse le disque) sans jamais fermer définitivement
# la porte : trente dépôts sur trente jours, deux fois une entrée en relation
# complète.
DEPOTS_MAX_PAR_FENETRE = 30
FENETRE_DEPOTS = timedelta(days=30)

# Compteur par jeton en base : fenêtre fixe d'une heure. 120 couvre large un usage
# réel (ouvrir la page plusieurs fois, déposer 15 pièces, rafraîchir entre chaque)
# et coupe un script qui martèle un lien volé.
PLAFOND_REQUETES_HEURE_PAR_JETON = 120
_FENETRE_JETON = timedelta(hours=1)


# L'enum CGP historique de `piece_dossier.type` ne connaît que 5 valeurs : les ids
# du référentiel qui y existent gardent leur valeur, tout le reste entre en
# `autre`. `type_piece` porte l'id fin, lui.
_TYPES_CGP_COMMUNS = {"piece_identite", "justificatif_domicile", "avis_imposition"}

# Refus au dépôt sans texte destiné au client : le socle de conformité est
# censé toujours en fournir un, ce repli existe pour qu'un verdict bâclé
# n'envoie jamais au client une page vide. Il dit quoi faire, comme tous les
# messages du portail.
MESSAGE_REFUS_SANS_TEXTE = (
    "Ce document ne peut pas être accepté : vérifiez qu'il est complet et "
    "en cours de validité, puis redéposez-le."
)


# Le refus unique d'une ligne du drive, pièce ou document : un identifiant
# deviné n'apprend rien de plus qu'une ligne légitimement fermée.
MESSAGE_LIGNE_DRIVE_INDISPONIBLE = (
    "Ce document n'est pas disponible. Contactez votre conseiller, "
    "il vous en enverra un nouveau."
)


class GardeParIp:
    """Garde par IP en mémoire process : fenêtre glissante.

    Premier étage du rate limiting, le seul qui voit le balayage de jetons
    (un jeton inconnu ne touche aucune ligne en base). En mémoire process :
    perdue au redémarrage, c'est assumé, le compteur par jeton en base fait
    l'autre moitié du travail. 60 requêtes par minute : un client réel qui
    dépose ses 15 pièces d'un coup en fait une trentaine, un scanner de
    jetons en tente des milliers.
    """

    def __init__(
        self,
        plafond: int = 60,
        fenetre_secondes: float = 60.0,
        horloge: Callable[[], float] = time.monotonic,
    ) -> None:
        self.plafond = plafond
        self.fenetre_secondes = fenetre_secondes
        self._horloge = horloge
        self._appels: dict[str, deque[float]] = {}

    def autoriser(self, ip: str) -> bool:
        maintenant = self._horloge()
        seuil = maintenant - self.fenetre_secondes
        appels = self._appels.setdefault(ip, deque())
        while appels and appels[0] <= seuil:
            appels.popleft()
        if len(appels) >= self.plafond:
            return False
        appels.append(maintenant)
        # Borne la mémoire : les IP silencieuses depuis une fenêtre entière
        # sont purgées quand le registre grossit (balayage d'adresses).
        if len(self._appels) > 10_000:
            self._appels = {
                adresse: file
                for adresse, file in self._appels.items()
                if file and file[-1] > seuil
            }
        return True


garde_ip = GardeParIp()


def _ip_client(requete: Request) -> str:
    """L'adresse du client derrière le proxy éventuel.

    En prod, seul Caddy est exposé (`deploy/Caddyfile`) : il ajoute
    l'adresse du pair en DERNIÈRE position de X-Forwarded-For, c'est la
    seule entrée de l'en-tête qu'on peut croire (celles d'avant sont
    déclarées par le client). Sans l'en-tête (dev, tests) : l'adresse de la
    connexion."""
    transmis = requete.headers.get("x-forwarded-for", "")
    if transmis:
        return transmis.rsplit(",", 1)[-1].strip()
    return requete.client.host if requete.client else "inconnue"


def _garder(requete: Request) -> None:
    if not garde_ip.autoriser(_ip_client(requete)):
        raise ErreurDepot(
            "trop_de_requetes",
            "Trop de demandes. Réessayez dans quelques minutes.",
            429,
        )


def _lien_ou_404(session: SessionDep, jeton: str) -> LienDepot:
    """Un lien invalide, expiré ou révoqué rend TOUJOURS la même réponse
    (message unique, app/erreurs.py) : le porteur du lien n'apprend rien de plus,
    et un attaquant encore moins.

    Une fiche ARCHIVÉE ferme ses liens, même celui qui aurait échappé à la
    révocation : le client ne remplit plus rien sur une fiche sortie des outils du
    conseiller."""
    lien = lien_depot.resoudre(session, jeton)
    if lien is None:
        raise ErreurDepot("lien_invalide", MESSAGE_LIEN_MORT, 404)
    personne = session.get(Personne, lien.personne_id)
    if personne is not None and personne.archivee_le is not None:
        raise ErreurDepot("lien_invalide", MESSAGE_LIEN_MORT, 404)
    return lien


def _compter_requete_jeton(session, lien: LienDepot) -> None:
    """Compteur par jeton en base, fenêtre fixe d'une heure.

    UPDATE atomique (le portail n'a pas de session utilisateur pour
    sérialiser les accès) et commit immédiat : une requête refusée ensuite
    (413, 415...) reste comptée, c'est le point du compteur."""
    colonne_debut = LienDepot.fenetre_debut
    colonne_compte = LienDepot.fenetre_requetes
    plafond = PLAFOND_REQUETES_HEURE_PAR_JETON
    maintenant = datetime.now(timezone.utc)
    fenetre_courante = colonne_debut > maintenant - _FENETRE_JETON
    ligne = session.execute(
        sa.update(LienDepot)
        .where(LienDepot.id == lien.id)
        .values(
            {
                colonne_compte: sa.case(
                    (fenetre_courante, colonne_compte + 1), else_=1
                ),
                colonne_debut: sa.case(
                    (fenetre_courante, colonne_debut), else_=maintenant
                ),
            }
        )
        .returning(colonne_compte, colonne_debut)
    ).one()
    session.commit()
    compte, debut = ligne
    if compte > plafond:
        # LE VRAI DÉLAI. Le message de la garde par IP (« quelques minutes »,
        # fenêtre glissante d'une minute) ne convient pas ici, où la fenêtre est
        # FIXE et dure une heure : le client réessaierait et la page refuserait
        # encore. Il lit le temps qui reste, arrondi à la minute supérieure.
        restant = (debut + _FENETRE_JETON - maintenant).total_seconds()
        minutes = max(1, math.ceil(restant / 60))
        raise ErreurDepot(
            "trop_de_requetes",
            "Trop de demandes sur ce lien. Réessayez dans "
            f"{minutes} minute{'s' if minutes > 1 else ''}.",
            429,
        )


def _du_lien(lien: LienDepot) -> tuple:
    """Ce qui fait d'une pièce une pièce « arrivée par CE lien » : déposée
    par le client de ce lien, depuis sa création, toujours au dossier. Une
    seule définition pour ce que la page MONTRE et ce que le client peut
    RETIRER : un jeton n'atteint jamais que ce qu'il voit."""
    return (
        PieceDossier.personne_id == lien.personne_id,
        PieceDossier.deposee_par_client.is_(True),
        PieceDossier.supprime_le.is_(None),
        PieceDossier.televerse_le >= lien.cree_le,
    )


def _pieces_recues(session, lien: LienDepot) -> list[PieceDossier]:
    """Les pièces arrivées par CE lien : la page ne montre jamais ce qu'un
    autre canal (le CGP, un lien précédent) a déposé. Ordre d'arrivée : le client
    relit ce qu'il vient d'envoyer."""
    return list(
        session.execute(
            sa.select(PieceDossier)
            .where(*_du_lien(lien))
            .order_by(PieceDossier.televerse_le.asc(), PieceDossier.id.asc())
        ).scalars()
    )


def _types_demandes(session: SessionSql, personne: Personne) -> set[str]:
    """Tout ce qu'on peut avoir demandé à cette personne, au sens LARGE : une
    pièce de cette liste ne se signale jamais « hors demande ».

    Large à dessein, la doctrine de prudence du portail : le faux négatif
    vaut mieux qu'un client à qui l'on suggère de retirer une pièce qu'on lui
    a bel et bien demandée. Deux sources réunies :

    - ce que le portail attend aujourd'hui (choix du CGP, sinon défaut par
      étape, `pieces_attendues_de`) ;
    - toutes les pièces du parcours de vente, toutes étapes confondues : la
      liste ci-dessus se recalcule à la lecture, et un bulletin demandé en
      R0 ne doit pas devenir une erreur quand l'opportunité se clôt."""
    demandees = {
        p.id for p in relances_pieces.pieces_attendues_de(session, personne.id)
    }
    demandees |= {
        p.id
        for p in pieces_par_defaut(ORDRE_DES_ETAPES[-1], morale=personne.nature == "morale")
    }
    return demandees


def _hors_demande(piece: PieceDossier, demandees: set[str]) -> str | None:
    """Le type RECONNU de la pièce, en clair, quand il n'est aucune des
    pièces demandées au client. Nul sinon.

    « Reconnu » : la lecture déterministe du dépôt (`lecture_json`, posée
    dans la requête du dépôt), et seulement quand elle se dit SÛRE : la même
    borne que le classement automatique (`_classer_si_non_typee`) et que
    `type_inattendu`. Rien de lu, ou lu « probable » : nul, le portail ne
    dit rien. Le nom du fichier n'entre jamais ici. Le type que le client a
    lui-même choisi et que la lecture confirme n'est jamais une erreur.

    L'avis d'imposition n'est pas une erreur quand le justificatif de
    domicile est demandé : il peut en tenir lieu."""
    lecture = piece.lecture_json or {}
    reconnu = lecture.get("type_lu")
    if lecture.get("certitude") != "sure" or reconnu not in PIECES_PAR_ID:
        return None
    if reconnu in demandees or lecture.get("type_declare") == reconnu:
        return None
    if (
        reconnu == relances_pieces.ID_AVIS_IMPOSITION
        and relances_pieces.ID_JUSTIFICATIF_DOMICILE in demandees
    ):
        return None
    return PIECES_PAR_ID[reconnu].libelle


def _pieces_attendues(session, personne_id: uuid.UUID) -> list[dict]:
    """Les pièces jamais déposées, dites dans les mots du client.

    Une personne au pipe EN COURS ne se voit proposer que l'UNION des pièces des
    étapes déjà atteintes ; sans pipe en cours (lead, client hors pipe) : les
    REQUISES, comme avant. La population vit dans
    `relances_pieces.attendues_manquantes` (définition UNIQUE, partagée avec les
    relances, leur filet à l'envoi et le bloc du tableau de bord). « Déposée » :
    une pièce non supprimée porte ce `type_piece`, quelle que soit son origine :
    une CNI posée par le CGP n'est pas redemandée. Les pièces historiques non
    typées ne comptent pas.

    UNE EXCEPTION : la pièce d'identité dont il manque une face revient dans la
    liste, avec ses mots à elle. Sans cela, le client à qui le contrôle vient de
    réclamer l'autre face ne peut plus la déposer sous le bon type : le sélecteur
    du portail n'offre que les attendues, et la pièce en était sortie au premier
    fichier. La case se referme quand la seconde face arrive.

    L'exception s'arrête ICI, à la page publique : `attendues_manquantes`
    ne bouge pas d'un pouce, donc ni les relances, ni le bloc du CGP, ni « En
    attente de documents » ne repartent là-dessus. Le compte des faces ne sait pas
    distinguer une photo de passeport d'un recto de carte : relancer par mail sur
    ce doute enverrait des rappels sans fin à un client qui n'a rien à envoyer. Le
    lui DIRE une fois, sur la page qu'il vient d'ouvrir, est d'un tout autre
    poids."""
    attendues = [
        {"type": piece.id, "libelle_client": piece.libelle_client}
        for piece in relances_pieces.attendues_manquantes(session, personne_id)
    ]
    deja_listee = any(piece["type"] == ID_PIECE_IDENTITE for piece in attendues)
    if not deja_listee and controle_depot.identite_incomplete(session, personne_id):
        attendues.insert(
            0,
            {
                "type": ID_PIECE_IDENTITE,
                "libelle_client": LIBELLE_CLIENT_FACE_MANQUANTE,
            },
        )
    return attendues


def _derniere_soumission(
    session: SessionSql, personne_id: uuid.UUID
) -> SoumissionDepot | None:
    return session.execute(
        sa.select(SoumissionDepot)
        .where(SoumissionDepot.personne_id == personne_id)
        .order_by(SoumissionDepot.soumis_le.desc(), SoumissionDepot.id.desc())
        .limit(1)
    ).scalar_one_or_none()


@router_public.get("/{jeton}")
def ouvrir(jeton: str, requete: Request, session: SessionDep) -> PageDepot:
    """Ce que le client voit en ouvrant son lien."""
    _garder(requete)
    lien = _lien_ou_404(session, jeton)
    _compter_requete_jeton(session, lien)
    lien_depot.marquer_ouvert(lien)
    personne = session.get(Personne, lien.personne_id)
    soumission = _derniere_soumission(session, lien.personne_id)
    recues = _pieces_recues(session, lien)
    # Le client revient sur son lien : il retrouve l'état de ce qu'il a
    # envoyé, avertissements compris. Relu, jamais réanalysé : la page ne
    # retélécharge aucun contenu.
    verdicts = controle_depot.verdicts_clients_par_piece(
        session, [piece.id for piece in recues]
    )
    demandees = _types_demandes(session, personne) if personne else set()
    page = PageDepot(
        # Le client doit se reconnaître en une seconde : sans son prénom,
        # il se demande sur quelle page il est tombé.
        prenom=personne.prenom if personne else None,
        pieces_attendues=_pieces_attendues(session, lien.personne_id),
        pieces_recues=[
            PieceRecue(
                id=piece.id,
                nom_fichier=piece.nom_fichier,
                libelle_affiche=libelle_affiche(
                    piece.type_piece, piece.type, piece.nom_fichier
                ),
                type_piece=piece.type_piece,
                deposee_le=piece.televerse_le,
                verdicts=verdicts.get(piece.id, []),
                hors_demande=_hors_demande(piece, demandees),
            )
            for piece in recues
        ],
        # Les coordonnées COURANTES de la personne du lien, pour que le
        # client relise au lieu de ressaisir (le coût, un lien volé rend ces cinq
        # champs en clair, est assumé). Cinq champs et pas un de plus, la liste
        # blanche étant portée par le schéma lui-même.
        formulaire=FormulaireDepot(
            coordonnees=(
                CoordonneesDepot.model_validate(personne)
                if personne
                else CoordonneesDepot()
            ),
            coordonnees_soumises_le=soumission.soumis_le if soumission else None,
        ),
    )
    session.commit()
    return page


async def _lire_borne(fichier: UploadFile) -> bytes:
    """Lit le fichier, mais s'arrête dès que la borne est franchie.

    `read()` d'un coup monterait l'envoi entier en mémoire AVANT le
    contrôle de taille, sur la seule surface de l'application qui n'exige
    pas de session. On lit donc par blocs et on coupe au premier octet de
    trop."""
    morceaux: list[bytes] = []
    total = 0
    while bloc := await fichier.read(_BLOC_OCTETS):
        total += len(bloc)
        if total > TAILLE_MAX_OCTETS:
            raise ErreurDepot(
                "fichier_trop_lourd",
                f"Le fichier est trop lourd (maximum "
                f"{TAILLE_MAX_OCTETS // (1024 * 1024)} Mo).",
                413,
            )
        morceaux.append(bloc)
    return b"".join(morceaux)


@router_public.post("/{jeton}/pieces", status_code=201)
async def deposer_piece(
    jeton: str,
    requete: Request,
    session: SessionDep,
    taches: BackgroundTasks,
    # `file` et non `fichier` : nom de champ multipart verrouillé avec la
    # page publique.
    file: UploadFile = File(...),
    type_piece: str | None = Form(None),
) -> ReponseDepotPiece:
    """Le client dépose une pièce. Contrôles dans l'ordre : lien, rate limiting,
    plafond de pièces, taille bornée, magic bytes, PDF actif, dédup, puis
    contrôle de conformité (lecture locale : une pièce périmée ou au nom d'un
    tiers est refusée en 422 `piece_refusee`, une face de carte manquante est
    dite), puis lecture de la pièce : la règle locale tout de suite, l'OCR
    après la réponse si une clé Mistral est posée. Ce qui est lu devient des
    propositions que le conseiller tranche."""
    _garder(requete)
    lien = _lien_ou_404(session, jeton)
    _compter_requete_jeton(session, lien)

    # On compte les pièces que LE CLIENT a déposées dans la fenêtre
    # glissante : compter toutes les pièces du dossier fermerait la porte à
    # un client dont le CGP a déjà déposé quinze pièces. Le compte se relit en
    # base, aucun état en mémoire à perdre au redémarrage.
    deposees = session.execute(
        sa.select(sa.func.count(PieceDossier.id)).where(
            PieceDossier.personne_id == lien.personne_id,
            PieceDossier.deposee_par_client.is_(True),
            PieceDossier.supprime_le.is_(None),
            PieceDossier.televerse_le >= datetime.now(timezone.utc) - FENETRE_DEPOTS,
        )
    ).scalar_one()
    # Une pièce retirée par le client compte encore : sinon déposer puis retirer
    # en boucle ferait sauter la borne.
    deposees += _retraits_recents(session, lien.personne_id)
    if deposees >= DEPOTS_MAX_PAR_FENETRE:
        raise ErreurDepot(
            "trop_de_pieces",
            "Trop de documents déposés ces dernières semaines : réessayez dans "
            "quelques jours, ou écrivez à votre conseiller.",
            429,
        )

    if type_piece is not None and type_piece not in PIECES_PAR_ID:
        raise ErreurDepot("type_piece_inconnu", "Type de pièce inconnu.", 422)

    contenu = await _lire_borne(file)
    if not contenu:
        raise ErreurDepot("fichier_vide", "Le fichier est vide.", 400)

    # Le content-type déclaré vient du client : on tranche sur les octets
    # d'en-tête, et on refuse tout ce qui n'est pas une pièce attendue.
    # Message lu par le CLIENT : accents compris.
    detection = detecter_type(contenu[:16])
    if detection is None:
        raise ErreurDepot(
            "type_fichier_refuse",
            "Ce type de fichier n'est pas accepté : envoyez un PDF ou une "
            "photo (JPEG ou PNG).",
            415,
        )
    mime, extension = detection

    # PDF actif : un lancement de programme, un fichier embarqué ou un appel de
    # partage réseau s'ouvriraient ensuite dans le lecteur PDF du CGP. Un tel PDF
    # n'est pas refusé : ses pages aplaties en images sont gardées à sa place,
    # l'original ne l'est pas. Un formulaire à script n'est pas actif. Route
    # PUBLIQUE non authentifiée : l'analyse et le rendu ne tournent jamais dans le
    # process de la requête (bombe zlib possible dès l'ouverture du PDF), mais
    # dans des sous-processus bornés mémoire/temps. Un SEUL passage d'analyse rend
    # le verdict.
    # raccourci: analyse synchrone dans la requête, plafond 512 Mo / 10 s ;
    # passer par une file si le portail prend du volume.
    if mime == "application/pdf":
        recu = await run_in_threadpool(recevoir_pdf_borne, contenu)
        if recu.verdict is None:
            raise ErreurDepot(
                "pdf_illisible_refuse",
                "Ce PDF n'a pas pu être vérifié : déposez un PDF standard.",
                415,
            )
        if recu.verdict == VERDICT_PROTEGE:
            # Un mot de passe utilisateur non vide obtient un message dédié,
            # distinct du refus générique de contenu actif.
            raise ErreurDepot(
                "pdf_protege_refuse",
                "Ce PDF est protégé par un mot de passe : déposez-le "
                "sans protection.",
                415,
            )
        if recu.verdict == VERDICT_ILLISIBLE:
            # Un PDF tronqué ne doit pas rendre « bien reçue ».
            raise ErreurDepot(
                "pdf_illisible_refuse",
                "Ce PDF ne s'ouvre pas : il est peut-être incomplet. "
                "Enregistrez-le de nouveau en PDF (Imprimer, puis Enregistrer "
                "au format PDF) et déposez cette copie.",
                415,
            )
        if recu.contenu is None:
            raise ErreurDepot(
                "pdf_actif_refuse",
                "Ce PDF embarque un programme ou un fichier, et ne peut pas être "
                "accepté. Enregistrez-le de nouveau en PDF (Imprimer, puis "
                "Enregistrer au format PDF) et déposez cette copie.",
                415,
            )
        contenu = recu.contenu

    # Lecture bornée : `verdict_pdf` ne décompresse pas le contenu des pages,
    # pdfplumber si, et 20 Ko de PDF peuvent y prendre 1,4 Go. Illisible dans la
    # borne, la pièce est ACCEPTÉE sans aucune lecture en process et le contrôle
    # s'abstient (doctrine de prudence, services/controle_depot.py).
    lisible = mime != "application/pdf" or await run_in_threadpool(
        lecture_pdf_bornee, contenu
    )

    # Dédup par personne : le même contenu déjà au dossier n'est ni réécrit ni
    # dupliqué, et le client le sait (« déjà reçue »).
    empreinte = hashlib.sha256(contenu).hexdigest()
    deja = session.execute(
        sa.select(PieceDossier.id)
        .where(
            PieceDossier.personne_id == lien.personne_id,
            PieceDossier.sha256 == empreinte,
            PieceDossier.supprime_le.is_(None),
        )
        .limit(1)
    ).scalar_one_or_none()
    if deja is not None:
        lien_depot.marquer_ouvert(lien)
        session.commit()
        # Le client renvoie une pièce déjà reçue : il revoit ce que le
        # contrôle en avait dit, sinon il croirait l'avertissement effacé.
        return ReponseDepotPiece(
            recu=True,
            deja_presente=True,
            verdicts=controle_depot.verdicts_clients_par_piece(
                session, [deja]
            ).get(deja, []),
        )

    piece_id = uuid.uuid4()
    piece = PieceDossier(
        id=piece_id,
        personne_id=lien.personne_id,
        type=type_piece if type_piece in _TYPES_CGP_COMMUNS else "autre",
        type_piece=type_piece,
        # Nom sûr (`nom_de_piece_sur`) : sans contrôle ni bidirectionnel, sans
        # chemin, extension des octets.
        nom_fichier=nom_de_piece_sur(file.filename, extension, repli="piece-client"),
        chemin_stockage=stockage_documents._cle_piece(piece_id, extension),
        taille_octets=len(contenu),
        mime=mime,
        sha256=empreinte,
        # Aucun conseiller derrière : c'est le client qui dépose.
        televerse_par=None,
        deposee_par_client=True,
        # Posé côté Python et pas laissé au défaut serveur : le défaut
        # vaut transaction_timestamp(), et « déposée depuis la création
        # du lien » (quota, pièces reçues) se compare à un `cree_le` lui
        # aussi posé côté Python (services/lien_depot.py).
        televerse_le=datetime.now(timezone.utc),
    )

    # Contrôle de conformité SYNCHRONE, AVANT tout enregistrement : lecture
    # déterministe locale (MRZ, couche texte), aucun appel réseau, aucune clé
    # Mistral, le client attend le temps d'une requête. Un verdict bloquant
    # refuse la pièce : rien n'est écrit, ni fichier ni ligne, le client
    # corrige et redépose. La pièce n'est toujours pas dans la session ici :
    # le refus ne peut RIEN laisser derrière lui. Doctrine de prudence
    # (services/controle_depot.py) : on ne refuse que sur une lecture sûre,
    # le doute profite au client.
    controle = (
        controle_depot.controler_au_depot(
            session, piece, contenu, session.get(Personne, lien.personne_id)
        )
        if lisible
        else controle_depot.Controle([], None, a_conclu=False)
    )
    if controle.refus is not None:
        raise ErreurDepot(
            "piece_refusee",
            controle.refus.texte_client or MESSAGE_REFUS_SANS_TEXTE,
            422,
            verdict=controle.refus.code,
        )

    # Storage AVANT la ligne (même ordre que les pièces du CGP) : un objet sans
    # ligne n'est qu'un déchet silencieux, une ligne sans objet est un dossier qui
    # ment. La panne Storage sort dans la forme plate du portail : la page client
    # ne parle pas l'enveloppe `{"erreur": ...}` de l'API.
    try:
        stockage_documents.enregistrer_piece(piece_id, contenu, mime, extension)
    except ErreurApi as exc:
        raise ErreurDepot(
            "depot_indisponible",
            "Le dépôt est momentanément indisponible. Réessayez dans "
            "quelques minutes.",
            503,
        ) from exc

    session.add(piece)
    lien_depot.marquer_ouvert(lien)
    try:
        # Flush avant de persister les verdicts : ils s'accrochent à la
        # ligne, elle doit exister. L'index unique partiel tranche donc ici
        # plutôt qu'au commit, même conséquence.
        session.flush()
        # `a_conclu` redit au persisteur ce que le contrôle vient
        # d'apprendre : sans lecture sûre, l'abstention s'écrit, sinon la
        # fiche l'afficherait « rien à signaler ». Illisible dans la borne
        # (`lisible` faux) : aucune relecture en process, l'abstention
        # s'écrit directement.
        if lisible:
            verdicts = controle_depot.persister_verdicts(
                session, piece, contenu, controle.a_conclu
            )
        else:
            controle_depot.dire_l_abstention(session, piece, [])
            verdicts = []
        # APRÈS les verdicts, et pas avant : c'est l'analyse qui CLASSE une
        # pièce déposée sans type choisi. Calculées avant, les relances
        # jugeraient le dossier sur une pièce encore « autre » : la dernière
        # requise pourrait arriver sans que la campagne s'éteigne.
        relances_pieces.annuler_si_dossier_complet(session, lien.personne_id)
        # Dossier encore incomplet : la relance automatique laisse au client
        # sept jours après ce qu'il vient d'envoyer.
        relances_pieces.accorder_repit_apres_depot(
            session, lien.personne_id, datetime.now(timezone.utc)
        )
        # La lecture sans réseau, dans la requête : quelques centaines de
        # millisecondes, rien ne sort du serveur, et ce qui est lu attend le
        # conseiller à l'ouverture de la fiche.
        deja_lue = lisible and analyser_au_depot(session, piece, contenu)
        session.commit()
        # Ce que la règle n'a pas lu part à l'OCR APRÈS la réponse : le client
        # ne l'attend pas. Rien n'est programmé si la règle a conclu (aucun
        # appel inutile), ni sans clé, ni si la pièce est illisible dans la
        # borne.
        if lisible and not deja_lue and mistral_ocr.configure():
            taches.add_task(analyser_en_fond, piece.id, contenu)
    except IntegrityError:
        # Course entre deux POST simultanés du même contenu : tous deux passent le
        # SELECT de garde, l'index unique partiel
        # `uq_piece_dossier_personne_sha256` tranche. Le perdant constate « déjà
        # reçue », comme s'il était arrivé deuxième au SELECT. L'objet Storage du
        # perdant reste orphelin : déchet silencieux assumé, jamais une ligne qui
        # ment.
        session.rollback()
        lien_depot.marquer_ouvert(lien)
        session.commit()
        return ReponseDepotPiece(recu=True, deja_presente=True)
    return ReponseDepotPiece(
        recu=True,
        deja_presente=False,
        verdicts=controle_depot.verdicts_clients(verdicts),
    )


# Refus du retrait par le client, lus par lui tels quels. Introuvable : UN message
# pour tout ce qui n'est pas une pièce de ce lien (inexistante, du cabinet, d'une
# autre personne, d'un lien précédent, déjà retirée) : un identifiant deviné
# n'apprend rien.
MESSAGE_PIECE_INTROUVABLE = (
    "Ce document n'est plus disponible. Rechargez la page."
)
MESSAGE_PIECE_DEJA_TRAITEE = (
    "Votre conseiller a déjà traité ce document : contactez-le pour le retirer."
)


#: Le début de la ligne de Journal d'un retrait par le client : le quota de
#: dépôts la recompte (`_retraits_recents`), elle ne se reformule donc pas
#: sans lui.
PREFIXE_RETRAIT_CLIENT = "Le client a retiré la pièce "


def _deja_traitee(piece: PieceDossier) -> bool:
    """Le CONSEILLER s'est-il déjà servi de cette pièce ? Trace posée par un
    geste de sa part : la checklist d'une capture d'écran cochée
    (`controle_capture`).

    raccourci: le retypage par le CGP et la simple consultation ne laissent
    aucune trace et ne comptent donc pas."""
    return piece.controle_capture is not None


def _retraits_recents(session: SessionSql, personne_id: uuid.UUID) -> int:
    """Les retraits du client sur la fenêtre du quota de dépôts : sans eux,
    déposer puis retirer en boucle sur un lien volé contournait les trente
    dépôts par fenêtre (la ligne retirée ne se compte plus), au prix d'une
    analyse PDF et d'un stockage à chaque tour.

    raccourci: compté sur les lignes de Journal du retrait (sans auteur, au
    préfixe `PREFIXE_RETRAIT_CLIENT`), aucune colonne neuve. Upgrade : un
    compteur sur `lien_depot` si le Journal change de forme."""
    return session.execute(
        sa.select(sa.func.count(Interaction.id)).where(
            Interaction.personne_id == personne_id,
            Interaction.auteur_id.is_(None),
            Interaction.texte.startswith(PREFIXE_RETRAIT_CLIENT, autoescape=True),
            Interaction.created_at >= datetime.now(timezone.utc) - FENETRE_DEPOTS,
        )
    ).scalar_one()


@router_public.delete("/{jeton}/pieces/{piece_id}", status_code=204)
def retirer_piece_deposee(
    jeton: str, piece_id: str, requete: Request, session: SessionDep
) -> Response:
    """Le client retire une pièce qu'il a déposée par erreur : la pièce disparaît
    totalement, de l'espace du CGP comme de son lien de dépôt.

    Mêmes gardes que le dépôt (IP, jeton vivant, compteur du jeton). La
    pièce doit être une pièce de CE lien (`_du_lien`, la définition même de
    ce que la page lui montre) : jamais une pièce du cabinet, d'une autre
    personne ou d'un lien précédent. `piece_id` arrive en texte : un
    identifiant mal formé rend le même 404 qu'une pièce d'autrui, pas un
    422 qui dirait autre chose.

    SUPPRESSION PHYSIQUE, et non la suppression douce du CGP. La doctrine du soft
    delete protège ce qui appartient au dossier opposable ; une pièce dont le
    conseiller ne s'est pas servi (`_deja_traitee`) n'en fait pas partie, et le
    client demande qu'elle disparaisse. La garder laisserait en base son empreinte
    et sa lecture (état civil d'une bande MRZ compris) : exactement ce qu'un dépôt
    par erreur ne doit pas laisser. Les verdicts partent avec elle (FK `ON DELETE
    CASCADE`).

    La trace : une ligne au Journal de la fiche (interaction sans auteur),
    le nom de la pièce (libellé métier, nom du fichier) et sa date, jamais
    son contenu. Elle compte aussi au quota de dépôts (`_retraits_recents`).

    Ordre : la ligne d'abord, l'objet Storage ensuite (même ordre que la
    suppression d'une fiche, `base_client`) ; une panne Storage laisse un
    déchet journalisé, jamais une ligne qui ment."""
    _garder(requete)
    lien = _lien_ou_404(session, jeton)
    _compter_requete_jeton(session, lien)
    try:
        identifiant = uuid.UUID(piece_id)
    except ValueError:
        raise ErreurDepot("piece_introuvable", MESSAGE_PIECE_INTROUVABLE, 404)
    piece = session.execute(
        sa.select(PieceDossier)
        .where(PieceDossier.id == identifiant, *_du_lien(lien))
        .with_for_update()
    ).scalar_one_or_none()
    if piece is None:
        raise ErreurDepot("piece_introuvable", MESSAGE_PIECE_INTROUVABLE, 404)
    if _deja_traitee(piece):
        raise ErreurDepot("piece_deja_traitee", MESSAGE_PIECE_DEJA_TRAITEE, 409)

    libelle = libelle_affiche(piece.type_piece, piece.type, piece.nom_fichier)
    nom = f"{libelle} ({piece.nom_fichier})" if libelle != piece.nom_fichier else libelle
    chemin = piece.chemin_stockage
    texte = (
        f"{PREFIXE_RETRAIT_CLIENT}{nom} déposée le "
        f"{formats.date_courte(date_paris(piece.televerse_le))}"
    )
    session.add(
        Interaction(personne_id=piece.personne_id, auteur_id=None, texte=texte)
    )
    session.execute(sa.delete(PieceDossier).where(PieceDossier.id == piece.id))
    lien_depot.marquer_ouvert(lien)
    session.commit()
    try:
        stockage_documents.supprimer_piece(chemin)
    except Exception:  # noqa: BLE001 - la suppression est déjà commitée
        logger.exception(
            "Pièce retirée par le client, objet Storage resté en place "
            "(à balayer) : cle=%s",
            chemin,
        )
    return Response(status_code=204)


def _coordonnees_valides(brutes: dict) -> dict[str, str]:
    """Le sous-ensemble exploitable du bloc coordonnées : champs de la
    liste blanche, chaînes non vides, mono-lignes, bornées (le reste est
    ignoré, une valeur vide n'efface rien).

    VIDER N'EFFACE PAS, et c'est une DÉCISION. Sur un formulaire vide, tout champ
    non rempli serait « je n'ai rien à corriger ». Pré-rempli, un champ que le
    client EFFACE devient ambigu : « je n'ai pas d'adresse », ou un doigt qui a
    glissé sur un téléphone. On garde la valeur. Motif : ce canal n'a pas de
    compte derrière lui, il peut CORRIGER une donnée mais pas la détruire ; une
    suppression accidentelle emporterait l'email par lequel on renvoie un lien,
    sans annulation possible et sans que le conseiller en soit averti. Le client
    qui n'a réellement plus d'adresse le dit à son conseiller, la carte le lui
    écrit.

    Une valeur inexploitable (type faux, démesurée, multi-ligne, email
    sans arobase) vaut 422. Les gardes vivent dans
    `services/coordonnees.py` (partagées avec le miroir du bilan : deux canaux
    écrivent ces colonnes, une seule définition).

    CE 422 EST ATTEIGNABLE PAR UN CLIENT ORDINAIRE : un `type="email"` ne bloque
    pas la soumission, la page envoie quand même. Le message NOMME donc le champ
    et dit quoi faire, comme le refus de pièce (« Ce type de fichier n'est pas
    accepté : envoyez un PDF ou une photo »). Le portail est la seule surface du
    produit sans compte derrière : qui le lit n'a personne à appeler."""
    posees: dict[str, str] = {}
    for champ in CHAMPS_COORDONNEES:
        valeur = brutes.get(champ)
        if valeur in (None, ""):
            continue
        if coordonnee_inexploitable(champ, valeur):
            raise ErreurDepot("champs_invalides", MESSAGES_COORDONNEE[champ], 422)
        epuree = valeur.strip()
        if not epuree:
            continue
        posees[champ] = epuree
    return posees


@router_public.post("/{jeton}/formulaire", status_code=201)
def soumettre_formulaire(
    jeton: str,
    requete: Request,
    corps: CorpsFormulaireDepot,
    session: SessionDep,
) -> ReponseFormulaireDepot:
    """Le client confirme ses COORDONNÉES. Les coordonnées non vides s'écrivent
    sur la personne (le client fait foi). La soumission ne consomme PAS le lien
    (il sert aussi au dépôt de pièces) ; chacune est conservée. Une clé inconnue
    du corps (anciens questionnaires) est ignorée : un front resté en cache ne
    fait pas perdre les coordonnées."""
    _garder(requete)
    lien = _lien_ou_404(session, jeton)
    _compter_requete_jeton(session, lien)

    coordonnees = _coordonnees_valides(corps.coordonnees or {})

    personne = session.get(Personne, lien.personne_id)
    # Une adresse du cabinet n'est jamais celle du client
    # (`services/adresses_du_cabinet`).
    if est_une_adresse_du_cabinet(session, personne.cabinet_id, coordonnees.get("email")):
        raise ErreurDepot("email_adresse_du_cabinet", MESSAGE_ADRESSE_DU_CABINET_CLIENT, 422)
    for champ, valeur in coordonnees.items():
        setattr(personne, champ, valeur)

    # La ligne de soumission reste écrite : c'est elle qui trace « le client
    # a répondu, tel jour », et le journal comme la fiche s'y adossent.
    session.add(
        SoumissionDepot(
            personne_id=lien.personne_id,
            lien_depot_id=lien.id,
            coordonnees=coordonnees,
            # Posé côté Python, même raison que televerse_le au POST
            # pièces : comparable à un cree_le posé côté Python dans la
            # même transaction (tests) et horodate la soumission réelle.
            soumis_le=datetime.now(timezone.utc),
        )
    )
    lien_depot.marquer_ouvert(lien)
    session.commit()
    return ReponseFormulaireDepot(recu=True, champs_manquants=[])


def _ligne_de_drive_indisponible() -> ErreurDepot:
    """Le refus unique d'une ligne du drive, quelle que soit sa catégorie : pièce
    ou document."""
    return ErreurDepot(
        "ligne_indisponible", MESSAGE_LIGNE_DRIVE_INDISPONIBLE, 404
    )


@router_public.get("/{jeton}/documents")
def documents_du_client(
    jeton: str, requete: Request, session: SessionDep
) -> dict:
    """Le DRIVE du client : ce qu'il a déposé et les documents de conformité qui
    lui sont destinés. Liste blanche, refusée par défaut : le portail s'ouvre SANS
    COMPTE, sur un jeton qui peut être transféré, imprimé, retrouvé dans une boîte
    mail."""
    _garder(requete)
    lien = _lien_ou_404(session, jeton)
    _compter_requete_jeton(session, lien)
    lien_depot.marquer_ouvert(lien)
    session.commit()
    return {
        "elements": [
            {
                "categorie": ligne.categorie,
                "id": str(ligne.id),
                "libelle": ligne.libelle,
                "date": ligne.date,
            }
            for ligne in drive_client.lignes(session, lien.personne_id)
        ]
    }


@router_public.get("/{jeton}/documents/{categorie}/{cible_id}")
def telecharger_du_drive(
    jeton: str, categorie: str, cible_id: str, requete: Request, session: SessionDep
) -> Response:
    """Télécharge une ligne du drive.

    L'AUTORISATION EST RELUE DEPUIS LE MAGASIN, jamais depuis la liste servie
    plus tôt : le jeton est public, un identifiant deviné doit se heurter à la
    même règle que l'affichage. Un refus unique pour tous les cas (inconnu,
    hors liste blanche, appartenant à quelqu'un d'autre) : il n'apprend donc
    rien à qui essaie."""
    _garder(requete)
    lien = _lien_ou_404(session, jeton)
    _compter_requete_jeton(session, lien)
    # Ce téléchargement prolonge l'échéance du lien, comme les autres routes du
    # portail.
    lien_depot.marquer_ouvert(lien)
    session.commit()
    try:
        identifiant = uuid.UUID(cible_id)
    except ValueError:
        raise _ligne_de_drive_indisponible() from None
    if not drive_client.autorise(session, lien.personne_id, categorie, identifiant):
        raise _ligne_de_drive_indisponible()

    if categorie == "document":
        # La version LA PLUS OFFICIELLE : le PDF signé dès qu'il existe, la
        # finalisation sinon - le client reçoit ce qui fait foi, jamais une
        # version dépassée par sa propre signature.
        lecture = stockage_documents.lire_pdf_officiel(identifiant)
        if lecture is None:
            raise _ligne_de_drive_indisponible()
        contenu, _ = lecture
        return Response(content=contenu, media_type="application/pdf")

    piece = session.get(PieceDossier, identifiant)
    contenu = stockage_documents.lire_piece(piece.chemin_stockage)
    if contenu is None:
        raise _ligne_de_drive_indisponible()
    return Response(
        content=contenu,
        media_type=piece.mime,
        # `attachment`, jamais `inline` : `nom_fichier` vient du dépôt CLIENT, non
        # authentifié - un octet de contrôle (CRLF) dans un `inline;
        # filename="..."` non échappé casse la réponse (500 par pièce).
        # `entete_disposition` échappe systématiquement (RFC 6266) et suit la
        # doctrine du module (`services/securite_fichiers.py`) : jamais rendu
        # inline.
        headers={"Content-Disposition": entete_disposition(piece.nom_fichier)},
    )


# ---------------------------------------------------------------------------
# Côté CGP : le bloc « Lien de dépôt » de la fiche.
# ---------------------------------------------------------------------------


@router.post(
    "/personnes/{personne_id}/lien-depot",
    response_model=LienDepotCree,
    status_code=201,
)
def generer_lien(
    personne_id: uuid.UUID,
    session: SessionDep,
    utilisateur: UtilisateurDep,
    renouveler: bool = False,
) -> LienDepotCree:
    """Obtenir ou créer : le lien VIVANT est rendu tel quel (jeton relisible), un
    lien neuf ne naît que s'il n'y en a aucun. La révocation du précédent n'arrive
    QUE sur `renouveler=true` (bouton Renouveler de la fiche, geste explicite) :
    jamais de lien tué en silence par une composition de mail.

    Relances de pièces : programmées à la première création seulement ; un
    renouvellement conserve leurs échéances (jamais repoussées) et réécrit les
    corps en attente avec la nouvelle URL."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if renouveler:
        remplacait = lien_depot.lien_vivant(session, personne.id) is not None
        lien, jeton = lien_depot.creer_lien(
            session, personne.id, cree_par=utilisateur.id
        )
        if remplacait:
            emails_programmes.remplacer_url_depot(
                session, personne.id, lien_depot.url_publique(jeton)
            )
        else:
            # Rien à remplacer : ce renouvellement est une première
            # création (lien expiré ou jamais créé), il emporte ses
            # relances comme le chemin nominal.
            relances_pieces.programmer_relances(
                session, personne, lien.cree_le, lien_depot.url_publique(jeton),
                utilisateur.id,
            )
    else:
        lien, jeton, cree = lien_depot.obtenir_ou_creer(
            session, personne.id, cree_par=utilisateur.id
        )
        if cree:
            relances_pieces.programmer_relances(
                session, personne, lien.cree_le, lien_depot.url_publique(jeton),
                utilisateur.id,
            )
            # Un lien a pu être remplacé ici (vivant non relisible,
            # antérieur à la migration 0045) : les corps encore en attente
            # (rappel d'une avancée passée) pointeraient sur le lien mort.
            # No-op quand rien n'est en attente.
            emails_programmes.remplacer_url_depot(
                session, personne.id, lien_depot.url_publique(jeton)
            )
    expire_le = lien.expire_le
    session.commit()
    return LienDepotCree(
        jeton=jeton, chemin=f"/depot/{jeton}", expire_le=expire_le
    )


@router.get("/personnes/{personne_id}/lien-depot/mail", response_model=MailLienDepot)
def mail_du_lien(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> MailLienDepot:
    """Le mail prérempli qui envoie le lien de dépôt au client : le lien vivant et
    les pièces encore attendues, par rubrique. Rien n'est envoyé ici : l'écran
    l'ouvre dans le circuit du mail manuel. 409 `lien_depot_absent` sans lien
    vivant relisible."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    return MailLienDepot(**mail_lien_depot.preparer(session, utilisateur, personne))


@router.get("/personnes/{personne_id}/lien-depot", response_model=EtatLienDepot)
def etat_lien(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> EtatLienDepot:
    """L'état du bloc de la fiche : le dernier lien non révoqué (`vivant` ou
    `expire`, mention explicite), ou `aucun`. Un lien vivant sort avec son
    `chemin` (jeton relisible) : la fiche affiche le lien en clair en permanence.
    Les compteurs de pièces portent sur TOUTES les pièces client non supprimées de
    la personne, tous liens confondus : le badge de la fiche parle du dossier, pas
    d'un lien.

    `pieces_manquantes` : ce que le client doit encore déposer, en toutes lettres.
    Le seul nombre ne dirait pas au CGP qui relance par téléphone quoi demander.
    Même source que la page publique et les relances : une seule définition de
    « ce qui manque »."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    dernier = lien_depot.dernier_lien(session, personne.id)
    nb_recues, derniere_le = session.execute(
        sa.select(
            sa.func.count(PieceDossier.id), sa.func.max(PieceDossier.televerse_le)
        ).where(
            PieceDossier.personne_id == personne.id,
            PieceDossier.deposee_par_client.is_(True),
            PieceDossier.supprime_le.is_(None),
        )
    ).one()
    if dernier is None:
        etat = "aucun"
    elif (
        dernier.expire_le is not None
        and dernier.expire_le < datetime.now(timezone.utc)
    ):
        # Ne concerne que les anciens liens à échéance : aujourd'hui, `expire_le`
        # est nul et seul le CGP ferme un lien.
        etat = "expire"
    else:
        etat = "vivant"
    # Le chemin du lien vivant (jeton relisible, migration 0045). Nul sur
    # un lien vivant d'avant la migration ou chiffré illisible : la fiche
    # propose alors de renouveler.
    jeton = lien_depot.jeton_clair(dernier) if etat == "vivant" else None
    return EtatLienDepot(
        etat=etat,
        cree_le=dernier.cree_le if dernier else None,
        expire_le=dernier.expire_le if dernier else None,
        ouvert_le=dernier.ouvert_le if dernier else None,
        revocable=etat == "vivant",
        chemin=f"/depot/{jeton}" if jeton else None,
        nb_pieces_recues=nb_recues,
        derniere_piece_le=derniere_le,
        pieces_manquantes=[
            PieceManquanteCgp(type=piece.id, libelle=piece.libelle)
            for piece in relances_pieces.attendues_manquantes(session, personne.id)
        ],
    )


@router.get(
    "/personnes/{personne_id}/pieces-demandees", response_model=PiecesDemandees
)
def pieces_demandees(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> PiecesDemandees:
    """Le choix du CGP pour cette personne (migration 0147), et le
    référentiel entier pour la case à cocher.

    `personnalise` faux : rien n'a encore été posé pour cette personne, et
    `pieces` porte le calcul historique par étape : une suggestion de départ, pas
    encore le choix du CGP. Cocher puis enregistrer (PUT) le fige."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    if personne.pieces_demandees is not None:
        choix = [p for p in personne.pieces_demandees if p in PIECES_PAR_ID]
    else:
        # Le défaut par étape ajusté à la situation (société, statut
        # professionnel), le même que le portail et les relances.
        choix = [p.id for p in relances_pieces.pieces_attendues_de(session, personne.id)]
    return PiecesDemandees(
        personnalise=personne.pieces_demandees is not None,
        pieces=choix,
        referentiel=[
            PieceDuReferentiel(type=p.id, libelle=p.libelle, requis=p.requis)
            for p in PIECES
        ],
    )


@router.put(
    "/personnes/{personne_id}/pieces-demandees", response_model=PiecesDemandees
)
def definir_pieces_demandees(
    personne_id: uuid.UUID,
    corps: PiecesDemandeesEcriture,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> PiecesDemandees:
    """Fige le choix du CGP (migration 0147) : remplace, pour cette
    personne, le calcul par étape dans `relances_pieces.attendues_manquantes`
    - portail, relances et bloc de la fiche le lisent au prochain
    chargement, sans nouveau lien à renvoyer. Une liste vide reste un choix posé
    (`PiecesDemandees.personnalise`) : ne rien redemander à ce client-là,
    délibérément, n'est pas la même chose qu'un dossier jamais ouvert sur cet
    écran."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    # Ids inconnus refusés plutôt qu'enregistrés en silence : un id qui ne
    # se lit jamais nulle part est une faute de saisie du front, pas un
    # choix.
    inconnus = [p for p in corps.pieces if p not in PIECES_PAR_ID]
    if inconnus:
        raise ErreurApi(
            "piece_inconnue",
            f"Pièce(s) inconnue(s) du référentiel : {', '.join(inconnus)}.",
            422,
            {"pieces": inconnus},
        )
    # Dédupliqué, ordre du référentiel : deux CGP qui cochent la même case
    # à quelques secondes d'écart ne doivent pas écrire un doublon, et
    # l'affichage suit toujours le même ordre.
    personne.pieces_demandees = [p.id for p in PIECES if p.id in set(corps.pieces)]
    session.commit()
    return pieces_demandees(personne_id, session, utilisateur)


@router.delete("/personnes/{personne_id}/lien-depot", status_code=204)
def revoquer_lien(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    """Coupe l'accès : le lien du client ne s'ouvre plus, message unique du
    portail. Idempotent : rien à révoquer rend aussi 204."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    lien_depot.revoquer_liens(session, personne.id)
    # Les relances en attente portent un lien qui ne s'ouvre plus (même doctrine
    # pour la relance proposée envoyée à la main).
    relances_pieces.annuler_relances(session, personne.id)
    relance_proposee.annuler_relances_manuelles(session, personne.id)
    session.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Retypage d'une pièce par le CGP, et reflets d'une pièce acceptée dans le bilan.
# ---------------------------------------------------------------------------


def _piece_du_perimetre(
    session: SessionSql, utilisateur: Utilisateur, piece_id: uuid.UUID
) -> PieceDossier:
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


@router.patch("/pieces/{piece_id}/type", status_code=204)
def retyper_piece(
    piece_id: uuid.UUID,
    corps: CorpsTypePiece,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Response:
    """Le CGP nomme (ou renomme) une pièce déposée.

    Le sélecteur du portail est facultatif et vaut « Sans précision » par défaut :
    une pièce peut arriver sans type fin, donc en `autre`, et doit pouvoir se
    rattraper.

    Ne touche qu'au type : le fichier, son stockage et son horodatage de
    dépôt ne bougent pas.
    """
    piece = _piece_du_perimetre(session, utilisateur, piece_id)
    if corps.type_piece not in PIECES_PAR_ID:
        raise ErreurApi(
            "type_piece_inconnu",
            "Type de pièce inconnu.",
            422,
            {"type_piece": "valeur absente du référentiel des pièces"},
        )
    piece.type_piece = corps.type_piece
    # `type` porte l'enum CGP historique à 5 valeurs : il suit le type fin quand
    # celui-ci y existe, sinon la pièce reste `autre`. Même règle qu'au dépôt, une
    # seule doctrine pour les deux chemins.
    piece.type = (
        corps.type_piece if corps.type_piece in _TYPES_CGP_COMMUNS else "autre"
    )
    session.commit()
    # 204 et non la pièce sérialisée : son sérialisateur complet (libellé
    # métier, verdicts, téléverseur) vit avec la liste des pièces. Le front
    # réinvalide la liste, une seule définition de la pièce servie.
    return Response(status_code=204)


def _element_proposition(
    proposition: PropositionExtraction, nom_fichier: str
) -> dict:
    return {
        "id": proposition.id,
        "piece_id": proposition.piece_id,
        "nom_fichier": nom_fichier,
        # Une proposition d'avis posée sur `nbParts` se lit sur la clé
        # saisie (`nbPartsSaisi`), sous son champ (`champ_vise`).
        "champ": champ_vise(proposition.champ),
        "champ_cible": proposition.champ_cible,
        "valeur": proposition.valeur,
        "statut": proposition.statut,
        "cree_le": proposition.cree_le,
        "traite_le": proposition.traite_le,
    }


def _valeurs_en_place(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    type_piece: str,
) -> Callable[[str], str]:
    """Lit la valeur COURANTE d'un champ cible, LÀ OÙ L'ACCEPTATION
    l'écrira : le bilan patrimonial ou les colonnes de `personne`, selon la
    même règle qu'à l'acceptation (`mistral_ocr.vise_le_bilan`). Sert à ne
    pas proposer ce qui est déjà en place ; lue du mauvais côté, la garde ne
    verrait rien et reproposerait ce que l'écran affiche déjà.

    Bilan RÉSOLU (celui du foyer) et pas la ligne propre : sur un foyer, ce qui est
    « déjà en place » est ce que le conseiller a sous les yeux. Lu une seule
    fois, et seulement si un champ le demande : une pièce d'identité ne vise
    le bilan que par ses autres prénoms, qui manquent le plus souvent."""
    donnees: dict | None = None

    def en_place(champ: str) -> str:
        nonlocal donnees
        if not mistral_ocr.vise_le_bilan(type_piece, champ):
            return str(getattr(personne, champ, None) or "")
        if donnees is None:
            donnees = bilan_foyer.lire_bilan(session, utilisateur, personne)
        return _en_texte_bilan(lire_champ(donnees, champ))

    return en_place


# L'ADRESSE DU DOMICILE, EN UNE PROPOSITION : l'adresse lue doit pouvoir se
# valider pour remplacer l'existante. Une pièce qui porte l'adresse du client
# fait UNE proposition `adresse`, dont `valeur_json` garde les morceaux lus
# ({adresse, codePostal, ville}, clés du bilan) : la valider REMPLACE
# l'adresse du domicile, celle du foyer (clés communes du bilan).
# Les noms des morceaux, par type de pièce, tels que l'extraction les rend.
_MORCEAUX_ADRESSE: dict[str, dict[str, str]] = {
    "justificatif_domicile": {
        "adresse": "adresse", "code_postal": "codePostal", "ville": "ville",
    },
    "avis_imposition": {
        "adresse": "adresse", "codePostal": "codePostal", "ville": "ville",
    },
}
# Clé du bilan -> colonne de `personne` (la colonne suit l'écran).
_COLONNES_ADRESSE = {"adresse": "adresse", "codePostal": "code_postal", "ville": "ville"}


def _adresse_lue(type_analyse: str, champs: dict[str, str]) -> dict[str, str]:
    """Retire de `champs` les morceaux d'adresse et les rend aux clés du
    bilan, vides et invraisemblables écartés. Vide : rien d'écrivable."""
    morceaux = _MORCEAUX_ADRESSE.get(type_analyse, {})
    lue = {cle: (champs.pop(nom, None) or "").strip() for nom, cle in morceaux.items()}
    return {
        cle: valeur
        for cle, valeur in lue.items()
        if valeur and not lecture_invraisemblable(_COLONNES_ADRESSE[cle], valeur)
    }


def _adresse_en_ligne(adresse: dict[str, str]) -> str:
    """« 99 rue X, 75018 Paris » : ce que le conseiller lit et valide."""
    commune = " ".join(
        v for v in (adresse.get("codePostal"), adresse.get("ville")) if v
    )
    return ", ".join(v for v in (adresse.get("adresse"), commune) if v)


def _adresse_en_place(donnees: dict, personne: Personne) -> dict[str, str]:
    """L'adresse du domicile telle que l'écran la montre : le bilan, et la
    colonne de `personne` tant que le bilan n'a jamais porté la clé (même
    règle que le pré-remplissage du front, `jamaisEnregistree`)."""
    return {
        cle: str(
            donnees.get(cle) if donnees.get(cle) is not None
            else getattr(personne, colonne, None) or ""
        )
        for cle, colonne in _COLONNES_ADRESSE.items()
    }


def _meme_adresse(en_place: dict[str, str], lue: dict[str, str]) -> bool:
    """Chaque morceau lu dit-il ce que la fiche porte déjà ?"""
    return all(
        en_place.get(cle, "") == valeur
        or ecrits_equivalents(_COLONNES_ADRESSE[cle], en_place.get(cle, ""), valeur)
        for cle, valeur in lue.items()
    )


def _ecrire_adresse(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
    adresse: dict[str, str],
) -> None:
    """La validation : les morceaux lus REMPLACENT ceux du domicile (bilan
    du foyer, puis colonnes de chaque membre : le domicile est partagé, et
    le contrôle d'adresse des pièces lit les colonnes). Un morceau
    non lu ne vide rien. Une lecture hors des règles d'une saisie : 409
    `valeur_invalide`, rien n'est écrit."""
    valeurs = {
        cle: _valeur_de_colonne(_COLONNES_ADRESSE[cle], valeur)
        for cle, valeur in adresse.items()
        if cle in _COLONNES_ADRESSE
    }
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        ecriture.donnees.update(valeurs)
    membres = (
        session.execute(
            sa.select(Personne).where(Personne.foyer_id == personne.foyer_id)
        ).scalars().all()
        if personne.foyer_id is not None
        else [personne]
    )
    for membre in membres:
        for cle, valeur in valeurs.items():
            setattr(membre, _COLONNES_ADRESSE[cle], valeur)


def _en_texte_bilan(valeur) -> str:
    """Forme texte d'une valeur du bilan, dans le même alphabet que les
    propositions (les booléens du JSONB en « true »/« false »)."""
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        return "true" if valeur else "false"
    return str(valeur)


def _ecrire_dans_le_bilan(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    champ: str,
    valeur: str,
) -> None:
    """Écrit un champ accepté dans le bilan patrimonial (JSONB FicheData),
    par le chemin et le typage de l'analyse des rendez-vous : deux
    écritures divergentes sur le même JSONB seraient deux bilans.

    Chemin d'écriture unique du bilan : sur un foyer, un champ commun part
    sur la ligne de référence. Écrit sur la ligne de la personne, il
    n'apparaissait sur aucun des deux écrans et faisait un second bilan."""
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        cible_societe = CHAMPS_SOCIETE.get(champ)
        if cible_societe is not None:
            # Un champ de société accepté rejoint la LISTE des sociétés et jamais
            # la clé plate que l'écran ne lit plus. Ce chemin ne sert plus
            # que les propositions posées AVANT le passage à la liste :
            # depuis, le Kbis propose la société entière en une ligne.
            appliquer_societe(ecriture.donnees, {cible_societe: valeur})
        else:
            ecrire_champ(ecriture.donnees, champ, valeur_typee(champ, valeur))
    _refleter_sur_la_colonne(personne, champ, valeur)


# L'INVERSE de `_REFLETS_BILAN` : une clé du BILAN acceptée redescend sur la
# COLONNE de `personne` quand les deux portent le même fait. Une seule entrée, et c'est de la conformité (voir
# `_refleter_sur_la_colonne`).
_REFLETS_COLONNE: dict[str, str] = {"personne1.dateNaissance": "date_naissance"}


def _refleter_sur_la_colonne(personne: Personne, champ: str, valeur: str) -> None:
    """La date de naissance acceptée dans le bilan s'écrit AUSSI sur la
    colonne, parce que c'est elle que le criblage LCB-FT lit.

    Sur une proposition lue dans un avis d'imposition,
    `personne1.dateNaissance` passait à « 12/04/1978 » (et
    l'écran d'état civil l'affichait) pendant que `personne.date_naissance`
    restait au 1958-01-22. Or c'est la COLONNE que le criblage des gels et
    sanctions compare aux registres (`services/criblage.py`) : l'écran
    montrait une date, le criblage en lisait une autre. Le miroir inverse
    (`routers/fiche_patrimoniale`) ne rattrape pas : il ne pose que
    sur une colonne VIDE, celle-ci ne l'était pas, et l'écart tenait donc
    indéfiniment. `_REFLETS_BILAN` ne le voyait pas non plus : il est indexé
    sur les noms de COLONNES, et cette proposition-là nomme une clé du
    bilan.

    ELLE ÉCRASE, exactement comme l'identité de `_REFLETS_BILAN` et pour le
    même motif écrit là-bas : le clic d'acceptation est un arbitrage
    EXPLICITE du conseiller, du même rang qu'une saisie sur la fiche. La
    règle « le miroir pose, il n'écrase jamais » gouverne l'autosave du
    bilan - un écran rouvert et réenvoyé, qui ne décide rien - et elle n'est
    pas touchée ici.

    `personne2.dateNaissance` n'entre PAS dans la table : c'est la date du
    conjoint, la colonne de cette personne-ci ne la porte pas.

    Une valeur qu'on ne sait pas relire (ou future : une naissance à venir
    est une faute de saisie, même lecture que la fiche) ne touche à rien. Le
    bilan garde ce qu'il affiche, la colonne son ancienne valeur, et le
    conseiller corrige la fiche à la main.
    """
    colonne = _REFLETS_COLONNE.get(champ)
    if colonne is None:
        return
    lue = _date_de_naissance(valeur)
    if lue is not None:
        setattr(personne, colonne, lue)


def _date_de_naissance(valeur: str) -> date | None:
    """« 12/04/1978 » ou « 1978-04-12 » en date, None si illisible ou
    future. Les deux formes : le bilan saisit à la française (placeholder du
    champ), une proposition posée par un autre canal peut porter l'ISO.

    LA BORNE DU FUTUR EST LE JOUR DE PARIS, et non le jour UTC : entre
    minuit et 2 h heure de Paris, une naissance du jour même passerait pour
    future et la colonne ne bougerait pas, alors que la fiche patrimoniale
    l'accepte. Même règle, même jour, un seul
    critère : `services/date_naissance`."""
    return date_naissance_retenue(valeur)


def analyser_au_depot(
    session: SessionSql,
    piece: PieceDossier,
    contenu: bytes,
    utilisateur: Utilisateur | None = None,
) -> bool:
    """Analyse automatique d'une pièce au dépôt.

    Publique : le dépôt du CONSEILLER
    (`routers/fiche_personne.televerser_piece`) l'appelle aussi. Il passe son
    `utilisateur`, le portail n'en a pas.

    **Le chemin déterministe SEUL, jamais le réseau.** Le client attend la
    réponse de son dépôt : une passe OCR (plusieurs dizaines de secondes
    avec les retries) le ferait patienter devant une page qui ne dit rien,
    et partirait vers un fournisseur pendant qu'il attend. La règle locale,
    elle, coûte quelques centaines de millisecondes et ne sort pas du
    serveur. Ce que la règle ne conclut pas reste au bouton Analyser du
    conseiller, qui, lui, a le droit d'attendre.

    **Ne fait jamais échouer le dépôt.** La pièce reçue est le seul
    résultat qui compte pour le client ; une extraction ratée est un
    silence, pas une erreur. L'appelant a déjà commité la pièce.

    La gate ne bouge pas : ce qui est extrait devient une PROPOSITION, le
    conseiller tranche. Le bilan ne se remplit pas seul.
    """
    type_analyse = piece.type_piece or piece.type
    champs = mistral_ocr.analyser_sans_reseau(contenu, piece.mime, type_analyse)
    if not champs:
        return False
    # Sans conseiller (portail), aucun périmètre à appliquer à la
    # résolution du foyer ; avec (fiche du conseiller), c'est le sien.
    _poser_propositions(
        session, utilisateur, piece.id, piece.personne_id, type_analyse, champs,
        _champs_surs(contenu, piece.mime, type_analyse),
    )
    return True


def _champs_surs(contenu: bytes, mime: str, type_analyse: str) -> frozenset[str]:
    """Les champs que la BANDE a rendus, seuls candidats à l'écriture
    d'office. Vide pour tout type qui n'est pas une pièce
    d'identité : rien d'autre ne porte de clés de contrôle."""
    if type_analyse != "piece_identite":
        return frozenset()
    return frozenset(mistral_ocr.champs_de_la_bande(contenu, mime))


def analyser_en_fond(piece_id: uuid.UUID, contenu: bytes) -> None:
    """Analyse OCR d'une pièce APRÈS la réponse au client.

    Pourquoi après : l'OCR prend plusieurs dizaines de secondes avec les
    reprises. Le faire pendant la requête laisserait le client devant une
    page qui ne dit rien, sur un mobile qui peut couper. Il a déjà sa
    réponse, sa pièce est enregistrée ; l'extraction est un bonus qui
    arrive dans la minute, avant que le conseiller n'ouvre la fiche.

    Sa PROPRE session : celle de la requête est refermée quand la réponse
    part. Elle se referme ici quoi qu'il arrive.

    Ne lève jamais : une extraction ratée est un silence (même règle qu'au
    dépôt), et personne n'attend le résultat pour agir.
    """
    with Session() as session:
        try:
            piece = session.get(PieceDossier, piece_id)
            if piece is None:
                return
            type_analyse = piece.type_piece or piece.type
            if type_analyse not in mistral_ocr.SCHEMAS_PAR_TYPE:
                return
            champs = mistral_ocr.analyser_piece(contenu, piece.mime, type_analyse)
            if not champs:
                return
            # Tâche de fond, sans requête ni conseiller : même régime que
            # le dépôt public, le foyer entier fait foi.
            _poser_propositions(
                session, None, piece.id, piece.personne_id, type_analyse, champs,
                _champs_surs(contenu, piece.mime, type_analyse),
            )
            session.commit()
        except Exception:
            # Silence pour le client et le conseiller, pas pour le journal :
            # un OCR cassé ne doit pas passer sans trace.
            logger.exception("OCR de fond : analyse de la pièce %s abandonnée", piece_id)
            session.rollback()


# Les clés qui disent « c'est la même ligne », par tableau du bilan. Repli
# (crédits) : le type et le capital restant dû.
_CLES_RAPPROCHEMENT: dict[str, tuple[str, ...]] = {
    "placementsFinanciers": ("etablissement", "encours"),
    "societes": ("nom",),
}


def _ligne_deja_presente(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    champ: str,
    ligne: dict,
) -> bool:
    """La ligne est-elle déjà au bilan, ou déjà proposée ?

    Le même relevé redéposé (ou réanalysé après un OCR) ne doit pas faire
    une deuxième ligne. Rapprochement sur l'établissement ET l'encours :
    un numéro de contrat n'est pas toujours lu, ces deux-là le sont
    toujours quand la règle conclut.

    Une SOCIÉTÉ se rapproche sur son NOM seul : c'est ce qu'un
    Kbis identifie, et deux Kbis de la même entreprise ne font pas deux
    lignes. Mais une ligne de société qui APPORTE une valeur que la
    jumelle n'a pas n'est PAS un doublon : la
    liasse déposée après le Kbis porte les mêmes nom et forme, plus le
    revenu du dirigeant et les exercices - la jeter neutralisait tout ce
    qu'elle apporte. Son acceptation COMPLÈTE la ligne, elle n'en crée
    pas une seconde (`fusionner_ligne_societe`).

    Le rapprochement se fait sur le bilan RÉSOLU du foyer : les tableaux du
    patrimoine sont des clés communes, le relevé déjà saisi par le conjoint
    est le même contrat.
    """
    cles = _CLES_RAPPROCHEMENT.get(champ, ("type", "capitalRestant"))
    signature = tuple(ligne.get(cle) for cle in cles)
    if any(v in (None, "") for v in signature):
        return False

    donnees = bilan_foyer.lire_bilan(session, utilisateur, personne)
    for existante in donnees.get(champ) or []:
        if isinstance(existante, dict) and tuple(
            existante.get(cle) for cle in cles
        ) == signature:
            if champ == "societes" and ligne_societe_apporte(existante, ligne):
                continue
            return True

    en_attente = session.execute(
        sa.select(PropositionExtraction).where(
            PropositionExtraction.personne_id == personne.id,
            PropositionExtraction.champ == champ,
            PropositionExtraction.statut == "proposee",
        )
    ).scalars()
    return any(
        p.valeur_json
        and tuple(p.valeur_json.get(cle) for cle in cles) == signature
        and not (
            champ == "societes"
            and ligne_societe_apporte(p.valeur_json, ligne)
        )
        for p in en_attente
    )


def _refusees_sur_la_piece(
    session: SessionSql, piece_id: uuid.UUID
) -> set[tuple[str, str]]:
    """Ce que le conseiller a REFUSÉ sur cette pièce : la relecture ne le
    repropose pas (« Refuser » écarte, la valeur ne revient pas).
    Bornée à la pièce, comme la demande : sur un avis de l'année suivante,
    une TMI de 30 % refusée une fois doit pouvoir se reproposer."""
    return {
        (champ_vise(ligne.champ), ligne.valeur)
        for ligne in session.execute(
            sa.select(
                PropositionExtraction.champ, PropositionExtraction.valeur
            ).where(
                PropositionExtraction.piece_id == piece_id,
                PropositionExtraction.statut == "refusee",
            )
        )
    }


def _poser_lignes(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    piece_id: uuid.UUID,
    personne: Personne,
    lignes: list[tuple[str, str, dict]],
) -> None:
    """Propose des LIGNES de tableau, doublons écartés.

    `lignes` : (champ visé, résumé lisible, ligne). Le résumé est ce que le
    conseiller lit dans le bandeau ; la ligne est ce qui sera ajouté. Une
    ligne refusée sur cette pièce ne se repropose pas à la relecture.
    """
    refusees = _refusees_sur_la_piece(session, piece_id)
    for champ, resume, ligne in lignes:
        if (champ, resume) in refusees or _ligne_deja_presente(
            session, utilisateur, personne, champ, ligne
        ):
            continue
        session.add(
            PropositionExtraction(
                piece_id=piece_id,
                personne_id=personne.id,
                champ=champ,
                champ_cible=True,
                valeur=resume,
                valeur_json=ligne,
            )
        )
    session.flush()


def _poser_propositions(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    piece_id: uuid.UUID,
    personne_id: uuid.UUID,
    type_analyse: str,
    champs: dict[str, str],
    champs_surs: frozenset[str] = frozenset(),
) -> None:
    """Les champs extraits deviennent des propositions à trancher.

    Partagée entre `analyser_piece` et l'analyse automatique au dépôt : une
    seule définition de ce
    qu'est une proposition, et de ce qu'une nouvelle passe remplace.

    `champs_surs` : les champs dont la valeur vient d'une lecture VÉRIFIÉE
    ce jour-là (la bande d'une pièce d'identité, `champs_de_la_bande`), et
    non du modèle. Seuls ceux-là peuvent s'écrire d'office - le
    nom du champ ne suffit pas à le dire, il se remplit par les deux
    chemins.

    Ne commite pas : l'appelant décide de la transaction.
    """
    personne = session.get(Personne, personne_id)
    # Le patrimoine professionnel est une LISTE de sociétés : les
    # champs de société que le Kbis a lus font UNE ligne à proposer, jamais
    # deux champs plats que l'écran ne lit plus. Un seul clic pose la
    # société entière, et `_ligne_deja_presente` écarte le Kbis redéposé.
    societe = {
        cible: champs.pop(champ)
        for champ, cible in CHAMPS_SOCIETE.items()
        if champs.get(champ, "").strip()
    }
    if societe:
        ligne = ligne_societe(societe)
        resume = " - ".join(v for v in (ligne["nom"], ligne["forme"]) if v)
        _poser_lignes(
            session, utilisateur, piece_id, personne, [("societes", resume, ligne)]
        )
    # LA VRAISEMBLANCE AVANT LA PROPOSITION : un libellé du gabarit lu pour un nom, des chiffres dans
    # une ville, un code postal d'aucun département ne se proposent pas.
    # Écartés AVANT le remplacement ci-dessous : une lecture invraisemblable
    # n'efface pas la proposition qu'une lecture plus sûre avait posée.
    champs = {
        champ: valeur
        for champ, valeur in champs.items()
        if not lecture_invraisemblable(champ, valeur)
    }
    # L'adresse en UNE proposition : ses morceaux quittent
    # `champs`, la ligne lisible y rentre sous `adresse`. Le delete
    # ci-dessous retire aussi les morceaux posés avant, à l'ancienne.
    remplaces = list(champs)
    adresse = _adresse_lue(type_analyse, champs)
    if adresse:
        champs["adresse"] = _adresse_en_ligne(adresse)
        remplaces = [*champs, *_MORCEAUX_ADRESSE[type_analyse]]
    session.execute(
        sa.delete(PropositionExtraction).where(
            PropositionExtraction.piece_id == piece_id,
            PropositionExtraction.statut == "proposee",
            # Seuls les champs que CETTE passe repropose sont remplacés.
            # Une extraction plus pauvre n'efface plus ce
            # qu'une lecture plus sûre avait posé : la lecture
            # déterministe du dépôt (MRZ) lit une date
            # d'expiration que l'OCR d'une photo floue peut très bien ne
            # pas retrouver. Ce qu'elle ne repropose pas, elle ne le
            # contredit pas.
            # Une proposition ancienne sur `nbParts` est remplacée
            # par celle sur `nbPartsSaisi`.
            PropositionExtraction.champ.in_(avec_anciens_noms(remplaces)),
        )
    )
    # Ce qui attend DÉJÀ un arbitrage, à la même valeur. Huit
    # pièces d'un même dossier portent la même adresse : l'avis, la facture,
    # la quittance et le relevé la proposaient chacun, et le conseiller
    # lirait trente propositions pour quinze faits. Une valeur identique
    # déjà en attente n'ajoute rien à trancher ; une valeur DIFFÉRENTE
    # reste proposée, c'est précisément l'écart qu'il doit voir.
    #
    # Après le delete ci-dessus : une re-analyse de la même pièce doit
    # pouvoir reposer ce qu'elle vient de retirer.
    #
    # Les seules ÉCRIVABLES : une information n'est plus
    # servie, donc plus jamais tranchée ; dédoublonnée, elle manquerait à la
    # pièce suivante (l'année d'un second avis, que `_avis_plus_recent_deja_lu`
    # lit encore si le premier est retiré du dossier).
    session.flush()
    deja_en_attente = {
        (champ_vise(ligne.champ), ligne.valeur)
        for ligne in session.execute(
            sa.select(
                PropositionExtraction.champ, PropositionExtraction.valeur
            ).where(
                PropositionExtraction.personne_id == personne_id,
                PropositionExtraction.statut == "proposee",
                PropositionExtraction.champ_cible.is_(True),
            )
        )
    }
    deja_refusees = _refusees_sur_la_piece(session, piece_id)

    cibles = mistral_ocr.CIBLES_PAR_TYPE.get(type_analyse, frozenset())
    # UN AVIS PLUS ANCIEN NE REMPLACE PAS LE BILAN D'UN PLUS RÉCENT
    # (un avis sur les revenus 2022 étiqueté 2023, par exemple). Ses chiffres se lisent,
    # en information : l'acceptation n'écrit rien au bilan.
    if type_analyse == "avis_imposition" and _avis_plus_recent_deja_lu(
        session, personne_id, piece_id, champs.get("annee_revenus")
    ):
        cibles = frozenset()
    en_place = _valeurs_en_place(session, utilisateur, personne, type_analyse)
    for champ, valeur in champs.items():
        if (champ, valeur) in deja_en_attente or (champ, valeur) in deja_refusees:
            continue
        if champ == "adresse" and adresse:
            # Un avis déclassé (`cibles` vide) garde son adresse en
            # information : elle ne s'écrit pas, elle ne se montre pas.
            if cibles and _meme_adresse(
                _adresse_en_place(
                    bilan_foyer.lire_bilan(session, utilisateur, personne), personne
                ),
                adresse,
            ):
                continue
            session.add(
                PropositionExtraction(
                    piece_id=piece_id,
                    personne_id=personne_id,
                    champ=champ,
                    champ_cible=bool(cibles),
                    valeur=valeur,
                    valeur_json=adresse if cibles else None,
                )
            )
            continue
        cible = champ in cibles
        # Une valeur déjà sur la fiche n'a rien à proposer : du bruit en
        # moins pour le CGP. La même valeur écrite autrement ne se propose
        # pas non plus (`texte/fausses_contradictions`) : « PARIS » sur une
        # fiche « Paris », un
        # montant à moins d'un euro, la même voie abrégée.
        if cible and (
            en_place(champ) == valeur
            or ecrits_equivalents(champ, en_place(champ), valeur)
        ):
            continue
        proposition = PropositionExtraction(
            piece_id=piece_id,
            personne_id=personne_id,
            champ=champ,
            champ_cible=cible,
            valeur=valeur,
        )
        if cible and champ in champs_surs and _ecrire_sans_attendre(
            session, utilisateur, personne, type_analyse, champ, valeur, en_place
        ):
            # Posée DÉJÀ ACCEPTÉE, et par personne : la fiche porte la
            # valeur, l'histoire de la pièce dit d'où elle vient et qu'aucun
            # conseiller ne l'a tranchée. Sans cette ligne, un numéro de
            # pièce apparaîtrait sur la fiche sans que rien ne dise pourquoi.
            proposition.statut = "acceptee"
            proposition.traite_le = datetime.now(timezone.utc)
        session.add(proposition)
    session.flush()


def _avis_plus_recent_deja_lu(
    session: SessionSql,
    personne_id: uuid.UUID,
    piece_id: uuid.UUID,
    annee: str | None,
) -> bool:
    """Une AUTRE pièce de la personne porte-t-elle une année des revenus plus
    récente, acceptée ou en attente ? Une année refusée par le conseiller, ou
    lue sur une pièce retirée du dossier, ne compte pas ; un avis sans année
    lue n'est jamais déclassé."""
    try:
        annee_lue = int(str(annee).strip())
    except (TypeError, ValueError):
        return False
    autres = session.execute(
        sa.select(PropositionExtraction.valeur)
        .join(PieceDossier, PieceDossier.id == PropositionExtraction.piece_id)
        .where(
            PieceDossier.supprime_le.is_(None),
            PropositionExtraction.personne_id == personne_id,
            PropositionExtraction.piece_id != piece_id,
            PropositionExtraction.champ == "annee_revenus",
            PropositionExtraction.statut.in_(("proposee", "acceptee")),
        )
    ).scalars()
    return any(
        str(valeur).strip().isdigit() and int(str(valeur).strip()) > annee_lue
        for valeur in autres
    )


def _ecrire_sans_attendre(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    type_analyse: str,
    champ: str,
    valeur: str,
    en_place: Callable[[str], str],
) -> bool:
    """Écrit tout de suite ce que la BANDE a vérifié, si la case est VIDE.

    Amendement de la gate : le type et le numéro de la pièce d'identité
    doivent remplir l'état civil sans clic. La gate
    reste la règle - elle existe parce qu'un modèle invente - mais elle
    protégeait aussi les trois champs de la bande de lecture automatique,
    qui ne sont PAS des lectures d'IA : leurs clés de contrôle sont
    vérifiées, une clé fausse ne rend rien plutôt qu'une valeur approchée
    (`lecture_pieces/mrz.py`). Faire cliquer sur une valeur que le
    conseiller ne peut que confirmer était un clic pour rien.

    **Deux bornes, et elles portent tout le risque du geste** :

    - la case doit être VIDE. Une saisie manuelle ne s'écrase jamais sans
      qu'on le dise : sur une case remplie, la valeur redevient une
      proposition, et l'écart se voit ;
    - seuls `CHAMPS_VERIFIES_PAR_LA_BANDE` y ont droit, **et seulement quand
      la bande les a effectivement rendus ce jour-là** (`champs_surs`, posé
      par l'appelant depuis `champs_de_la_bande`). Ces trois champs se
      remplissent par deux chemins, et le second est le modèle : sur une
      pièce dont la bande ne décode pas, c'est sa lecture à lui qui
      s'écrirait sans clic. Le lieu de naissance,
      que la bande ne porte pas, garde sa gate entière par construction.

    Rend False dès qu'une borne manque : l'appelant repasse en proposition.
    """
    if champ not in mistral_ocr.CHAMPS_VERIFIES_PAR_LA_BANDE:
        return False
    if en_place(champ) != "":
        return False
    if mistral_ocr.vise_le_bilan(type_analyse, champ):
        _ecrire_dans_le_bilan(session, utilisateur, personne, champ, valeur)
    else:
        setattr(personne, champ, valeur)
    return True


def _propositions_en_attente(
    session: SessionSql, piece_id: uuid.UUID, nom_fichier: str
) -> dict:
    """L'état des propositions de la pièce APRÈS une passe : les neuves et
    celles que la passe n'a pas contredites (cf. le delete de
    `_poser_propositions`)."""
    en_attente = session.execute(
        sa.select(PropositionExtraction)
        .where(
            PropositionExtraction.piece_id == piece_id,
            PropositionExtraction.statut == "proposee",
        )
        .order_by(
            PropositionExtraction.cree_le.desc(), PropositionExtraction.id.desc()
        )
    ).scalars()
    return {
        "elements": [_element_proposition(p, nom_fichier) for p in en_attente]
    }


def _ajouter_ligne_au_bilan(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    champ: str,
    ligne: dict,
) -> None:
    """Ajoute une ligne à un tableau de `FicheData`.

    AJOUTE, jamais ne remplace : un relevé décrit un contrat de plus, pas
    la totalité du patrimoine du client. Deux relevés acceptés font deux
    lignes ; c'est au conseiller de fusionner s'il a déposé deux fois le
    même contrat, et la garde de doublon posée à la proposition
    (`_ligne_deja_presente`) lui évite le cas courant.

    Chemin d'écriture unique du bilan : les tableaux du patrimoine sont des
    clés communes, la ligne rejoint donc le bilan du foyer, celui que les
    deux écrans servent.

    Exception SOCIÉTÉ : une société nommée
    retrouve sa ligne et la COMPLÈTE, cases vides seulement - la liasse
    acceptée après le Kbis enrichit la ligne du Kbis au lieu de faire une
    deuxième entreprise.
    """
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        if champ == "societes":
            fusionner_ligne_societe(ecriture.donnees, ligne)
            return
        existantes = ecriture.donnees.get(champ)
        if not isinstance(existantes, list):
            existantes = []
        ecriture.donnees[champ] = [*existantes, ligne]


@router.post("/pieces/{piece_id}/analyser", response_model=ListePropositions)
def analyser_piece(
    piece_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """OCR + extraction d'une pièce, à la demande. Les champs
    extraits deviennent des propositions `proposee` : rien ne s'écrit sur
    la personne sans acceptation (la gate). Une re-analyse
    remplace les propositions non traitées de la pièce ; les traitées sont
    l'histoire, elles restent."""
    piece = _piece_du_perimetre(session, utilisateur, piece_id)
    type_analyse = piece.type_piece or piece.type
    analysable = (
        type_analyse in mistral_ocr.SCHEMAS_PAR_TYPE
        or type_analyse in mistral_ocr.TYPES_VERS_UNE_LIGNE
    )
    if not analysable:
        # Deux refus, deux gestes, jamais les IDS TECHNIQUES du référentiel
        # (« releve_scpi, taxe_fonciere... ») sans dire quoi faire.
        # Une pièce SANS type ne s'analyse pas parce qu'on ne sait pas quoi
        # y lire : le geste est de la nommer, le sélecteur est à côté du
        # bouton. Une pièce d'un type que rien ne couvre encore se dit par
        # son LIBELLÉ, le seul mot que l'écran connaisse.
        if piece.type_piece is None:
            message = (
                "Cette pièce n'a pas de type : choisissez-le dans le "
                "sélecteur juste à côté, l'analyse saura alors quoi lire."
            )
        else:
            libelle = libelle_affiche(
                piece.type_piece, piece.type, piece.nom_fichier
            )
            message = (
                f"« {libelle} » ne s'analyse pas encore : rien n'est prévu "
                "pour lire ce type de document."
            )
        raise ErreurApi(
            "type_non_analysable",
            message,
            409,
            {"type": type_analyse},
        )
    # La garde de configuration ne vaut QUE pour les types qui ont besoin du
    # réseau. Un avis d'imposition natif d'impots.gouv.fr se lit par la
    # règle déterministe, en local, sans qu'un octet sorte du serveur : le
    # refuser faute de clé Mistral, c'était éteindre le seul chemin qui n'a
    # jamais eu besoin d'elle, et le seul qui alimente le bilan.
    # La cascade rebascule d'elle-même vers l'OCR si la règle ne conclut pas
    # (avis scanné, photo) : ce cas-là, lui, exige toujours la clé, et le
    # préalable RGPD qui va avec (contrat du fournisseur : DPA, ZDR).
    lu_par_une_regle = (
        type_analyse in mistral_ocr.TYPES_LUS_PAR_LA_REGLE
        or type_analyse in mistral_ocr.TYPES_VERS_UNE_LIGNE
    )
    if not lu_par_une_regle and not mistral_ocr.configure():
        raise ErreurApi(
            "mistral_non_configure",
            "La lecture automatique des pièces n'est pas activée : "
            "enregistrez la clé Mistral dans Réglages.",
            409,
        )
    # Referme la transaction AVANT les allers-retours réseau (Storage puis
    # OCR, plusieurs dizaines de secondes avec les retries) : même pattern
    # qu'envoyer_emails et l'enrichissement des leads, jamais une
    # transaction (et sa connexion du pool) tenue pendant un appel externe
    # Les valeurs utiles sont capturées d'abord.
    piece_id_lu = piece.id
    personne_id = piece.personne_id
    chemin, mime, nom_fichier = piece.chemin_stockage, piece.mime, piece.nom_fichier
    session.commit()
    contenu = stockage_documents.lire_piece(chemin)
    if contenu is None:
        raise introuvable("Pièce introuvable.")

    # Lecture bornée : ce bouton relit en process une
    # pièce déjà STOCKÉE, sans la garantie qu'elle ait franchi la borne du
    # dépôt (une pièce a pu être déposée avant ce correctif, ou par un
    # autre chemin). Illisible dans la borne -> message clair, aucune
    # lecture en process (ni la règle déterministe, ni la ligne de
    # tableau, ni l'OCR réseau plus bas).
    if mime == "application/pdf" and not lecture_pdf_bornee(contenu):
        raise ErreurApi(
            "piece_trop_lourde_a_analyser",
            "Pièce non vérifiable : trop lourde à analyser.",
            409,
        )

    # La lecture DÉTERMINISTE d'abord : locale, en quelques millisecondes,
    # elle ne dépend ni de la clé Mistral ni de la santé du fournisseur. Elle
    # recalcule les verdicts de la pièce (une pièce déposée avant les
    # contrôles, ou dont la fiche a changé, se relit) et se commite AVANT
    # l'appel réseau, sinon une panne d'OCR (503 plus bas) emporterait des
    # verdicts déjà calculés et justes. L'IA reste ce qu'elle est : elle
    # PROPOSE des champs, elle ne conclut pas sur la conformité.
    piece_relue = session.get(PieceDossier, piece_id_lu)
    verdicts_relus = conformite_pieces.analyser_et_controler(
        session, piece_relue, contenu
    )
    # Le recalcul REMPLACE les verdicts de la pièce : sans ce rappel, le
    # clic « Analyser » sur un document illisible effacerait l'abstention
    # posée au dépôt et la fiche se remettrait à dire « rien à signaler ».
    # `lecture_json` nul est ici le mot même du socle : la lecture n'a rien
    # rendu.
    if piece_relue.lecture_json is None:
        controle_depot.dire_l_abstention(session, piece_relue, verdicts_relus)
    session.commit()

    if type_analyse in mistral_ocr.TYPES_VERS_UNE_LIGNE:
        # Relevé de placement : la lecture rend une LIGNE de
        # tableau, pas des champs. Déterministe seul : pas de clé à
        # vérifier, rien ne sort du serveur.
        lue = mistral_ocr.lire_ligne_de_tableau(contenu, mime, type_analyse)
        if lue is not None:
            _poser_lignes(
                session,
                utilisateur,
                piece_id_lu,
                personne_du_perimetre(session, utilisateur, personne_id),
                [lue],
            )
        session.commit()
        return _propositions_en_attente(session, piece_id_lu, nom_fichier)

    try:
        # Le conseiller attend : une tentative par appel, un budget borné.
        with fabrique.appels_bornes(*fabrique.BUDGET_LECTURE_DE_PIECE):
            champs = mistral_ocr.analyser_piece(contenu, mime, type_analyse)
    except mistral_ocr.OcrNonConfigure as exc:
        # Pas une panne : la règle locale n'a pas conclu et l'OCR n'est pas
        # configuré. Réessayer ne changera rien, le message dit quoi faire.
        raise ErreurApi(
            "ocr_non_configure",
            "Ce document n'a pas de couche texte lisible : son analyse "
            "demande l'OCR, qui n'est pas encore activé. Redéposez le PDF "
            "d'origine (téléchargé depuis le site, pas une photo ni un scan).",
            409,
        ) from exc
    except mistral_ocr.ErreurMistral as exc:
        # Panne du fournisseur, pas un bug de l'API : rejouable tel quel.
        raise ErreurApi(
            "ocr_indisponible",
            "L'analyse est momentanément indisponible. Réessayez.",
            503,
        ) from exc

    _poser_propositions(
        session, utilisateur, piece_id_lu, personne_id, type_analyse, champs,
        _champs_surs(contenu, mime, type_analyse),
    )
    session.commit()
    return _propositions_en_attente(session, piece_id_lu, nom_fichier)


@router.get(
    "/personnes/{personne_id}/propositions-extraction",
    response_model=ListePropositions,
)
def lister_propositions(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Les propositions ÉCRIVABLES de la personne, les plus récentes d'abord
    (le front sépare `proposee` des traitées).

    Voir sans pouvoir écrire n'apporte rien au conseiller : une information sans champ sur la fiche
    (`champ_cible` faux) reste stockée - le déclassement d'un avis lit son
    année - mais ne se sert plus. Une proposition en attente
    porte `valeur_actuelle`, ce que la validation remplacera ; celle qui dit
    désormais ce que la fiche porte n'a plus rien à valider et ne se sert
    pas."""
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    lignes = session.execute(
        sa.select(
            PropositionExtraction,
            PieceDossier.nom_fichier,
            PieceDossier.type_piece,
            PieceDossier.type,
        )
        .join(PieceDossier, PropositionExtraction.piece_id == PieceDossier.id)
        .where(
            PropositionExtraction.personne_id == personne_id,
            PropositionExtraction.champ_cible.is_(True),
        )
        .order_by(
            PropositionExtraction.cree_le.desc(), PropositionExtraction.id.desc()
        )
    ).all()
    donnees: dict | None = None
    elements = []
    for ligne in lignes:
        proposition = ligne.PropositionExtraction
        element = _element_proposition(proposition, ligne.nom_fichier)
        # Une ligne de tableau s'AJOUTE : elle ne remplace rien à montrer.
        if proposition.statut == "proposee" and (
            proposition.valeur_json is None or proposition.champ == "adresse"
        ):
            if donnees is None:
                donnees = bilan_foyer.lire_bilan(session, utilisateur, personne)
            actuelle = _valeur_actuelle(
                donnees, personne, proposition, ligne.type_piece or ligne.type
            )
            if actuelle is None:
                continue
            element["valeur_actuelle"] = actuelle or None
        elements.append(element)
    return {"elements": elements}


def _valeur_actuelle(
    donnees: dict, personne: Personne, proposition: PropositionExtraction,
    type_piece: str,
) -> str | None:
    """Ce que la fiche porte là où la proposition écrira, en texte (vide :
    rien). None : la fiche dit déjà la valeur lue, rien à valider."""
    if proposition.champ == "adresse" and proposition.valeur_json is not None:
        en_place = _adresse_en_place(donnees, personne)
        if _meme_adresse(en_place, proposition.valeur_json):
            return None
        return _adresse_en_ligne(en_place)
    champ = champ_vise(proposition.champ)
    if mistral_ocr.vise_le_bilan(type_piece, champ):
        actuelle = _en_texte_bilan(lire_champ(donnees, champ))
    else:
        actuelle = str(getattr(personne, champ, None) or "")
    if actuelle == proposition.valeur or ecrits_equivalents(
        champ, actuelle, proposition.valeur
    ):
        return None
    return actuelle


def _proposition_a_trancher(
    session: SessionSql, utilisateur: Utilisateur, proposition_id: uuid.UUID
) -> tuple[PropositionExtraction, str, str]:
    """La proposition, le nom du fichier, et le TYPE de la pièce : c'est
    lui qui dit où l'acceptation écrira (`personne` ou le bilan), le nom du
    champ seul ne suffit pas à trancher."""
    requete = restreindre_au_perimetre(
        session,
        sa.select(
            PropositionExtraction,
            PieceDossier.nom_fichier,
            PieceDossier.type_piece,
            PieceDossier.type,
        )
        .join(PieceDossier, PropositionExtraction.piece_id == PieceDossier.id)
        .join(Personne, PropositionExtraction.personne_id == Personne.id)
        .where(PropositionExtraction.id == proposition_id),
        utilisateur,
    )
    ligne = session.execute(requete).one_or_none()
    if ligne is None:
        raise introuvable("Proposition introuvable.")
    if ligne.PropositionExtraction.statut != "proposee":
        # Le double-clic ou le second onglet : la décision est prise, elle
        # ne se reprend pas ici (le CGP corrige la fiche directement).
        raise ErreurApi(
            "deja_traitee", "Cette proposition a déjà été traitée.", 409
        )
    return (
        ligne.PropositionExtraction,
        ligne.nom_fichier,
        ligne.type_piece or ligne.type,
    )


_NOM_LU = TypeAdapter(NomPersonne)


def _valeur_de_colonne(champ: str, lue: str) -> object:
    """La valeur lue, aux règles d'une saisie à la main sur la même colonne :
    un nom lu par l'OCR posé en `setattr` brut n'aurait ni borne, ni ligne
    unique, ni rognage, quand la fiche refuse tout cela au conseiller. Une
    lecture inexploitable ne s'écrit pas : 409, et le conseiller corrige la
    fiche à la main, comme pour une date illisible."""
    try:
        if champ == "date_naissance":
            return date.fromisoformat(lue)
        if champ in ("nom", "prenom"):
            return _NOM_LU.validate_python(lue)
        if champ in ("ville", "code_postal"):
            if coordonnee_inexploitable(champ, lue) or not lue.strip():
                raise ValueError(champ)
            return lue.strip()
        return lue
    except (ValueError, ValidationError) as exc:
        raise ErreurApi(
            "valeur_invalide",
            "La date extraite n'est pas une date valide : corrigez la fiche "
            "à la main."
            if champ == "date_naissance"
            else "La valeur extraite n'est pas exploitable : corrigez la "
            "fiche à la main.",
            409,
        ) from exc


@router.post(
    "/propositions-extraction/{proposition_id}/accepter",
    response_model=ElementProposition,
)
def accepter_proposition(
    proposition_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """La gate : le clic qui écrit. Un champ cible part sur la
    personne, ou dans le BILAN patrimonial quand le type de la pièce y mène
    (tout ce qu'un avis d'imposition porte est du bilan) ou quand le champ
    NOMME son chemin dans `FicheData` (les autres prénoms d'une pièce
    d'identité) ; un champ d'information est simplement marqué vu."""
    proposition, nom_fichier, type_piece = _proposition_a_trancher(
        session, utilisateur, proposition_id
    )
    if (
        proposition.champ == "adresse"
        and proposition.champ_cible
        and proposition.valeur_json is not None
    ):
        # L'adresse du domicile : elle REMPLACE, elle
        # n'ajoute pas de ligne. Testée avant la branche des tableaux.
        _ecrire_adresse(
            session,
            utilisateur,
            personne_du_perimetre(session, utilisateur, proposition.personne_id),
            proposition.valeur_json,
        )
    elif proposition.valeur_json is not None:
        # Ligne de tableau : on AJOUTE, on ne remplace
        # jamais. Un relevé d'assurance-vie décrit UN contrat de plus, pas
        # la totalité du patrimoine financier du client.
        _ajouter_ligne_au_bilan(
            session,
            utilisateur,
            personne_du_perimetre(session, utilisateur, proposition.personne_id),
            proposition.champ,
            proposition.valeur_json,
        )
    elif proposition.champ_cible and mistral_ocr.vise_le_bilan(
        type_piece, proposition.champ
    ):
        _ecrire_dans_le_bilan(
            session,
            utilisateur,
            personne_du_perimetre(session, utilisateur, proposition.personne_id),
            champ_vise(proposition.champ),
            proposition.valeur,
        )
    elif proposition.champ_cible:
        valeur = _valeur_de_colonne(proposition.champ, proposition.valeur)
        personne = session.get(Personne, proposition.personne_id)
        setattr(personne, proposition.champ, valeur)
        _refleter_dans_le_bilan(
            session, utilisateur, personne, proposition.champ, proposition.valeur
        )
    proposition.statut = "acceptee"
    proposition.traite_le = datetime.now(timezone.utc)
    proposition.traite_par = utilisateur.id
    session.commit()
    return _element_proposition(proposition, nom_fichier)


# Où l'acceptation d'une COLONNE se reflète dans le bilan.
#
# Sans reflet, accepter « Date de naissance » écrirait `personne.date_naissance`
# et l'écran d'état civil, qui lit `personne1.dateNaissance` du bilan, RESTERAIT
# VIDE. Le conseiller regarde l'écran où il vient de cliquer : pour lui, le clic
# n'aurait pas marché.
#
# Pire que l'affichage, la PERTE : le miroir du bilan
# (`routers/fiche_patrimoniale`) redescend `personne1.nom` sur la colonne en
# ÉCRASANT - c'est sa doctrine, la fiche est l'endroit où une identité se corrige.
# Un nom accepté depuis une pièce serait donc détruit au premier autosave du
# bilan, qui y remettrait la valeur d'avant.
#
# Le triplet : (clé bilan, sous `personne1` ?, écrase ?). L'identité s'ÉCRIT
# même sur une case remplie - le clic d'acceptation est un arbitrage explicite,
# du même rang qu'une saisie sur la fiche, et ne pas écrire livre la colonne au
# miroir inverse. L'adresse se POSE seulement : elle est COMMUNE au foyer
# et la pièce d'UNE personne ne doit pas écraser sans confirmation
# l'adresse que le foyer a saisie.
_REFLETS_BILAN: dict[str, tuple[str, bool, bool]] = {
    "nom": ("nom", True, True),
    "prenom": ("prenom", True, True),
    "date_naissance": ("dateNaissance", True, True),
    "adresse": ("adresse", False, False),
    "ville": ("ville", False, False),
    "code_postal": ("codePostal", False, False),
}


def _refleter_dans_le_bilan(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne: Personne,
    champ: str,
    valeur: str,
) -> None:
    reflet = _REFLETS_BILAN.get(champ)
    if reflet is None:
        return
    cle, sous_personne1, ecrase = reflet
    if champ == "date_naissance":
        # Le bilan porte la date en texte, au format que l'écran affiche
        # (JJ/MM/AAAA) et que le miroir de la fiche sait relire.
        annee, mois, jour = valeur.split("-")
        valeur = f"{jour}/{mois}/{annee}"
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        if sous_personne1:
            bloc = ecriture.donnees.get("personne1")
            if not isinstance(bloc, dict):
                bloc = {}
                ecriture.donnees["personne1"] = bloc
        else:
            bloc = ecriture.donnees
        if ecrase or not str(bloc.get(cle) or "").strip():
            bloc[cle] = valeur


@router.post(
    "/propositions-extraction/{proposition_id}/refuser",
    response_model=ElementProposition,
)
def refuser_proposition(
    proposition_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict:
    """Refuser ne touche à rien : la valeur reste visible dans l'histoire
    de la pièce, la fiche ne bouge pas."""
    proposition, nom_fichier, _type_piece = _proposition_a_trancher(
        session, utilisateur, proposition_id
    )
    proposition.statut = "refusee"
    proposition.traite_le = datetime.now(timezone.utc)
    proposition.traite_par = utilisateur.id
    session.commit()
    return _element_proposition(proposition, nom_fichier)
