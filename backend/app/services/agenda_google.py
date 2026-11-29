"""Invitation Google Agenda et lien Google Meet.

En plus du mail, le conseiller peut envoyer une invitation Google Agenda qui
porte un Google Meet. Le Meet ne sert qu'en visio ; en présentiel il est
inutile, d'où une case à cocher dans la modale et jamais une déduction du
type de rendez-vous.

Brique quasi pure, sur le patron de `gmail_auth` : elle ne touche pas la
base et ne reçoit que le jeton chiffré du conseiller. Aucune dépendance
nouvelle, l'appel se fait en HTTP direct (`httpx`), comme tout ce que le
repo dit à Google.

POURQUOI CE SCOPE-CI PASSE ALORS QUE LA LECTURE GMAIL EST INTERDITE. La
règle du projet interdit tout scope de
lecture de boîte : Google les classe en RESTREINTS, ce qui impose un audit
de sécurité externe payé et refait tous les douze mois. `calendar.events`
n'est pas de cette classe : Google donne le calendrier en exemple de scope
SENSIBLE, comme le `gmail.send` déjà en place. Un scope sensible passe par
une revue Google, sans audit externe payant. La classe de coût du projet ne
change donc pas.

CE QUI NE DOIT JAMAIS ARRIVER : qu'un mail ne parte pas à cause de
l'agenda. Rien ici ne lève, tout rend un motif que l'appelant affiche. Un
mail non parti parce qu'une invitation a échoué serait une régression bien
pire que l'absence d'invitation.

L'ORDRE DES OPÉRATIONS EST IMPOSÉ par le lien Meet, qui doit figurer dans
le corps du mail : création de l'événement, puis composition, puis envoi
(`app/routers/mails.py`).

LECTURE DES CRÉNEAUX. La modale affiche l'agenda du conseiller pour qu'il
y choisisse sa date. Le même scope
`calendar.events` couvre la lecture des événements : rien à redemander en
console. Deux règles s'y ajoutent, qui ne se négocient pas :

- `plage` ne lève pas plus que `creer_invitation` : voir son agenda est un
  confort, saisir sa date reste le geste, et une panne Google ne doit pas
  figer un passage d'étape ;
- LES INTITULÉS SORTENT, BORNÉS. Le conseiller choisit sa date devant un
client, et le titre d'un rendez-vous nomme un AUTRE client : ce coût est
assumé pour qu'il reconnaisse ses propres rendez-vous.

LA SEMAINE, ET NON LE JOUR. Le conseiller voit l'agenda global de la
semaine pour choisir le jour et l'heure du rendez-vous client. La lecture
prend une PLAGE (`lire_creneaux(du, au)`) et rend ses jours groupés, tous
présents même vides. Un seul appel Google couvre les sept : le découper en
sept appels multiplierait le quota pour la même réponse.

PRÉSENTIEL OU VISIO, JAMAIS LES DEUX. L'adresse va dans
`location` de l'événement, le Meet reste la demande de conférence.
L'exclusion est tenue au schéma de la demande (`app/schemas/mails.py`).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import httpx

from app.config import reglages
from app.services import gmail_auth
from app.services.chiffrement import dechiffrer
from app.services.horloge import FUSEAU_PARIS

logger = logging.getLogger(__name__)

URL_EVENEMENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"

# Le scope demandé en plus de ceux de l'envoi de mail (`gmail_auth.SCOPES`).
SCOPE_AGENDA = "https://www.googleapis.com/auth/calendar.events"

FUSEAU = FUSEAU_PARIS.key
PARIS = FUSEAU_PARIS

# raccourci: le modèle ne porte PAS la durée d'un rendez-vous (`rendez_vous` :
# une date, une heure optionnelle, rien de plus). Défaut d'une heure plutôt
# qu'une colonne inventée sur une lecture du front. Plafond : un rendez-vous
# plus long occupe un créneau trop court, le conseiller l'étire dans son
# agenda ; l'écran annonce la durée pour qu'il le sache avant d'envoyer.
# Upgrade : durée en base (par étape ou saisie dans la modale).
DUREE_DEFAUT_MINUTES = 60

DELAI = 30

# UNE COULEUR PAR TYPE D'ÉTAPE :
# les managers lisent les agendas de leurs CGP d'un coup d'oeil. `colorId` de
# l'API Calendar (palette des événements, 1 à 11). Seule table de
# correspondance : tout événement posé ou corrigé par l'application la lit.
COULEUR_AGENDA_PAR_ETAPE = {
    "r_moins_1": "7",  # Paon (bleu clair) : R-1, présentation
    "r0": "5",  # Banane (jaune) : R0, audit
    "r1": "6",  # Mandarine (orange) : R1, découverte et bilan
    "r2": "3",  # Raisin (violet) : R2, stratégie et mise en place
    "r_sign": "10",  # Basilic (vert) : Rsign, signature
}
# Un rendez-vous d'étape dont l'étape n'est pas dite (appel d'un ancien front).
COULEUR_AGENDA_RDV_ETAPE = "8"  # Graphite


def couleur_agenda(etape: str | None) -> str:
    """Le `colorId` de l'événement d'un rendez-vous de cette étape."""
    return COULEUR_AGENDA_PAR_ETAPE.get(etape or "", COULEUR_AGENDA_RDV_ETAPE)

# La fin d'un créneau qui déborde sur le lendemain, sur la colonne du jour
# qu'il quitte. « 23:00 - 01:00 » sur une seule colonne dessinerait un bloc
# de hauteur négative ; la suite de l'événement se lit « 00:00 - ... » sur la
# colonne suivante, qui est bien là où elle se passe.
FIN_DE_JOUR = "24:00"

# Motifs rendus à l'appelant, qui les traduit à l'écran. Aucun ne porte de
# détail technique : ni jeton, ni corps de réponse Google.
MOTIF_SCOPE_MANQUANT = "scope_manquant"
MOTIF_BOITE_NON_CONNECTEE = "boite_non_connectee"
MOTIF_VISIO_INDISPONIBLE = "visio_indisponible"
MOTIF_ECHEC = "echec"
# Interne, jamais rendu à l'écran : l'événement gardé n'existe plus chez
# Google (404/410), l'appelant en pose un neuf (`agenda_opportunite`).
MOTIF_DISPARU = "disparu"


class ErreurAgenda(RuntimeError):
    """Google a refusé l'événement, ou sa réponse est inexploitable."""


