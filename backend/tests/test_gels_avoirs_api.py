"""Le client du registre national des gels (DG Trésor).

Aucun appel réseau : `httpx.MockTransport` joue le Trésor, comme pour
Yousign. Ce fichier dit surtout ce que le client fait QUAND ÇA RATE, parce
que c'est là que se joue sa promesse : une panne du Trésor ne
doit pas bloquer une saisie de dossier, mais elle ne doit pas non plus se
lire comme « aucune correspondance ».

L'EN-TÊTE `User-Agent` EST OBLIGATOIRE depuis le 21/01/2025 - c'est écrit en
rouge dans la documentation de l'API. Un client qui l'oublierait marcherait
en développement contre un bouchon et échouerait en production : d'où le test
qui le vérifie explicitement.
"""

from datetime import date

import httpx
import pytest

from app.services import gels_avoirs_api


def _client(gestionnaire) -> gels_avoirs_api.ClientGelsAvoirs:
    return gels_avoirs_api.ClientGelsAvoirs(
        client=httpx.Client(
            transport=httpx.MockTransport(gestionnaire),
            base_url=gels_avoirs_api.BASE,
        )
    )


def test_l_en_tete_user_agent_part_sur_chaque_appel() -> None:
    """Obligatoire depuis le 21/01/2025. Sans lui, l'API refuse."""
    vus: list[str | None] = []

    def tresor(requete: httpx.Request) -> httpx.Response:
        vus.append(requete.headers.get("user-agent"))
        return httpx.Response(200, text="22/08/2026 07:37:40")

    _client(tresor).derniere_publication_date()

    assert vus and vus[0]
    assert "crm-prospection" in vus[0].lower()


def test_la_date_de_publication_se_lit_au_format_du_tresor() -> None:
    """Le point d'API rend une chaîne « JJ/MM/AAAA hh:mm:ss », pas de l'ISO :
    vérifié contre le service réel."""

    def tresor(requete: httpx.Request) -> httpx.Response:
        assert requete.url.path.endswith("/publication/derniere-publication-date")
        return httpx.Response(200, text="22/08/2026 07:37:40")

    assert _client(tresor).derniere_publication_date() == date(2026, 8, 22)


def test_une_date_illisible_ne_fait_pas_tomber_le_client() -> None:
    """Une source externe change de format sans prévenir. Rendre `None` fait
    que le cron TÉLÉCHARGE quand même, ce qui est le bon repli : mieux vaut un
    import de trop qu'un import manqué."""

    def tresor(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="bientôt")

    assert _client(tresor).derniere_publication_date() is None


def test_le_flux_rend_le_json_du_registre() -> None:
    def tresor(requete: httpx.Request) -> httpx.Response:
        assert requete.url.path.endswith(
            "/publication/derniere-publication-flux-json"
        )
        return httpx.Response(200, json={"Publications": {"PublicationDetail": []}})

    assert "Publications" in _client(tresor).flux()


def test_un_refus_du_tresor_leve_une_erreur_nommee() -> None:
    """Nommée, et non une `HTTPError` nue : c'est le cron qui l'attrape, et il
    doit pouvoir dire « le Trésor a refusé » dans son journal sans exposer une
    trace d'appel réseau."""

    def tresor(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    with pytest.raises(gels_avoirs_api.ErreurRegistreGels):
        _client(tresor).flux()


def test_une_panne_reseau_leve_la_meme_erreur() -> None:
    """Le cron n'a qu'un cas à traiter : « je n'ai pas pu ». Distinguer un 503
    d'un DNS mort ne changerait rien à ce qu'il fait."""

    def tresor(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns", request=requete)

    with pytest.raises(gels_avoirs_api.ErreurRegistreGels):
        _client(tresor).derniere_publication_date()


def test_un_flux_qui_n_est_pas_du_json_leve_aussi() -> None:
    """Le Trésor sert parfois une page d'erreur HTML en 200. La prendre pour
    un registre viderait le miroir."""

    def tresor(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>maintenance</html>")

    with pytest.raises(gels_avoirs_api.ErreurRegistreGels):
        _client(tresor).flux()
