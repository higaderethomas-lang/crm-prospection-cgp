"""Déclencheur d'envoi des mails programmés : prend les lignes
`en_attente` échues, tente l'envoi par l'adaptateur configuré, marque
`envoye` ; l'adaptateur NonBranche laisse tout en attente."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from app.envoyer_emails import envoyer_emails_dus
from app.models.emails import CompteGoogle, EmailProgramme
from app.models.organisation import Utilisateur
from app.services.emails import NonBranche
from tests.factories import make_personne, make_utilisateur

# Fixe et loin dans le passé : sûr d'être antérieur à tout `envoyer_le` posé
# par les tests de ce fichier (tous calculés à partir de `maintenant`).
ACTIVATION_PAR_DEFAUT = datetime(2020, 1, 1, tzinfo=timezone.utc)


def _purger_la_table(session) -> None:
    """La base de dev est partagée (conftest) et l'API locale y écrit de
    vraies lignes `email_programme` au fil des gestes UI : les bilans
    globaux d'`envoyer_emails_dus` exigent une table connue. Suppression
    DANS la transaction de test, donc annulée au rollback (les `commit()`
    de la fonction ne relâchent que des savepoints) : la base de dev n'est
    pas touchée."""
    session.execute(sa.delete(EmailProgramme))


class EnvoyeurQuiPart:
    """Adaptateur de test : l'envoi réussit toujours."""

    def __init__(self):
        self.envoyes = []

    def envoyer(self, expediteur_id, destinataire: str, sujet: str, corps: str) -> bool:
        self.envoyes.append((destinataire, sujet, corps))
        return True


def _programmer(
    session,
    personne,
    envoyer_le: datetime,
    statut: str = "en_attente",
    expediteur_id: uuid.UUID | None = None,
) -> EmailProgramme:
    ligne = EmailProgramme(
        personne_id=personne.id,
        type="confirmation_rdv",
        destinataire=personne.email,
        sujet="Sujet de test",
        corps="Corps de test",
        envoyer_le=envoyer_le,
        statut=statut,
        expediteur_id=expediteur_id,
    )
    session.add(ligne)
    session.flush()
    return ligne


def _compte_google_actif(
    session, activation: datetime | None = None
) -> Utilisateur:
    """Un CGP dont les envois sont actifs : sert d'expéditeur pour
    que la garde 2 (`envoyer_emails.py`) laisse passer la ligne jusqu'à
    l'adaptateur de test, comme avant l'introduction de cette garde."""
    if activation is None:
        activation = ACTIVATION_PAR_DEFAUT
    utilisateur = make_utilisateur(session)
    session.add(
        CompteGoogle(
            utilisateur_id=utilisateur.id,
            envois_actifs_depuis=activation,
            # Boîte branchée : sans jeton, la réclamation l'écarte comme
            # une boîte révoquée.
            refresh_token=b"jeton-chiffre-factice",
        )
    )
    session.flush()
    return utilisateur


def test_non_branche_laisse_tout_en_attente(session):
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    echu = _programmer(
        session,
        personne,
        datetime.now(timezone.utc) - timedelta(minutes=5),
        expediteur_id=expediteur.id,
    )

    bilan = envoyer_emails_dus(session, NonBranche())

    assert echu.statut == "en_attente"
    assert bilan == {
        "echus": 1,
        "envoyes": 0,
        "annules": 0,
        "non_actifs": 0,
        "retenus": 0,
        "laisses": 1,
    }


def test_adaptateur_qui_part_marque_envoye(session):
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    echu = _programmer(
        session, personne, maintenant - timedelta(minutes=5), expediteur_id=expediteur.id
    )
    futur = _programmer(
        session, personne, maintenant + timedelta(days=1), expediteur_id=expediteur.id
    )
    annule = _programmer(
        session,
        personne,
        maintenant - timedelta(days=1),
        statut="annule",
        expediteur_id=expediteur.id,
    )
    deja_parti = _programmer(
        session,
        personne,
        maintenant - timedelta(days=1),
        statut="envoye",
        expediteur_id=expediteur.id,
    )

    envoyeur = EnvoyeurQuiPart()
    bilan = envoyer_emails_dus(session, envoyeur)

    assert echu.statut == "envoye"
    # Non échu, annulé ou déjà parti : intouchés.
    assert futur.statut == "en_attente"
    assert annule.statut == "annule"
    assert deja_parti.statut == "envoye"
    assert envoyeur.envoyes == [(personne.email, "Sujet de test", "Corps de test")]
    assert bilan == {
        "echus": 1,
        "envoyes": 1,
        "annules": 0,
        "non_actifs": 0,
        "retenus": 0,
        "laisses": 0,
    }