class EvenementDisparu(ErreurAgenda):
    """L'événement visé n'existe plus chez Google (404 ou 410) : supprimé
    dans l'agenda, ou déjà retiré par une passe précédente."""


class ScopeAgendaManquant(ErreurAgenda):
    """Le jeton du conseiller ne porte pas `calendar.events`.

    Le cas normal, et non le cas rare : tout conseiller connecté avant l'ajout
    du scope agenda a un jeton qui n'a jamais vu ce scope, et Google ne l'ajoute pas
    rétroactivement. Leur jeton continue d'envoyer des mails ; seul l'agenda
    répond 403. Ils reconnectent leur boîte une fois dans les Réglages.
    """


@dataclass(frozen=True)
class Invitation:
    """Ce que l'appel a produit, du point de vue de l'écran.

    `motif` nul = tout s'est passé comme demandé. Renseigné, il se traduit
    en une phrase pour le conseiller ; l'invitation peut malgré tout avoir
    été créée (visio indisponible).
    """

    creee: bool
    lien_visio: str | None = None
    motif: str | None = None
    # L'événement posé ou corrigé chez Google : l'appelant le
    # garde sur l'opportunité pour le corriger ou le retirer ensuite
    # (`app/services/agenda_opportunite.py`). Nul si rien n'a été posé.
    evenement_id: str | None = None


@dataclass(frozen=True)
class Creneau:
    """Une heure déjà prise dans l'agenda du conseiller, et son intitulé.

    Heures de Paris, `HH:MM`. Les deux sont nulles pour un événement d'une
    journée entière : lui inventer 00:00-00:00 dirait au conseiller qu'il
    est libre l'après-midi.

    `intitule` : il sort, borné, pour que le conseiller voie l'heure et le
    nom de ses rendez-vous. Le coût reste vrai : le conseiller choisit sa
    date DEVANT son client, et le titre d'un rendez-vous nomme quelqu'un
    d'autre. L'utilité (reconnaître ses propres rendez-vous) l'emporte.

    Nul quand l'événement n'a pas de titre chez Google : on n'en fabrique
    pas. Tronqué, parce qu'un titre d'agenda n'a pas de longueur maximale et
    que la modale n'a pas de place pour un paragraphe.
    """

    debut: str | None
    fin: str | None
    intitule: str | None = None


@dataclass(frozen=True)
class JourAgenda:
    """Un jour de la plage demandée, et ce qui l'occupe.

    LE JOUR EST PORTÉ PAR LE GROUPE, pas par chaque créneau : sept jours qui
    répéteraient leur date sur chaque ligne ne diraient rien de plus, et un
    jour VIDE disparaîtrait de la réponse - or la grille de la semaine a
    besoin de sa colonne libre autant que des occupées, c'est même ce
    qu'elle vient montrer.
    """

    jour: date
    creneaux: tuple[Creneau, ...] = ()


