"""Invitation Google Agenda et Google Meet.

Aucun appel réseau : `httpx.post` du module est monkeypatché, comme dans
`test_gmail_auth.py` et `test_envoyeur_gmail.py`.

Ce que ces tests verrouillent :

- ce qui est ENVOYÉ à Google (fuseau, créneau, invité, demande de
  conférence, `conferenceDataVersion`), la partie qu'aucun test
  d'intégration ne rattrapera ;
- le jeton SANS le scope d'agenda, cas de tous les conseillers connectés
  avant ce lot : motif rendu, jamais d'exception qui remonterait jusqu'à
  faire échouer l'envoi du mail ;
- qu'aucun jeton ne sort dans un motif ni dans un message d'erreur.
"""

from datetime import date, datetime, time

import httpx
import pytest
from cryptography.fernet import Fernet

from app.config import reglages
from app.services import agenda_google
from app.services.chiffrement import chiffrer

CLE_TEST = Fernet.generate_key().decode()

JOUR = date(2026, 8, 20)
HEURE = time(14, 30)


@pytest.fixture
def google_configure(monkeypatch):
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", CLE_TEST)


@pytest.fixture
def jeton_avec_agenda(monkeypatch):
    """Le rafraîchissement rend un jeton qui porte bien le scope d'agenda."""
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {
            "access_token": "at-frais",
            "scope": f"openid {agenda_google.SCOPE_AGENDA}",
        },
    )


def _reponse(donnees: dict, statut: int = 200) -> httpx.Response:
    return httpx.Response(
        statut, json=donnees, request=httpx.Request("POST", "https://exemple.test")
    )


def _evenement_google(lien: str | None = "https://meet.google.com/abc-defg-hij") -> dict:
    return {"id": "evt-1", "hangoutLink": lien} if lien else {"id": "evt-1"}


def _capturer_post(monkeypatch, reponse: httpx.Response) -> dict:
    capture: dict = {}

    def faux_post(url, **kwargs):
        capture.update(url=url, **kwargs)
        return reponse

    monkeypatch.setattr(agenda_google.httpx, "post", faux_post)
    return capture


def test_le_creneau_se_lit_a_paris_et_dure_une_heure():
    """Le modèle ne porte pas la durée d'un rendez-vous : défaut assumé
    d'une heure, dit à l'écran. Et l'heure saisie
    est celle de Paris, jamais celle du fuseau du serveur."""
    debut, fin = agenda_google.creneau(JOUR, HEURE)
    assert debut.isoformat() == "2026-08-20T14:30:00+02:00"
    assert (fin - debut).total_seconds() == 3600


def test_corps_evenement_avec_visio_demande_un_meet():
    corps = agenda_google.corps_evenement(
        "Luc MARTIN et Henri BERTIN - Bilan patrimonial",
        *agenda_google.creneau(JOUR, HEURE),
        "l.martin@exemple.com",
        True,
    )
    assert corps["start"]["timeZone"] == "Europe/Paris"
    assert corps["end"]["timeZone"] == "Europe/Paris"
    assert corps["attendees"] == [{"email": "l.martin@exemple.com"}]
    demande = corps["conferenceData"]["createRequest"]
    assert demande["conferenceSolutionKey"] == {"type": "hangoutsMeet"}
    assert demande["requestId"]


def test_corps_evenement_sans_visio_ne_demande_aucune_conference():
    """Le Meet ne sert qu'en visio : en présentiel il est inutile."""
    corps = agenda_google.corps_evenement(
        "Rendez-vous", *agenda_google.creneau(JOUR, HEURE), "l.martin@exemple.com", False
    )
    assert "conferenceData" not in corps


