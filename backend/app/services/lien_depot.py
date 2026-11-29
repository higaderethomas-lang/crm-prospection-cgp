"""Liens de dépôt remis au client final.

Le client n'a pas de compte : il reçoit un lien qui ouvre SA page de dépôt.
Le lien porte sur une personne (prospect ou client), pas sur un dossier, et
un dépôt ne consomme pas le lien (le client revient déposer la pièce qui
manque ; il se ferme par révocation du CGP, ou après 30 jours sans usage,
échéance glissante).

LE LIEN VIVANT SE RÉUTILISE : il est toujours visible sur la fiche.
Le jeton clair est stocké chiffré (Fernet, `app/services/chiffrement.py`) :
la fiche l'affiche en permanence, les mails composent leurs corps avec lui,
et un lien neuf ne naît que s'il n'en existe aucun de vivant, ou sur le
geste EXPLICITE de renouvellement du CGP. Aucun mail ne pointe donc sur un
lien mort parce qu'une composition ultérieure l'aurait révoqué en silence.

Règles de sécurité, toutes portées ici :

- jeton tiré au sort (`secrets`, jamais `random`), COURT ET LISIBLE :
`k7m2-p9x4-t3rb-w6dq`, 76 bits (voir `tirer_jeton`) ;
- résolu par empreinte (SHA-256, égalité stricte, pas de balayage) : le
  chiffré ne sert JAMAIS à résoudre ;
- clair chiffré au repos : sans `CLE_CHIFFREMENT_SECRETS`, la colonne est
  illisible même avec un accès direct à Postgres. Clé absente à la
  création : le lien naît sans clair relisible (dégradé documenté, il se
  remplace au geste suivant) ;
- échéance glissante de 30 jours, prolongée à chaque
usage (voir plus bas) ;
- un seul lien vivant par personne, toujours.
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as SessionSql

from app.models.depot import LienDepot
from app.services import chiffrement

# ÉCHÉANCE GLISSANTE DE 30 JOURS. Un lien qui ne mourrait que par
# révocation serait, une fois transféré, retrouvé dans une boîte mail ou un
# historique, une ouverture du portail sans limite (prénom, coordonnées,
# documents du client, dépôt).
# Compromis retenu : chaque USAGE repousse l'échéance à 30 jours (ouverture
# du portail par `marquer_ouvert`, mail qui réutilise le lien par
# `obtenir_ou_creer` et `url_lien_vivant`) ; 30 jours sans usage le ferment,
# et le CGP en recrée un. Une relation qui dure garde donc son lien tant
# qu'elle vit. Les liens sans échéance d'avant sont datés par la migration
# 0170.
DUREE_SANS_USAGE = timedelta(days=30)


def prolonger(lien: LienDepot, jusqu_a: datetime | None = None) -> None:
    """Repousse l'échéance du lien à 30 jours d'ici : appelée à chaque usage
    (voir le commentaire ci-dessus). `jusqu_a` : un mail programmé peut
    partir loin devant (le rappel de veille, jusqu'à six semaines,
    `emails_programmes.moment_du_rappel`) ; sans ce plancher, le lien
    composé aujourd'hui à 30 jours serait mort avant l'envoi. Le repère retenu
    est le plus tardif des deux, jamais plus court que
    l'usage immédiat. Ne rouvre jamais un lien révoqué ou échu : les
    appelants ne tiennent qu'un lien déjà résolu vivant."""
    maintenant = datetime.now(timezone.utc)
    repere = max(maintenant, jusqu_a) if jusqu_a is not None else maintenant
    lien.expire_le = repere + DUREE_SANS_USAGE


# --- Format du jeton --------------------------------------------------------
#
# Un jeton de 43 caractères de base64url est illisible. Une adresse
# `/depot/prenom-nom` est REFUSÉE : le portail n'a aucune authentification,
# le jeton EST la serrure, une adresse devinable ouvrirait le dossier de
# chaque client. Arbitrage retenu : un jeton COURT ET LISIBLE, sans aucune
# donnée personnelle.
# Alphabet : minuscules et chiffres, moins tout ce qui se confond à l'oeil ou
# à la dictée (`0`/`o`, `1`/`l`/`i`, `5`/`s`, `8`/`b`). Reste 27 caractères.
ALPHABET_JETON = "234679acdefghjkmnpqrtuvwxyz"
# Groupé comme un numéro de carte : quatre paquets de quatre, séparés par des
# tirets. 19 caractères en tout contre 43 avant.
GROUPES_JETON = 4
CARACTERES_PAR_GROUPE = 4

