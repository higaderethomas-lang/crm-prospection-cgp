"""Lecture des créneaux de l'agenda du conseiller.

La modale d'avancement d'étape montre les heures déjà prises, pour que le
conseiller pose son prochain rendez-vous sans ouvrir son agenda ailleurs,
devant son client.

La route lit une PLAGE, pas un jour : la grille de la semaine demande
lundi-dimanche d'un coup, et un seul appel Google la couvre.

Ce que ces tests verrouillent :

- la route rend TOUJOURS 200, même sans boîte connectée : la modale
  dégrade en saisie manuelle, elle ne se bloque jamais sur un agenda ;
- tous les jours de la plage sortent, même libres : la grille a besoin de
  ses sept colonnes ;
- l'agenda lu est celui du CONSEILLER AUTHENTIFIÉ, jamais celui d'un autre.
"""

import uuid
from datetime import date, datetime, timezone

import pytest
from cryptography.fernet import Fernet

from app.config import reglages
from app.models.emails import CompteGoogle
from app.services import agenda_google
from app.services.chiffrement import chiffrer, dechiffrer
from tests.factories import make_utilisateur

CLE_TEST = Fernet.generate_key().decode()

JOUR = "2026-08-20"
CHEMIN = f"/api/v1/agenda/creneaux?du={JOUR}&au={JOUR}"

LUNDI = "2026-08-24"
DIMANCHE = "2026-08-30"
CHEMIN_SEMAINE = f"/api/v1/agenda/creneaux?du={LUNDI}&au={DIMANCHE}"


@pytest.fixture
def google_configure(monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)


@pytest.fixture
def boite_connectee(session, utilisateur_dev, google_configure):
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()
    return utilisateur_dev


@pytest.fixture
def agenda_espion(monkeypatch):
    """Remplace la lecture Google par un espion : aucun réseau, et on voit
    quel jeton et quelle plage la route a présentés."""
    appels: list[dict] = []
    resultat = {
        "plage": agenda_google.PlageAgenda(
            True,
            jours=(
                agenda_google.JourAgenda(
                    date(2026, 8, 20),
                    creneaux=(
                        agenda_google.Creneau(
                            "09:00", "10:30", "Camille - Onboarding"
                        ),
                    ),
                ),
            ),
        )
    }

    def fausse_lecture(refresh_token_chiffre, du, au):
        appels.append({"jeton": refresh_token_chiffre, "du": du, "au": au})
        return resultat["plage"]

    monkeypatch.setattr(agenda_google, "plage", fausse_lecture)
    return {"appels": appels, "resultat": resultat}


def test_les_creneaux_du_jour_sortent_avec_leur_intitule(
    client, boite_connectee, agenda_espion
):
    """L'heure ET l'intitulé du rendez-vous sortent.

    Le conseiller choisit sa date DEVANT son client et ce titre nomme
    quelqu'un d'autre : le risque est connu, l'utilité l'emporte. La sortie
    de l'intitulé est ce qui est promis, et c'est à ce titre qu'elle se
    surveille."""
    reponse = client.get(CHEMIN)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "disponible": True,
        "motif": None,
        "jours": [
            {
                "jour": JOUR,
                "creneaux": [
                    {
                        "debut": "09:00",
                        "fin": "10:30",
                        "intitule": "Camille - Onboarding",
                        "source": "google",
                    }
                ],
            }
        ],
    }


def test_la_semaine_se_demande_d_un_coup(client, boite_connectee, agenda_espion):
    """L'agenda global de la semaine, pour choisir par semaine. Sept jours,
    UN appel."""
    agenda_espion["resultat"]["plage"] = agenda_google.PlageAgenda(
        True,
        jours=tuple(
            agenda_google.JourAgenda(date(2026, 8, numero))
            for numero in range(24, 31)
        ),
    )

    reponse = client.get(CHEMIN_SEMAINE)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [jour["jour"] for jour in corps["jours"]] == [
        f"2026-08-{numero}" for numero in range(24, 31)
    ]
    (appel,) = agenda_espion["appels"]
    assert (appel["du"].isoformat(), appel["au"].isoformat()) == (LUNDI, DIMANCHE)


def test_un_jour_libre_sort_quand_meme(client, boite_connectee, agenda_espion):
    """Un jour absent de la réponse et un jour libre ne se distinguent pas à
    l'écran : la grille indexerait une colonne dans le vide."""
    agenda_espion["resultat"]["plage"] = agenda_google.PlageAgenda(
        True, jours=(agenda_google.JourAgenda(date(2026, 8, 20)),)
    )

    reponse = client.get(CHEMIN)

    assert reponse.json()["jours"] == [{"jour": JOUR, "creneaux": []}]


