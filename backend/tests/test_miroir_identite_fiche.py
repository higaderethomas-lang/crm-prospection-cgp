"""Corriger le nom ou le prénom sur la fiche corrige le pipe.

Défaut constaté : le conseiller rectifie le prénom dans l'état civil de la
fiche, et la carte du pipe continue d'afficher l'ancien. Le miroir du PUT
recopiait la date de naissance, l'email, le téléphone et l'adresse, jamais
l'identité.

SEULE EXCEPTION à la règle « le bilan pose, il n'écrase jamais » : ici il
écrase. La fiche est l'endroit où le conseiller corrige une identité, et une
identité fausse qui survit à sa correction finit sur un bulletin de
souscription. Les autres colonnes se posent une fois et viennent d'ailleurs
(import, portail, lecture de pièce) ; celle-ci se relit et se retape.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from tests.factories import make_personne


def _ecrire(
    client: TestClient, personne_id: uuid.UUID, donnees: dict
) -> None:
    """Le PUT de la fiche exige le verrou optimiste : on relit d'abord, comme
    l'écran le fait."""
    lu = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale")
    assert lu.status_code == 200, lu.text
    corps = lu.json()
    reponse = client.put(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale",
        json={
            "donnees": donnees,
            "updated_at": corps["updated_at"],
            "bilan_personne_id": corps["bilan_personne_id"],
        },
    )
    assert reponse.status_code == 200, reponse.text


def test_le_prenom_corrige_sur_la_fiche_descend_sur_la_ligne_crm(
    session: SessionSql, client: TestClient
) -> None:
    """Le cas vécu : la ligne CRM porte les trois prénoms d'état civil, le
    conseiller ne garde que le prénom d'usage sur la fiche."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal, Michel, Eugène")

    _ecrire(client, personne.id, {"personne1": {"nom": "Lambert", "prenom": "Pascal"}})

    session.refresh(personne)
    assert personne.prenom == "Pascal"


def test_le_nom_corrige_descend_aussi(session: SessionSql, client: TestClient) -> None:
    personne = make_personne(session, nom="Lambart", prenom="Pascal")

    _ecrire(client, personne.id, {"personne1": {"nom": "Lambert", "prenom": "Pascal"}})

    session.refresh(personne)
    assert personne.nom == "LAMBERT"


def test_une_fiche_muette_n_efface_pas_l_identite(
    session: SessionSql, client: TestClient
) -> None:
    """Une fiche qui ne porte pas d'état civil n'est pas une identité vide :
    c'est une fiche qui parle d'autre chose. La règle vaut pour tous les
    miroirs, l'exception porte sur l'écrasement, pas sur l'effacement."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    _ecrire(client, personne.id, {"objectifs": ["Préparer la retraite"]})

    session.refresh(personne)
    assert (personne.nom, personne.prenom) == ("LAMBERT", "Pascal")


def test_un_champ_vide_n_efface_pas(session: SessionSql, client: TestClient) -> None:
    """Même règle qu'une fiche muette : un conseiller qui vide la case ne
    demande pas une personne sans nom, il est en train de retaper."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    _ecrire(client, personne.id, {"personne1": {"nom": "", "prenom": "   "}})

    session.refresh(personne)
    assert (personne.nom, personne.prenom) == ("LAMBERT", "Pascal")


def test_les_autres_prenoms_ne_descendent_pas(
    session: SessionSql, client: TestClient
) -> None:
    """`personne.prenom` est le prénom d'USAGE, celui des listes et de la
    recherche. Les prénoms d'état civil restent au bilan, ils ne servent
    qu'aux documents : les concaténer ferait réapparaître exactement ce que
    le conseiller venait de corriger."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    _ecrire(
        client, personne.id,
        {"personne1": {"nom": "Lambert", "prenom": "Pascal", "autresPrenoms": "Michel, Eugène"}},
    )

    session.refresh(personne)
    assert personne.prenom == "Pascal"