def test_deux_appels_demandent_deux_conferences_distinctes():
    """Deux insertions au même `requestId` rendraient la même conférence :
    deux rendez-vous partageraient un Meet."""
    creneau = agenda_google.creneau(JOUR, HEURE)
    premier = agenda_google.corps_evenement("A", *creneau, "l.martin@exemple.com", True)
    second = agenda_google.corps_evenement("B", *creneau, "l.martin@exemple.com", True)
    assert (
        premier["conferenceData"]["createRequest"]["requestId"]
        != second["conferenceData"]["createRequest"]["requestId"]
    )


def test_insertion_pose_les_parametres_qui_font_le_meet_et_l_invitation(monkeypatch):
    """Sans `conferenceDataVersion=1` Google ignore la demande de conférence
    EN SILENCE, et sans `sendUpdates=all` le client ne reçoit rien."""
    capture = _capturer_post(monkeypatch, _reponse(_evenement_google()))

    agenda_google.inserer_evenement(
        "at-frais",
        "Bilan patrimonial",
        *agenda_google.creneau(JOUR, HEURE),
        "l.martin@exemple.com",
        True,
    )

    assert capture["url"] == agenda_google.URL_EVENEMENTS
    assert capture["params"] == {"conferenceDataVersion": 1, "sendUpdates": "all"}
    assert capture["headers"]["Authorization"] == "Bearer at-frais"


def test_invitation_nominale_rend_le_lien_du_meet(
    google_configure, jeton_avec_agenda, monkeypatch
):
    _capturer_post(monkeypatch, _reponse(_evenement_google()))

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.creee is True
    assert invitation.lien_visio == "https://meet.google.com/abc-defg-hij"
    assert invitation.motif is None


def test_le_lien_se_lit_aussi_dans_les_points_d_entree(
    google_configure, jeton_avec_agenda, monkeypatch
):
    _capturer_post(
        monkeypatch,
        _reponse(
            {
                "id": "evt-1",
                "conferenceData": {
                    "entryPoints": [
                        {"entryPointType": "phone", "uri": "tel:+33100000000"},
                        {
                            "entryPointType": "video",
                            "uri": "https://meet.google.com/zzz-yyyy-xxx",
                        },
                    ]
                },
            }
        ),
    )

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.lien_visio == "https://meet.google.com/zzz-yyyy-xxx"


def test_invitation_sans_visio_ne_rend_aucun_lien(
    google_configure, jeton_avec_agenda, monkeypatch
):
    _capturer_post(monkeypatch, _reponse(_evenement_google()))

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=False,
    )

    assert invitation.creee is True
    assert invitation.lien_visio is None
    assert invitation.motif is None


def test_jeton_sans_scope_agenda_rend_le_motif_sans_appeler_google(
    google_configure, monkeypatch
):
    """LE CAS DE TOUS LES CONSEILLERS DÉJÀ CONNECTÉS : leur jeton n'a jamais
    vu ce scope et Google ne l'ajoute pas rétroactivement. Le rafraîchissement
    énumère les scopes accordés : l'appel voué au 403 ne part même pas."""
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {
            "access_token": "at-frais",
            "scope": "openid https://www.googleapis.com/auth/gmail.send",
        },
    )
    appels = _capturer_post(monkeypatch, _reponse(_evenement_google()))

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.creee is False
    assert invitation.motif == agenda_google.MOTIF_SCOPE_MANQUANT
    assert appels == {}


def test_403_de_scope_insuffisant_rend_le_meme_motif(
    google_configure, monkeypatch
):
    """Filet quand la réponse de rafraîchissement n'énumère pas les scopes :
    Google refuse alors l'insertion, et ce 403-là se soigne en reconnectant
    la boîte."""
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {"access_token": "at-frais"},
    )
    _capturer_post(
        monkeypatch,
        _reponse(
            {
                "error": {
                    "code": 403,
                    "message": "Request had insufficient authentication scopes.",
                    "errors": [{"reason": "insufficientPermissions"}],
                }
            },
            403,
        ),
    )

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.creee is False
    assert invitation.motif == agenda_google.MOTIF_SCOPE_MANQUANT