def test_une_ligne_echue_avant_l_activation_ne_part_pas(session):
    """La garde 2 : activer plus tard ne relâche pas l'arriéré."""
    _purger_la_table(session)
    personne = make_personne(session)
    maintenant = datetime.now(timezone.utc)
    expediteur = _compte_google_actif(session, maintenant - timedelta(days=1))
    ancienne = _programmer(
        session,
        personne,
        maintenant - timedelta(days=30),
        expediteur_id=expediteur.id,
    )
    # Point de contrôle avant l'appel : les fixtures ne dépendent pas de ce
    # que fait l'appel (la garde d'activation est en SQL).
    session.commit()

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart())

    assert bilan["envoyes"] == 0
    assert bilan["non_actifs"] == 1
    # Ni envoyée, ni annulée : elle reste disponible pour un tri ultérieur.
    session.refresh(ancienne)
    assert ancienne.statut == "en_attente"


def test_une_ligne_echue_apres_l_activation_part(session):
    """Miroir : le fil normal reprend pour tout ce qui suit l'activation."""
    _purger_la_table(session)
    personne = make_personne(session)
    maintenant = datetime.now(timezone.utc)
    expediteur = _compte_google_actif(session, maintenant - timedelta(days=30))
    recente = _programmer(
        session,
        personne,
        maintenant - timedelta(minutes=5),
        expediteur_id=expediteur.id,
    )

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart())

    assert bilan["envoyes"] == 1
    session.refresh(recente)
    assert recente.statut == "envoye"


def test_sans_activation_aucune_ligne_ne_part_et_rien_n_est_consomme(session):
    """L'état nominal d'un CGP qui vient de brancher sa boîte : connecté mais
    `envois_actifs_depuis` nul."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = make_utilisateur(session)
    session.add(CompteGoogle(utilisateur_id=expediteur.id))
    session.flush()
    maintenant = datetime.now(timezone.utc)
    ligne = _programmer(
        session,
        personne,
        maintenant - timedelta(minutes=5),
        expediteur_id=expediteur.id,
    )
    # Point de contrôle avant l'appel : les fixtures ne dépendent pas de ce
    # que fait l'appel (la garde d'activation est en SQL).
    session.commit()

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart())

    assert bilan["envoyes"] == 0
    assert bilan["non_actifs"] == 1
    session.refresh(ligne)
    assert ligne.statut == "en_attente"


def test_envoi_date_la_ligne(session):
    """La date d'envoi RÉELLE (migration 0056) : le journal la lit,
    l'échéance ne dit que quand le mail devait partir."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    echeance = datetime.now(timezone.utc) - timedelta(days=30)
    echu = _programmer(session, personne, echeance, expediteur_id=expediteur.id)

    envoyer_emails_dus(session, EnvoyeurQuiPart())

    assert echu.envoye_le is not None
    assert echu.envoye_le > echeance