# Entropie : 16 tirages dans 27 caractères = 27^16, soit 76 bits (le seuil
# visé est 60 ; trois groupes de quatre n'en auraient donné que 57, d'où le
# quatrième). Ce que ça vaut face au balayage, avec les protections déjà en
# place : 60 requêtes par minute et par IP, 120 par heure et
# par jeton, 404 au message unique (aucun oracle). Une IP qui tape sans
# discontinuer pendant un an essaie 31 millions de jetons pour 7,6 · 10^22
# possibles ; même avec 10 000 liens vivants en même temps et un million d'IP
# complices, la probabilité d'en ouvrir un sur l'année reste sous 10^-9. La
# durée de vie ne change pas cet ordre de grandeur :
# c'est l'entropie qui tient le balayage à distance, jamais la durée de vie.
# Le facteur limitant du portail n'est pas là, il est dans le lien que le
# client fait suivre par mail.
#
# Collision : sur un espace aussi petit qu'un jeton court, deux tirages
# identiques ne sont plus impensables (et un tirage biaisé le rendrait
# certain). L'index unique `uq_lien_depot_jeton_empreinte` tranche, la
# création retire (`creer_lien`) : jamais un lien qui écrase celui d'un autre
# client.
TENTATIVES_JETON = 5


class JetonIndisponible(RuntimeError):
    """Cinq tirages de suite sont tombés sur une empreinte déjà prise.

    À 76 bits d'entropie, c'est impossible par hasard : ça signale un tirage
    cassé (source d'aléa figée, alphabet vidé). On lève, l'API rend 500, et
    AUCUN lien n'est posé. L'alternative - écraser l'empreinte existante -
    volerait le lien d'un autre client."""


def tirer_jeton() -> str:
    """Un jeton neuf au format court : `k7m2-p9x4-t3rb-w6dq`.

    `secrets.choice`, jamais `random` : c'est la seule serrure du portail.
    Minuscules seules ; la résolution, elle, accepte n'importe quelle casse
    (`resoudre`)."""
    groupes = [
        "".join(
            secrets.choice(ALPHABET_JETON) for _ in range(CARACTERES_PAR_GROUPE)
        )
        for _ in range(GROUPES_JETON)
    ]
    return "-".join(groupes)


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def _chiffrer_jeton(jeton: str) -> bytes | None:
    """Le clair chiffré à stocker, ou None si la clé serveur manque : un
    environnement sans `CLE_CHIFFREMENT_SECRETS` produit des liens valables
    mais non relisibles (comportement d'avant le pivot), jamais un clair nu
    en base."""
    try:
        return chiffrement.chiffrer(jeton)
    except chiffrement.CleChiffrementAbsente:
        return None


def jeton_clair(lien: LienDepot) -> str | None:
    """Le jeton clair d'un lien, relu du chiffré. None : lien d'avant la
    migration 0045, clé serveur absente, ou chiffré illisible (rotation de
    clé) : le lien reste valable côté public, il n'est juste plus
    relisible, un renouvellement le remplace."""
    if lien.jeton_chiffre is None:
        return None
    try:
        return chiffrement.dechiffrer(lien.jeton_chiffre)
    except (chiffrement.CleChiffrementAbsente, ValueError):
        return None


def _sans_echeance_ou_a_venir() -> sa.ColumnElement[bool]:
    """« Le temps ne l'a pas fermé » : `expire_le` nul (liens sans échéance,
    d'avant la migration 0170) ou encore à venir. Un `>=` seul écarterait les
    nuls, SQL ne comparant pas NULL : ces liens seraient invisibles."""
    return sa.or_(
        LienDepot.expire_le.is_(None),
        LienDepot.expire_le >= datetime.now(timezone.utc),
    )


def _liens_vivants(session: SessionSql, personne_id: uuid.UUID) -> list[LienDepot]:
    """Liens de cette personne encore ouvrables (ni révoqués, ni expirés).
    Interne : les appelants passent par `lien_vivant` (LE vivant) ou
    `revoquer_liens` (aucun consommateur externe)."""
    return list(
        session.execute(
            sa.select(LienDepot).where(
                LienDepot.personne_id == personne_id,
                LienDepot.revoque_le.is_(None),
                _sans_echeance_ou_a_venir(),
            )
        ).scalars()
    )


