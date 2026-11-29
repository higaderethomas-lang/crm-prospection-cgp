"""Templates des mails automatiques de rendez-vous.

TEXTES PAR DÉFAUT, calés sur le process de vente du cabinet : un mail de
confirmation par étape du pipe, objet « Prénom NOM client et Prénom NOM CGP -
objet de l'étape », signature commune « Prénom NOM CGP / Conseiller en
gestion de patrimoine / téléphone » (téléphone omis s'il est vide). Le « [votre
profession] » du mail R-1 reste TEL QUEL dans le corps : champ libre que le
CGP adapte avant envoi (pas de cibles configurées).

CE MODULE PORTE LES TEXTES PAR DÉFAUT et le rendu. Un CGP peut réécrire
chacun de ces modèles : la résolution
(modèle personnalisé sinon défaut, signature libre sinon calculée) vit dans
`app/services/templates_mails.py`, seul appelant de `rendre` et seul chemin
de composition, file automatique comme bloc manuel du front.
Le front ne porte plus de copie des textes : il les demande au back.
"""

import re
from datetime import date, time

from app.services.noms import nom_famille, prenom_affiche

# Ancre du lien de dépôt : posée dans les templates qui portent le
# lien (r0, r_sign, rappel de veille), remplacée par l'URL au rendu, ligne
# retirée sans trace quand aucun lien n'existe (rappel recréé post-lapin
# sans lien vivant). Même mécanique que l'ancre du front (mail-rdv.ts).
ANCRE_LIEN_DEPOT = "{lien_depot}"

# Ancre du lien de visioconférence, même mécanique que
# celle du dépôt : remplacée par l'URL du Meet, ligne retirée sans trace
# quand il n'y en a pas.
#
# Elle N'EST PAS une variable de modèle : `VARIABLES_ACCEPTEES` la
# refuse volontairement. Un modèle qui la porterait serait rendu par la file
# automatique, qui ne crée aucun événement, et le client lirait
# « {lien_visio} » en clair. Elle ne vit que dans le corps composé à la main
# de la modale, où la case à cocher la pose et où l'envoi immédiat
# la résout toujours.
ANCRE_LIEN_VISIO = "{lien_visio}"

# Ancre de l'adresse du rendez-vous (le domicile du client, par exemple).
# PRÉSENTIEL OU VISIO, JAMAIS LES DEUX : le corps porte
# l'une ou l'autre, l'exclusion est tenue au schéma de la demande.
#
# Elle passe par une ancre plutôt que par du texte écrit au front, pour la
# même raison que le Meet : le corps se compose une fois, puis l'adresse se
# corrige jusqu'au dernier moment sans réécrire le mail sous les doigts du
# conseiller. Et comme `{lien_visio}`, elle n'est PAS une variable de modèle
# : la file automatique ne sait pas où se tient le rendez-vous,
# elle enverrait « {adresse} » en clair chez le client.
ANCRE_ADRESSE = "{adresse}"

# Phrases du lien de dépôt : elles servent à ÉCRIRE
# les corps par défaut (ici) et ceux des relances (services/relances_pieces).
# Deux formulations : celle des documents à préparer (r0, rappel) et celle
# des pièces déjà nommées par le corps (r_sign, mail du lien de dépôt).
MARQUEUR_LIEN_DEPOT = "Vous pouvez déposer vos documents en toute sécurité ici : "
MARQUEUR_LIEN_DEPOT_PIECES = "Vous pouvez les déposer en toute sécurité ici : "

# RELIRE l'URL d'un corps déjà rendu ne passe PAS par ces phrases (modèles
# personnalisables) : un CGP qui réécrit son modèle
# réécrit d'abord la phrase qui précède le lien, et une relecture par phrase
# aurait cessé de trouver l'URL en silence - report qui perd le lien,
# renouvellement qui laisse une URL morte dans un mail en attente. L'URL
# s'identifie donc à elle-même : le chemin `/depot/<jeton>` du portail
# est le seul de l'application, quel que soit le texte autour et quel que
# soit l'hôte (`APP_URL_PUBLIQUE` se dérive de `SITE_ADDRESS` et peut avoir
# changé depuis la programmation d'une ligne encore `en_attente`).
URL_DEPOT = re.compile(r"https?://\S*/depot/\S+")

MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)

# La ligne du mail R0 qui demande la fiche de paie : retirée pour qui ne
# touche pas de salaire (`retirer_fiche_de_paie`).
LIGNE_FICHE_DE_PAIE_R0 = "- Dernière fiche de paie de décembre\n"