def test_autre_403_n_est_pas_un_scope_manquant(
    google_configure, jeton_avec_agenda, monkeypatch
):
    """Un 403 de quota ne se soigne pas en reconnectant sa boîte : lui dire
    le contraire enverrait le conseiller refaire un parcours OAuth inutile."""
    _capturer_post(
        monkeypatch,
        _reponse(
            {"error": {"code": 403, "errors": [{"reason": "rateLimitExceeded"}]}},
            403,
        ),
    )

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.motif == agenda_google.MOTIF_ECHEC


def test_evenement_cree_sans_meet_le_dit(
    google_configure, jeton_avec_agenda, monkeypatch
):
    """L'invitation est partie, la visio non : le conseiller doit le savoir
    avant que le client ouvre un mail sans lien de connexion."""
    _capturer_post(monkeypatch, _reponse(_evenement_google(lien=None)))

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.creee is True
    assert invitation.lien_visio is None
    assert invitation.motif == agenda_google.MOTIF_VISIO_INDISPONIBLE


def test_panne_google_ne_leve_jamais(google_configure, jeton_avec_agenda, monkeypatch):
    """L'envoi du mail ne doit pas dépendre de l'agenda : une panne rend un
    motif, elle ne remonte pas."""

    def casse(*a, **k):
        raise httpx.ConnectError("réseau coupé")

    monkeypatch.setattr(agenda_google.httpx, "post", casse)

    invitation = agenda_google.creer_invitation(
        chiffrer("rt"),
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.creee is False
    assert invitation.motif == agenda_google.MOTIF_ECHEC


def test_sans_boite_connectee_aucun_appel(google_configure, monkeypatch):
    appels = _capturer_post(monkeypatch, _reponse(_evenement_google()))

    invitation = agenda_google.creer_invitation(
        None,
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.motif == agenda_google.MOTIF_BOITE_NON_CONNECTEE
    assert appels == {}


def test_cle_tournee_rien_ne_casse(google_configure, monkeypatch):
    """Le jeton stocké est illisible (clé du fichier d'environnement
    changée) : cela se lit « pas d'invitation », pas une panne d'envoi."""
    jeton = chiffrer("rt")
    monkeypatch.setattr(
        reglages, "cle_chiffrement_secrets", Fernet.generate_key().decode()
    )
    rafraichissements: list = []
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda *a: rafraichissements.append(a) or {"access_token": "at"},
    )

    invitation = agenda_google.creer_invitation(
        jeton,
        titre="Bilan patrimonial",
        date_rdv=JOUR,
        heure_rdv=HEURE,
        invite="l.martin@exemple.com",
        avec_visio=True,
    )

    assert invitation.creee is False
    assert invitation.motif == agenda_google.MOTIF_ECHEC
    # Un jeton illisible s'arrête AVANT tout appel à Google.
    assert rafraichissements == []


def test_aucun_jeton_dans_le_message_d_erreur(monkeypatch):
    """Le motif et le message remontent jusqu'à l'écran : ni jeton ni corps
    de réponse Google n'y ont leur place."""
    _capturer_post(monkeypatch, _reponse({"error": {"message": "at-secret"}}, 500))

    with pytest.raises(agenda_google.ErreurAgenda) as echec:
        agenda_google.inserer_evenement(
            "at-tres-secret",
            "Bilan patrimonial",
            *agenda_google.creneau(JOUR, HEURE),
            "l.martin@exemple.com",
            True,
        )

    assert "at-tres-secret" not in str(echec.value)
    assert "at-secret" not in str(echec.value)
    assert "500" in str(echec.value)


def test_le_debut_du_creneau_traverse_le_changement_d_heure():
    """L'horodatage est décalé ET le fuseau est nommé : un rendez-vous
    d'hiver ne se décale pas d'une heure."""
    debut, _ = agenda_google.creneau(date(2026, 12, 15), time(9, 0))
    assert debut.isoformat() == "2026-12-15T09:00:00+01:00"


def test_le_datetime_porte_bien_une_heure_de_paris():
    debut, fin = agenda_google.creneau(JOUR, HEURE)
    assert isinstance(debut, datetime)
    assert debut.tzinfo is not None and fin.tzinfo is not None


# ---------------------------------------------------------------------------
# Lecture des créneaux déjà pris
#
# Le conseiller voit son agenda et y sélectionne sa date. Il la choisit sa date sans quitter l'outil, donc sans
# ouvrir son agenda dans un autre onglet devant son client.
#
# AUCUN TITRE NE SORT D'ICI, et ces tests le verrouillent : le conseiller fait
# ce geste DEVANT un client, l'intitulé d'un rendez-vous nomme un AUTRE client.
# ---------------------------------------------------------------------------


def _capturer_get(monkeypatch, reponse: httpx.Response) -> dict:
    capture: dict = {}

    def faux_get(url, **kwargs):
        capture.update(url=url, **kwargs)
        return reponse

    monkeypatch.setattr(agenda_google.httpx, "get", faux_get)
    return capture


def _reponse_get(donnees: dict, statut: int = 200) -> httpx.Response:
    return httpx.Response(
        statut, json=donnees, request=httpx.Request("GET", "https://exemple.test")
    )


def _creneaux(jeton: str = "at-frais", jour=JOUR) -> tuple:
    """Les créneaux d'UN jour : la plage d'un jour, dégroupée.

    La lecture prend une plage (grille de la semaine).
    Les tests qui portent sur la lecture d'un événement - fuseau, titre,
    journée entière - n'ont rien à dire du groupement et gardent leur forme
    d'origine."""
    (unique,) = agenda_google.lire_creneaux(jeton, jour, jour)
    return unique.creneaux


def _evenement(debut: str, fin: str, **surcharges) -> dict:
    return {
        "id": "evt",
        "summary": "Rendez-vous d'un autre client",
        "start": {"dateTime": debut},
        "end": {"dateTime": fin},
    } | surcharges


def test_la_lecture_borne_la_journee_a_paris_et_deplie_les_recurrences(
    monkeypatch,
):
    """`singleEvents` déplie les récurrences (sans lui, un rendez-vous
    hebdomadaire ne sort qu'à sa première date et le conseiller se croit
    libre). `orderBy=startTime` ne marche qu'avec lui, Google refuse la
    combinaison inverse."""
    capture = _capturer_get(monkeypatch, _reponse_get({"items": []}))

    agenda_google.lire_creneaux("at-frais", JOUR, JOUR)

    assert capture["url"] == agenda_google.URL_EVENEMENTS
    assert capture["headers"]["Authorization"] == "Bearer at-frais"
    assert capture["params"]["timeMin"] == "2026-08-20T00:00:00+02:00"
    assert capture["params"]["timeMax"] == "2026-08-21T00:00:00+02:00"
    assert capture["params"]["singleEvents"] == "true"
    assert capture["params"]["orderBy"] == "startTime"


def test_les_creneaux_sortent_en_heures_de_paris_avec_leur_titre(monkeypatch):
    """Le conseiller lit l'intitulé d'un rendez-vous déjà pris (entre 9h30
    et 11h30, par exemple) pour placer le suivant juste après.

    Ce test a tenu l'inverse : aucun titre ne sortait, parce
    que l'écran est tourné vers un client et que ce titre nomme quelqu'un
    d'autre. Ce coût n'a pas disparu, il est assumé : reconnaître ses
    propres rendez-vous vaut mieux qu'une liste d'heures anonymes."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement("2026-08-20T09:00:00+02:00", "2026-08-20T10:30:00+02:00"),
                    _evenement("2026-08-20T14:00:00+02:00", "2026-08-20T15:00:00+02:00"),
                ]
            }
        ),
    )

    creneaux = _creneaux()

    assert [(c.debut, c.fin) for c in creneaux] == [("09:00", "10:30"), ("14:00", "15:00")]
    assert [c.intitule for c in creneaux] == [
        "Rendez-vous d'un autre client", "Rendez-vous d'un autre client",
    ]


def test_un_evenement_sans_titre_n_en_recoit_pas_un(monkeypatch):
    """Un événement sans titre existe (Google l'affiche « (Sans titre) ») :
    on ne lui en invente pas, l'écran montrera son heure seule."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-20T09:00:00+02:00",
                        "2026-08-20T10:00:00+02:00",
                        summary="   ",
                    )
                ]
            }
        ),
    )

    assert _creneaux()[0].intitule is None


