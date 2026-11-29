"""Client du registre national des gels (DG Trésor), pour le criblage LCB-FT.

API PUBLIQUE ET GRATUITE, Licence Ouverte 2.0, **sans clé**. Elle consolide
les mesures ONU, européennes et nationales : une seule intégration suffit,
là où trois listes séparées auraient été à tenir.

**L'EN-TÊTE `User-Agent` EST OBLIGATOIRE** depuis le 21/01/2025, écrit en
rouge dans la documentation de l'API. Sans lui, l'appel est refusé. Un client
qui l'oublierait marcherait contre un bouchon en développement et échouerait
en production : il est donc posé ici et vérifié par un test.

**AUCUN ENDPOINT DE RECHERCHE PAR NOM** : on télécharge le flux entier
(12 Mo, plus de 6 500 registres) et le rapprochement se fait chez nous
(`services/criblage.py`).

Brique quasi pure, sur le patron de `signature_yousign` : elle ne touche pas
la base et rend ce qu'elle a lu. Tout échec lève `ErreurRegistreGels`, une
seule erreur nommée - le cron n'a qu'un cas à traiter, « je n'ai pas pu », et
distinguer un 503 d'un DNS mort ne changerait rien à ce qu'il en fait.
"""

from datetime import date, datetime

import httpx

BASE = "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1"

# Ce que le Trésor voit de nous. Une adresse de contact est la politesse
# d'usage sur une API publique : elle permet de nous joindre plutôt que de
# nous bloquer si un appel se comporte mal.
USER_AGENT = "crm-prospection/1.0"

# Le point d'API rend « JJ/MM/AAAA hh:mm:ss », pas de l'ISO. Vérifié contre
# le service réel.
FORMAT_DATE_PUBLICATION = "%d/%m/%Y %H:%M:%S"

DELAI_DATE = 15.0
# Le flux pèse 12 Mo : un délai de quinze secondes suffirait un jour de
# bonne santé et couperait un jour de lenteur, sur un travail qui tourne la
# nuit et n'attend personne.
DELAI_FLUX = 180.0


class ErreurRegistreGels(RuntimeError):
    """Le registre n'a pas pu être lu. Refus du Trésor, panne réseau, ou
    réponse qui n'est pas le registre attendu : un seul cas pour l'appelant."""


class ClientGelsAvoirs:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(base_url=BASE)

    def _lire(self, chemin: str, delai: float) -> httpx.Response:
        try:
            reponse = self._client.get(
                chemin, headers={"User-Agent": USER_AGENT}, timeout=delai
            )
            reponse.raise_for_status()
        except httpx.HTTPError as erreur:
            raise ErreurRegistreGels(
                f"Registre des gels injoignable ({chemin})."
            ) from erreur
        return reponse

    def derniere_publication_date(self) -> date | None:
        """La date de la dernière publication, ou `None` si elle est
        illisible.

        `None` et non une erreur : le cron TÉLÉCHARGE alors quand même. Mieux
        vaut un import de trop qu'un import manqué parce que le Trésor a
        changé le format d'une chaîne.
        """
        texte = self._lire(
            "/publication/derniere-publication-date", DELAI_DATE
        ).text.strip().strip('"')
        try:
            return datetime.strptime(texte, FORMAT_DATE_PUBLICATION).date()
        except ValueError:
            pass
        try:
            return date.fromisoformat(texte[:10])
        except ValueError:
            return None

    def flux(self) -> dict:
        """Le registre entier, en JSON.

        Une réponse qui n'est pas du JSON LÈVE. Le Trésor sert parfois une
        page de maintenance en HTTP 200 ; la prendre pour un registre
        viderait le miroir, et le criblage rendrait « aucune correspondance »
        sur tout le portefeuille.
        """
        reponse = self._lire("/publication/derniere-publication-flux-json", DELAI_FLUX)
        try:
            corps = reponse.json()
        except ValueError as erreur:
            raise ErreurRegistreGels(
                "Le registre des gels n'a pas rendu du JSON."
            ) from erreur
        if not isinstance(corps, dict):
            raise ErreurRegistreGels(
                "Le registre des gels n'a pas rendu un objet JSON."
            )
        return corps
