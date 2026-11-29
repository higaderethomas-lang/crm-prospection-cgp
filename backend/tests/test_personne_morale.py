"""La société est une PERSONNE MORALE, rattachée à son dirigeant.

À partir des sociétés du patrimoine professionnel, un bouton crée une
fiche société et une double liaison entre le dirigeant et sa société.
C'est sur la société que passent les ordres et les contrats, et que se
fait la conformité.

DEUX COLONNES SUR `personne`, pas une table à part. Les modules du back
pendent déjà à `personne` ; une société qui en est une hérite du pipe,
du dossier réglementaire et du dépôt de pièces sans une ligne de plus.
"""

import uuid

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import BeneficiaireEffectif, Personne
from tests.factories import make_foyer, make_personne


def _creer(client: TestClient, dirigeant_id: uuid.UUID, **corps):
    return client.post(
        f"/api/v1/personnes/{dirigeant_id}/societes",
        json={"nom": "Bellerive Gestion", **corps},
    )


def test_la_societe_nait_morale_et_prospect(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _creer(client, dirigeant.id)

    assert reponse.status_code == 201, reponse.text
    societe = session.get(Personne, uuid.UUID(reponse.json()["personne_id"]))
    assert societe is not None
    assert societe.nature == "morale"
    # Prospect et AUCUNE opportunité : la société existe, elle n'est pas
    # encore une affaire qu'on travaille (même règle que le conjoint).
    assert societe.statut == "prospect"


def test_la_liaison_va_dans_LES_DEUX_SENS(
    session: SessionSql, client: TestClient
) -> None:
    """Le coeur de la demande. Une seule colonne porte les deux sens : elles
    ne peuvent donc pas se contredire."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _creer(client, dirigeant.id)
    societe_id = uuid.UUID(reponse.json()["personne_id"])

    # Aller : la société nomme son dirigeant.
    assert session.get(Personne, societe_id).dirigeant_id == dirigeant.id
    # Retour : le dirigeant retrouve la sienne.
    liste = client.get(f"/api/v1/personnes/{dirigeant.id}/societes").json()
    assert [s["id"] for s in liste] == [str(societe_id)]


def test_le_conjoint_VOIT_la_societe_du_foyer_et_n_en_cree_pas_un_double(
    session: SessionSql, client: TestClient
) -> None:
    """Le bouton « créer la fiche société » ne doit pas créer de fiches en
    double.

    Le patrimoine professionnel est saisi dans un bilan COMMUN au foyer :
    la même ligne d'audit se lit des deux fiches. Filtrée sur le
    seul dirigeant, la liste répondait « aucune société » chez le conjoint,
    dont le bouton proposait alors de la CRÉER.
    """
    bernard = make_personne(session, nom="Lambert", prenom="Pascal")
    tama = make_personne(session, nom="Vidal", prenom="Sylvie")
    make_foyer(session, bernard, tama)

    creee = _creer(client, bernard.id, societe_origine_id="ligne-1")
    societe_id = creee.json()["personne_id"]

    # La fiche du conjoint la voit, elle n'a donc rien à créer.
    liste = client.get(f"/api/v1/personnes/{tama.id}/societes").json()
    assert [s["id"] for s in liste] == [societe_id]
    # Et si le conseiller clique quand même, le doublon est refusé.
    double = _creer(client, tama.id, societe_origine_id="ligne-1")
    assert double.status_code == 409
    assert double.json()["erreur"]["code"] == "societe_deja_creee"


def test_hors_foyer_chacun_ne_voit_que_les_siennes(
    session: SessionSql, client: TestClient
) -> None:
    """Le partage s'arrête au foyer : deux clients sans lien ne se prêtent
    pas leurs sociétés."""
    lambert = make_personne(session, nom="Lambert", prenom="Pascal")
    vidal = make_personne(session, nom="Vidal", prenom="Sylvie")

    _creer(client, lambert.id, societe_origine_id="ligne-1")

    assert client.get(f"/api/v1/personnes/{vidal.id}/societes").json() == []
    # Et la ligne d'audit d'un autre foyer ne bloque pas sa création.
    assert _creer(client, vidal.id, societe_origine_id="ligne-1").status_code == 201


def test_la_societe_suit_le_cabinet_et_le_conseiller_du_dirigeant(
    session: SessionSql, client: TestClient
) -> None:
    """Une société conseillée par quelqu'un d'autre que celui qui la saisit
    sortirait du périmètre de son auteur."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _creer(client, dirigeant.id)

    societe = session.get(Personne, uuid.UUID(reponse.json()["personne_id"]))
    assert societe.cabinet_id == dirigeant.cabinet_id
    assert societe.conseiller_id == dirigeant.conseiller_id


def test_deux_clics_ne_font_pas_deux_societes(
    session: SessionSql, client: TestClient
) -> None:
    """La seconde serait invisible du dirigeant et porterait ses propres
    contrats : le doublon se refuse, il ne se répare pas."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    _creer(client, dirigeant.id, societe_origine_id="ligne-1")

    seconde = _creer(client, dirigeant.id, societe_origine_id="ligne-1")

    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "societe_deja_creee"


def test_deux_lignes_d_audit_font_bien_deux_societes(
    session: SessionSql, client: TestClient
) -> None:
    """Le garde ne bloque que le MÊME contrat : un dirigeant a souvent une
    holding et son exploitation."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    _creer(client, dirigeant.id, societe_origine_id="ligne-1")

    seconde = _creer(client, dirigeant.id, societe_origine_id="ligne-2")

    assert seconde.status_code == 201, seconde.text


def test_une_societe_ne_dirige_pas_une_societe(
    session: SessionSql, client: TestClient
) -> None:
    """La chaîne de participations se décrit dans l'audit (« en direct ou via
    une holding »), elle ne s'empile pas en fiches."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = uuid.UUID(_creer(client, dirigeant.id).json()["personne_id"])

    reponse = _creer(client, societe_id)

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "dirigeant_invalide"


def test_toutes_les_personnes_existantes_sont_physiques(
    session: SessionSql,
) -> None:
    """La colonne arrive avec un défaut : aucune fiche d'avant ne devient
    une société par accident."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    assert personne.nature == "physique"
    assert personne.dirigeant_id is None


def test_supprimer_le_dirigeant_ne_supprime_pas_la_societe(
    session: SessionSql, client: TestClient
) -> None:
    """SET NULL et non CASCADE : la société porte des contrats et une
    conformité qui lui sont propres, elle survit à son dirigeant."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = uuid.UUID(_creer(client, dirigeant.id).json()["personne_id"])

    session.execute(sa.delete(Personne).where(Personne.id == dirigeant.id))
    session.flush()

    societe = session.get(Personne, societe_id)
    assert societe is not None
    assert societe.dirigeant_id is None


def test_hors_perimetre_404(session: SessionSql, client: TestClient) -> None:
    reponse = _creer(client, uuid.uuid4())

    assert reponse.status_code == 404


# --- Le dirigeant est DÉJÀ bénéficiaire effectif à la création : il ne
# doit jamais y avoir zéro bénéficiaire effectif. ----------------------------


def test_le_dirigeant_est_deja_beneficiaire_effectif_a_la_creation(
    session: SessionSql, client: TestClient
) -> None:
    """La liste n'est jamais vide juste après la création : le dirigeant y
    pose sa liaison dans la MÊME transaction que la société."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _creer(client, dirigeant.id)

    societe_id = uuid.UUID(reponse.json()["personne_id"])
    assert session.execute(
        sa.select(sa.func.count()).select_from(BeneficiaireEffectif)
        .where(BeneficiaireEffectif.societe_id == societe_id)
    ).scalar_one() == 1
    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()
    assert len(liste) == 1
    assert liste[0]["personne_id"] == str(dirigeant.id)
    # Non connue à la création : un zéro affirmerait une absence de
    # détention (commentaire de la colonne).
    assert liste[0]["part_detenue"] is None


def test_le_beneficiaire_dirigeant_porte_ses_informations_lues_a_la_source(
    session: SessionSql, client: TestClient
) -> None:
    """Aucune recopie : la liaison pointe la personne du dirigeant, donc son
    identité se lit à SA fiche et ne peut pas diverger."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    dirigeant.telephone = "0601020304"
    session.commit()

    reponse = _creer(client, dirigeant.id)

    societe_id = uuid.UUID(reponse.json()["personne_id"])
    [ligne] = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()
    assert ligne["nom"] == dirigeant.nom
    assert ligne["prenom"] == dirigeant.prenom
    assert ligne["email"] == dirigeant.email
    assert ligne["telephone"] == dirigeant.telephone

    # Une correction sur SA fiche se répercute ici, preuve qu'il n'y a
    # qu'une seule vérité.
    dirigeant.telephone = "0699887766"
    session.commit()
    [ligne_a_jour] = client.get(
        f"/api/v1/personnes/{societe_id}/beneficiaires"
    ).json()
    assert ligne_a_jour["telephone"] == "0699887766"
