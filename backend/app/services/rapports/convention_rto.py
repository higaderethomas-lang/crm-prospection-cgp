"""La convention de réception-transmission d'ordres (RTO), composée
(`TYPE_CONVENTION_RTO`).

Un conseiller en investissements financiers peut, à titre accessoire de son
conseil, recevoir et transmettre les ordres de ses clients sur des parts ou
actions d'organismes de placement collectif (OPC) pour lesquels il a fourni
un conseil (article L. 541-1, II, du Code monétaire et financier ; Règlement
général de l'AMF, articles 325-13 et suivants). La convention fixe les
conditions de cette prestation ; le client la contresigne.

MÊME DOCTRINE QUE LA LETTRE DE MISSION (`lettre_mission.py`) : composée en
code, section fermée par section fermée, jamais un gabarit ; le corps est
articulé (Article 1, 2, ...) et adressé au client (« vous ») et au cabinet
nommé. Elle est RÉSERVÉE aux cabinets CIF (la garde est au routeur) et
FACULTATIVE : le client n'en a besoin que s'il confie ses ordres au cabinet,
elle n'est donc pas parmi les documents attendus de l'enveloppe de
signature.

Au titre de cette activité, le cabinet ne reçoit jamais de fonds du client et
n'exécute jamais un ordre : il le transmet, tel qu'il l'a reçu, à celui qui
l'exécute. Un cabinet aussi courtier en assurance peut encaisser des primes
au titre de l'assurance (lettre de mission, garantie financière) : la
phrase de l'article 5 est bornée à la RTO.
"""

from dataclasses import dataclass
from datetime import date
from html import escape

from app.services.rapports import blocs, charte, couverture, formats, mentions, pagination
from app.services.rapports.lettre_mission import (
    FEUILLE_LETTRE,
    RESERVE_PIED_MENTIONS_MM,
    Client,
)
from app.services.rapports.mentions import IdentiteCabinet
from app.services.rapports.pagination import Bloc, Section

TITRE = "Convention de réception-transmission d'ordres"


@dataclass(frozen=True)
class LigneBareme:
    libelle: str
    montant: str


@dataclass(frozen=True)
class Donnees:
    client: Client
    conseiller: str
    cabinet: IdentiteCabinet
    date_edition: date
    # La commune du siège, pour « Fait à » ; vide = « Fait le ».
    lieu: str = ""
    # `aucune` : la RTO est accessoire au conseil et ne coûte rien de plus ;
    # `honoraires` : le barème de l'annexe s'applique.
    remuneration: str = "aucune"
    bareme: tuple[LigneBareme, ...] = ()


def styles() -> str:
    """Un seul jeu de styles, pour la mesure comme pour l'impression."""
    return charte.feuille(couverture.FEUILLE_COUVERTURE, FEUILLE_LETTRE)


def _t(valeur: str) -> str:
    return escape(valeur or "", quote=False)


def _p(texte: str, classe: str = "") -> str:
    attribut = f" class='{classe}'" if classe else ""
    return f"<p{attribut}>{texte}</p>"


def _liste(items: list[str]) -> str:
    return "<ul class='liste-mission'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def _article(numero: int, titre: str) -> str:
    return f"Article {numero} : {titre}"


def _section(numero: int, titre: str, corps: str) -> Section:
    intitule = _article(numero, titre)
    return Section(
        titre=intitule, detail="", blocs=[Bloc(html=blocs.section(intitule) + corps)]
    )


# ==========================================================================
# LES SECTIONS
# ==========================================================================