@dataclass(frozen=True)
class PlageAgenda:
    """L'agenda d'une plage de jours, du point de vue de l'écran.

    `disponible` à faux = la modale n'affiche aucun agenda et le conseiller
    saisit sa date à la main. Jamais un blocage : une
    boîte non connectée, un jeton d'avant l'agenda ou une panne Google ne
    doivent pas empêcher de faire avancer une étape.

    UN JOUR ou SEPT passent par le même chemin : la grille de la semaine
    demande lundi-dimanche, rien n'interdit de redemander un
    jour seul. Un appel Google couvre la plage entière, ce n'est pas sept
    appels.
    """

    disponible: bool
    jours: tuple[JourAgenda, ...] = ()
    motif: str | None = None


def _lien_visio(evenement: dict) -> str | None:
    """Le lien Meet de l'événement rendu par Google.

    `hangoutLink` d'abord, puis les points d'entrée : la première clé est la
    plus stable, la seconde est celle que la documentation décrit.
    """
    if evenement.get("hangoutLink"):
        return evenement["hangoutLink"]
    entrees = (evenement.get("conferenceData") or {}).get("entryPoints") or []
    for entree in entrees:
        if entree.get("entryPointType") == "video" and entree.get("uri"):
            return entree["uri"]
    return None


def _scope_manquant(reponse: httpx.Response) -> bool:
    """Le 403 dit-il « ce jeton n'a pas le droit », et non « ce calendrier
    n'est pas à toi » ? Les deux sont des 403, ils ne se soignent pas
    pareil : le premier se règle en reconnectant la boîte."""
    if reponse.status_code != 403:
        return False
    try:
        erreur = reponse.json().get("error") or {}
    except ValueError:
        return False
    raisons = {detail.get("reason", "") for detail in erreur.get("errors") or []}
    message = erreur.get("message") or ""
    return "insufficientPermissions" in raisons or (
        "insufficient authentication scopes" in message.lower()
    )


def _jeton_frais(refresh_token_chiffre: bytes) -> str:
    """Un jeton d'accès frais, PORTEUR du scope d'agenda.

    Google énumère les scopes accordés dans la réponse de rafraîchissement.
    Les lire évite un appel voué au 403 sur ces conseillers.
    La clé peut manquer : le 403 des appels reste le filet.
    """
    jetons = gmail_auth.rafraichir_jeton(
        reglages.google_client_id,
        reglages.google_client_secret,
        dechiffrer(refresh_token_chiffre),
    )
    accordes = jetons.get("scope")
    if accordes is not None and SCOPE_AGENDA not in accordes.split():
        raise ScopeAgendaManquant("Scope d'agenda absent du jeton.")
    return jetons["access_token"]


