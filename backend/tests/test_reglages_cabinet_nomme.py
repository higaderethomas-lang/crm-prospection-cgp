"""Les réglages « Tout le cabinet » nomment
le cabinet qu'ils règlent.

Un utilisateur rattaché à plusieurs cabinets règle celui de
`mentions_legales.cabinet_de`, sans qu'aucun écran ne le nomme : le
titulaire d'un autre cabinet lisait « seul le titulaire peut modifier »
sur la carte Yousign, qui visait en fait le Cabinet de développement. Chaque
lecture sert donc `cabinet_nom`, le même cabinet que l'écriture viserait."""

import pytest

from app.services import mentions_legales

LECTURES = (
    "/api/v1/referentiel/bilan",
    "/api/v1/reglages/yousign",
)


@pytest.mark.parametrize("route", LECTURES)
def test_la_lecture_nomme_le_cabinet_regle(client, session, utilisateur_dev, route):
    attendu = mentions_legales.cabinet_de(session, utilisateur_dev).nom
    reponse = client.get(route)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["cabinet_nom"] == attendu