def lien_vivant(session: SessionSql, personne_id: uuid.UUID) -> LienDepot | None:
    """LE lien vivant de la personne (le plus récent si l'invariant « un
    seul vivant » avait été contourné), ou None."""
    return session.execute(
        sa.select(LienDepot)
        .where(
            LienDepot.personne_id == personne_id,
            LienDepot.revoque_le.is_(None),
            _sans_echeance_ou_a_venir(),
        )
        .order_by(LienDepot.cree_le.desc(), LienDepot.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def revoquer_liens(session: SessionSql, personne_id: uuid.UUID) -> int:
    """Ferme tous les liens vivants de la personne. Rend le nombre fermé.

    Deux moments : quand le CGP renouvelle explicitement (le successeur
    fait foi), et quand il coupe un accès qui a fuité (DELETE de la fiche)."""
    fermes = _liens_vivants(session, personne_id)
    maintenant = datetime.now(timezone.utc)
    for lien in fermes:
        lien.revoque_le = maintenant
    return len(fermes)


def creer_lien(
    session: SessionSql, personne_id: uuid.UUID, cree_par: uuid.UUID
) -> tuple[LienDepot, str]:
    """Crée un lien pour cette personne. Rend (enregistrement, jeton CLAIR).

    Révoque les précédents : un seul lien vivant par personne, toujours
    (sans cette règle, plusieurs liens vivants s'accumulent pour un même
    dossier). À N'APPELER que sur un geste
    explicite de renouvellement ou quand aucun lien vivant n'existe : le
    chemin nominal est `obtenir_ou_creer`, qui réutilise le vivant.

    Retire tant que l'empreinte tirée est déjà prise (jeton court), au plus
    `TENTATIVES_JETON` fois : `JetonIndisponible` au
    bout, jamais un lien qui écrase celui d'un autre client."""
    revoquer_liens(session, personne_id)
    # Les révocations partent AVANT la boucle : le savepoint d'une tentative
    # ne couvre alors que son INSERT, et son annulation ne peut pas rouvrir
    # les liens qu'on vient de fermer.
    session.flush()
    maintenant = datetime.now(timezone.utc)
    for _ in range(TENTATIVES_JETON):
        jeton = tirer_jeton()
        lien = LienDepot(
            personne_id=personne_id,
            jeton_empreinte=_empreinte(jeton),
            jeton_chiffre=_chiffrer_jeton(jeton),
            cree_par=cree_par,
            # Posé côté Python et pas laissé au server_default : le quota du
            # portail et l'expiration se comparent à cette valeur sans
            # aller-retour de refresh.
            cree_le=maintenant,
            # Échéance glissante de 30 jours : voir en tête de module.
            expire_le=maintenant + DUREE_SANS_USAGE,
        )
        try:
            # Savepoint : sans lui, l'échec de l'INSERT condamnerait toute la
            # transaction (révocations comprises) au lieu du seul tirage.
            with session.begin_nested():
                session.add(lien)
                session.flush()
        except IntegrityError:
            continue
        return lien, jeton
    raise JetonIndisponible(
        f"{TENTATIVES_JETON} tirages de jeton de dépôt déjà pris : tirage "
        "cassé (source d'aléa ou alphabet), aucun lien créé."
    )


def obtenir_ou_creer(
    session: SessionSql,
    personne_id: uuid.UUID,
    cree_par: uuid.UUID,
    jusqu_a: datetime | None = None,
) -> tuple[LienDepot, str, bool]:
    """Le lien vivant de la personne, ou un lien neuf s'il n'y en a aucun.

    Rend (lien, jeton clair, cree). LE chemin nominal :
    tout le monde (fiche, mails d'avancée, bloc « Préparer le mail »)
    réutilise le lien vivant, personne ne le révoque en silence. Un lien
    vivant dont le clair n'est plus relisible (antérieur à la migration
    0045, ou clé serveur absente à sa création) est remplacé : c'est le
    seul cas où obtenir crée par-dessus un vivant, faute de pouvoir rendre
    son jeton.

    `jusqu_a` : un appelant qui compose un mail programmé y passe sa date
    d'envoi, pour que le lien ne meure pas avant que le mail parte. Porté par
    `prolonger` sur le lien réutilisé ; sur un lien
    neuf, `creer_lien` pose toujours 30 jours depuis maintenant (chemin
    partagé avec le renouvellement explicite, qui ne connaît pas de mail à
    programmer), `prolonger(lien, jusqu_a)` rattrape ensuite si besoin (sans
    quoi un premier lien pour un mail à six semaines mourrait avant l'envoi)."""
    vivant = lien_vivant(session, personne_id)
    if vivant is not None:
        clair = jeton_clair(vivant)
        if clair is not None:
            prolonger(vivant, jusqu_a)
            return vivant, clair, False
    lien, jeton = creer_lien(session, personne_id, cree_par)
    if jusqu_a is not None:
        prolonger(lien, jusqu_a)
    return lien, jeton, True


def url_publique(jeton: str) -> str:
    """URL complète de la page publique pour ce jeton clair : composée de
    `APP_URL_PUBLIQUE` (backend/README.md) et du chemin `/depot/<jeton>`.
    Seul endroit qui compose cette URL côté back (mails, fiche)."""
    from app.config import reglages

    return f"{reglages.app_url_publique.rstrip('/')}/depot/{jeton}"


def url_lien_vivant(
    session: SessionSql, personne_id: uuid.UUID, jusqu_a: datetime | None = None
) -> str | None:
    """L'URL publique du lien vivant de la personne, ou None (aucun lien
    vivant, ou clair non relisible). `jusqu_a` : voir `obtenir_ou_creer`."""
    vivant = lien_vivant(session, personne_id)
    if vivant is None:
        return None
    clair = jeton_clair(vivant)
    if clair is None:
        return None
    prolonger(vivant, jusqu_a)
    return url_publique(clair)


def _par_empreinte(session: SessionSql, jeton: str) -> LienDepot | None:
    return session.execute(
        sa.select(LienDepot).where(LienDepot.jeton_empreinte == _empreinte(jeton))
    ).scalar_one_or_none()


def resoudre(session: SessionSql, jeton: str) -> LienDepot | None:
    """Lien VALABLE correspondant à ce jeton, ou None (inconnu, expiré,
    révoqué). Un seul motif de refus rendu à l'appelant : le client ne doit
    pas apprendre si son lien a expiré ou n'a jamais existé, et un attaquant
    encore moins (404 unique).

    DEUX FORMATS, et c'est voulu : le jeton court et les anciens
    `token_urlsafe(32)` déjà chez des clients en production. Rien n'exige de
    longueur ni de forme, seule l'empreinte décide, les anciens liens vivent
    donc jusqu'à leur expiration.

    Casse : essai EXACT d'abord (un base64url historique est sensible à la
    casse, la normaliser d'office fermerait des liens vivants), repli en
    minuscules ensuite (le format court est tiré en minuscules ; un client
    qui retape depuis un téléphone récupère une capitale automatique). Le
    repli ne peut donc qu'ajouter des ouvertures, jamais en retirer."""
    if not jeton:
        return None
    lien = _par_empreinte(session, jeton)
    if lien is None and jeton != jeton.lower():
        lien = _par_empreinte(session, jeton.lower())
    if lien is None or lien.revoque_le is not None:
        return None
    if lien.expire_le is not None and lien.expire_le < datetime.now(timezone.utc):
        return None
    return lien


def marquer_ouvert(lien: LienDepot) -> None:
    """Chaque usage du portail prolonge l'échéance ; seule la première
    ouverture est datée (les suivantes ne redatent rien)."""
    if lien.ouvert_le is None:
        lien.ouvert_le = datetime.now(timezone.utc)
    prolonger(lien)


def dernier_lien(session: SessionSql, personne_id: uuid.UUID) -> LienDepot | None:
    """Le dernier lien NON révoqué de la personne : celui que la fiche
    décrit (vivant ou expiré). Un lien révoqué, par le CGP ou par un
    remplacement, n'est plus un état à montrer : sans successeur vivant,
    l'état de la fiche est « aucun »."""
    return session.execute(
        sa.select(LienDepot)
        .where(
            LienDepot.personne_id == personne_id,
            LienDepot.revoque_le.is_(None),
        )
        .order_by(LienDepot.cree_le.desc(), LienDepot.id.desc())
        .limit(1)
    ).scalar_one_or_none()
