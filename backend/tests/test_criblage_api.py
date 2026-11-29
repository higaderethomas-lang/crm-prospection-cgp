"""Les deux routes du criblage : lire l'état, statuer une correspondance.

CE QUE CES ROUTES DOIVENT REFUSER, et c'est là que se joue la doctrine :

- **statuer sans motif** : une levée sans motif ne se relit pas, et c'est
  elle qu'un contrôleur viendra lire ;
- **repasser une correspondance « à lever »** : on lève ou on retient, on ne
  revient pas à l'indécision. Corriger une erreur d'appréciation, c'est
  statuer autrement, avec un nouveau motif - et l'ancien reste au journal
  d'audit de la ligne ;
- **sortir du périmètre** : une correspondance de gel est la donnée la plus
  sensible du CRM.
"""

import uuid

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import CriblageCorrespondance
from app.services import criblage
from app.services.horloge import aujourdhui_paris
from tests.factories import make_personne
import pytest

pytestmark = pytest.mark.usefixtures("registre_vierge")


def _armer(session: SessionSql, nom: str = "LAMBERT", prenom: str = "Pascal") -> None:
    criblage.remplacer_le_registre(
        session,
        {
            "Publications": {
                "DatePublication": aujourdhui_paris().isoformat(),
                "PublicationDetail": [
                    {
                        "IdRegistre": 4240,
                        "Nature": "Personne physique",
                        "Nom": nom,
                        "RegistreDetail": [
                            {
                                "TypeChamp": "PRENOM",
                                "Valeur": [{"Prenom": prenom}],
                            },
                            {
                                "TypeChamp": "MOTIFS",
                                "Valeur": [{"Motifs": "Gel européen."}],
                            },
                        ],
                    }
                ],
            }
        },
    )


def test_l_etat_du_criblage_se_lit_avec_ses_correspondances(
    session: SessionSql, client: TestClient
) -> None:
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = client.get(f"/api/v1/personnes/{personne.id}/criblage")

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "correspondance_a_lever"
    assert corps["registre_disponible"] is True
    assert len(corps["correspondances"]) == 1
    trouvee = corps["correspondances"][0]
    assert trouvee["nom_registre"] == "LAMBERT"
    assert trouvee["statut"] == "a_lever"
    # Le MOTIF du registre descend : une correspondance sans lui ne se lève
    # pas en connaissance de cause.
    assert "Gel européen." in trouvee["motifs_registre"]


def test_un_registre_jamais_charge_le_dit(
    session: SessionSql, client: TestClient
) -> None:
    """Jamais « aucune correspondance » sur une base vide : ce serait un feu
    vert sur une absence d'information."""
    personne = make_personne(session, nom="Guillot", prenom="Bruno")

    corps = client.get(f"/api/v1/personnes/{personne.id}/criblage").json()

    assert corps["etat"] == "indisponible"
    assert corps["registre_disponible"] is False


def test_lever_une_correspondance_avec_son_motif(
    session: SessionSql, client: TestClient
) -> None:
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "levee", "motif": "Homonyme, né en 1944, pièce au dossier"},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "levee"
    assert reponse.json()["statue_par_nom"]
    apres = client.get(f"/api/v1/personnes/{personne.id}/criblage").json()
    assert apres["etat"] == "aucune_correspondance"


def test_retenir_une_correspondance_rend_l_etat_le_plus_grave(
    session: SessionSql, client: TestClient
) -> None:
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()

    client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "retenue", "motif": "Identité confirmée, date et lieu"},
    )

    apres = client.get(f"/api/v1/personnes/{personne.id}/criblage").json()
    assert apres["etat"] == "correspondance_retenue"


def test_statuer_sans_motif_est_refuse(
    session: SessionSql, client: TestClient
) -> None:
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "levee", "motif": "  "},
    )

    assert reponse.status_code == 422, reponse.text


