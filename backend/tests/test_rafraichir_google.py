"""Rafraîchissement périodique des boîtes connectées.

Deux échéances courent en permanence : le refresh token Google meurt après six
mois SANS USAGE, et Google supprime les clients OAuth restés inutilisés aussi
longtemps. Un CGP qui ne fait avancer aucune étape pendant six mois perdrait sa
connexion sans rien avoir fait de mal. Le cron hebdomadaire est ce qui l'évite.
"""

import pytest
from cryptography.fernet import Fernet

from app import rafraichir_google
from app.config import reglages
from app.models.emails import CompteGoogle
from app.services import gmail_auth
from app.services.chiffrement import chiffrer, dechiffrer
from tests.factories import make_utilisateur

CLE_TEST = Fernet.generate_key().decode()


@pytest.fixture
def google_configure(monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)


def test_un_rafraichissement_reussi_date_la_ligne(
    session, utilisateur_dev, google_configure, monkeypatch
):
    session.add(
        CompteGoogle(utilisateur_id=utilisateur_dev.id, refresh_token=chiffrer("rt"))
    )
    session.flush()
    monkeypatch.setattr(
        rafraichir_google.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )

    bilan = rafraichir_google.rafraichir_comptes(session)

    assert bilan == {"comptes": 1, "rafraichis": 1, "revoques": 0, "echecs": 0}
    compte = session.get(CompteGoogle, utilisateur_dev.id)
    assert compte.rafraichi_le is not None
    # Google ne fait pas tourner le refresh token : celui d'origine reste en
    # place, on ne l'écrase pas. Fernet n'étant pas déterministe, on compare
    # le clair, jamais le chiffré.
    assert dechiffrer(compte.refresh_token) == "rt"


def test_un_jeton_revoque_deconnecte_la_boite(
    session, utilisateur_dev, google_configure, monkeypatch
):
    """`invalid_grant` = le CGP a révoqué l'accès ou changé son mot de passe.
    On efface le jeton pour que l'application dise « à reconnecter » au lieu de
    retenter éternellement."""
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur_dev.id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
        )
    )
    session.flush()

    def revoque(*a):
        raise gmail_auth.ErreurGoogle("Google a refusé : invalid_grant")

    monkeypatch.setattr(rafraichir_google.gmail_auth, "rafraichir_jeton", revoque)

    bilan = rafraichir_google.rafraichir_comptes(session)

    assert bilan["revoques"] == 1
    compte = session.get(CompteGoogle, utilisateur_dev.id)
    assert compte.refresh_token is None
    assert compte.adresse is None


def test_une_panne_reseau_ne_deconnecte_pas(
    session, utilisateur_dev, google_configure, monkeypatch
):
    """Une panne passagère ne doit pas coûter la connexion : le jeton reste,
    le passage suivant retentera."""
    session.add(
        CompteGoogle(utilisateur_id=utilisateur_dev.id, refresh_token=chiffrer("rt"))
    )
    session.flush()

    def panne(*a):
        raise gmail_auth.ErreurGoogle("Réponse Google invalide (statut 502).")

    monkeypatch.setattr(rafraichir_google.gmail_auth, "rafraichir_jeton", panne)

    bilan = rafraichir_google.rafraichir_comptes(session)

    assert bilan == {"comptes": 1, "rafraichis": 0, "revoques": 0, "echecs": 1}
    assert session.get(CompteGoogle, utilisateur_dev.id).refresh_token is not None


def test_une_boite_en_echec_n_arrete_pas_les_autres(
    session, utilisateur_dev, google_configure, monkeypatch
):
    """Un lot ne se perd pas sur une ligne : chaque compte est indépendant."""
    autre = make_utilisateur(session)
    session.add(
        CompteGoogle(utilisateur_id=utilisateur_dev.id, refresh_token=chiffrer("rt-1"))
    )
    session.add(CompteGoogle(utilisateur_id=autre.id, refresh_token=chiffrer("rt-2")))
    session.flush()

    def selon_le_jeton(client_id, client_secret, refresh_token):
        if refresh_token == "rt-1":
            raise gmail_auth.ErreurGoogle("Réponse Google invalide (statut 502).")
        return {"access_token": "at-frais"}

    monkeypatch.setattr(
        rafraichir_google.gmail_auth, "rafraichir_jeton", selon_le_jeton
    )

    bilan = rafraichir_google.rafraichir_comptes(session)
    assert bilan["comptes"] == 2
    assert bilan["rafraichis"] == 1
    assert bilan["echecs"] == 1


def test_sans_configuration_le_lot_est_vide(session, monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", None)
    assert rafraichir_google.rafraichir_comptes(session)["comptes"] == 0