def retirer_fiche_de_paie(corps: str) -> str:
    """Le corps sans la ligne de la fiche de paie, pour un retraité, un
    indépendant ou un client sans activité (`pieces_depot.situation_salariee`
    faux) : une liste qui ne parle pas du client est une liste qu'il ne
    lit pas. Un modèle réécrit par le CGP qui ne porte plus cette ligne
    exacte reste tel quel : c'est son texte."""
    return corps.replace(LIGNE_FICHE_DE_PAIE_R0, "", 1)


# Un template de confirmation par étape du pipe : le mail confirme le
# rendez-vous de l'étape CIBLE d'une avancée. `objet` est la partie
# spécifique du sujet (voir `sujet_mail`) ; le corps porte {bonjour_prenom},
# {date} (avec l'heure quand elle existe), {lien_depot} là où le PROCESS DE
# VENTE met le lien, et {signature}.
TEMPLATES_CONFIRMATION = {
    "r_moins_1": {
        "objet": "Présentation accompagnement patrimonial",
        "corps": (
            "{bonjour_prenom}\n\n"
            "Suite à ma prise de contact, je vous confirme notre échange du "
            "{date} à votre domicile / en visio afin de vous présenter notre "
            "service d'accompagnement patrimonial à destination de "
            "[votre profession].\n\n"
            "Bonne journée à vous,\n\n"
            "{signature}"
        ),
    },
    "r0": {
        "objet": "Bilan patrimonial",
        "corps": (
            "{bonjour_prenom}\n\n"
            "Comme convenu, je vous confirme notre premier échange du {date} "
            "à votre domicile / en visio.\n\n"
            "Pouvez-vous, je vous prie, préparer les documents suivants pour "
            "ce RDV afin de pouvoir vous conseiller au mieux sur vos besoins "
            "et objectifs :\n\n"
            # La pièce d'identité se demande dès R0, la fiche de paie est
            # celle de décembre : de janvier à l'été, le nouvel
            # avis d'imposition n'existe pas encore ; le cumul net annuel de
            # la fiche de décembre est alors le seul revenu de l'année
            # précédente connaissable. L'avis d'imposition sert AUSSI aux
            # plafonds de versement PER (dernière page).
            "- Dernier avis d'impôt\n"
            "- Pièce d'identité en cours de validité\n"
            + LIGNE_FICHE_DE_PAIE_R0 +
            "- Vision globale sur votre épargne financière\n"
            "- Vision sur vos crédits en cours\n\n"
            + MARQUEUR_LIEN_DEPOT + ANCRE_LIEN_DEPOT + "\n\n"
            "Je vous souhaite une excellente semaine,\n\n"
            "Bonne journée à vous,\n\n"
            "{signature}"
        ),
    },
    "r1": {
        "objet": "Préconisation d'investissement",
        "corps": (
            "{bonjour_prenom}\n\n"
            "Je vous remercie pour notre échange du jour.\n"
            "Comme convenu, je vous confirme notre deuxième RDV du {date} à "
            "votre domicile / en visio afin de vous présenter les solutions "
            "adaptées à votre situation et vos objectifs.\n\n"
            "Je vous souhaite une excellente semaine,\n\n"
            "Bonne journée à vous,\n\n"
            "{signature}"
        ),
    },
    "r2": {
        "objet": "Mise en place des préconisations",
        "corps": (
            "{bonjour_prenom}\n\n"
            "Merci pour notre échange d'aujourd'hui.\n\n"
            "Comme convenu, je vous confirme notre rendez-vous du {date} à "
            "votre domicile / en visio, afin de vous présenter la mise en "
            "place des préconisations validées ensemble.\n\n"
            "Je vous souhaite une excellente semaine,\n\n"
            "Bonne journée à vous,\n\n"
            "{signature}"
        ),
    },
    "r_sign": {
        "objet": "Souscriptions des contrats",
        "corps": (
            "{bonjour_prenom}\n\n"
            "Merci pour notre échange d'aujourd'hui.\n\n"
            "Comme convenu, je vous confirme notre rendez-vous du {date} à "
            "votre domicile, afin de finaliser les souscriptions des "
            "supports validées ensemble.\n\n"
            "Pouvez-vous, je vous prie, m'envoyer au plus tard 48h avant "
            "notre RDV les documents suivants :\n\n"
            "- Pièce d'identité en cours de validité\n"
            "- Justificatif de domicile de moins de 3 mois\n"
            "- RIB sur lequel seront prélevés les versements\n\n"
            + MARQUEUR_LIEN_DEPOT_PIECES + ANCRE_LIEN_DEPOT + "\n\n"
            "Je vous souhaite une excellente semaine,\n\n"
            "Bonne journée à vous,\n\n"
            "{signature}"
        ),
    },
}