@pytest.mark.parametrize(
    "motif",
    [".", "Homonyme", "1944-01-19 / 1950-02-01", "x" * 25, "Homonyme. " + "a" * 400],
    ids=["un_point", "un_mot", "sans_mot", "un_seul_mot_long", "plus_de_400"],
)
def test_un_motif_qui_ne_dit_rien_est_refuse(
    session: SessionSql, client: TestClient, motif: str
) -> None:
    """Un motif « . » levait une correspondance forte. Vingt caractères et deux mots
    au moins, quatre cents au plus."""
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "levee", "motif": motif},
    )

    assert reponse.status_code == 422, reponse.text
    session.refresh(ligne)
    assert ligne.statut == "a_lever"


def test_on_ne_repasse_pas_une_correspondance_a_lever(
    session: SessionSql, client: TestClient
) -> None:
    """On lève ou on retient, on ne revient pas à l'indécision. Corriger une
    appréciation, c'est statuer autrement, avec un nouveau motif."""
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "a_lever", "motif": "je remets à plus tard"},
    )

    assert reponse.status_code == 422, reponse.text


def test_une_correspondance_deja_statuee_se_corrige(
    session: SessionSql, client: TestClient
) -> None:
    """Une levée n'est pas définitive : un élément nouveau peut la renverser,
    et l'interdire pousserait à contourner l'outil."""
    _armer(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    client.get(f"/api/v1/personnes/{personne.id}/criblage")
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalars().one()
    client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "levee", "motif": "Homonyme apparent, date différente"},
    )

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{ligne.id}/statut",
        json={"statut": "retenue", "motif": "Passeport reçu, identité confirmée"},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["motif"] == "Passeport reçu, identité confirmée"


def test_une_correspondance_inconnue_rend_404(client: TestClient) -> None:
    reponse = client.post(
        f"/api/v1/criblage/correspondances/{uuid.uuid4()}/statut",
        json={"statut": "levee", "motif": "Homonyme, date de naissance différente"},
    )

    assert reponse.status_code == 404


def test_une_personne_hors_perimetre_rend_404(client: TestClient) -> None:
    reponse = client.get(f"/api/v1/personnes/{uuid.uuid4()}/criblage")

    assert reponse.status_code == 404


def test_la_date_de_publication_du_registre_est_servie(
    session: SessionSql, client: TestClient
) -> None:
    """Le conseiller doit pouvoir dire CONTRE QUOI il a criblé, et de quand
    cela datait : c'est la moitié de la preuve."""
    _armer(session)
    personne = make_personne(session, nom="Guillot", prenom="Bruno")

    corps = client.get(f"/api/v1/personnes/{personne.id}/criblage").json()

    assert corps["publication_le"] == aujourdhui_paris().isoformat()
    # `services/criblage.py` pose `importe_le=aujourdhui_paris()` : comparer a
    # `date.today()` faisait rougir ce test entre 22h UTC et minuit, ou le
    # fuseau du runner a un jour de retard sur Paris.
    assert corps["importe_le"] == aujourdhui_paris().isoformat()


