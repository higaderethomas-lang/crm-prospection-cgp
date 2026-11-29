"""Créer le conjoint depuis la fiche ne touche PAS au bilan servi, et un état
civil vide n'atteint jamais la ligne CRM.

Défaut corrigé : après « Créer le conjoint », l'écran retombait sur
« Nouveau prospect », carte « Personne 1 », état civil vide. La cause était
côté front (deux lectures divergentes du même document, corrigées dans
`frontend/src/pages/FicheClient.tsx`). Ces tests verrouillent les deux
hypothèses serveur sur lesquelles cette correction repose, parce qu'elles
sont invisibles depuis le front :

1. la création du conjoint ne change ni le document, ni son horodatage, ni
   son porteur. Le conjoint tout neuf n'est JAMAIS élu porteur du bilan :
   la résolution prend le membre le plus ancien, et l'état
   civil est de toute façon une clé PERSONNELLE, jamais lue chez l'autre ;
2. le rayon d'action d'un enregistrement d'état civil vide. C'est la
   question qui décidait de la gravité du défaut : la sauvegarde
   automatique partait à la première frappe et remplace le document entier.
   Réponse : le vide atterrit dans `donnees.personne1` de la ligne
   PROPRE de la personne, et nulle part ailleurs. Les colonnes CRM
   survivent, leurs miroirs POSENT sur une colonne vide et n'écrasent
   jamais.

Personnages du roster fictif fermé : Patrick Fabre, Géraldine Vasseur.
"""

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Personne
from tests.factories import make_fiche_patrimoniale, make_personne, version_lue

# Le bilan tel qu'une MACHINE le laisse : des objectifs, et rien d'autre.
# C'est ce que pose le seed de démonstration à chaque prospect
# (`app/seed_demo.py`, `assurer_profils_investisseur`), ce qu'écrit un dépôt
# au portail. La ligne existe,
# elle porte un horodatage, et elle ne dit RIEN de l'état civil.
BILAN_MACHINE = {"objectifs": ["Préparer la retraite"]}


