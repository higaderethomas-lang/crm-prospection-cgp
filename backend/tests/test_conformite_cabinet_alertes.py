"""Alertes d'échéance de conformité du cabinet : destinataires, anti-doublon de
25 jours, formation, cabinet non déclaré, compatibilité de l'envoi."""

from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa

from app.envoyer_emails import envoyer_emails_dus
from app.models.conformite_cabinet import PieceCabinet
from app.models.notification import Notification
from app.models.emails import EmailProgramme
from app import alerter_conformite_cabinet
from app.services.conformite_cabinet.alertes import alerter_cabinet, destinataires
from tests.factories import make_cabinet, make_reseau, make_utilisateur

AUJOURDHUI = date(2026, 11, 2)
RC_OK = {"montant_sinistre": 1_500_000, "montant_annee": 2_000_000}


def _cabinet_declare(session, *agrements, declare=True):
    responsable = make_utilisateur(
        session, role_global="responsable_reseau", nom="DUBOIS", prenom="Claire"
    )
    cabinet = make_cabinet(session, make_reseau(session, responsable_id=responsable.id))
    for a in agrements:
        setattr(cabinet, f"agrement_{a}", True)
    if declare:
        cabinet.agrements_declares_le = datetime(2026, 10, 1, tzinfo=timezone.utc)
    titulaire = make_utilisateur(session, cabinet, role="titulaire", nom="MARTIN", prenom="Julien")
    session.flush()
    return cabinet, titulaire, responsable


def _piece(session, cabinet, type_piece, **champs):
    piece = PieceCabinet(
        cabinet_id=cabinet.id,
        type_piece=type_piece,
        etat="validee",
        fichier_cle=f"pieces-cabinet/{type_piece}.pdf",
        nom_fichier=f"{type_piece}.pdf",
        mime="application/pdf",
        taille_octets=10,
        depose_le=datetime(2026, 3, 1, tzinfo=timezone.utc),
        **champs,
    )
    session.add(piece)
    session.flush()
    return piece


def _notifications(session, cabinet, cle_debut=None):
    requete = sa.select(Notification).where(Notification.cabinet_id == cabinet.id)
    if cle_debut:
        requete = requete.where(Notification.cle.like(f"%:{cle_debut}:%"))
    return list(session.execute(requete).scalars())


def _mails(session, emails):
    return list(
        session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.type == "alerte_conformite_cabinet",
                EmailProgramme.destinataire.in_(emails),
            )
        ).scalars()
    )


def test_destinataires_sans_doublon(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "coa")
    # Le titulaire cumule la conformité : une seule fois dans la liste.
    session.execute(
        sa.text(
            "update utilisateur_cabinet set responsable_conformite = true "
            "where utilisateur_id = :u"
        ),
        {"u": titulaire.id},
    )
    resp_conf = make_utilisateur(session, cabinet, role="responsable_conformite", nom="GIRARD", prenom="Sophie")
    make_utilisateur(session, cabinet, role="conseiller", nom="LAMBERT", prenom="Peter")
    ids = [u.id for u in destinataires(session, cabinet)]
    assert sorted(ids) == sorted([titulaire.id, resp_conf.id, responsable.id])


def test_rc_pro_bientot_echue_previent_titulaire_et_responsable_reseau(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "coa")
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))

    poses = alerter_cabinet(session, cabinet, AUJOURDHUI)

    notifs = _notifications(session, cabinet, "rc_pro")
    assert poses == len(_notifications(session, cabinet))
    assert {n.utilisateur_id for n in notifs} == {titulaire.id, responsable.id}
    assert all(n.cle == f"{cabinet.id}:rc_pro:a_renouveler" for n in notifs)
    assert all(n.type == "conformite_cabinet" for n in notifs)
    # Le lien désigne le cabinet : rattaché ou responsable du réseau, tous
    # vont à Mon cabinet (pas d'écran d'administration séparé).
    liens = {n.utilisateur_id: n.lien for n in notifs}
    # `&ligne=` désigne la ligne en cause (l'écran y fait défiler).
    assert liens[titulaire.id] == f"/mon-cabinet?onglet=conformite&cabinet={cabinet.id}&ligne=rc_pro"
    assert liens[responsable.id] == f"/mon-cabinet?onglet=conformite&cabinet={cabinet.id}&ligne=rc_pro"
    mails = _mails(session, [titulaire.email, responsable.email])
    assert len(mails) == 2
    assert all(m.personne_id is None and m.expediteur_id == titulaire.id for m in mails)
    assert all(m.statut == "en_attente" for m in mails)


