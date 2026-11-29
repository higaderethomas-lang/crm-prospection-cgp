"""Format d'erreur unique de l'API.

Toute erreur sortante a la même forme :
`{"erreur": {"code": ..., "message": ..., "details": ...}}`. Un routeur ne
construit jamais de réponse d'erreur à la main : il lève `ErreurApi`.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as ErreurHttpStarlette


class ErreurApi(Exception):
    """Erreur métier ou d'accès, rendue telle quelle au client.

    `code` est le code parlant de l'API (`date_passee`, `cabinet_ambigu`,
    `introuvable`...), `http_status` le statut associé.
    """

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int,
        details: dict[str, Any] | None = None,
        entetes: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.details = details
        # En-têtes HTTP de la réponse d'erreur (`Retry-After` du 429 de débit,
        # `app/debit.py`) ; le corps garde le format unique.
        self.entetes = entetes


def introuvable(message: str = "Ressource introuvable.") -> ErreurApi:
    """404 unique de l'API : inexistant et hors périmètre sont indiscernables (pas
    d'oracle d'existence, jamais de 403 sur l'existence d'une ressource)."""
    return ErreurApi("introuvable", message, 404)


def refuser_nuls(champs: dict[str, Any], interdits: tuple[str, ...]) -> None:
    """`null` explicite sur un champ non effaçable (colonne non nulle) : 422
    `champs_invalides`, qui nomme les champs. Partagée par les routeurs plutôt que
    recopiée."""
    nuls = [champ for champ in interdits if champ in champs and champs[champ] is None]
    if nuls:
        raise ErreurApi(
            "champs_invalides",
            f"{', '.join(nuls)} ne peut pas être effacé.",
            422,
            {champ: "valeur requise" for champ in nuls},
        )


class ErreurDepot(Exception):
    """Erreur du portail public de dépôt, la seule surface de l'API lue par le
    CLIENT FINAL et pas par le front CGP.

    Forme plate `{"code": ..., "message": ...}`, verrouillée avec la page
    publique : le message est rédigé pour être affiché tel quel au client. Ne pas
    confondre avec `ErreurApi` et son enveloppe `{"erreur": ...}` : les routes
    authentifiées ne changent pas de format.

    `verdict` : la seule clé qui s'ajoute à la forme plate, et seulement
    sur le refus de conformité au dépôt (422 `piece_refusee`) : le code du verdict
    qui a fermé la porte (`cni_expiree`...). Le front la lit pour distinguer un
    refus rattrapable (le client change sa pièce) d'une panne ; le message, lui,
    s'affiche tel quel.
    """

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int,
        verdict: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.verdict = verdict


# Préfixe des routes publiques du portail : TOUTE erreur qui en sort prend
# la forme plate, y compris celles que le routeur ne lève pas lui-même
# (validation multipart, 404 de route, 500). La page client ne parle pas
# l'enveloppe `{"erreur": ...}`.
_PREFIXE_DEPOT = "/api/v1/depot/"

# Corps unique de tout 404 du portail : le porteur du lien n'apprend rien de son
# état, un attaquant encore moins. Défini ici et pas au routeur : le gestionnaire
# de 404 de route l'utilise aussi (un chemin qui ne matche pas est indiscernable
# d'un jeton mort).
MESSAGE_LIEN_MORT = (
    "Ce lien n'est plus valable. Contactez votre conseiller, "
    "il vous en enverra un nouveau."
)


def _est_portail(requete: Request) -> bool:
    return requete.url.path.startswith(_PREFIXE_DEPOT)


def _reponse_plate(code: str, message: str, http_status: int) -> JSONResponse:
    return JSONResponse(
        status_code=http_status, content={"code": code, "message": message}
    )


def _reponse(
    code: str,
    message: str,
    http_status: int,
    details: dict[str, Any] | None = None,
    entetes: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=http_status,
        content={"erreur": {"code": code, "message": message, "details": details}},
        headers=entetes,
    )


def reponse_erreur_interne(
    request_id: str | None = None, requete: Request | None = None
) -> JSONResponse:
    """500 de l'API. Aucun détail technique ne sort ; la trace part dans les logs
    du serveur, retrouvable par `details.request_id`. Sur le portail public (la
    requête fournie le dit), la forme plate du portail."""
    if requete is not None and _est_portail(requete):
        return _reponse_plate("erreur_interne", "Erreur interne du serveur.", 500)
    details = {"request_id": request_id} if request_id else None
    return _reponse("erreur_interne", "Erreur interne du serveur.", 500, details)


def enregistrer_gestionnaires_erreur(app: FastAPI) -> None:
    @app.exception_handler(ErreurApi)
    async def _erreur_api(requete: Request, exc: ErreurApi) -> JSONResponse:
        if exc.http_status == 401:
            # Un seul point de changement pour tous les `raise` 401 de
            # app/auth.py : le middleware de journalisation lit ces champs
            # pour tracer la cause précise (les messages restent volontairement
            # flous côté client, la précision vit dans les logs).
            requete.state.motif_auth = exc.code
            requete.state.detail_auth = exc.message
            if exc.__cause__ is not None:
                requete.state.cause_auth = str(exc.__cause__)
        return _reponse(
            exc.code, exc.message, exc.http_status, exc.details, exc.entetes
        )

    @app.exception_handler(ErreurDepot)
    async def _erreur_depot(_: Request, exc: ErreurDepot) -> JSONResponse:
        corps = {"code": exc.code, "message": exc.message}
        if exc.verdict is not None:
            corps["verdict"] = exc.verdict
        return JSONResponse(status_code=exc.http_status, content=corps)

    @app.exception_handler(RequestValidationError)
    async def _validation(
        requete: Request, exc: RequestValidationError
    ) -> JSONResponse:
        if _est_portail(requete):
            # Multipart sans fichier, champ malformé : la page client
            # affiche le message tel quel, sans détail par champ (il ne
            # peut rien en faire).
            return _reponse_plate("champs_invalides", "Demande mal formée.", 422)
        erreurs = exc.errors()
        if any(e["type"] == "json_invalid" for e in erreurs):
            return _reponse("corps_illisible", "Corps de requête JSON illisible.", 400)
        if all(e["loc"] and e["loc"][0] == "path" for e in erreurs):
            # Un identifiant mal formé dans l'URL désigne une ressource qui ne
            # peut pas exister : même réponse que l'inexistant.
            return _reponse("introuvable", "Ressource introuvable.", 404)
        if all(e["loc"] and e["loc"][0] == "query" for e in erreurs):
            return _reponse(
                "parametre_invalide",
                "Paramètre de requête invalide.",
                400,
                _details_par_champ(erreurs),
            )
        return _reponse(
            "champs_invalides",
            "Corps de requête invalide.",
            422,
            _details_par_champ(erreurs),
        )

    @app.exception_handler(ErreurHttpStarlette)
    async def _erreur_http(requete: Request, exc: ErreurHttpStarlette) -> JSONResponse:
        # Erreurs levées par le framework lui-même (route inconnue, méthode non
        # autorisée) : remises au format unique.
        if _est_portail(requete):
            # Un chemin qui ne matche aucune route du portail est
            # indiscernable d'un jeton mort pour le client : même corps
            # unique. Le reste (405...) sort plat aussi.
            if exc.status_code == 404:
                return _reponse_plate("lien_invalide", MESSAGE_LIEN_MORT, 404)
            return _reponse_plate("erreur_http", str(exc.detail), exc.status_code)
        if exc.status_code == 404:
            return _reponse("introuvable", "Ressource introuvable.", 404)
        return _reponse("erreur_http", str(exc.detail), exc.status_code)

    @app.exception_handler(Exception)
    async def _inattendue(requete: Request, exc: Exception) -> JSONResponse:
        # Filet : ce gestionnaire est monté en dehors du CORS, sa réponse part
        # donc sans en-têtes CORS. Le cas normal est intercepté plus bas dans la
        # pile par le middleware de `app/main.py`.
        return reponse_erreur_interne(
            getattr(requete.state, "request_id", None), requete
        )


def _details_par_champ(erreurs: list[Any]) -> dict[str, Any]:
    """Un message par champ fautif, chemin en pointillé (`lignes.0.nom`)."""
    return {
        ".".join(str(partie) for partie in erreur["loc"][1:]) or "corps": erreur["msg"]
        for erreur in erreurs
    }