def test_envoi_qui_ne_part_pas_ne_laisse_pas_de_date(session):
    """Repassée `en_attente`, la ligne rend la date prise à la réclamation :
    un mail qui n'est pas parti n'a pas de date d'envoi."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    echu = _programmer(
        session,
        personne,
        datetime.now(timezone.utc) - timedelta(minutes=5),
        expediteur_id=expediteur.id,
    )

    envoyer_emails_dus(session, NonBranche())

    session.refresh(echu)
    assert echu.statut == "en_attente"
    assert echu.envoye_le is None


class EnvoyeurQuiLeveAuDeuxieme:
    """Adaptateur de test : premier envoi réussi, deuxième lève (panne
    réseau au milieu d'un lot)."""

    def __init__(self):
        self.appels = 0

    def envoyer(self, expediteur_id, destinataire: str, sujet: str, corps: str) -> bool:
        self.appels += 1
        if self.appels >= 2:
            raise ConnectionError("panne réseau simulée")
        return True


def test_lot_limite(session):
    """Le déclencheur traite au plus `limite` lignes par passage : un backlog
    ne part jamais d'un bloc, le cron reprend au passage suivant."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    for minutes in (30, 20, 10):
        _programmer(
            session,
            personne,
            maintenant - timedelta(minutes=minutes),
            expediteur_id=expediteur.id,
        )

    envoyeur = EnvoyeurQuiPart()
    bilan = envoyer_emails_dus(session, envoyeur, limite=2)

    assert bilan == {
        "echus": 2,
        "envoyes": 2,
        "annules": 0,
        "non_actifs": 0,
        "retenus": 0,
        "laisses": 0,
    }
    statuts = [
        ligne.statut
        for ligne in session.query(EmailProgramme)
        .filter(EmailProgramme.personne_id == personne.id)
        .order_by(EmailProgramme.envoyer_le)
    ]
    # Les plus anciens d'abord ; le troisième attend le prochain passage.
    assert statuts == ["envoye", "envoye", "en_attente"]


def test_chaque_ligne_tentee_une_fois_par_passage(session):
    """Une ligne dont l'envoi ne part pas (NonBranche) n'est pas retentée en
    boucle dans le même passage : un passage = une tentative par ligne."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    _programmer(
        session, personne, maintenant - timedelta(minutes=10), expediteur_id=expediteur.id
    )
    _programmer(
        session, personne, maintenant - timedelta(minutes=5), expediteur_id=expediteur.id
    )

    bilan = envoyer_emails_dus(session, NonBranche())

    assert bilan == {
        "echus": 2,
        "envoyes": 0,
        "annules": 0,
        "non_actifs": 0,
        "retenus": 0,
        "laisses": 2,
    }


def test_envoyeur_qui_leve_reste_resumable(session):
    """Une panne au milieu du lot ne perd rien : ce qui est parti reste
    `envoye` (commit par mail), la ligne en cours revient `en_attente`, le
    reste n'est pas touché. Le prochain passage reprend."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    premier = _programmer(
        session, personne, maintenant - timedelta(minutes=10), expediteur_id=expediteur.id
    )
    deuxieme = _programmer(
        session, personne, maintenant - timedelta(minutes=5), expediteur_id=expediteur.id
    )

    try:
        envoyer_emails_dus(session, EnvoyeurQuiLeveAuDeuxieme())
        raise AssertionError("la panne devait se propager")
    except ConnectionError:
        pass

    session.expire_all()
    assert premier.statut == "envoye"
    assert deuxieme.statut == "en_attente"


def test_l_arriere_d_un_cgp_non_active_ne_bloque_pas_les_autres(session):
    """201 lignes échues d'un CGP sans envois actifs,
    plus anciennes, passaient devant au tri par `envoyer_le` et consommaient
    tout le lot (200) : la ligne d'un CGP actif ne partait plus, à aucun
    passage, sans signal. La réclamation filtre désormais l'activation."""
    _purger_la_table(session)
    personne = make_personne(session)
    non_active = make_utilisateur(session)
    session.add(CompteGoogle(utilisateur_id=non_active.id))
    actif = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    session.add_all(
        EmailProgramme(
            personne_id=personne.id,
            type="confirmation_rdv",
            destinataire=personne.email,
            sujet="Arriéré",
            corps="Corps",
            envoyer_le=maintenant - timedelta(days=2, minutes=rang),
            expediteur_id=non_active.id,
        )
        for rang in range(201)
    )
    recente = _programmer(
        session, personne, maintenant - timedelta(minutes=5), expediteur_id=actif.id
    )
    session.commit()

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart())

    session.refresh(recente)
    assert recente.statut == "envoye"
    assert bilan["envoyes"] == 1
    # L'arriéré reste compté et visible, jamais consommé.
    assert bilan["non_actifs"] == 201
    assert bilan["laisses"] == 201