def test_un_titre_trop_long_est_borne(monkeypatch):
    """Un titre d'agenda n'a pas de longueur maximale chez Google, la
    modale si : elle a une colonne, pas un paragraphe."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-20T09:00:00+02:00",
                        "2026-08-20T10:00:00+02:00",
                        summary="Onboarding " * 20,
                    )
                ]
            }
        ),
    )

    intitule = _creneaux()[0].intitule
    assert intitule is not None
    assert len(intitule) == agenda_google.LONGUEUR_INTITULE
    assert intitule.endswith("…")


def test_un_evenement_de_journee_entiere_n_a_pas_d_heure(monkeypatch):
    """Un congé posé sur la journée n'a que des dates chez Google : lui
    inventer 00:00-00:00 dirait au conseiller qu'il est libre l'après-midi."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    {
                        "id": "evt",
                        "summary": "Congés",
                        "start": {"date": "2026-08-20"},
                        "end": {"date": "2026-08-21"},
                    }
                ]
            }
        ),
    )

    (creneau,) = _creneaux()

    assert creneau.debut is None and creneau.fin is None


def test_les_evenements_annules_ou_marques_disponible_n_occupent_rien(
    monkeypatch,
):
    """Une instance annulée d'une récurrence et un événement marqué
    « Disponible » chez Google ne prennent pas le créneau : les afficher
    ferait renoncer le conseiller à une heure qui est libre."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-20T09:00:00+02:00",
                        "2026-08-20T10:00:00+02:00",
                        status="cancelled",
                    ),
                    _evenement(
                        "2026-08-20T11:00:00+02:00",
                        "2026-08-20T12:00:00+02:00",
                        transparency="transparent",
                    ),
                    _evenement(
                        "2026-08-20T16:00:00+02:00", "2026-08-20T17:00:00+02:00"
                    ),
                ]
            }
        ),
    )

    creneaux = _creneaux()

    assert [(c.debut, c.fin) for c in creneaux] == [("16:00", "17:00")]


def test_un_evenement_d_un_autre_fuseau_se_lit_a_paris(monkeypatch):
    """Google rend l'horodatage dans le fuseau de l'événement. Sans
    conversion, un rendez-vous saisi à Londres s'afficherait une heure trop
    tôt dans l'agenda parisien du conseiller."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-20T09:00:00+01:00", "2026-08-20T10:00:00+01:00"
                    )
                ]
            }
        ),
    )

    (creneau,) = _creneaux()

    assert (creneau.debut, creneau.fin) == ("10:00", "11:00")