def test_orias_sans_date_de_fin_alerte_en_janvier(session):
    """Une attestation du 2026-09-15
    sans date de fin n'alerte pas en décembre, alerte au 2027-01-05 (fin de
    l'inscription le 2027-02-28)."""
    cabinet, titulaire, _ = _cabinet_declare(session, "coa")
    _piece(
        session, cabinet, "attestation_orias", valeurs={"categories": ["coa"]},
        date_document=date(2026, 9, 15),
    )
    alerter_cabinet(session, cabinet, date(2026, 12, 1))
    assert _notifications(session, cabinet, "attestation_orias") == []
    alerter_cabinet(session, cabinet, date(2027, 1, 5))
    notifs = _notifications(session, cabinet, "attestation_orias")
    assert titulaire.id in {n.utilisateur_id for n in notifs}
    assert all(n.cle == f"{cabinet.id}:attestation_orias:a_renouveler" for n in notifs)


def test_pas_de_double_alerte_avant_25_jours(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "coa")
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))

    premier = alerter_cabinet(session, cabinet, AUJOURDHUI)
    second = alerter_cabinet(session, cabinet, AUJOURDHUI)

    assert premier > 0
    assert second == 0
    assert len(_notifications(session, cabinet, "rc_pro")) == 2
    assert len(_mails(session, [titulaire.email, responsable.email])) == 2


def test_nouvelle_alerte_apres_25_jours(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "coa")
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))
    alerter_cabinet(session, cabinet, AUJOURDHUI)
    for n in _notifications(session, cabinet):
        n.created_at = datetime.now(timezone.utc) - timedelta(days=26)
    session.flush()

    assert alerter_cabinet(session, cabinet, AUJOURDHUI) > 0
    assert len(_notifications(session, cabinet, "rc_pro")) == 4


def test_formation_incomplete_previent_la_personne(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "carte_t")
    conseiller = make_utilisateur(session, cabinet, role="conseiller", nom="LAMBERT", prenom="Peter")

    alerter_cabinet(session, cabinet, AUJOURDHUI)

    notifs = _notifications(session, cabinet, "formation_carte_t")
    # La personne ET les destinataires du cabinet ; le
    # titulaire, personne et destinataire, n'est prévenu qu'une fois.
    assert sorted(n.utilisateur_id for n in notifs) == sorted(
        [titulaire.id, conseiller.id, responsable.id]
    )
    assert all(n.cle == f"{cabinet.id}:formation_carte_t:incomplet" for n in notifs)
    # Titre sans double espace.
    assert all("  " not in n.titre for n in notifs)
    assert notifs[0].titre == "Formation Carte T 2025 incomplète"


def test_cabinet_non_declare_pas_d_alerte_manquant(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "coa", declare=False)

    alerter_cabinet(session, cabinet, AUJOURDHUI)

    assert _notifications(session, cabinet, "rc_pro") == []
    declare, titulaire_d, _ = _cabinet_declare(session, "coa")
    alerter_cabinet(session, declare, AUJOURDHUI)
    assert len(_notifications(session, declare, "rc_pro")) == 2