def test_une_boite_revoquee_ne_bloque_pas_les_autres(session):
    """Même blocage par une autre porte : `rafraichir_google` efface le jeton
    sur `invalid_grant` sans toucher `envois_actifs_depuis`. Le CGP restait
    « actif » pour la réclamation, ses lignes étaient prises puis rendues à
    chaque passage par l'envoyeur (pas de jeton), et passaient devant."""
    _purger_la_table(session)
    personne = make_personne(session)
    revoque = make_utilisateur(session)
    session.add(
        CompteGoogle(
            utilisateur_id=revoque.id,
            envois_actifs_depuis=ACTIVATION_PAR_DEFAUT,
            refresh_token=None,
        )
    )
    actif = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    for rang in range(3):
        _programmer(
            session,
            personne,
            maintenant - timedelta(days=2, minutes=rang),
            expediteur_id=revoque.id,
        )
    recente = _programmer(
        session, personne, maintenant - timedelta(minutes=5), expediteur_id=actif.id
    )
    session.commit()

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart(), limite=1)

    session.refresh(recente)
    assert recente.statut == "envoye"
    assert bilan["non_actifs"] == 3


def test_une_relance_non_active_encore_utile_reste_en_attente(session, monkeypatch):
    """Le second passage n'annule que ce que le filet juge sans objet : une
    relance de pièces non active dont les pièces manquent encore reste en
    attente, comptée non active."""
    from app import envoyer_emails as module

    _purger_la_table(session)
    personne = make_personne(session)
    ligne = _programmer(
        session, personne, datetime.now(timezone.utc) - timedelta(minutes=5)
    )
    ligne.type = "relance_pieces"
    session.commit()
    monkeypatch.setattr(
        module.relances_pieces, "attendues_manquantes", lambda session, pid: ["rib"]
    )

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart())

    session.refresh(ligne)
    assert ligne.statut == "en_attente"
    assert bilan["annules"] == 0
    assert bilan["non_actifs"] == 1


def test_le_filet_purge_aussi_l_arriere_non_active(session, monkeypatch):
    """Le filet « sans objet » annule une relance de pièces devenue
    inutile même quand son CGP n'a pas activé ses envois : il ne dépend pas
    de l'activation, il tourne dans un passage séparé."""
    from app import envoyer_emails as module

    _purger_la_table(session)
    personne = make_personne(session)
    ligne = _programmer(
        session, personne, datetime.now(timezone.utc) - timedelta(minutes=5)
    )
    ligne.type = "relance_pieces"
    session.commit()
    monkeypatch.setattr(
        module.relances_pieces, "attendues_manquantes", lambda session, pid: []
    )

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart())

    session.refresh(ligne)
    assert ligne.statut == "annule"
    assert bilan["annules"] == 1
    assert bilan["non_actifs"] == 0


# --- Motif de refus, plafond horaire, fenêtre d'envoi ----------------------

# Mercredi 2026-11-04, heure d'hiver (Paris = UTC+1) : midi à Paris.
MIDI_PARIS = datetime(2026, 11, 4, 11, 0, tzinfo=timezone.utc)


class EnvoyeurAMotif:
    """Adaptateur de test qui rend un motif (`remettre`), comme
    `EnvoyeurGmail` : `motifs` dit le motif par expéditeur, `parti` sinon."""

    def __init__(self, motifs: dict):
        self.motifs = motifs
        self.appels = []

    def envoyer(self, *args) -> bool:
        raise AssertionError("le déclencheur doit lire le motif")

    def remettre(self, expediteur_id, destinataire, sujet, corps) -> str:
        self.appels.append(expediteur_id)
        return self.motifs.get(expediteur_id, "parti")


def _programmer_type(session, personne, type_, envoyer_le, expediteur_id, statut="en_attente"):
    ligne = _programmer(session, personne, envoyer_le, statut=statut, expediteur_id=expediteur_id)
    ligne.type = type_
    if statut == "envoye":
        ligne.envoye_le = envoyer_le
    return ligne