# Le rappel de la veille est le même quelle que soit l'étape : il rappelle
# le rendez-vous de demain, il ne re-déroule pas son ordre du jour. Texte
# harmonisé au ton des confirmations, mécanique inchangée.
TEMPLATE_RAPPEL_VEILLE = {
    "objet": "Rappel de notre rendez-vous",
    "corps": (
        "{bonjour_prenom}\n\n"
        "Je me permets de vous rappeler notre rendez-vous de demain, "
        "le {date}.\n\n"
        + MARQUEUR_LIEN_DEPOT + ANCRE_LIEN_DEPOT + "\n\n"
        "Bonne journée à vous,\n\n"
        "{signature}"
    ),
}


def date_longue(valeur: date) -> str:
    """« 20 août 2026 », comme `dateLongue` du front (jour numérique, mois en
    toutes lettres, année)."""
    return f"{valeur.day} {MOIS[valeur.month - 1]} {valeur.year}"


def heure_courte(valeur: time) -> str:
    """« 14h30 », minutes nulles omises (« 9h ») : même rendu que
    `heureCourte` du front, minuit compris : « 00h »,
    « 00h30 », jamais « 0h » qui se lit comme un bug."""
    heures = "00" if valeur.hour == 0 else str(valeur.hour)
    if valeur.minute == 0:
        return f"{heures}h"
    return f"{heures}h{valeur.minute:02d}"


def nom_complet(prenom: str | None, nom: str | None) -> str:
    """« Prénom NOM » (nom en capitales), convention d'objet et de signature
    des mails de rendez-vous, prénom capitalisé comme au front. Les
    morceaux absents s'omettent sans trou."""
    morceaux = [prenom_affiche(prenom), nom_famille(nom)]
    return " ".join(m for m in morceaux if m)


def signature_cgp(nom_complet_cgp: str, telephone: str | None = None) -> str:
    """La signature commune des mails de rendez-vous : « Prénom NOM /
    Conseiller en gestion de patrimoine / téléphone ». Téléphone vide : la ligne s'omet
    proprement ; CGP inconnu (ligne historique sans expéditeur) : la
    fonction reste utilisable, seule la ligne du titre sort."""
    lignes = [nom_complet_cgp, "Conseiller en gestion de patrimoine"]
    if telephone and telephone.strip():
        lignes.append(telephone.strip())
    return "\n".join(ligne for ligne in lignes if ligne)


def sujet_mail(objet: str, nom_client: str = "", nom_cgp: str = "") -> str:
    """« {Prénom NOM client} et {Prénom NOM CGP} - {objet} ». Un nom
    manquant s'omet avec son « et » ; les deux manquants :
    l'objet seul."""
    noms = " et ".join(n for n in (nom_client, nom_cgp) if n)
    return f"{noms} - {objet}" if noms else objet


def bonjour_prenom(prenom: str | None) -> str:
    """« Bonjour Prénom, », ou « Bonjour, » quand le prénom est inconnu.

    Ancien nom : `{salutation}`. Le nom de la variable dit maintenant ce
    qu'elle écrit. Prénom capitalisé comme au front : sinon « Bonjour JACQUES, »
    partirait chez le client."""
    affiche = prenom_affiche(prenom)
    return f"Bonjour {affiche}," if affiche else "Bonjour,"


def url_depot_du_corps(corps: str) -> str | None:
    """L'URL de dépôt déjà promise par un corps rendu, ou None.

    Repli des re-rendus (report) quand aucun
    lien vivant n'est relisible : l'URL déjà promise est conservée plutôt
    que perdue. Trouve l'URL quelle que soit la phrase qui la porte : les
    corps d'anciens templates comme ceux qu'un CGP a réécrits à sa main."""
    trouve = URL_DEPOT.search(corps)
    return trouve.group(0) if trouve else None


def remplacer_url_depot_du_corps(corps: str, url_depot: str) -> str:
    """Le corps avec TOUTE URL de dépôt remplacée par `url_depot`. Rend le
    corps inchangé quand il n'en porte aucune. Le texte autour est
    préservé : seule l'URL bouge."""
    return URL_DEPOT.sub(url_depot, corps)