def test_plage_nominale_rend_les_creneaux_et_se_dit_disponible(
    google_configure, jeton_avec_agenda, monkeypatch
):
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-20T09:00:00+02:00", "2026-08-20T10:00:00+02:00"
                    )
                ]
            }
        ),
    )

    lecture = agenda_google.plage(chiffrer("rt"), JOUR, JOUR)

    assert lecture.disponible is True
    assert lecture.motif is None
    (jour,) = lecture.jours
    assert jour.jour == JOUR
    assert [(c.debut, c.fin) for c in jour.creneaux] == [("09:00", "10:00")]


def test_sans_boite_connectee_la_plage_se_dit_indisponible_sans_lever(
    google_configure,
):
    """Dégradation : un conseiller sans boîte Google saisit sa date à la
    main, comme avant ce lot. Rien ne lève, rien ne bloque la modale."""
    lecture = agenda_google.plage(refresh_token_chiffre=None, du=JOUR, au=JOUR)

    assert lecture.disponible is False
    assert lecture.motif == agenda_google.MOTIF_BOITE_NON_CONNECTEE
    assert lecture.jours == ()


def test_jeton_sans_scope_agenda_ne_lit_rien_et_le_dit(
    google_configure, monkeypatch
):
    """Même cas qu'à l'invitation : le jeton d'avant ce lot n'a jamais vu le
    scope. L'écran le traduit en « reconnectez votre boîte »."""
    monkeypatch.setattr(
        agenda_google.gmail_auth,
        "rafraichir_jeton",
        lambda *a: {
            "access_token": "at-frais",
            "scope": "openid https://www.googleapis.com/auth/gmail.send",
        },
    )
    capture = _capturer_get(monkeypatch, _reponse_get({"items": []}))

    lecture = agenda_google.plage(chiffrer("rt"), JOUR, JOUR)

    assert lecture.disponible is False
    assert lecture.motif == agenda_google.MOTIF_SCOPE_MANQUANT
    assert capture == {}


