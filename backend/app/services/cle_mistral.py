"""La clé de l'API Mistral, FACULTATIVE.

L'admin groupe ou le titulaire d'un cabinet la saisit dans Réglages ; elle
est chiffrée en base (`parametre_plateforme`, service « mistral »). Pour un
service géré par une page, la base fait foi. Une ligne présente fait foi même
vidée : supprimer = débrancher, jamais retomber sur l'environnement. Sans
aucune ligne en base, `MISTRAL_API_KEY` de `backend/.env` sert de repli.

Sans clé (ni en base ni dans `.env`), l'IA est coupée et rien d'autre ne
change : les gestes IA se disent désactivés et renvoient vers Réglages, les
routes répondent 409 `mistral_non_configure`. La clé ne sort vers le front
que par la route de révélation ; ailleurs, seul un booléen le fait.

Deux lectures sans session de requête : `mistral_ocr` est appelé depuis des
routeurs ET des services qui n'en portent pas. `cle_en_base` et
`signaler_cle_refusee` ouvrent donc leur propre session courte ; les tests
les remplacent (fixture autouse de `tests/conftest.py`), sans quoi la suite
lirait la clé posée sur la base de développement du poste."""

import logging
from datetime import datetime, timezone

import httpx
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.db import Session
from app.models.plateforme import ParametrePlateforme
from app.services import chiffrement

journal = logging.getLogger(__name__)

SERVICE = "mistral"
# Liste des modèles : lecture seule, sans coût, et 401 sur une clé refusée.
URL_VERIFICATION = "https://api.eu.mistral.ai/v1/models"


class MistralIndisponible(Exception):
    """Mistral injoignable ou en panne : jamais confondu avec une clé fausse."""


def lire_ligne(session: SessionSql) -> ParametrePlateforme | None:
    return session.get(ParametrePlateforme, SERVICE)


def dechiffrer_cle(ligne: ParametrePlateforme | None) -> str | None:
    """Clé en clair, ou None si absente, vidée ou illisible (même
    dégradation que `reglages_personnels._cle_personnelle`)."""
    if ligne is None or ligne.valeur_chiffree is None:
        return None
    try:
        return chiffrement.dechiffrer(ligne.valeur_chiffree)
    except (chiffrement.CleChiffrementAbsente, ValueError):
        return None


def _cle_en_base_dans(session: SessionSql) -> tuple[bool, str | None]:
    ligne = lire_ligne(session)
    return ligne is not None, dechiffrer_cle(ligne)


def cle_en_base() -> tuple[bool, str | None]:
    """(ligne présente, clé en clair)."""
    with Session() as session:
        return _cle_en_base_dans(session)


def cle_active() -> str | None:
    presente, cle = cle_en_base()
    if presente:
        return cle
    # Repli sur MISTRAL_API_KEY tant qu'aucune ligne n'existe : une
    # installation peut se configurer par `backend/.env` sans écran.
    return (reglages.mistral_api_key or "").strip() or None


def repli_env_actif(session: SessionSql) -> bool:
    """Aucune ligne en base et une clé dans `.env` : c'est elle qui sert."""
    return lire_ligne(session) is None and bool((reglages.mistral_api_key or "").strip())


def _marquer_refusee_dans(session: SessionSql, cle: str) -> None:
    """Marque « en erreur » la ligne, SI elle porte encore `cle`, la clé
    refusée.

    La clé est lue avant l'appel (construction du client, test depuis les Réglages) et
    le refus arrive après : si elle a été remplacée entre les deux, c'est
    l'ancienne qui a été refusée, et la neuve ne doit pas passer « en
    erreur ». Le chiffrement n'est pas déterministe : on compare
    en clair la ligne lue, puis l'UPDATE se filtre sur la valeur chiffrée
    LUE, pour qu'un remplacement concurrent à cet instant même ne soit pas
    marqué non plus."""
    ligne = lire_ligne(session)
    if ligne is None or ligne.valeur_chiffree is None or dechiffrer_cle(ligne) != cle:
        return
    session.execute(
        sa.update(ParametrePlateforme)
        .where(
            ParametrePlateforme.service == SERVICE,
            ParametrePlateforme.valeur_chiffree == ligne.valeur_chiffree,
        )
        .values(erreur_le=datetime.now(timezone.utc))
    )
    session.commit()


def signaler_cle_refusee(cle: str) -> None:
    """Un 401 de Mistral en usage réel : la clé posée passe « en erreur »
    à l'écran des Réglages, si c'est bien elle qui a été refusée. Sans ligne
    (clé d'environnement), rien à marquer : le refus se dit au journal, jamais
    la clé en clair (ses quatre derniers caractères seulement)."""
    with Session() as session:
        if lire_ligne(session) is None:
            journal.error(
                "clé Mistral refusée (401) : ...%s, à remplacer dans MISTRAL_API_KEY",
                cle[-4:],
            )
            return
        _marquer_refusee_dans(session, cle)


def verifier_cle(cle: str) -> bool:
    """401/403 = clé refusée (False) ; toute autre erreur = Mistral
    indisponible (503 côté routeur)."""
    # Un caractère non ASCII (espace invisible U+200B collé depuis un PDF) ou
    # un espace fait planter httpx en UnicodeEncodeError plus loin : refusée.
    if not (cle.isascii() and cle.isprintable()) or " " in cle:
        return False
    try:
        reponse = httpx.get(
            URL_VERIFICATION,
            headers={"Authorization": f"Bearer {cle}"},
            timeout=reglages.mistral_timeout_s,
        )
    except httpx.HTTPError as exc:
        raise MistralIndisponible("Mistral est injoignable.") from exc
    if reponse.status_code in (401, 403):
        return False
    if not reponse.is_success:
        raise MistralIndisponible(f"Mistral a répondu {reponse.status_code}.")
    return True


def etat_cle(session: SessionSql) -> dict:
    """État montré dans les Réglages : seulement les 4 derniers caractères (la
    valeur ne sort que par la route de révélation). `erreur` = refusée
    depuis la pose, ou illisible."""
    ligne = lire_ligne(session)
    if ligne is None or ligne.valeur_chiffree is None:
        return {"etat": "aucune", "suffixe": None, "pose_le": None, "erreur_le": None}
    cle = dechiffrer_cle(ligne)
    return {
        "etat": "erreur" if cle is None or ligne.erreur_le is not None else "active",
        "suffixe": cle[-4:] if cle else None,
        "pose_le": ligne.pose_le,
        "erreur_le": ligne.erreur_le,
    }
