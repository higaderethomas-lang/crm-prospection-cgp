"""L'attribution s'ancre sur l'IDENTITÉ d'un membre, pas sur un rang.

Le défaut que ces tests portent : l'attribution est rangée dans la moitié
COMMUNE du bilan, son sens se lisait dans la moitié PERSONNELLE. Les deux
blocs d'état civil (`personne1`, `personne2`) sont propres à chaque ligne,
donc `personne1` désignait deux personnes différentes selon la fiche
ouverte.

Ce que le serveur doit servir pour que l'écran s'en sorte : **les membres du
bilan, dans un ordre qui ne dépend pas de la fiche par laquelle on entre**,
avec de quoi les nommer (le CRM, pas le texte libre du bilan) et de quoi
faire les totaux du foyer (le revenu de chacun, lu sur SA ligne).

Roster fictif fermé : Géraldine et Pierre Vasseur.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne


def _couple(session: SessionSql) -> tuple:
    geraldine = make_personne(
        session, statut="client", nom="Vasseur", prenom="Géraldine"
    )
    geraldine.civilite = "Mme"
    pierre = make_personne(session, statut="prospect", nom="Vasseur", prenom="Pierre")
    pierre.civilite = "M."
    make_foyer(session, geraldine, pierre)
    session.flush()
    return geraldine, pierre


def _bilan(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale")
    assert reponse.status_code == 200
    return reponse.json()


def test_les_deux_fiches_servent_les_memes_membres_dans_le_meme_ordre(
    client: TestClient, session: SessionSql
) -> None:
    """La clé de tout : l'ordre des membres est celui du FOYER. S'il dépendait
    de la fiche ouverte, `personne1` désignerait encore deux personnes."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(
        session,
        geraldine,
        {
            "personne1": {"prenom": "Géraldine", "civilite": "Mme"},
            "liquidites": "20000",
            "liquiditesPersonne1": "50000",
            "liquiditesPersonne2": "300000",
        },
    )
    session.commit()

    vu_de_geraldine = _bilan(client, geraldine.id)
    vu_de_pierre = _bilan(client, pierre.id)

    assert vu_de_geraldine["membres_bilan"] == vu_de_pierre["membres_bilan"]
    identifiants = [m["personne_id"] for m in vu_de_geraldine["membres_bilan"]]
    # Le porteur du bilan en tête : le document vit sur SA ligne, ses clés
    # positionnelles se lisent contre lui.
    assert identifiants == [str(geraldine.id), str(pierre.id)]
    assert [m["prenom"] for m in vu_de_geraldine["membres_bilan"]] == [
        "Géraldine",
        "Pierre",
    ]


def test_les_membres_sont_nommes_par_le_crm_jamais_par_le_texte_du_bilan(
    client: TestClient, session: SessionSql
) -> None:
    """Le bloc texte « Personne 2 » d'une fiche peut porter « Jeanne » :
    l'argent du foyer ne doit pas s'afficher attribué à quelqu'un qui n'en
    fait pas partie."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(
        session,
        geraldine,
        {
            "personne1": {"prenom": "Géraldine", "civilite": "Mme"},
            "personne2": {"prenom": "Jeanne", "civilite": "Mme"},
            "liquidites": "20000",
        },
    )
    session.commit()

    membres = _bilan(client, geraldine.id)["membres_bilan"]

    assert [m["prenom"] for m in membres] == ["Géraldine", "Pierre"]
    assert [m["civilite"] for m in membres] == ["Mme", "M."]


def test_le_revenu_de_chaque_membre_vient_de_SA_ligne(
    client: TestClient, session: SessionSql
) -> None:
    """« Revenus annuels foyer » vaut -11 400 € en rouge sur une fiche et
    54 K€ en vert sur l'autre, parce qu'il somme deux blocs d'état civil
    personnels. Le revenu d'un membre est sur sa propre ligne : c'est de là
    qu'il se lit, et il vaut la même chose des deux côtés."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(
        session,
        geraldine,
        {
            "personne1": {"prenom": "Géraldine", "revenuAnnuel": "45000"},
            "liquidites": "20000",
        },
    )
    make_fiche_patrimoniale(
        session,
        pierre,
        {"personne1": {"prenom": "Pierre", "revenuAnnuel": "65000"}},
    )
    session.commit()

    vu_de_geraldine = _bilan(client, geraldine.id)
    vu_de_pierre = _bilan(client, pierre.id)

    revenus = {
        m["personne_id"]: m["revenu_annuel"] for m in vu_de_geraldine["membres_bilan"]
    }
    assert revenus == {str(geraldine.id): "45000", str(pierre.id): "65000"}
    assert vu_de_pierre["membres_bilan"] == vu_de_geraldine["membres_bilan"]


def test_sans_foyer_la_liste_ne_porte_que_la_personne(
    client: TestClient, session: SessionSql
) -> None:
    """Une fiche sans foyer garde son conjoint saisi à la main : rien à
    ancrer, l'écran retombe sur les deux blocs d'état civil."""
    seule = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    session.commit()

    servie = _bilan(client, seule.id)

    assert [m["personne_id"] for m in servie["membres_bilan"]] == [str(seule.id)]


def test_le_choix_en_attente_laisse_chacun_sur_sa_ligne(
    client: TestClient, session: SessionSql
) -> None:
    """Tant que le conseiller n'a pas tranché, rien n'est partagé : chaque
    fiche est son propre document, et c'est SON porteur qui ouvre la liste."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "20000"})
    make_fiche_patrimoniale(session, pierre, {"liquidites": "80000"})
    session.commit()

    vu_de_geraldine = _bilan(client, geraldine.id)
    vu_de_pierre = _bilan(client, pierre.id)

    assert vu_de_geraldine["choix_bilan_requis"] is True
    assert vu_de_geraldine["membres_bilan"][0]["personne_id"] == str(geraldine.id)
    assert vu_de_pierre["membres_bilan"][0]["personne_id"] == str(pierre.id)