def test_l_agenda_lu_est_celui_du_conseiller_authentifie(
    client, session, boite_connectee, agenda_espion
):
    """Un autre conseiller a sa propre boîte : lire la sienne montrerait
    l'agenda de quelqu'un d'autre au conseiller connecté."""
    autre = make_utilisateur(session, nom="Boyer", prenom="Jacques")
    session.add(
        CompteGoogle(
            utilisateur_id=autre.id,
            refresh_token=chiffrer("rt-de-l-autre"),
            adresse="autre@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()

    client.get(CHEMIN)

    (appel,) = agenda_espion["appels"]
    assert dechiffrer(appel["jeton"]) == "rt"
    assert appel["du"].isoformat() == JOUR


def test_sans_boite_connectee_la_route_repond_200_et_le_dit(
    client, google_configure, agenda_espion
):
    """DÉGRADATION : la modale saisit la date à la main.
    Une erreur HTTP ferait clignoter un toast à chaque ouverture."""
    reponse = client.get(CHEMIN)

    assert reponse.status_code == 200
    assert reponse.json() == {
        "disponible": False,
        "motif": "boite_non_connectee",
        # Les jours sortent TOUJOURS : ils portent les
        # rendez-vous du pipe, Google ou pas (ici, aucun).
        "jours": [{"jour": JOUR, "creneaux": []}],
    }
    # Rien n'est demandé à Google sans jeton à présenter.
    assert agenda_espion["appels"] == []


def test_sans_configuration_google_la_route_repond_200_et_le_dit(
    client, boite_connectee, monkeypatch, agenda_espion
):
    """L'installation n'a pas ses identifiants Google : le conseiller n'y
    peut rien, la modale se contente de ne rien afficher."""
    monkeypatch.setattr(reglages, "google_client_id", "")

    reponse = client.get(CHEMIN)

    assert reponse.status_code == 200
    assert reponse.json()["disponible"] is False
    assert reponse.json()["motif"] == "google_non_configure"
    assert agenda_espion["appels"] == []


def test_un_jeton_sans_scope_agenda_remonte_son_motif(
    client, boite_connectee, agenda_espion
):
    """Le conseiller connecté avant l'ajout de l'agenda : l'écran lui dit de
    reconnecter sa boîte, une seule fois."""
    agenda_espion["resultat"]["plage"] = agenda_google.PlageAgenda(
        False, motif=agenda_google.MOTIF_SCOPE_MANQUANT
    )

    reponse = client.get(CHEMIN)

    assert reponse.status_code == 200
    assert reponse.json() == {
        "disponible": False,
        "motif": "scope_manquant",
        # Les jours sortent TOUJOURS : ils portent les
        # rendez-vous du pipe, Google ou pas (ici, aucun).
        "jours": [{"jour": JOUR, "creneaux": []}],
    }


def test_un_jour_illisible_est_refuse(client, boite_connectee, agenda_espion):
    """Convention transverse du repo : un paramètre de requête invalide est
    un 400 `parametre_invalide`, pas un 422."""
    reponse = client.get("/api/v1/agenda/creneaux?du=pas-une-date&au=pas-une-date")

    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"
    assert agenda_espion["appels"] == []


def test_une_plage_a_l_envers_est_refusee(client, boite_connectee, agenda_espion):
    """Une plage inversée ne rend aucun jour : la grille afficherait sept
    colonnes vides et le conseiller se croirait libre toute la semaine."""
    reponse = client.get(f"/api/v1/agenda/creneaux?du={DIMANCHE}&au={LUNDI}")

    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"
    assert agenda_espion["appels"] == []


def test_une_plage_trop_large_est_refusee(client, boite_connectee, agenda_espion):
    """La lecture Google tient en UNE page : une année demandée d'un coup la
    dépasserait en silence et rendrait un agenda faussement libre."""
    reponse = client.get("/api/v1/agenda/creneaux?du=2026-01-01&au=2026-12-31")

    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"
    assert agenda_espion["appels"] == []


def test_les_rendez_vous_du_pipe_sortent_meme_sans_google(
    client, session, monkeypatch, agenda_espion
):
    """La grille de semaine porte aussi les rendez-vous du CRM non poussés
    dans Google. Le rendez-vous planifié
    dans le pipe sort avec son étape et le nom du client, marqué `crm`,
    sans configuration Google."""
    from datetime import time

    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    monkeypatch.setattr(reglages, "google_client_id", "")
    _, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", nom="Lambert", prenom="Pascal"
    )
    rdv = make_rendez_vous(session, opportunite, type="strategie", date_prevue=date(2026, 8, 20))
    rdv.heure_prevue = time(9, 30)
    # Un rendez-vous d'un AUTRE conseiller ne sort pas : l'agenda est le sien.
    autre = make_utilisateur(session, nom="Guillot", prenom="Bruno")
    p2, o2 = make_prospect_avec_opportunite(session, etape="r1", nom="Guillot", prenom="Bruno")
    p2.conseiller_id = autre.id
    make_rendez_vous(session, o2, type="strategie", date_prevue=date(2026, 8, 20))
    session.flush()

    reponse = client.get(CHEMIN)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["disponible"] is False
    assert corps["jours"] == [
        {
            "jour": JOUR,
            "creneaux": [
                {"debut": "09:30", "fin": "10:30", "intitule": "R1 · Pascal LAMBERT", "source": "crm"}
            ],
        }
    ]
    assert agenda_espion["appels"] == []


def test_google_et_le_pipe_se_lisent_ensemble(client, session, boite_connectee, agenda_espion):
    from datetime import time

    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    _, opportunite = make_prospect_avec_opportunite(session, etape="r1", nom="Lambert", prenom="Pascal")
    rdv = make_rendez_vous(session, opportunite, type="strategie", date_prevue=date(2026, 8, 20))
    rdv.heure_prevue = time(14, 0)
    session.flush()
    corps = client.get(CHEMIN).json()
    assert corps["disponible"] is True
    assert [c["source"] for c in corps["jours"][0]["creneaux"]] == ["crm", "google"]
    assert corps["jours"][0]["creneaux"][0]["intitule"] == "R1 · Pascal LAMBERT"


def test_l_assistante_lit_l_agenda_du_conseiller_pour_qui_elle_planifie(
    client, session, boite_connectee, agenda_espion
):
    """Une assistante qui planifie pour la conseillère verrait SA grille,
    vide, et réserverait un créneau déjà pris.
    Avec `conseiller_id`, la grille porte les rendez-vous du pipe de la
    conseillère ; son agenda Google n'est pas lu (son jeton est le sien)."""
    from datetime import time

    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from tests.conftest import signer_jeton
    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    conseillere = make_utilisateur(session, cabinet, "conseiller", nom="HAMON", prenom="Nadine")
    assistante = make_utilisateur(session, cabinet, "assistante", nom="VIDAL", prenom="Sylvie")
    _, opportunite = make_prospect_avec_opportunite(
        session, etape="r_moins_1", conseiller_id=conseillere.id, nom="AUBERT", prenom="Basile"
    )
    rdv = make_rendez_vous(session, opportunite, type="presentation", date_prevue=date(2026, 8, 20))
    rdv.heure_prevue = time(11, 0)
    session.flush()
    entetes = {"Authorization": f"Bearer {signer_jeton(sub=assistante.id)}"}

    # Sans paramètre : sa propre grille, vide.
    assert client.get(CHEMIN, headers=entetes).json()["jours"][0]["creneaux"] == []

    corps = client.get(f"{CHEMIN}&conseiller_id={conseillere.id}", headers=entetes).json()
    assert corps["jours"][0]["creneaux"] == [
        {"debut": "11:00", "fin": "12:00", "intitule": "R-1 · Basile AUBERT", "source": "crm"}
    ]
    assert corps["disponible"] is False
    assert corps["motif"] == "agenda_d_un_confrere"
    assert agenda_espion["appels"] == []


def test_un_conseiller_borne_ne_lit_pas_l_agenda_d_un_confrere(client, session, agenda_espion):
    """Le confrère hors périmètre est un 404, comme sa fiche."""
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from tests.conftest import signer_jeton

    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    moi = make_utilisateur(session, cabinet, "conseiller", nom="TESSIER", prenom="Jacques")
    confrere = make_utilisateur(session, cabinet, "conseiller", nom="BOYER", prenom="Jacques")
    session.flush()
    reponse = client.get(
        f"{CHEMIN}&conseiller_id={confrere.id}",
        headers={"Authorization": f"Bearer {signer_jeton(sub=moi.id)}"},
    )
    assert reponse.status_code == 404
    # Un identifiant inconnu aussi, pour un rôle qui voit le cabinet.
    assert client.get(f"{CHEMIN}&conseiller_id={uuid.uuid4()}").status_code == 404