def test_une_panne_de_lecture_ne_leve_pas_et_rend_le_motif_d_echec(
    google_configure, jeton_avec_agenda, monkeypatch
):
    """La modale doit rester utilisable quand Google tombe : la date se
    saisit à la main."""
    _capturer_get(monkeypatch, _reponse_get({"error": {"message": "at-secret"}}, 500))

    lecture = agenda_google.plage(chiffrer("rt"), JOUR, JOUR)

    assert lecture.disponible is False
    assert lecture.motif == agenda_google.MOTIF_ECHEC
    assert lecture.jours == ()


def test_l_adresse_du_presentiel_va_dans_le_lieu_de_l_evenement():
    """L'adresse du rendez-vous quand il a lieu au domicile de la
    personne. `location` est le champ que tous les clients d'agenda
    affichent et savent ouvrir dans un plan."""
    corps = agenda_google.corps_evenement(
        "Bilan patrimonial",
        *agenda_google.creneau(JOUR, HEURE),
        "l.martin@exemple.com",
        False,
        "12 rue de la Paix, 75002 Paris",
    )

    assert corps["location"] == "12 rue de la Paix, 75002 Paris"
    assert "conferenceData" not in corps


def test_sans_adresse_l_evenement_ne_porte_aucun_lieu():
    """Une clé `location` vide s'afficherait comme un lieu chez le client."""
    corps = agenda_google.corps_evenement(
        "Bilan patrimonial",
        *agenda_google.creneau(JOUR, HEURE),
        "l.martin@exemple.com",
        True,
    )

    assert "location" not in corps


# ---------------------------------------------------------------------------
# LA SEMAINE, et non plus le jour
#
# Le conseiller voit l'agenda global de la semaine pour choisir le jour et
# l'heure qui conviennent au moment du rendez-vous client. La grille lit lundi-dimanche d'un coup.
#
# CE QUE CES TESTS VERROUILLENT, et qui n'existait pas au jour seul : un
# événement qui DÉBORDE son jour (congés de la semaine, rendez-vous à cheval
# sur minuit) occupe chacun des jours qu'il couvre. Ne le poser que sur son
# premier jour laisserait les suivants libres à l'écran - le pire sens de
# l'erreur, le conseiller proposerait une heure qu'il n'a pas.
# ---------------------------------------------------------------------------

LUNDI = date(2026, 8, 24)
DIMANCHE = date(2026, 8, 30)