def _lire(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale")
    assert reponse.status_code == 200
    return reponse.json()


def test_le_conjoint_cree_d_un_foyer_marie_est_marie_au_meme_regime(
    session: SessionSql, client: TestClient
):
    """Défaut corrigé : Richard « Marié(e), Communauté réduite aux acquêts »,
    Maud créée depuis son foyer : « Sélectionner » aux deux champs. L'état
    civil reste PERSONNEL : la situation et
    le régime se recopient à la création, sans devenir des clés communes, et
    le bilan de Richard n'est pas touché."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    donnees = {
        "situationMatrimoniale": "Marié(e)",
        "regimeMatrimonial": "Communauté réduite aux acquêts",
        "objectifs": ["Préparer la retraite"],
    }
    make_fiche_patrimoniale(session, patrick, dict(donnees))
    session.commit()
    avant = _lire(client, patrick.id)

    reponse = client.post(
        f"/api/v1/personnes/{patrick.id}/foyer/conjoint",
        json={"civilite": "Mme", "nom": "VASSEUR", "prenom": "Géraldine"},
    )
    assert reponse.status_code == 201
    geraldine = _lire(client, uuid.UUID(reponse.json()["personne_id"]))["donnees"]
    assert geraldine["situationMatrimoniale"] == "Marié(e)"
    assert geraldine["regimeMatrimonial"] == "Communauté réduite aux acquêts"
    session.expire_all()
    assert session.get(FichePatrimoniale, patrick.id).donnees == donnees
    assert _lire(client, patrick.id)["updated_at"] == avant["updated_at"]


def test_le_conjoint_d_un_celibataire_ne_recoit_rien(
    session: SessionSql, client: TestClient
):
    """Hors couple, rien à recopier : « Célibataire » ne se transmet pas."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    make_fiche_patrimoniale(session, patrick, {"situationMatrimoniale": "Célibataire"})
    session.commit()
    reponse = client.post(
        f"/api/v1/personnes/{patrick.id}/foyer/conjoint", json={"nom": "VASSEUR"}
    )
    assert reponse.status_code == 201
    assert session.get(FichePatrimoniale, uuid.UUID(reponse.json()["personne_id"])) is None


def test_creer_le_conjoint_ne_change_rien_au_bilan_servi(
    session: SessionSql, client: TestClient
):
    """Le geste forme le foyer et ne touche à aucun bilan.

    Trois choses ne bougent pas, et le front en dépend : `donnees` (l'écran
    garde ce qu'il montre), `updated_at` (le verrou d'écriture ne périme pas
    un écran qui n'a rien fait de mal) et `bilan_personne_id` (le porteur
    reste la personne d'origine). Seule la composition du foyer change."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    make_fiche_patrimoniale(session, patrick, BILAN_MACHINE)
    session.commit()

    avant = _lire(client, patrick.id)

    reponse = client.post(
        f"/api/v1/personnes/{patrick.id}/foyer/conjoint",
        json={"civilite": "Mme", "nom": "Vasseur", "prenom": "Géraldine"},
    )
    assert reponse.status_code == 201

    apres = _lire(client, patrick.id)
    assert apres["donnees"] == avant["donnees"] == BILAN_MACHINE
    assert apres["updated_at"] == avant["updated_at"]
    # Le porteur reste Patrick : c'est le membre le plus ancien du foyer.
    assert apres["bilan_personne_id"] == str(patrick.id)
    assert apres["bilan_partage"] is False
    # Le seul changement : le document nomme désormais deux personnes.
    assert [membre["prenom"] for membre in apres["membres_bilan"]] == [
        "Patrick",
        "Géraldine",
    ]


def test_le_conjoint_tout_neuf_n_est_jamais_le_porteur_du_bilan(
    session: SessionSql, client: TestClient
):
    """Y compris quand la personne d'origine n'a AUCUN bilan.

    Sans bilan rempli d'aucun côté, la résolution du porteur départage par
    ancienneté : le conjoint créé à l'instant est le plus récent, il ne peut
    pas devenir la référence. Servir le bilan (vide) du conjoint à la
    personne d'origine reviendrait à lui montrer une fiche vierge.

    `created_at` posé explicitement : toute la suite tourne dans UNE
    transaction (conftest), et `now()` valant l'heure de début de
    transaction, les deux personnes naîtraient au même instant. Le
    départage retomberait sur l'identifiant, tiré au hasard, et le test
    serait à pile ou face. En production les deux créations sont deux
    requêtes, donc deux transactions, et le conjoint est toujours le plus
    récent : c'est cet écart-là qu'on reproduit."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    patrick.created_at = datetime(2026, 8, 1, 9, 0, tzinfo=timezone.utc)
    session.commit()

    reponse = client.post(
        f"/api/v1/personnes/{patrick.id}/foyer/conjoint",
        json={"civilite": "Mme", "nom": "Vasseur", "prenom": "Géraldine"},
    )
    assert reponse.status_code == 201
    conjointe_id = reponse.json()["personne_id"]

    servie = _lire(client, patrick.id)
    assert servie["bilan_personne_id"] == str(patrick.id)
    assert servie["bilan_personne_id"] != conjointe_id
    # Et la fiche de la conjointe désigne le même porteur : la résolution ne
    # dépend que du foyer, jamais de la porte par laquelle on entre.
    assert _lire(client, uuid.UUID(conjointe_id))["bilan_personne_id"] == str(
        patrick.id
    )


def test_un_etat_civil_vide_enregistre_n_efface_aucune_colonne_crm(
    session: SessionSql, client: TestClient
):
    """Où atterrit un état civil vide, et jusqu'où il va.

    Le scénario est celui de l'écran fautif : la sauvegarde automatique
    part avec un `personne1` vidé et remplace le document entier. Ce qu'il
    faut mesurer, c'est le rayon d'action.

    Il s'arrête à `fiche_patrimoniale.donnees.personne1` de la ligne PROPRE
    de la personne (`personne1` est une clé personnelle). Les
    colonnes de `personne` - celles qui servent aux envois, aux
    anniversaires et aux documents réglementaires - ne bougent pas : les
    miroirs du `PUT` POSENT sur une colonne vide et n'écrasent
    jamais. Un écran vidé abîmait donc le bilan, jamais l'identité."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    patrick.telephone = "06 11 22 33 44"
    patrick.adresse = "12 rue de la Bourse"
    make_fiche_patrimoniale(session, patrick, BILAN_MACHINE)
    session.commit()
    email_crm = patrick.email

    document_vide = {
        **BILAN_MACHINE,
        "personne1": {"nom": "", "prenom": "", "telephone": "", "email": ""},
        "adresse": "",
        "notes": "Rappeler lundi",
    }
    reponse = client.put(
        f"/api/v1/personnes/{patrick.id}/fiche-patrimoniale",
        json={"donnees": document_vide, **version_lue(client, patrick.id)},
    )
    assert reponse.status_code == 200

    session.expire_all()
    relue = session.get(Personne, patrick.id)
    assert relue.nom == "FABRE"
    assert relue.prenom == "Patrick"
    assert relue.telephone == "06 11 22 33 44"
    assert relue.email == email_crm
    assert relue.adresse == "12 rue de la Bourse"
    # Le bilan, lui, porte bien ce qui a été envoyé : c'est un PUT, il
    # remplace. C'est LÀ que se logeait le dégât, et nulle part ailleurs.
    assert session.get(FichePatrimoniale, patrick.id).donnees["personne1"] == {
        "nom": "",
        "prenom": "",
        "telephone": "",
        "email": "",
    }