def _section_parties(donnees: Donnees) -> Section:
    client = donnees.client
    cab = donnees.cabinet
    lignes: list[tuple[str, str]] = [("Le client", _t(client.nom))]
    if client.signataire and client.signataire != client.nom:
        representant = client.signataire
        if client.qualite:
            representant += f", {formats.minuscule_initiale(client.qualite)}"
        lignes.append(("Représenté par", _t(representant)))
    lignes.append(("Le cabinet", _t(mentions.denomination(cab))))
    if cab.adresse:
        lignes.append(("Siège social", _t(cab.adresse)))
    if cab.code_orias:
        lignes.append(("Immatriculation", _t(mentions.orias(cab))))
    lignes.append(("Association professionnelle", _t(mentions.association_cif(cab))))
    coordonnees = " · ".join(p for p in (cab.telephone, cab.email, cab.site_internet) if p)
    if coordonnees:
        lignes.append(("Coordonnées", _t(coordonnees)))
    if donnees.conseiller:
        lignes.append(("Conseiller en charge", _t(donnees.conseiller)))
    return Section(
        titre="Identification des parties",
        detail="",
        blocs=[
            Bloc(html=(
                f"<h1 class='titre'>{_t(TITRE)}</h1>"
                "<div class='filet-or'></div>"
                + _p(
                    "La présente convention fixe, entre les parties désignées "
                    "ci-dessous, les conditions dans lesquelles le cabinet reçoit "
                    "et transmet les ordres du client, à titre accessoire de sa "
                    "mission de conseil.",
                    "intro",
                )
            )),
            Bloc(html=blocs.section("Identification des parties") + blocs.paires(lignes, _t)),
        ],
    )