def corps_evenement(
    titre: str,
    debut: datetime,
    fin: datetime,
    invite: str,
    avec_visio: bool,
    adresse: str | None = None,
    etape: str | None = None,
) -> dict:
    """L'événement tel qu'il est posté à Google. Fonction pure, extraite
    pour être lisible et testable sans réseau. Sa couleur dit l'étape
    (`couleur_agenda`).

    Le fuseau est nommé (`Europe/Paris`) EN PLUS de l'horodatage décalé : un
    créneau qui traverse un changement d'heure se lit alors comme le
    conseiller l'a saisi, et l'invité voit l'heure de sa propre zone.

    PRÉSENTIEL OU VISIO, JAMAIS LES DEUX : le lien pour la visio, ou l'adresse
    si le rendez-vous est au domicile de la personne. L'adresse va dans
    `location`, le champ que tous les clients d'agenda savent afficher et
    ouvrir dans un plan ; le Meet reste la demande de conférence. L'exclusion
    est tenue en amont, au schéma de la demande.
    """
    evenement: dict = {
        "summary": titre,
        "start": {"dateTime": debut.isoformat(), "timeZone": FUSEAU},
        "end": {"dateTime": fin.isoformat(), "timeZone": FUSEAU},
        "attendees": [{"email": invite}],
        "colorId": couleur_agenda(etape),
    }
    if adresse:
        evenement["location"] = adresse
    if avec_visio:
        # `requestId` identifie la DEMANDE de conférence : deux insertions
        # avec le même identifiant rendraient la même conférence. Neuf à
        # chaque appel, donc un Meet par rendez-vous.
        evenement["conferenceData"] = {
            "createRequest": {
                "requestId": str(uuid.uuid4()),
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        }
    return evenement


def inserer_evenement(
    access_token: str,
    titre: str,
    debut: datetime,
    fin: datetime,
    invite: str,
    avec_visio: bool,
    adresse: str | None = None,
    etape: str | None = None,
) -> dict:
    """Pose l'événement dans l'agenda principal du porteur du jeton et
    invite le client. Rend l'événement créé, lève `ErreurAgenda` sinon.

    `conferenceDataVersion=1` n'est pas décoratif : sans ce paramètre Google
    IGNORE `conferenceData` en silence et crée un rendez-vous sans Meet.
    `sendUpdates=all` est ce qui fait partir l'invitation chez le client ;
    sans lui l'événement n'existerait que dans l'agenda du conseiller.
    """
    reponse = httpx.post(
        URL_EVENEMENTS,
        headers={"Authorization": f"Bearer {access_token}"},
        params={"conferenceDataVersion": 1, "sendUpdates": "all"},
        json=corps_evenement(titre, debut, fin, invite, avec_visio, adresse, etape),
        timeout=DELAI,
    )
    if _scope_manquant(reponse):
        raise ScopeAgendaManquant(
            "Le jeton de ce conseiller ne porte pas l'autorisation d'agenda."
        )
    if reponse.status_code not in (200, 201):
        # Le corps de la réponse n'entre PAS dans le message : il remonte
        # jusqu'à l'écran, et rien de ce que Google renvoie n'a vocation à y
        # être lu. Le statut suffit à diagnostiquer.
        raise ErreurAgenda(
            f"Google Agenda a refusé l'événement (statut {reponse.status_code})."
        )
    try:
        return reponse.json()
    except ValueError as erreur:
        raise ErreurAgenda("Réponse Google Agenda invalide.") from erreur


# --- L'événement gardé : corriger, retirer, relire ------------------------
#
# Corriger en PATCH, retirer en DELETE où 404/410 valent succès, lire, et
# lister avec showDeleted. Sans événement gardé, l'invitation créerait
# l'événement puis l'oublierait : un report en posterait un second, une
# perte ou une pause le laisserait chez le client.


def _verifier(reponse: httpx.Response, geste: str) -> None:
    """Les refus communs aux gestes sur un événement gardé : scope absent,
    événement disparu, autre refus. Le corps de la réponse n'entre jamais
    dans le message (même règle qu'à l'insertion)."""
    if _scope_manquant(reponse):
        raise ScopeAgendaManquant(
            "Le jeton de ce conseiller ne porte pas l'autorisation d'agenda."
        )
    if reponse.status_code in (404, 410):
        raise EvenementDisparu(f"Événement introuvable ({geste}).")
    if reponse.status_code >= 400:
        raise ErreurAgenda(
            f"Google Agenda a refusé ({geste}, statut {reponse.status_code})."
        )


def _json(reponse: httpx.Response) -> dict:
    try:
        return reponse.json()
    except ValueError as erreur:
        raise ErreurAgenda("Réponse Google Agenda invalide.") from erreur


def corriger_evenement(access_token: str, evenement_id: str, corps: dict) -> dict:
    """PATCH de l'événement : seuls les champs de `corps` changent, le reste
    (le Meet déjà posé, notamment) demeure. `sendUpdates=all` : le client
    reçoit la mise à jour, comme il a reçu l'invitation. Lève
    `EvenementDisparu` sur 404/410."""
    params: dict = {"sendUpdates": "all"}
    if "conferenceData" in corps:
        params["conferenceDataVersion"] = 1
    reponse = httpx.patch(
        f"{URL_EVENEMENTS}/{evenement_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        params=params,
        json=corps,
        timeout=DELAI,
    )
    _verifier(reponse, "correction")
    return _json(reponse)


def supprimer_evenement(access_token: str, evenement_id: str) -> None:
    """DELETE de l'événement, le client prévenu (`sendUpdates=all`). Déjà
    retiré chez Google (404/410) : le but est atteint, rien ne lève."""
    reponse = httpx.delete(
        f"{URL_EVENEMENTS}/{evenement_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"sendUpdates": "all"},
        timeout=DELAI,
    )
    try:
        _verifier(reponse, "suppression")
    except EvenementDisparu:
        return


def lire_evenement(access_token: str, evenement_id: str) -> dict | None:
    """L'événement par son identifiant, ou None s'il n'existe plus (404/410).
    Un événement supprimé peut aussi revenir `status: cancelled` : c'est à
    l'appelant de le lire."""
    reponse = httpx.get(
        f"{URL_EVENEMENTS}/{evenement_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=DELAI,
    )
    try:
        _verifier(reponse, "lecture")
    except EvenementDisparu:
        return None
    return _json(reponse)


# Garde-fou de pagination : 20 pages de 250.
PAGES_MAX = 20


def lister_evenements(access_token: str, debut: datetime, fin: datetime) -> list[dict]:
    """Les événements de la fenêtre, SUPPRIMÉS COMPRIS (`showDeleted`) : un
    événement retiré de l'agenda revient `cancelled`, ce qui dit au
    rendez-vous qu'il ne tient plus au lieu de le laisser croire maintenu.
    `singleEvents` : chaque occurrence a son identifiant."""
    lus: list[dict] = []
    params: dict = {
        "timeMin": debut.isoformat(),
        "timeMax": fin.isoformat(),
        "singleEvents": "true",
        "showDeleted": "true",
        "maxResults": 250,
    }
    for _page in range(PAGES_MAX):
        reponse = httpx.get(
            URL_EVENEMENTS,
            headers={"Authorization": f"Bearer {access_token}"},
            params=params,
            timeout=DELAI,
        )
        _verifier(reponse, "liste")
        corps = _json(reponse)
        lus.extend(corps.get("items") or [])
        suivante = corps.get("nextPageToken")
        if not suivante:
            break
        params = {**params, "pageToken": suivante}
    return lus


def corps_correction(
    titre: str,
    debut: datetime,
    fin: datetime,
    invite: str,
    adresse: str | None = None,
    etape: str | None = None,
) -> dict:
    """Le PATCH d'une nouvelle invitation sur l'événement gardé : titre,
    créneau, invité, lieu, couleur de l'étape. Le lieu est toujours envoyé,
    vide en visio : un rendez-vous passé du domicile à la visio ne doit pas
    garder l'adresse. Aucune conférence ici : celle qui existe reste (le
    client garde son lien), `corriger_invitation` n'en demande une que s'il
    en manque."""
    corps = corps_evenement(
        titre, debut, fin, invite, avec_visio=False, adresse=adresse, etape=etape
    )
    corps["location"] = adresse or ""
    return corps


def corriger_invitation(
    refresh_token_chiffre: bytes | None,
    evenement_id: str,
    titre: str,
    date_rdv: date,
    heure_rdv: time,
    invite: str,
    avec_visio: bool,
    adresse: str | None = None,
    etape: str | None = None,
) -> Invitation:
    """La nouvelle invitation portée par l'événement déjà gardé, en PATCH et
    non en second POST. NE LÈVE JAMAIS, comme `creer_invitation`.

    `refresh_token_chiffre` est celui du CRÉATEUR de l'événement : c'est sa
    boîte qui le porte. Absent ou illisible : rien n'est touché et le motif
    le dit. Disparu chez Google : `MOTIF_DISPARU`, l'appelant en pose un
    neuf.

    raccourci: un rendez-vous passé de la visio au présentiel garde son Meet
    (la conférence n'est pas retirée). Plafond : un lien de visio inutile
    dans l'agenda du client, le mail ne le porte plus. Upgrade :
    `conferenceData: null` au PATCH si le besoin se présente.
    """
    if not refresh_token_chiffre:
        return Invitation(False, motif=MOTIF_BOITE_NON_CONNECTEE)
    try:
        access_token = _jeton_frais(refresh_token_chiffre)
        debut, fin = creneau(date_rdv, heure_rdv)
        evenement = corriger_evenement(
            access_token,
            evenement_id,
            corps_correction(titre, debut, fin, invite, adresse, etape),
        )
        if avec_visio and _lien_visio(evenement) is None:
            # Le Meet manque (l'événement était en présentiel) : demandé ici,
            # et seulement ici, pour ne jamais changer le lien d'un client
            # qui l'a déjà reçu.
            evenement = corriger_evenement(
                access_token,
                evenement_id,
                {"conferenceData": corps_evenement(titre, debut, fin, invite, True)[
                    "conferenceData"
                ]},
            )
    except EvenementDisparu:
        return Invitation(False, motif=MOTIF_DISPARU)
    except ScopeAgendaManquant:
        logger.warning(
            "agenda_google_scope_manquant",
            extra={"evenement": {"type": "agenda_google_scope_manquant"}},
        )
        return Invitation(False, motif=MOTIF_SCOPE_MANQUANT)
    except Exception:
        logger.exception(
            "agenda_google_correction_echouee",
            extra={"evenement": {"type": "agenda_google_correction_echouee"}},
        )
        return Invitation(False, motif=MOTIF_ECHEC)
    lien = _lien_visio(evenement) if avec_visio else None
    if avec_visio and lien is None:
        return Invitation(True, motif=MOTIF_VISIO_INDISPONIBLE, evenement_id=evenement_id)
    return Invitation(True, lien_visio=lien, evenement_id=evenement_id)


def deplacer_invitation(
    refresh_token_chiffre: bytes | None,
    evenement_id: str,
    debut: datetime,
) -> str:
    """Le report déplace l'événement gardé, rien d'autre : un PATCH du
    seul créneau, titre, invité et Meet demeurent. NE LÈVE JAMAIS. Rend
    `MOTIF_DISPARU` si l'événement n'existe plus, un autre motif si rien n'a
    pu être fait (jeton du créateur absent, scope, panne), None si c'est
    fait."""
    if not refresh_token_chiffre:
        return MOTIF_BOITE_NON_CONNECTEE
    fin = debut + timedelta(minutes=DUREE_DEFAUT_MINUTES)
    try:
        corriger_evenement(
            _jeton_frais(refresh_token_chiffre),
            evenement_id,
            {
                "start": {"dateTime": debut.isoformat(), "timeZone": FUSEAU},
                "end": {"dateTime": fin.isoformat(), "timeZone": FUSEAU},
            },
        )
    except EvenementDisparu:
        return MOTIF_DISPARU
    except ScopeAgendaManquant:
        return MOTIF_SCOPE_MANQUANT
    except Exception:
        logger.exception(
            "agenda_google_report_echoue",
            extra={"evenement": {"type": "agenda_google_report_echoue"}},
        )
        return MOTIF_ECHEC
    return None


def retirer_invitation(refresh_token_chiffre: bytes | None, evenement_id: str) -> bool:
    """Retire l'événement gardé (annulation, perte, pause, rendez-vous quitté
    avant sa date). NE LÈVE JAMAIS : vrai si l'événement n'est plus chez
    Google (retiré, ou déjà absent), faux si rien n'a pu être fait."""
    if not refresh_token_chiffre:
        return False
    try:
        supprimer_evenement(_jeton_frais(refresh_token_chiffre), evenement_id)
    except ScopeAgendaManquant:
        return False
    except Exception:
        logger.exception(
            "agenda_google_retrait_echoue",
            extra={"evenement": {"type": "agenda_google_retrait_echoue"}},
        )
        return False
    return True


def relire_evenements(
    refresh_token_chiffre: bytes, identifiants: set[str], debut: datetime, fin: datetime
) -> dict[str, dict | None]:
    """Les événements GARDÉS d'un conseiller, tels que Google les voit : un
    appel de liste sur la fenêtre (supprimés compris), puis un GET pour
    chaque gardé absent de la liste (déplacé hors fenêtre, ou supprimé pour
    de bon). Rend {identifiant : événement, ou None s'il n'existe plus}.
    LÈVE sur panne ou scope absent : la relecture saute ce conseiller.

    Les absents de la liste sont demandés un par un : on demande à l'agenda,
    on ne devine pas. Les événements inconnus ne sont pas lus : aucun import
    ici."""
    access_token = _jeton_frais(refresh_token_chiffre)
    vus = {
        element["id"]: element
        for element in lister_evenements(access_token, debut, fin)
        if element.get("id") in identifiants
    }
    for identifiant in identifiants - vus.keys():
        vus[identifiant] = lire_evenement(access_token, identifiant)
    return vus


def creneau(date_rdv: date, heure_rdv: time) -> tuple[datetime, datetime]:
    """Le créneau du rendez-vous, en heure de Paris. La date et l'heure sont
    celles que le conseiller a saisies dans la modale : elles se lisent à
    Paris, jamais dans le fuseau du navigateur ni en UTC."""
    debut = datetime.combine(date_rdv, heure_rdv, tzinfo=PARIS)
    return debut, debut + timedelta(minutes=DUREE_DEFAUT_MINUTES)


def creer_invitation(
    refresh_token_chiffre: bytes | None,
    titre: str,
    date_rdv: date,
    heure_rdv: time,
    invite: str,
    avec_visio: bool,
    adresse: str | None = None,
    etape: str | None = None,
) -> Invitation:
    """L'invitation demandée avec le mail. NE LÈVE JAMAIS : l'envoi du mail
    ne doit pas dépendre de l'agenda.

    Le jeton arrive CHIFFRÉ, tel qu'il vit en base : ce module n'ouvre
    jamais de session, et l'appelant n'a pas à manipuler de secret en clair.
    """
    if not refresh_token_chiffre:
        return Invitation(False, motif=MOTIF_BOITE_NON_CONNECTEE)
    try:
        access_token = _jeton_frais(refresh_token_chiffre)
        debut, fin = creneau(date_rdv, heure_rdv)
        evenement = inserer_evenement(
            access_token, titre, debut, fin, invite, avec_visio, adresse, etape
        )
    except ScopeAgendaManquant:
        # Attendu, pas exceptionnel : journalisé en avertissement, sans
        # trace d'exception qui ferait croire à une panne.
        logger.warning(
            "agenda_google_scope_manquant",
            extra={"evenement": {"type": "agenda_google_scope_manquant"}},
        )
        return Invitation(False, motif=MOTIF_SCOPE_MANQUANT)
    except Exception:
        # Toute autre panne (jeton illisible, réseau, quota, refus) : le
        # mail part sans lien et l'écran le dit. `logger.exception` ne
        # journalise que la pile ; aucun jeton n'y transite, les appels
        # Google ne portent le leur que dans un en-tête.
        logger.exception(
            "agenda_google_echoue",
            extra={"evenement": {"type": "agenda_google_echoue"}},
        )
        return Invitation(False, motif=MOTIF_ECHEC)
    lien = _lien_visio(evenement) if avec_visio else None
    evenement_id = evenement.get("id")
    if avec_visio and lien is None:
        # L'invitation est partie, la visio non : le conseiller doit le
        # savoir avant que le client ouvre un mail sans lien de connexion.
        return Invitation(True, motif=MOTIF_VISIO_INDISPONIBLE, evenement_id=evenement_id)
    return Invitation(True, lien_visio=lien, evenement_id=evenement_id)


# Un titre d'agenda n'a pas de longueur bornée chez Google, la modale si.
LONGUEUR_INTITULE = 60


def _intitule(evenement: dict) -> str | None:
    """Le titre de l'événement, borné, ou None s'il n'en a pas.

    Un événement sans titre existe (Google l'affiche « (Sans titre) ») :
    on ne lui en invente pas, l'écran montrera l'heure seule."""
    titre = (evenement.get("summary") or "").strip()
    if not titre:
        return None
    if len(titre) <= LONGUEUR_INTITULE:
        return titre
    return titre[: LONGUEUR_INTITULE - 1].rstrip() + "…"


def _jours(premier: date, dernier: date) -> list[date]:
    """Les jours de `premier` à `dernier` inclus, vide si l'ordre est
    inversé (un événement entièrement hors de la plage demandée)."""
    return [premier + timedelta(days=n) for n in range((dernier - premier).days + 1)]


def _jours_occupes(evenement: dict, du: date, au: date) -> list[tuple[date, Creneau]]:
    """Les jours de la plage que cet événement occupe, un créneau par jour.

    UN ÉVÉNEMENT DÉBORDE PARFOIS SON JOUR : une semaine de congés (journée
    entière du lundi au vendredi) et un rendez-vous à cheval sur minuit
    existent tous les deux. Ne les poser que sur leur premier jour
    laisserait les suivants LIBRES à l'écran, et c'est le pire sens de
    l'erreur : le conseiller proposerait au client une heure qu'il n'a pas.
    """
    borne_debut = evenement.get("start") or {}
    borne_fin = evenement.get("end") or {}
    titre = _intitule(evenement)

    if borne_debut.get("date"):
        # Journée entière : Google borne la fin au LENDEMAIN du dernier jour
        # occupé (fin exclusive), d'où le jour retiré.
        premier = date.fromisoformat(borne_debut["date"])
        dernier = (
            date.fromisoformat(borne_fin["date"]) - timedelta(days=1)
            if borne_fin.get("date")
            else premier
        )
        return [
            (jour, Creneau(None, None, titre))
            for jour in _jours(max(premier, du), min(dernier, au))
        ]

    if not borne_debut.get("dateTime"):
        # Ni date ni horodatage : rien d'exploitable, et rien à inventer.
        return []

    debut = datetime.fromisoformat(borne_debut["dateTime"]).astimezone(PARIS)
    fin = (
        datetime.fromisoformat(borne_fin["dateTime"]).astimezone(PARIS)
        if borne_fin.get("dateTime")
        else debut
    )
    premier, dernier = debut.date(), fin.date()
    fin_du_dernier = fin.strftime("%H:%M")
    # Une fin à minuit PILE appartient à la veille : 22:00-00:00 n'occupe pas
    # le lendemain, et lui donner une colonne y dessinerait un bloc vide. Le
    # jour rendu se ferme alors à 24:00, sa fin réelle vue de sa colonne.
    if dernier > premier and fin.time() == time(0, 0):
        dernier -= timedelta(days=1)
        fin_du_dernier = FIN_DE_JOUR
    return [
        (
            jour,
            Creneau(
                debut.strftime("%H:%M") if jour == premier else "00:00",
                fin_du_dernier if jour == dernier else FIN_DE_JOUR,
                titre,
            ),
        )
        for jour in _jours(max(premier, du), min(dernier, au))
    ]


def lire_creneaux(access_token: str, du: date, au: date) -> list[JourAgenda]:
    """Les créneaux déjà pris dans l'agenda principal du porteur du jeton,
    groupés par jour, du `du` au `au` INCLUS. Lève `ErreurAgenda` si Google
    refuse.

    UN SEUL APPEL POUR TOUTE LA PLAGE : `timeMin`/`timeMax` prennent
    n'importe quel intervalle, et sept appels pour une semaine coûteraient
    sept fois le quota Google pour la même réponse.

    `singleEvents=true` DÉPLIE les récurrences : sans lui, un rendez-vous
    hebdomadaire ne sortirait qu'à sa première date et le conseiller se
    croirait libre. `orderBy=startTime` l'exige, Google refuse la
    combinaison inverse.

    TOUS LES JOURS DE LA PLAGE SORTENT, même vides : un jour absent de la
    réponse et un jour libre ne se distinguent pas à l'écran, et la grille
    de la semaine a besoin de ses sept colonnes.
    """
    reponse = httpx.get(
        URL_EVENEMENTS,
        headers={"Authorization": f"Bearer {access_token}"},
        params={
            "timeMin": datetime.combine(du, time(0, 0), tzinfo=PARIS).isoformat(),
            "timeMax": datetime.combine(
                au + timedelta(days=1), time(0, 0), tzinfo=PARIS
            ).isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            # Le maximum que Google accepte. La plage est bornée à un mois
            # par la route : un agenda personnel n'y tient pas 2 500
            # événements, et paginer pour ce cas-là serait du code mort.
            "maxResults": 2500,
        },
        timeout=DELAI,
    )
    if _scope_manquant(reponse):
        raise ScopeAgendaManquant(
            "Le jeton de ce conseiller ne porte pas l'autorisation d'agenda."
        )
    if reponse.status_code != 200:
        # Même règle qu'à l'insertion : le corps de la réponse n'entre pas
        # dans le message, il remonterait jusqu'à l'écran.
        raise ErreurAgenda(
            f"Google Agenda a refusé la lecture (statut {reponse.status_code})."
        )
    try:
        elements = reponse.json().get("items") or []
    except ValueError as erreur:
        raise ErreurAgenda("Réponse Google Agenda invalide.") from erreur
    par_jour: dict[date, list[Creneau]] = {jour: [] for jour in _jours(du, au)}
    for element in elements:
        # Une instance annulée d'une récurrence et un événement marqué
        # « Disponible » ne prennent pas le créneau : les afficher ferait
        # renoncer le conseiller à une heure qui est libre.
        if element.get("status") == "cancelled":
            continue
        if element.get("transparency") == "transparent":
            continue
        for jour, creneau in _jours_occupes(element, du, au):
            par_jour[jour].append(creneau)
    return [JourAgenda(jour, tuple(creneaux)) for jour, creneaux in par_jour.items()]


def plage(refresh_token_chiffre: bytes | None, du: date, au: date) -> PlageAgenda:
    """L'agenda d'une plage de jours pour la modale. NE LÈVE JAMAIS,
    exactement comme `creer_invitation` : voir ses créneaux est un confort,
    saisir sa date reste le geste, et une panne Google ne doit pas figer un
    passage d'étape.
    """
    if not refresh_token_chiffre:
        return PlageAgenda(False, motif=MOTIF_BOITE_NON_CONNECTEE)
    try:
        jours = lire_creneaux(_jeton_frais(refresh_token_chiffre), du, au)
    except ScopeAgendaManquant:
        # Attendu sur les conseillers connectés avant l'ajout du scope agenda :
        # avertissement, pas trace d'exception.
        logger.warning(
            "agenda_google_scope_manquant",
            extra={"evenement": {"type": "agenda_google_scope_manquant"}},
        )
        return PlageAgenda(False, motif=MOTIF_SCOPE_MANQUANT)
    except Exception:
        logger.exception(
            "agenda_google_lecture_echouee",
            extra={"evenement": {"type": "agenda_google_lecture_echouee"}},
        )
        return PlageAgenda(False, motif=MOTIF_ECHEC)
    return PlageAgenda(True, jours=tuple(jours))