def test_envoyer_emails_ignore_pas_la_ligne_sans_personne(session):
    cabinet, titulaire, responsable = _cabinet_declare(session, "coa")
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))
    alerter_cabinet(session, cabinet, AUJOURDHUI)

    class Envoyeur:
        def envoyer(self, expediteur_id, destinataire, sujet, corps):
            return True

    bilan = envoyer_emails_dus(session, Envoyeur())

    assert bilan["echus"] >= 2
    mails = _mails(session, [titulaire.email, responsable.email])
    # Le titulaire n'a pas activé ses envois (pas de compte Google) : la garde
    # écarte la ligne, qui reste en attente, comptée « non_actifs ».
    assert len(mails) == 2
    assert all(m.statut == "en_attente" and m.envoye_le is None for m in mails)
    assert bilan["envoyes"] == 0


def test_le_mail_regroupe_part_a_9h_paris(session):
    """Le cron tourne à 4h UTC : le mail regroupé est daté de 9h à Paris du jour
    examiné, pas de l'heure du cron."""
    from app.services.horloge import FUSEAU_PARIS

    cabinet, titulaire, responsable = _cabinet_declare(session, "coa")
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))
    alerter_cabinet(session, cabinet, AUJOURDHUI)

    mails = _mails(session, [titulaire.email, responsable.email])
    assert len(mails) == 2
    for mail in mails:
        local = mail.envoyer_le.astimezone(FUSEAU_PARIS)
        assert (local.date(), local.hour, local.minute) == (AUJOURDHUI, 9, 0)


def test_formation_cabinet_non_declare_pas_d_alerte(session):
    cabinet, titulaire, _ = _cabinet_declare(session, "coa", declare=False)
    make_utilisateur(session, cabinet, role="conseiller", nom="LAMBERT", prenom="Peter")

    assert alerter_cabinet(session, cabinet, AUJOURDHUI) == 0
    assert _notifications(session, cabinet) == []


def test_sans_titulaire_notification_posee_mail_en_file_sans_expediteur(session):
    """Pas de titulaire : le responsable réseau est notifié, le mail est mis en
    file avec `expediteur_id` nul, que la garde d'envoi n'enverra jamais (pas de
    boîte). Comportement assumé : la cloche reste le canal."""
    responsable = make_utilisateur(
        session, role_global="responsable_reseau", nom="DUBOIS", prenom="Claire"
    )
    cabinet = make_cabinet(session, make_reseau(session, responsable_id=responsable.id))
    cabinet.agrement_coa = True
    cabinet.agrements_declares_le = datetime(2026, 10, 1, tzinfo=timezone.utc)
    session.flush()
    _piece(session, cabinet, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))

    poses = alerter_cabinet(session, cabinet, AUJOURDHUI)

    assert poses == len(_notifications(session, cabinet)) > 0
    assert {n.utilisateur_id for n in _notifications(session, cabinet)} == {responsable.id}
    assert len(_notifications(session, cabinet, "rc_pro")) == 1
    (mail,) = _mails(session, [responsable.email])
    assert mail.expediteur_id is None and mail.statut == "en_attente"


def test_un_cabinet_en_echec_n_empeche_pas_les_autres(session, monkeypatch):
    sain, titulaire, _ = _cabinet_declare(session, "coa")
    casse, _, _ = _cabinet_declare(session, "coa")
    _piece(session, sain, "rc_pro", valeurs=RC_OK, date_expiration=date(2026, 12, 1))
    reel = alerter_conformite_cabinet.alerter_cabinet

    def alerter(s, cabinet, jour):
        if cabinet.id == casse.id:
            raise RuntimeError("évaluation en panne")
        return reel(s, cabinet, jour)

    monkeypatch.setattr(alerter_conformite_cabinet, "alerter_cabinet", alerter)

    bilan = alerter_conformite_cabinet.alerter_cabinets(session, AUJOURDHUI)

    assert bilan["en_echec"] >= 1
    assert len(_notifications(session, sain, "rc_pro")) == 2
    assert _notifications(session, casse) == []