def test_une_boite_au_quota_n_est_appelee_qu_une_fois_par_passe(session, caplog):
    """Au premier `limite` d'un expéditeur, ses
    autres lignes ne sont plus réclamées de la passe, elles restent en attente
    sans avoir été touchées ; un autre expéditeur part. L'échec se journalise
    une fois."""
    _purger_la_table(session)
    personne = make_personne(session)
    au_quota = _compte_google_actif(session)
    autre = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    lignes = [
        _programmer(session, personne, maintenant - timedelta(minutes=10 + rang), expediteur_id=au_quota.id)
        for rang in range(5)
    ]
    sain = _programmer(session, personne, maintenant - timedelta(minutes=1), expediteur_id=autre.id)
    session.commit()
    envoyeur = EnvoyeurAMotif({au_quota.id: "limite"})

    with caplog.at_level("WARNING", logger="app.services.emails"):
        bilan = envoyer_emails_dus(session, envoyeur)

    assert envoyeur.appels.count(au_quota.id) == 1
    for ligne in lignes:
        session.refresh(ligne)
        assert (ligne.statut, ligne.envoye_le) == ("en_attente", None)
    session.refresh(sain)
    assert sain.statut == "envoye"
    assert bilan["retenus"] == 4
    assert [r.getMessage() for r in caplog.records].count("envoi_gmail_echoue") == 1


def test_un_refus_ne_coupe_pas_la_boite_mais_se_journalise_une_fois(session, caplog):
    """`refus` vaut pour CE message (adresse refusée) : les autres lignes de
    l'expéditeur sont tentées, le journal ne dit l'échec qu'une fois."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    maintenant = datetime.now(timezone.utc)
    for rang in range(3):
        _programmer(session, personne, maintenant - timedelta(minutes=rang + 1), expediteur_id=expediteur.id)
    session.commit()
    envoyeur = EnvoyeurAMotif({expediteur.id: "refus"})

    with caplog.at_level("WARNING", logger="app.services.emails"):
        envoyer_emails_dus(session, envoyeur)

    assert len(envoyeur.appels) == 3
    assert [r.getMessage() for r in caplog.records].count("envoi_gmail_echoue") == 1


def test_invalid_grant_efface_le_jeton_dans_la_passe(session, monkeypatch):
    """Révoquée au premier envoi : jeton et adresse effacés tout de suite (même
    règle que `rafraichir_google`), sans attendre son passage hebdomadaire ;
    les autres lignes ne sont pas tentées et deviennent non actives."""
    from cryptography.fernet import Fernet

    from app.config import reglages
    from app.services import emails as service_emails
    from app.services.chiffrement import chiffrer

    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", Fernet.generate_key().decode())
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = make_utilisateur(session)
    compte = CompteGoogle(
        utilisateur_id=expediteur.id,
        refresh_token=chiffrer("rt"),
        adresse="cgp@crm.test",
        envois_actifs_depuis=ACTIVATION_PAR_DEFAUT,
    )
    session.add(compte)
    maintenant = datetime.now(timezone.utc)
    lignes = [
        _programmer(session, personne, maintenant - timedelta(minutes=rang + 1), expediteur_id=expediteur.id)
        for rang in range(3)
    ]
    session.commit()
    appels = []

    def revoque(*args):
        appels.append(args)
        raise service_emails.gmail_auth.ErreurGoogle("Google a refusé : invalid_grant")

    monkeypatch.setattr(service_emails.gmail_auth, "rafraichir_jeton", revoque)

    bilan = envoyer_emails_dus(session, service_emails.EnvoyeurGmail(session))

    session.refresh(compte)
    assert (compte.refresh_token, compte.adresse) == (None, None)
    assert len(appels) == 1
    for ligne in lignes:
        session.refresh(ligne)
        assert ligne.statut == "en_attente"
    # La ligne tentée compte dans `laisses`, les deux autres en non actives.
    assert (bilan["non_actifs"], bilan["laisses"]) == (2, 3)


def test_le_plafond_horaire_retient_les_automatiques(session):
    """Au-delà de `PLAFOND_ENVOIS_HEURE` envois
    dans l'heure glissante, les mails automatiques de l'expéditeur restent en
    attente, sans changement de statut, pour un passage suivant."""
    from app.envoyer_emails import PLAFOND_ENVOIS_HEURE

    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    for rang in range(150):
        session.add(
            EmailProgramme(
                personne_id=personne.id,
                type="relance_pieces",
                destinataire="client@exemple.fr",
                sujet="Sujet",
                corps="Corps",
                envoyer_le=MIDI_PARIS - timedelta(minutes=10, seconds=rang),
                expediteur_id=expediteur.id,
            )
        )
    session.commit()

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart(), maintenant=MIDI_PARIS)

    assert PLAFOND_ENVOIS_HEURE == 100
    assert bilan["envoyes"] == 100
    assert bilan["retenus"] == 50
    en_attente = session.execute(
        sa.select(sa.func.count()).select_from(EmailProgramme).where(
            EmailProgramme.statut == "en_attente", EmailProgramme.envoye_le.is_(None)
        )
    ).scalar_one()
    assert en_attente == 50


@pytest.mark.parametrize("type_humain", ["mail_manuel", "confirmation_rdv"])
def test_un_geste_humain_part_malgre_le_plafond(session, type_humain):
    """Un geste du conseiller n'est jamais retenu : le plafond atteint, il part
    quand l'alerte automatique attend."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    for rang in range(100):
        _programmer_type(
            session, personne, "relance_pieces",
            MIDI_PARIS - timedelta(minutes=20, seconds=rang), expediteur.id, statut="envoye",
        )
    automatique = _programmer_type(
        session, personne, "relance_pieces", MIDI_PARIS - timedelta(minutes=5), expediteur.id
    )
    humain = _programmer_type(session, personne, type_humain, MIDI_PARIS - timedelta(minutes=5), expediteur.id)
    session.commit()

    envoyer_emails_dus(session, EnvoyeurQuiPart(), maintenant=MIDI_PARIS)

    session.refresh(automatique)
    session.refresh(humain)
    assert (humain.statut, automatique.statut) == ("envoye", "en_attente")