def _section_objet(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(1, "Objet", (
        _p(
            f"Vous confiez à {nom}, conseiller en investissements financiers, "
            "le service de réception et transmission d'ordres, au sens de "
            "l'article L. 541-1, II, du Code monétaire et financier et des "
            "articles 325-13 et suivants du Règlement général de l'AMF."
        )
        + _p(
            "Ce service est accessoire à la mission de conseil : il porte "
            "exclusivement sur des parts ou actions d'organismes de placement "
            f"collectif pour lesquels {nom} vous a fourni un conseil. Aucun "
            "autre instrument financier n'entre dans son champ, et tout ordre "
            "qui s'en écarterait ne serait pas pris en charge."
        )
        + _p(
            "Le cabinet reçoit votre ordre et le transmet à celui qui "
            "l'exécute : la société de gestion de l'organisme, son "
            "dépositaire ou l'établissement qui tient votre compte, ou la "
            "plateforme de distribution concernée. Il n'exécute jamais "
            "l'ordre lui-même, et ne dispose d'aucun pouvoir pour agir à "
            "votre place sans votre instruction."
        )
    ))


def _section_transmission(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(2, "Modalités de transmission des ordres", (
        _p(
            "Vous donnez vos ordres par écrit, sur un bon d'ordre daté et "
            f"signé remis à {nom}, ou par voie électronique, avec une "
            "signature électronique ou tout autre moyen d'authentification "
            "convenu avec le cabinet. Un ordre purement verbal n'est pas "
            "pris en charge."
        )
        + _p(
            f"{nom} transmet votre ordre dans les meilleurs délais, sans le "
            "modifier, à son destinataire. Il vous en confirme la "
            "transmission par écrit."
        )
        + _p(
            "Vous restez libre de transmettre vos ordres directement au "
            "producteur de l'organisme, à son dépositaire ou à tout "
            "intermédiaire de votre choix : le recours au cabinet n'a rien "
            "d'exclusif."
        )
    ))


def _section_contenu(donnees: Donnees) -> Section:
    return _section(3, "Contenu des ordres", (
        _p("Pour être pris en charge, tout ordre précise :")
        + _liste([
            "l'identité du client, et celle de la personne qui le signe "
            "lorsque le client est une société ;",
            "le sens de l'opération : souscription, rachat ou arbitrage ;",
            "l'instrument concerné : la dénomination de l'organisme et son "
            "code d'identification (code ISIN) ;",
            "la quantité ou le montant de l'opération, en nombre de parts ou en "
            "euros ;",
            "le compte ou le contrat sur lequel l'opération s'impute, lorsque "
            "cela est nécessaire à son traitement ;",
            "la date de l'ordre et la signature du client.",
        ])
        + _p(
            "Un ordre incomplet, illisible ou contradictoire n'est pas "
            "transmis : le cabinet vous en informe et vous demande de le "
            "confirmer ou de le corriger."
        )
    ))


def _section_reception(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(4, "Conditions de réception et de prise en charge", (
        _p(
            f"Un ordre est reçu lorsqu'il parvient à {nom} sous une forme "
            "conforme à l'article 3. Le cabinet en enregistre la date et "
            "l'heure de réception, puis en accuse réception."
        )
        + _p(
            "Il n'est pris en charge que si l'ordre porte sur un organisme "
            "pour lequel le cabinet vous a fourni un conseil, et s'il reste "
            "cohérent avec la recommandation qui vous a été remise et avec "
            "le profil que vous lui avez communiqué. À défaut, le cabinet "
            "vous le dit et vous invite à le reprendre avec votre conseiller "
            "ou à le transmettre vous-même."
        )
        + _p(
            "La date d'exécution, le prix et la valeur liquidative retenus "
            "dépendent du destinataire de l'ordre et des règles propres à "
            "chaque organisme, notamment son heure limite de centralisation. "
            f"{nom} ne les garantit pas : sa responsabilité porte sur la "
            "fidélité et la diligence de la transmission."
        )
    ))


def _section_engagements_conseiller(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(5, "Engagements du conseiller", (
        _p(f"{nom} s'engage à :")
        + _liste([
            "agir de manière honnête, loyale et professionnelle, dans votre "
            "intérêt ;",
            "transmettre fidèlement vos ordres, sans les modifier et dans "
            "leur ordre d'arrivée ;",
            "vous remettre, avant toute souscription, le document "
            "d'informations clés de l'organisme concerné ;",
            "vous informer sans délai de tout refus ou de toute difficulté de "
            "transmission ;",
            "préserver la confidentialité de vos ordres et des informations "
            "qui vous concernent.",
        ])
        + _p(
            "Au titre de la réception-transmission d'ordres, "
            f"{nom} ne reçoit aucun fonds, effet ou valeur de ses clients, et "
            "ne détient aucun instrument financier pour leur compte : les "
            "sommes destinées à vos investissements sont versées "
            "directement par vous à l'établissement qui les reçoit, et le "
            "produit des rachats vous est reversé directement par lui."
        )
    ))


def _section_engagements_client(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(6, "Engagements du client", (
        _p("Vous vous engagez à :")
        + _liste([
            f"communiquer à {nom} des instructions claires, complètes et "
            "conformes à l'article 3 ;",
            "prendre connaissance du document d'informations clés et des "
            "documents réglementaires de l'organisme avant de passer l'ordre ;",
            "faire en sorte que les fonds nécessaires à une souscription "
            "soient disponibles, sur le compte ou le contrat concerné, à la "
            "date de l'opération ;",
            f"informer {nom} de tout changement de votre situation ou de vos "
            "objectifs qui affecterait les ordres à venir.",
        ])
        + _p(
            "Vous demeurez seul décisionnaire de vos investissements : le "
            "cabinet ne passe aucun ordre de sa propre initiative."
        )
    ))


def _remuneration(donnees: Donnees) -> str:
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    if donnees.remuneration == "honoraires":
        html = _p(
            f"La réception et la transmission d'ordres donnent lieu à des "
            f"honoraires, payés directement par vous à {nom}, selon le "
            "barème figurant en annexe. Ils s'ajoutent à la rémunération de "
            "la mission de conseil prévue par la lettre de mission."
        )
    else:
        html = _p(
            "Aucune rémunération spécifique n'est due au titre de la "
            "réception et de la transmission d'ordres : ce service est "
            "accessoire à la mission de conseil, dont la rémunération est "
            "fixée par la lettre de mission."
        )
    html += _p(
        "Les frais propres à chaque organisme, notamment les droits d'entrée "
        "et de sortie et les frais de gestion, figurent dans son document "
        "d'informations clés et vous sont communiqués avant l'opération."
    )
    if cab.conseil_cif_independant is True:
        html += _p(
            f"{nom} fournit un conseil indépendant : il ne conserve aucune "
            "rémunération de tiers au titre des ordres qu'il transmet ; "
            "celles éventuellement reçues vous sont reversées intégralement."
        )
    elif cab.conseil_cif_independant is False:
        html += _p(
            f"{nom} peut percevoir des rétrocessions de la part de tiers sur "
            "les organismes souscrits, dans les conditions décrites dans la "
            "lettre de mission."
        )
    return html


def _section_enregistrement(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(8, "Enregistrement et traçabilité", (
        _p(
            f"{nom} enregistre chaque ordre reçu, avec sa date et son heure "
            "de réception, celles de sa transmission, son destinataire et "
            "les échanges qui l'ont précédé ou suivi. Ces éléments, qui "
            "permettent de reconstituer le traitement de l'ordre, sont "
            "conservés pendant cinq (5) ans, conformément au Règlement "
            "général de l'AMF."
        )
        + _p(
            "Vous pouvez à tout moment en obtenir une copie sur simple "
            "demande."
        )
    ))


def _section_duree(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return _section(9, "Durée et résiliation", (
        _p(
            "La présente convention prend effet à la date de sa signature, "
            "pour une durée indéterminée. Chacune des parties peut y mettre "
            "fin à tout moment, par lettre recommandée avec accusé de "
            "réception, moyennant un préavis de trente jours. Elle prend fin "
            "de plein droit avec la mission de conseil."
        )
        + _p(
            "Les ordres reçus avant la date d'effet de la résiliation sont "
            f"transmis par {nom} dans les conditions de la convention ; "
            "ceux reçus ensuite ne sont plus pris en charge."
        )
    ))


def _section_reclamation(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    interne: list[tuple[str, str]] = []
    if cab.reclamation_adresse:
        interne.append(("Par courrier", _t(mentions.adresse_reclamation(cab))))
    if cab.reclamation_email:
        interne.append(("Par courriel", _t(cab.reclamation_email)))
    if cab.reclamation_responsable:
        interne.append(("Personne en charge du suivi", _t(cab.reclamation_responsable)))
    return _section(10, "Réclamations et médiation", (
        _p(
            "En cas de mécontentement, vous pouvez formuler une réclamation "
            "écrite auprès du service interne de réclamation du cabinet :"
        )
        + blocs.paires(interne, _t)
        + _p(
            "Si la réponse apportée ne vous satisfait pas, vous pouvez saisir "
            "gratuitement le médiateur de l'Autorité des marchés financiers :"
        )
        + blocs.paires(list(mentions.MEDIATEUR_AMF), _t)
    ))


def _section_donnees(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    return _section(11, "Protection des données personnelles", (
        _p(
            "Les données personnelles recueillies pour la réception et la "
            "transmission de vos ordres font l'objet d'un traitement "
            "informatisé. "
            + (f"Responsable du traitement : {_t(cab.rgpd_responsable)}. " if cab.rgpd_responsable else "")
            + (f"Délégué à la protection des données : {_t(cab.rgpd_dpo)}. " if cab.rgpd_dpo else "")
            + "Elles sont collectées pour l'exécution de la présente "
            "convention et pour permettre au cabinet de satisfaire à ses "
            "obligations légales, notamment la conservation des ordres et la "
            "lutte contre le blanchiment de capitaux et le financement du "
            "terrorisme. Elles sont transmises au seul destinataire de "
            "l'ordre."
        )
        + _p(
            "Elles sont conservées pendant la durée de la convention, puis "
            "pendant cinq (5) ans. Conformément à la loi Informatique et "
            "Libertés du 6 janvier 1978 modifiée et au règlement (UE) "
            "2016/679 (RGPD), vous disposez d'un droit d'accès, de "
            "rectification, d'effacement, de limitation, d'opposition et de "
            "portabilité, à exercer auprès du responsable du traitement. "
            f"Vous pouvez également saisir la {_t(mentions.ADRESSE_CNIL)}."
        )
    ))


def _section_droit(donnees: Donnees) -> Section:
    return _section(12, "Droit applicable", _p(
        "La présente convention est régie par le droit français et rédigée "
        "en langue française. Tout litige relatif à sa validité, son "
        "interprétation ou son exécution relève, à défaut de résolution "
        "amiable ou de médiation, des juridictions françaises compétentes."
    ))


def _section_signatures(donnees: Donnees) -> Section:
    client = donnees.client
    qui = _t(formats.soussigne(
        client.signataire, client.nom, client.qualite, client.civilite
    ))
    fait = (
        f"Fait à {_t(donnees.lieu)}, le {_t(formats.date_longue(donnees.date_edition))}"
        if donnees.lieu
        else f"Fait le {_t(formats.date_longue(donnees.date_edition))}"
    )
    signataires = couverture.cases_signature([
        ("Le client", formats.nom_dans_la_case(client.signataire, client.nom)),
        ("Le conseiller", donnees.conseiller),
    ])
    return Section(
        titre="Acceptation et signatures",
        detail="",
        blocs=[Bloc(html=(
            "<h1 class='titre-suite'>Acceptation</h1>"
            "<div class='filet-or court'></div>"
            + _p(
                f"{qui} déclare avoir pris connaissance de la présente "
                "convention, notamment de ses conditions de transmission des "
                "ordres et de rémunération, et en accepter les termes. "
                f"Établie en deux exemplaires, dont un remis au client. {fait}.",
                "mention-legale",
            )
            + signataires
        ))],
    )


def _section_annexe(donnees: Donnees) -> Section | None:
    if donnees.remuneration != "honoraires" or not donnees.bareme:
        return None
    titre = "Annexe : barème de rémunération"
    lignes = [
        (ligne.libelle, formats.lier_au_signe(_t(ligne.montant)))
        for ligne in donnees.bareme
    ]
    return Section(
        titre=titre,
        detail="",
        blocs=[Bloc(html=(
            f"<h1 class='titre-suite'>{_t(titre)}</h1>"
            "<div class='filet-or court'></div>"
            + _p(
                "Honoraires dus à raison de la réception et de la "
                "transmission des ordres, payés directement par le client."
            )
            + blocs.paires(lignes, _t)
        ))],
    )


# ==========================================================================
# LE DOCUMENT
# ==========================================================================


def _couverture(donnees: Donnees) -> str:
    ligne = f"Remise le {formats.date_longue(donnees.date_edition)}"
    if donnees.conseiller:
        ligne += f" par {donnees.conseiller}"
    return couverture.pleine_page(
        sur_titre="Réception et transmission d'ordres",
        titre_html="Convention de<br /><em>réception-<br />transmission<br />d'ordres</em>",
        nom=donnees.client.nom,
        meta_html=f"{_t(ligne)}<br />{_t(donnees.cabinet.nom_usage)}",
        pied=(
            "Convention de réception et transmission d'ordres, article "
            "L. 541-1, II, du Code monétaire et financier"
        ),
    )


def _envelopper(
    corps: str,
    numero: int,
    total: int,
    donnees: Donnees,
    titre_entete: str,
    suite: bool = False,
    compression: float = 1.0,
) -> str:
    """Une feuille intérieure : même patron que `lettre_mission._envelopper`,
    à l'intitulé de cette convention."""
    rappel = (
        f"<h1 class='titre-suite'>{_t(titre_entete)} (suite)</h1>"
        "<div class='filet-or court'></div>"
        if suite
        else ""
    )
    serrage = f" style='zoom:{compression:.4f}'" if compression < 1 else ""
    return (
        "<article class='page'>"
        f"<header class='entete'><span>{_t(TITRE)}</span>"
        f"<span class='entete-titre'>{_t(titre_entete)}</span></header>"
        f"<div class='corps corps-suite'{serrage}>{rappel}{corps}</div>"
        "<footer class='pied'>"
        f"<span class='pied-mentions'>{_t(mentions.ligne_reglementaire(donnees.cabinet))}</span>"
        f"<span>{numero} / {total}</span></footer>"
        "</article>"
    )


def construire_html(donnees: Donnees) -> str:
    """La convention complète, prête pour `services/reglementaire.rendre_pdf`."""
    sections = [
        _section_parties(donnees),
        _section_objet(donnees),
        _section_transmission(donnees),
        _section_contenu(donnees),
        _section_reception(donnees),
        _section_engagements_conseiller(donnees),
        _section_engagements_client(donnees),
        _section(7, "Rémunération", _remuneration(donnees)),
        _section_enregistrement(donnees),
        _section_duree(donnees),
        _section_reclamation(donnees),
        _section_donnees(donnees),
        _section_droit(donnees),
        _section_signatures(donnees),
        _section_annexe(donnees),
    ]
    feuilles = pagination.repartir(
        pagination.mesurer([s for s in sections if s is not None], styles()),
        hauteur_utile_mm=pagination.HAUTEUR_UTILE_MM - RESERVE_PIED_MENTIONS_MM,
        enchainer=True,
    )
    total = len(feuilles) + 1
    pages = [_couverture(donnees)]
    for index, feuille in enumerate(feuilles, start=2):
        pages.append(
            _envelopper(
                feuille.html, index, total, donnees,
                titre_entete=feuille.titre, suite=feuille.suite,
                compression=feuille.compression,
            )
        )
    return formats.lier_ponctuation(
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>{_t(TITRE)}</title>{styles()}</head>"
        f"<body>{''.join(pages)}</body></html>"
    )