def test_la_semaine_se_lit_en_un_seul_appel(monkeypatch):
    """Sept appels pour sept jours coûteraient sept fois le quota Google
    pour la même réponse : `timeMin`/`timeMax` prennent la plage entière."""
    capture = _capturer_get(monkeypatch, _reponse_get({"items": []}))

    agenda_google.lire_creneaux("at-frais", LUNDI, DIMANCHE)

    assert capture["params"]["timeMin"] == "2026-08-24T00:00:00+02:00"
    assert capture["params"]["timeMax"] == "2026-08-31T00:00:00+02:00"


def test_chaque_jour_de_la_plage_sort_meme_libre(monkeypatch):
    """Un jour absent de la réponse et un jour libre ne se distinguent pas à
    l'écran : la grille a besoin de ses sept colonnes, dans l'ordre."""
    _capturer_get(monkeypatch, _reponse_get({"items": []}))

    jours = agenda_google.lire_creneaux("at-frais", LUNDI, DIMANCHE)

    assert [j.jour for j in jours] == [
        date(2026, 8, jour) for jour in range(24, 31)
    ]
    assert all(j.creneaux == () for j in jours)


def test_chaque_evenement_tombe_dans_la_colonne_de_son_jour(monkeypatch):
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-24T09:00:00+02:00", "2026-08-24T10:00:00+02:00"
                    ),
                    _evenement(
                        "2026-08-27T14:00:00+02:00", "2026-08-27T15:30:00+02:00"
                    ),
                ]
            }
        ),
    )

    jours = {j.jour: j.creneaux for j in agenda_google.lire_creneaux(
        "at-frais", LUNDI, DIMANCHE
    )}

    assert [(c.debut, c.fin) for c in jours[date(2026, 8, 24)]] == [("09:00", "10:00")]
    assert [(c.debut, c.fin) for c in jours[date(2026, 8, 27)]] == [("14:00", "15:30")]
    assert jours[date(2026, 8, 25)] == ()


def test_une_semaine_de_conges_occupe_chacun_de_ses_jours(monkeypatch):
    """Google borne la fin d'une journée entière au LENDEMAIN du dernier
    jour occupé. Ne poser les congés que sur le lundi laisserait le
    conseiller proposer un rendez-vous le mercredi de ses vacances."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    {
                        "id": "evt",
                        "summary": "Congés",
                        "start": {"date": "2026-08-24"},
                        "end": {"date": "2026-08-28"},
                    }
                ]
            }
        ),
    )

    jours = {j.jour: j.creneaux for j in agenda_google.lire_creneaux(
        "at-frais", LUNDI, DIMANCHE
    )}

    for numero in range(24, 28):
        (creneau,) = jours[date(2026, 8, numero)]
        assert (creneau.debut, creneau.fin, creneau.intitule) == (None, None, "Congés")
    assert jours[date(2026, 8, 28)] == ()


def test_un_rendez_vous_a_cheval_sur_minuit_occupe_les_deux_jours(monkeypatch):
    """`23:00 - 01:00` sur une seule colonne dessinerait un bloc de hauteur
    négative. Le jour qu'il quitte se ferme à `24:00`, la suite se lit sur
    la colonne du lendemain, là où elle se passe."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-24T23:00:00+02:00", "2026-08-25T01:00:00+02:00"
                    )
                ]
            }
        ),
    )

    jours = {j.jour: j.creneaux for j in agenda_google.lire_creneaux(
        "at-frais", LUNDI, DIMANCHE
    )}

    assert [(c.debut, c.fin) for c in jours[date(2026, 8, 24)]] == [("23:00", "24:00")]
    assert [(c.debut, c.fin) for c in jours[date(2026, 8, 25)]] == [("00:00", "01:00")]