def test_une_relance_automatique_attend_8h_a_paris(session):
    """À 03:00 UTC (4h à Paris) la relance automatique échue reste en attente, la confirmation de rendez-vous part ; à 08:00 UTC
    (9h) l'alerte part."""
    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    nuit = datetime(2026, 11, 4, 3, 0, tzinfo=timezone.utc)
    alerte = _programmer_type(
        session, personne, "relance_pieces", nuit - timedelta(hours=1), expediteur.id
    )
    confirmation = _programmer_type(session, personne, "confirmation_rdv", nuit - timedelta(hours=1), expediteur.id)
    session.commit()

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart(), maintenant=nuit)

    session.refresh(alerte)
    session.refresh(confirmation)
    assert (alerte.statut, confirmation.statut) == ("en_attente", "envoye")
    assert bilan["retenus"] == 1

    envoyer_emails_dus(session, EnvoyeurQuiPart(), maintenant=datetime(2026, 11, 4, 8, 0, tzinfo=timezone.utc))

    session.refresh(alerte)
    assert alerte.statut == "envoye"


def test_le_filet_annule_aussi_une_relance_retenue_la_nuit(session, monkeypatch):
    """Retenue par la fenêtre, une relance de pièces devenue sans objet est
    annulée sans attendre 8h, comme l'arriéré non actif."""
    from app import envoyer_emails as module

    _purger_la_table(session)
    personne = make_personne(session)
    expediteur = _compte_google_actif(session)
    nuit = datetime(2026, 11, 4, 3, 0, tzinfo=timezone.utc)
    ligne = _programmer_type(session, personne, "relance_pieces", nuit - timedelta(hours=1), expediteur.id)
    session.commit()
    monkeypatch.setattr(module.relances_pieces, "attendues_manquantes", lambda session, pid: [])

    bilan = envoyer_emails_dus(session, EnvoyeurQuiPart(), maintenant=nuit)

    session.refresh(ligne)
    assert ligne.statut == "annule"
    assert bilan["annules"] == 1


def test_chaque_type_de_mail_est_classe_une_seule_fois():
    """Liste fermée : un type neuf de `type_email_programme` doit être rangé
    automatique ou jamais retenu, en connaissance de cause."""
    from app.envoyer_emails import TYPES_AUTOMATIQUES, TYPES_JAMAIS_RETENUS
    from app.models.emails import TYPE_EMAIL_PROGRAMME

    assert not TYPES_AUTOMATIQUES & TYPES_JAMAIS_RETENUS
    assert TYPES_AUTOMATIQUES | TYPES_JAMAIS_RETENUS == set(TYPE_EMAIL_PROGRAMME.enums)


