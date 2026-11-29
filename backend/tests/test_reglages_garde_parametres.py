"""Hypothèses du bilan : écriture réservée au pilotage de la conformité du
cabinet OU à son titulaire (le titulaire a au moins les droits de ses
employés)."""

from datetime import timedelta

import pytest
import sqlalchemy as sa

from app.models.organisation import UtilisateurCabinet
from tests.factories import make_cabinet

ROUTES = (
    (
        "/api/v1/reglages/parametres-bilan",
        {"parametres": {"retraite": {"rendement_annuel_pct": 4.5}}},
    ),
)


def _rattachement(session, utilisateur_dev, **valeurs) -> None:
    """Le compte de dev est TITULAIRE de son cabinet
    (`seed_dev`) : un test de conseiller simple le rétrograde ici."""
    session.execute(
        sa.update(UtilisateurCabinet)
        .where(UtilisateurCabinet.utilisateur_id == utilisateur_dev.id)
        .values(**valeurs)
    )
    session.flush()


@pytest.mark.parametrize(("route", "corps"), ROUTES)
def test_un_conseiller_simple_est_refuse(client, session, utilisateur_dev, route, corps):
    _rattachement(session, utilisateur_dev, role="conseiller")
    reponse = client.put(route, json=corps)
    assert reponse.status_code == 403, reponse.text
    assert reponse.json()["erreur"]["code"] == "acces_interdit"


@pytest.mark.parametrize(("route", "corps"), ROUTES)
def test_le_pilotage_ecrit(client, session, utilisateur_dev, route, corps):
    _rattachement(session, utilisateur_dev, responsable_conformite=True)
    assert client.put(route, json=corps).status_code == 200


@pytest.mark.parametrize(("route", "corps"), ROUTES)
def test_le_titulaire_ecrit(client, session, utilisateur_dev, route, corps):
    _rattachement(session, utilisateur_dev, role="titulaire")
    assert client.put(route, json=corps).status_code == 200


def _titulaire_d_un_autre_cabinet(session, utilisateur_dev) -> None:
    """Rattache l'utilisateur comme titulaire d'un SECOND cabinet, posé APRÈS
    son rattachement de seed (le plus ancien, celui que `mentions_legales.
    cabinet_de` retient comme cible du PUT). Le rattachement de seed reste un
    conseiller simple, inchangé.

    `created_at` du second rattachement est posé EXPLICITEMENT au-delà de
    celui du rattachement de seed, lu en base : dans la même transaction de
    test, `now()` peut être figé au même instant pour les deux lignes, et le
    tie-break de `cabinet_de` (`order_by(created_at, nom)`) retomberait alors
    sur `Cabinet.nom` - aléatoire, puisque `make_cabinet` le suffixe d'un hex.
    Sans cette valeur explicite, le test serait non déterministe."""
    _rattachement(session, utilisateur_dev, role="conseiller")
    created_le_seed = session.execute(
        sa.select(UtilisateurCabinet.created_at).where(
            UtilisateurCabinet.utilisateur_id == utilisateur_dev.id
        )
    ).scalar_one()
    autre_cabinet = make_cabinet(session)
    session.add(
        UtilisateurCabinet(
            utilisateur_id=utilisateur_dev.id,
            cabinet_id=autre_cabinet.id,
            role="titulaire",
            created_at=created_le_seed + timedelta(days=1),
        )
    )
    session.flush()


@pytest.mark.parametrize(("route", "corps"), ROUTES)
def test_le_titulaire_d_un_autre_cabinet_est_refuse(
    client, session, utilisateur_dev, route, corps
):
    """Fixe le filtre `cabinet_id` de `exiger_pilotage_ou_titulaire` contre
    une régression : être titulaire d'UN cabinet ne doit pas ouvrir
    l'écriture sur les réglages d'un AUTRE, où l'utilisateur n'est que
    conseiller."""
    _titulaire_d_un_autre_cabinet(session, utilisateur_dev)
    reponse = client.put(route, json=corps)
    assert reponse.status_code == 403, reponse.text
    assert reponse.json()["erreur"]["code"] == "acces_interdit"


LECTURES = ("/api/v1/referentiel/bilan",)


@pytest.mark.parametrize("route", LECTURES)
def test_la_lecture_dit_non_modifiable_au_conseiller(client, session, utilisateur_dev, route):
    _rattachement(session, utilisateur_dev, role="conseiller")
    assert client.get(route).json()["modifiable"] is False


@pytest.mark.parametrize("route", LECTURES)
def test_la_lecture_dit_modifiable_au_pilotage(client, session, utilisateur_dev, route):
    _rattachement(session, utilisateur_dev, responsable_conformite=True)
    assert client.get(route).json()["modifiable"] is True


@pytest.mark.parametrize("route", LECTURES)
def test_la_lecture_dit_modifiable_au_titulaire(client, session, utilisateur_dev, route):
    _rattachement(session, utilisateur_dev, role="titulaire")
    assert client.get(route).json()["modifiable"] is True


@pytest.mark.parametrize("route", LECTURES)
def test_titulaire_ailleurs_ne_rend_pas_modifiable(client, session, utilisateur_dev, route):
    _titulaire_d_un_autre_cabinet(session, utilisateur_dev)
    assert client.get(route).json()["modifiable"] is False


@pytest.mark.parametrize(("route", "corps"), ROUTES)
def test_l_ecriture_rend_modifiable(client, session, utilisateur_dev, route, corps):
    """Le front écrit la réponse du PUT dans le cache du GET : sans ce champ,
    l'indicateur disparaîtrait après un enregistrement."""
    _rattachement(session, utilisateur_dev, role="titulaire")
    assert client.put(route, json=corps).json()["modifiable"] is True