def _retirer_ligne_ancre(corps: str, ancre: str) -> str:
    """Retire la ligne de l'ancre non remplacée et la ligne vide qui la
    suit : sans lien, le corps se referme sans trou."""
    lignes = corps.split("\n")
    gardees: list[str] = []
    retirer_vide = False
    for ligne in lignes:
        if ancre in ligne:
            retirer_vide = True
            continue
        if retirer_vide and ligne == "":
            retirer_vide = False
            continue
        retirer_vide = False
        gardees.append(ligne)
    return "\n".join(gardees)


def poser_lien_visio(corps: str, url_visio: str | None) -> str:
    """Le corps avec l'ancre de visio remplacée par l'URL du Meet, ou la
    ligne retirée quand il n'y en a pas.

    Appelée à CHAQUE envoi immédiat, même sans invitation demandée : un
    conseiller qui laisse l'ancre dans son texte après avoir décoché la case
    ne doit jamais envoyer « {lien_visio} » en clair à son client."""
    if ANCRE_LIEN_VISIO not in corps:
        return corps
    if url_visio:
        return corps.replace(ANCRE_LIEN_VISIO, url_visio)
    return _retirer_ligne_ancre(corps, ANCRE_LIEN_VISIO)


def poser_adresse(corps: str, adresse: str | None) -> str:
    """Le corps avec l'ancre d'adresse remplacée par l'adresse du
    rendez-vous, ou la ligne retirée quand il n'y en a pas.

    Appelée à CHAQUE envoi immédiat, comme `poser_lien_visio` : un
    conseiller qui bascule en visio après avoir posé l'ancre ne doit jamais
    envoyer « {adresse} » en clair à son client."""
    if ANCRE_ADRESSE not in corps:
        return corps
    if adresse:
        return corps.replace(ANCRE_ADRESSE, adresse)
    return _retirer_ligne_ancre(corps, ANCRE_ADRESSE)


def rendre(
    template: dict[str, str],
    prenom: str | None,
    date_rdv: date,
    heure: time | None = None,
    lien_depot_url: str | None = None,
    nom_client: str = "",
    nom_cgp: str = "",
    signature: str = "",
) -> tuple[str, str]:
    """(sujet, corps) d'un modèle rendu. Fonction PURE : elle ne sait pas
    d'où vient le modèle (défaut du code ou réécriture du CGP) ni
    d'où vient la signature (calculée ou libre). C'est
    `services/templates_mails.py` qui les résout et le seul appelant."""
    # L'heure optionnelle s'ajoute à la date : « du 20 août 2026 à
    # 14h30 », comme `construireMailRdv` du front.
    date_texte = date_longue(date_rdv)
    if heure is not None:
        date_texte += f" à {heure_courte(heure)}"
    bonjour = bonjour_prenom(prenom)
    corps = (
        template["corps"]
        .replace("{bonjour_prenom}", bonjour)
        # `{salutation}` est l'ANCIEN nom de la même variable.
        # Il reste substitué pour toujours : un modèle enregistré avant le
        # renommage le porte encore en base, et cesser de le
        # remplacer enverrait « {salutation} » en clair chez un client.
        .replace("{salutation}", bonjour)
        .replace("{date}", date_texte)
    )
    # `{signature}` N'EST PAS substituee ici :
    # elle traverse la file et la modale telle quelle, et ne devient du
    # texte qu'a l'envoi (`services/emails.py`). Deux raisons. Le CGP qui
    # relit son mail n'a pas a lire quinze lignes de mentions legales pour
    # trouver sa phrase : leur contenu vit dans les reglages. Et une signature corrigee
    # aux Reglages s'applique aux mails DEJA en file, au lieu de laisser
    # partir l'ancienne parce qu'elle avait ete figee a la programmation.
    if signature and "{signature}" not in template["corps"]:
        # Modele reecrit par un CGP qui a retire la variable : sa signature
        # ne partirait plus du tout. On la remet en pied, comme avant.
        corps = f"{corps.rstrip()}\n\n{signature}"
    if ANCRE_LIEN_DEPOT in corps:
        if lien_depot_url:
            corps = corps.replace(ANCRE_LIEN_DEPOT, lien_depot_url)
        else:
            corps = _retirer_ligne_ancre(corps, ANCRE_LIEN_DEPOT)
    return sujet_mail(template["objet"], nom_client, nom_cgp), corps