def test_le_conjoint_du_foyer_n_est_pas_touche(
    session: SessionSql, client: TestClient
) -> None:
    """`personne1` est une clé PERSONNELLE : elle porte l'identité de celui
    dont on écrit la fiche, jamais celle de l'autre membre du foyer."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    conjoint = make_personne(session, nom="Clement", prenom="Serge")

    _ecrire(client, personne.id, {"personne1": {"nom": "Lambert", "prenom": "Pierre"}})

    session.refresh(conjoint)
    assert (conjoint.nom, conjoint.prenom) == ("CLEMENT", "Serge")
    assert session.get(Personne, personne.id).prenom == "Pierre"


# --- Civilité, profession, employeur -------------------------------------
#
# Saisies au bilan, elles restaient nulles sur la ligne CRM. Même règle que
# les coordonnées (`_pose_ou_corrige`) : le bilan pose sur une colonne vide,
# corrige ce qu'il avait posé, n'écrase jamais un autre canal (import).


def test_civilite_profession_et_employeur_descendent_sur_la_ligne_crm(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Mercier", prenom="Claude")

    _ecrire(client, personne.id, {"personne1": {
        "nom": "Mercier", "prenom": "Claude", "civilite": "M.",
        "profession": "Avocat associé", "employeur": "Mercier et Associés",
    }})

    session.refresh(personne)
    assert (personne.civilite, personne.profession, personne.entreprise) == (
        "M.", "Avocat associé", "Mercier et Associés",
    )


def test_le_bilan_ne_pose_que_sur_une_colonne_vide(
    session: SessionSql, client: TestClient
) -> None:
    """Pour la civilité, la profession et
    l'entreprise, le bilan n'écrit QUE dans une colonne vide. Il ne sait pas
    distinguer sa propre saisie d'une valeur pré-remplie depuis le CRM et
    enregistrée telle quelle (aller-retour ci-dessous)."""
    personne = make_personne(session, nom="Mercier", prenom="Claude")
    _ecrire(client, personne.id, {"personne1": {"civilite": "Mme", "profession": "Avocat"}})

    _ecrire(client, personne.id, {"personne1": {"civilite": "M.", "profession": "Avocat associé"}})

    session.refresh(personne)
    assert (personne.civilite, personne.profession) == ("Mme", "Avocat")


def test_l_aller_retour_du_pre_remplissage_n_ecrase_pas_l_import(
    session: SessionSql, client: TestClient
) -> None:
    """L'import pose « Orme Industrie » ; le bilan s'enregistre avec la
    valeur pré-remplie, puis le conseiller tape autre chose. Le
    bilan se croyait auteur de la colonne et écrasait l'import."""
    personne = make_personne(session, nom="Deschamps", prenom="Samuel")
    personne.entreprise = "Orme Industrie"
    personne.profession = "Gérant"
    personne.civilite = "M."
    session.flush()
    _ecrire(client, personne.id, {"personne1": {
        "employeur": "Orme Industrie", "profession": "Gérant", "civilite": "M.",
    }})

    _ecrire(client, personne.id, {"personne1": {
        "employeur": "Beta", "profession": "Associé", "civilite": "Mme",
    }})

    session.refresh(personne)
    assert (personne.entreprise, personne.profession, personne.civilite) == (
        "Orme Industrie", "Gérant", "M.",
    )


def test_l_entreprise_posee_par_un_autre_canal_n_est_pas_ecrasee(
    session: SessionSql, client: TestClient
) -> None:
    """L'import a posé l'entreprise ; un bilan qui ne la portait pas avant
    ne la remplace pas d'office."""
    personne = make_personne(session, nom="Deschamps", prenom="Samuel")
    personne.entreprise = "Orme Industrie"
    session.flush()

    _ecrire(client, personne.id, {"personne1": {"employeur": "Autre SA"}})

    session.refresh(personne)
    assert personne.entreprise == "Orme Industrie"


def test_une_civilite_hors_vocabulaire_ne_descend_pas(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Mercier", prenom="Claude")

    _ecrire(client, personne.id, {"personne1": {"civilite": "Maître"}})

    session.refresh(personne)
    assert personne.civilite is None


def test_la_fiche_relue_porte_l_entreprise_du_lead(
    session: SessionSql, client: TestClient
) -> None:
    """Le front pré-remplit « Employeur / Entreprise » depuis la ligne CRM :
    la lecture la sert."""
    personne = make_personne(session, nom="Deschamps", prenom="Samuel")
    personne.entreprise = "Orme Industrie"
    session.flush()

    lu = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()

    assert lu["personne"]["entreprise"] == "Orme Industrie"