def test_une_fin_a_minuit_pile_n_occupe_pas_le_lendemain(monkeypatch):
    """`22:00 - 00:00` finit la veille : donner une colonne au lendemain y
    dessinerait un bloc vide."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    _evenement(
                        "2026-08-24T22:00:00+02:00", "2026-08-25T00:00:00+02:00"
                    )
                ]
            }
        ),
    )

    jours = {j.jour: j.creneaux for j in agenda_google.lire_creneaux(
        "at-frais", LUNDI, DIMANCHE
    )}

    assert [(c.debut, c.fin) for c in jours[date(2026, 8, 24)]] == [("22:00", "24:00")]
    assert jours[date(2026, 8, 25)] == ()


def test_un_evenement_qui_deborde_la_plage_est_coupe_a_ses_bornes(monkeypatch):
    """Google rend un événement qui MORD sur la plage, congés commencés la
    semaine d'avant compris. Aucun jour hors des sept demandés ne doit
    apparaître : la grille les indexerait dans le vide."""
    _capturer_get(
        monkeypatch,
        _reponse_get(
            {
                "items": [
                    {
                        "id": "evt",
                        "summary": "Congés",
                        "start": {"date": "2026-08-20"},
                        "end": {"date": "2026-09-03"},
                    }
                ]
            }
        ),
    )

    jours = agenda_google.lire_creneaux("at-frais", LUNDI, DIMANCHE)

    assert [j.jour for j in jours] == [date(2026, 8, jour) for jour in range(24, 31)]
    assert all(len(j.creneaux) == 1 for j in jours)


# --- Une couleur par type d'étape ---


def test_une_couleur_par_etape_distincte_et_valide():
    """Les managers lisent les agendas : chaque étape a sa couleur, le
    rendez-vous d'étape sans étape dite a la sienne, toutes dans la palette
    des événements de l'API Calendar (`colorId` 1 à 11)."""
    table = agenda_google.COULEUR_AGENDA_PAR_ETAPE
    assert set(table) == {"r_moins_1", "r0", "r1", "r2", "r_sign"}
    couleurs = [*table.values(), agenda_google.COULEUR_AGENDA_RDV_ETAPE]
    assert len(set(couleurs)) == len(couleurs)
    assert all(c in {str(n) for n in range(1, 12)} for c in couleurs)
    assert agenda_google.couleur_agenda(None) == agenda_google.COULEUR_AGENDA_RDV_ETAPE
    assert agenda_google.couleur_agenda("inconnue") == agenda_google.COULEUR_AGENDA_RDV_ETAPE


@pytest.mark.parametrize("etape", ["r_moins_1", "r0", "r1", "r2", "r_sign"])
def test_l_evenement_pose_porte_la_couleur_de_son_etape(monkeypatch, etape):
    capture = _capturer_post(monkeypatch, _reponse(_evenement_google()))
    agenda_google.inserer_evenement(
        "at-frais", "R", *agenda_google.creneau(JOUR, HEURE), "l.martin@exemple.com",
        False, None, etape,
    )
    assert capture["json"]["colorId"] == agenda_google.COULEUR_AGENDA_PAR_ETAPE[etape]


def test_la_creation_et_la_correction_portent_la_couleur(
    google_configure, jeton_avec_agenda, monkeypatch
):
    capture = _capturer_post(monkeypatch, _reponse(_evenement_google()))
    agenda_google.creer_invitation(
        chiffrer("rt"), titre="R", date_rdv=JOUR, heure_rdv=HEURE,
        invite="l.martin@exemple.com", avec_visio=False, etape="r0",
    )
    assert capture["json"]["colorId"] == agenda_google.COULEUR_AGENDA_PAR_ETAPE["r0"]

    corrections: list[dict] = []
    monkeypatch.setattr(
        agenda_google, "corriger_evenement",
        lambda _at, _id, corps: corrections.append(corps) or {"id": "evt-1"},
    )
    agenda_google.corriger_invitation(
        chiffrer("rt"), "evt-1", titre="R", date_rdv=JOUR, heure_rdv=HEURE,
        invite="l.martin@exemple.com", avec_visio=False, etape="r1",
    )
    assert corrections[0]["colorId"] == agenda_google.COULEUR_AGENDA_PAR_ETAPE["r1"]
