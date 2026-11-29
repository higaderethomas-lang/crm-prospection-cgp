"""Débit par compte des routes authentifiées.

`app/admission.py` borne
les requêtes EN COURS (dix), pas leur nombre : un script ou un compte volé
qui enchaîne les appels tient les dix places et affame tous les cabinets. Ici,
chaque compte a sa fenêtre glissante de 60 s, lectures et écritures à part :
une fiche charge ses rubriques une par une, les lectures sont donc larges ;
une écriture en rafale ressemble davantage à un script.

Posé en dépendance des routeurs authentifiés (`main.AUTHENTIFIE`), APRÈS
`utilisateur_courant` : un jeton refusé ne compte pas, et la clé est le
compte, jamais le jeton (un compte qui se reconnecte reste le même compte).

raccourci: aucun plafond par IP. uvicorn tourne sans `--proxy-headers`
derrière Caddy, il ne voit qu'une adresse, celle de Caddy : un plafond par IP
serait un plafond global. Plafond : un balayage de comptes (jetons volés en
nombre) n'est freiné que compte par compte. Upgrade : `--proxy-headers
--forwarded-allow-ips` sur le réseau compose, puis une clé `ip:` ici.
raccourci: compteurs en mémoire du process : un redémarrage
remet à zéro, et N workers uvicorn vaudraient N fois la limite (un seul
aujourd'hui). Upgrade : un compteur partagé le jour des workers.
"""

import time
from collections import deque

from fastapi import Depends, Request

from app.auth import utilisateur_courant
from app.erreurs import ErreurApi
from app.journalisation import journaliser_evenement
from app.models.organisation import Utilisateur

FENETRE_SECONDES = 60.0
#: Seuils par compte et par minute glissante (lectures, écritures).
MAX_LECTURES_PAR_COMPTE = 1500
MAX_ECRITURES_PAR_COMPTE = 300
#: Au-delà de ce nombre de clés, les fenêtres vides et les traces périmées
#: partent : une clé par compte vu dans la minute, jamais plus.
SEUIL_BALAYAGE = 1000
METHODES_DE_LECTURE = frozenset({"GET", "HEAD", "OPTIONS"})
MESSAGE = "Trop de demandes en même temps, réessayez dans un instant."

_fenetres: dict[str, deque[float]] = {}
# clé -> instant du dernier `debit_depasse` journalisé : un par fenêtre, sans
# quoi un script au-delà du plafond écrirait une ligne par requête refusée.
_traces: dict[str, float] = {}


def _maintenant() -> float:
    return time.monotonic()


def _purger(fenetre: deque[float], plancher: float) -> None:
    while fenetre and fenetre[0] <= plancher:
        fenetre.popleft()


def _balayer(present: float) -> None:
    for cle, fenetre in list(_fenetres.items()):
        _purger(fenetre, present - FENETRE_SECONDES)
        if not fenetre:
            del _fenetres[cle]
    for cle, instant in list(_traces.items()):
        if present - instant >= FENETRE_SECONDES:
            del _traces[cle]


def _compter(cle: str, maximum: int) -> int | None:
    """Compte la requête dans la fenêtre de `cle`, ou rend l'attente en
    secondes avant qu'une place se libère (la requête refusée ne compte
    pas)."""
    present = _maintenant()
    if len(_fenetres) + len(_traces) > SEUIL_BALAYAGE:
        _balayer(present)
    fenetre = _fenetres.setdefault(cle, deque())
    _purger(fenetre, present - FENETRE_SECONDES)
    if len(fenetre) >= maximum:
        return int(FENETRE_SECONDES - (present - fenetre[0])) + 1
    fenetre.append(present)
    return None


def vider() -> None:
    """Repart de zéro (tests : le compte de dev sert à toute la suite)."""
    _fenetres.clear()
    _traces.clear()


async def compter_debit(
    requete: Request, utilisateur: Utilisateur = Depends(utilisateur_courant)
) -> None:
    """429 `trop_de_requetes` au-delà du plafond de la famille (lecture ou
    écriture), avec `Retry-After`. Asynchrone : le compte se fait dans la
    boucle, sans passage de fil (la vérification et l'ajout ne se doublent
    pas entre deux requêtes du même compte)."""
    lecture = requete.method in METHODES_DE_LECTURE
    famille = "lecture" if lecture else "ecriture"
    maximum = MAX_LECTURES_PAR_COMPTE if lecture else MAX_ECRITURES_PAR_COMPTE
    cle = f"{famille}:{utilisateur.id}"
    attente = _compter(cle, maximum)
    if attente is None:
        return
    present = _maintenant()
    derniere = _traces.get(cle)
    if derniere is None or present - derniere >= FENETRE_SECONDES:
        _traces[cle] = present
        journaliser_evenement(
            "debit_depasse",
            famille=famille,
            utilisateur=utilisateur.email,
            maximum=maximum,
            statut_http=429,
        )
    raise ErreurApi(
        "trop_de_requetes",
        MESSAGE,
        429,
        {"reessayer_dans_secondes": attente},
        entetes={"Retry-After": str(attente)},
    )