def test_statuer_rend_la_ligne_statuee_pas_la_premiere(
    session: SessionSql, client: TestClient
) -> None:
    """L'ordre de service est `trouve_le desc, id desc` : statuer une autre
    ligne que la première doit rendre CELLE-LÀ, pas la tête de liste."""
    criblage.remplacer_le_registre(
        session,
        {
            "Publications": {
                "DatePublication": aujourdhui_paris().isoformat(),
                "PublicationDetail": [
                    {
                        "IdRegistre": 4240,
                        "Nature": "Personne physique",
                        "Nom": "LAMBERT",
                        "RegistreDetail": [
                            {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Pascal"}]}
                        ],
                    },
                    {
                        "IdRegistre": 5001,
                        "Nature": "Personne physique",
                        "Nom": "LAMBERT",
                        "RegistreDetail": [
                            {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Pascal"}]}
                        ],
                    },
                ],
            }
        },
    )
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    etat = client.get(f"/api/v1/personnes/{personne.id}/criblage").json()
    assert len(etat["correspondances"]) == 2
    derniere = etat["correspondances"][-1]

    reponse = client.post(
        f"/api/v1/criblage/correspondances/{derniere['id']}/statut",
        json={"statut": "levee", "motif": "Homonyme, pièce au dossier"},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["id"] == derniere["id"]
    assert reponse.json()["statut"] == "levee"


# --- La société et les personnes qui la portent ------------------------------


def _societe(session: SessionSql, *, beneficiaire=None, dirigeant=None):
    """Une personne morale saine (« ACME », absente du registre)."""
    from app.models.crm import BeneficiaireEffectif

    societe = make_personne(session, nom="ACME", prenom=None)
    societe.nature = "morale"
    if dirigeant is not None:
        societe.dirigeant_id = dirigeant.id
    if beneficiaire is not None:
        session.add(
            BeneficiaireEffectif(societe_id=societe.id, personne_id=beneficiaire.id)
        )
    session.flush()
    return societe


def test_la_societe_rend_l_etat_le_plus_grave_de_ses_personnes_liees(
    session: SessionSql, client: TestClient
) -> None:
    """L'écran préremplissait « aucune correspondance » sur la société d'un
    bénéficiaire effectif à lever, et le refus n'arrivait qu'en figeant
    (`lcbft_controle.verifier_le_criblage`, qui lit déjà les liées)."""
    _armer(session)
    beneficiaire = make_personne(session, nom="Lambert", prenom="Pascal", statut="lead")
    societe = _societe(session, beneficiaire=beneficiaire)

    corps = client.get(f"/api/v1/personnes/{societe.id}/criblage").json()

    assert corps["etat"] == "correspondance_a_lever"
    assert corps["en_cause_id"] == str(beneficiaire.id)
    assert corps["en_cause_nom"] == "Pascal LAMBERT"
    # Les correspondances restent celles de la fiche lue : celle du
    # bénéficiaire se lève sur sa propre fiche.
    assert corps["correspondances"] == []


def test_la_societe_saine_ne_nomme_personne(
    session: SessionSql, client: TestClient
) -> None:
    _armer(session)
    societe = _societe(
        session, dirigeant=make_personne(session, nom="Guillot", prenom="Bruno")
    )

    corps = client.get(f"/api/v1/personnes/{societe.id}/criblage").json()

    assert corps["etat"] == "aucune_correspondance"
    assert corps["en_cause_id"] is None
    assert corps["en_cause_nom"] is None


def test_la_societe_sans_registre_reste_indisponible(
    session: SessionSql, client: TestClient
) -> None:
    """Rien n'a jamais été su, ni de la société ni de ses liées : jamais
    « aucune correspondance »."""
    societe = _societe(
        session, dirigeant=make_personne(session, nom="Guillot", prenom="Bruno")
    )

    corps = client.get(f"/api/v1/personnes/{societe.id}/criblage").json()

    assert corps["etat"] == "indisponible"
    assert corps["registre_disponible"] is False


def test_registre_perime_la_correspondance_connue_d_une_liee_prime(
    session: SessionSql, client: TestClient
) -> None:
    """Même règle que le figer (`verifier_le_criblage`) : un registre périmé
    retombe sur la dernière correspondance connue. Préremplir
    « indisponible » faisait refuser le contrôle en figeant."""
    from datetime import timedelta

    _armer(session)
    beneficiaire = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, beneficiaire)
    trouvee = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == beneficiaire.id
        )
    ).scalar_one()
    criblage.statuer(session, trouvee, "retenue", None, "Identité confirmée par la pièce.")
    societe = _societe(session, beneficiaire=beneficiaire)
    dernier = criblage.dernier_import(session)
    dernier.importe_le = aujourdhui_paris() - timedelta(days=8)
    session.flush()

    corps = client.get(f"/api/v1/personnes/{societe.id}/criblage").json()

    assert corps["registre_disponible"] is False
    assert corps["etat"] == "correspondance_retenue"
    assert corps["en_cause_id"] == str(beneficiaire.id)
