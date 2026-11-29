"""Régulation d'admission des requêtes `/api`.

Le problème : dix pages ouvertes en même temps (cent requêtes, une fiche client
en lance une dizaine) peuvent rendre 80 % de 500 pendant 30 à 60 s, sans
rétablissement avant la fin de la rafale. Piles des fils
à l'appui, la cause est une famine croisée : FastAPI fait changer de fil une
requête synchrone plusieurs fois (dépendance d'authentification, endpoint,
sérialisation de la réponse, clôture de la session) et la connexion empruntée
au premier passage reste tenue jusqu'au dernier. Sous rafale, les 40 fils
d'anyio attendaient une connexion pendant que les 15 connexions du pool
attendaient, chacune, un fil pour avancer ; le pool rendait ses 500 au bout de
30 s (`pool_timeout`).

Boucher les passages de fil un par un ne suffit pas (mesuré : 80 % puis 37 %
puis 27 % de 500) et coûte un aller-retour par passage. Le remède est à
l'entrée : au plus `LIMITE_PAR_DEFAUT` requêtes `/api` en cours à la fois,
SOUS la capacité du pool. Une requête admise a toujours une connexion et
toujours un fil ; les autres attendent leur tour dans la boucle, sans tenir ni
fil ni connexion. Les routes hors `/api` (`/health`, sondes) passent sans
attendre : le healthcheck du conteneur ne fait jamais la queue.
"""
import asyncio

# Sous les 15 connexions du pool (5 + 10 de débordement, défauts de SQLAlchemy
# que `app/db.py` garde) : la marge sert aux tâches de fond qui ouvrent leur
# propre session pendant qu'une requête tient la sienne (verrou de collecte,
# par exemple). Une garde le vérifie
# (`tests/test_admission.py`).
LIMITE_PAR_DEFAUT = 10


class AdmissionRequetes:
    """Middleware ASGI pur (pas `BaseHTTPMiddleware`) : il n'enveloppe ni la
    requête ni la réponse, il ne fait que retenir l'appel."""

    def __init__(self, app, limite: int = LIMITE_PAR_DEFAUT) -> None:
        self.app = app
        self.limite = limite
        # Créé au premier appel, dans la boucle qui sert : un sémaphore créé à
        # l'import serait lié à une autre boucle sous le TestClient.
        self._semaphore: asyncio.Semaphore | None = None

    async def __call__(self, scope, recevoir, envoyer) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, recevoir, envoyer)
            return
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self.limite)
        async with self._semaphore:
            await self.app(scope, recevoir, envoyer)
