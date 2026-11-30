"""La lettre de mission, composée (`TYPE_LETTRE_MISSION`).

La lettre de mission est la convention qui lie le client au cabinet : elle
définit l'objet et le périmètre de la mission de conseil, les obligations
réciproques et les conditions de rémunération, et le client la contresigne.
MÊME DOCTRINE QUE LE DER (`der.py`) : composée en code, section fermée par
section fermée, jamais un gabarit.

Sa matière est la fiche réglementaire du cabinet (`services/fiche_cabinet`),
comme le DER : la garde 409 `cabinet_incomplet` tombe AVANT de composer
(routeur), une lettre de mission qui imprimerait un blanc à la place de
l'ORIAS ou du médiateur n'est pas une lettre de mission. Ce que la fiche ne
porte pas parmi ses champs FACULTATIFS (plafonds de RC pro, DPO, CNCEF) est
omis ou dit tel quel, jamais inventé - même règle que le DER.

Le corps est articulé (Article 1, 2, ...) : une convention se cite par ses
articles. Le texte est adressé au client
(« vous ») et au cabinet nommé, comme dans tous les documents composés.
"""

import re
from dataclasses import dataclass
from datetime import date
from html import escape

from app.services.rapports import blocs, charte, couverture, formats, mentions, pagination
from app.services.rapports.mentions import IdentiteCabinet
from app.services.rapports.pagination import Bloc, Section

TITRE = "Lettre de mission"
RESERVE_PIED_MENTIONS_MM = 7.5

# Les mêmes règles locales que le DER : les tableaux
# `blocs.paires` portent des intitulés et des adresses, pas des chiffres à
# aligner à droite, et une liste nue sortirait sans retrait et plus grosse
# que le texte (reset de la charte). Dupliquées plutôt qu'importées : les
# documents composés restent chacun autonomes.
FEUILLE_LETTRE = f"""
.paires td:first-child {{ width: 34%; color: {charte.GRIS}; vertical-align: top; }}
.paires td.valeur {{ text-align: left; font-weight: 400; }}
.liste-mission {{ margin-left: 5mm; font-size: 8.2pt; line-height: 1.5; }}
.liste-mission li {{ margin-bottom: var(--e1); }}
"""


@dataclass(frozen=True)
class Client:
    """Qui confie la mission, et qui la signe : la personne, ou le
    représentant d'une société (même forme que `der.Client`)."""

    nom: str
    signataire: str
    qualite: str = ""
    civilite: str = ""


@dataclass(frozen=True)
class MissionCif:
    """Les conditions de la mission de conseil en investissements financiers
    (celles du client, sinon celles du cabinet) : elles s'impriment aux
    articles de la rémunération, de l'objet et de la durée."""

    mode_remuneration: str
    honoraires_montant: str
    duree_mois: int
    suivi_periodique: bool


@dataclass(frozen=True)
class Donnees:
    client: Client
    conseiller: str
    cabinet: IdentiteCabinet
    date_edition: date
    # La commune du siège, pour « Fait à » ; vide = « Fait le ».
    lieu: str = ""
    # Obligatoires pour un cabinet CIF (la garde est à `donnees_lettre_mission`).
    mission_cif: MissionCif | None = None


def styles() -> str:
    """Un seul jeu de styles, pour la mesure comme pour l'impression (règle
    de `charte.styles`, comme le DER)."""
    return charte.feuille(couverture.FEUILLE_COUVERTURE, FEUILLE_LETTRE)


def _t(valeur: str) -> str:
    return escape(valeur or "", quote=False)


def _p(texte: str, classe: str = "") -> str:
    attribut = f" class='{classe}'" if classe else ""
    return f"<p{attribut}>{texte}</p>"


def _liste(items: list[str]) -> str:
    return "<ul class='liste-mission'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def _mission(donnees: Donnees) -> MissionCif | None:
    """Les conditions CIF, seulement pour un cabinet CIF."""
    return donnees.mission_cif if donnees.cabinet.agrement_cif else None


def _mois(duree: int) -> str:
    return f"{duree} mois"


def _article(numero: int, titre: str) -> str:
    return f"Article {numero} : {titre}"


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
            # « Denis TEXIER, représentant légal » : la qualité est un nom
            # commun, en minuscule, comme dans l'attestation (`soussigne`).
            representant += f", {formats.minuscule_initiale(client.qualite)}"
        lignes.append(("Représenté par", _t(representant)))
    lignes.append(("Le cabinet", _t(mentions.denomination(cab))))
    # L'immatriculation et l'ORIAS sont à l'article 2, deux paragraphes plus
    # bas, avec la RC professionnelle et l'autorité de contrôle : les dire
    # ici aussi ferait deux fois le même tableau.
    if cab.adresse:
        lignes.append(("Siège social", _t(cab.adresse)))
    coordonnees = " · ".join(p for p in (cab.telephone, cab.email, cab.site_internet) if p)
    if coordonnees:
        lignes.append(("Coordonnées", _t(coordonnees)))
    if donnees.conseiller:
        lignes.append(("Conseiller en charge de la mission", _t(donnees.conseiller)))
    return Section(
        titre="Identification des parties",
        detail="",
        blocs=[
            Bloc(html=(
                f"<h1 class='titre'>{_t(TITRE)}</h1>"
                "<div class='filet-or'></div>"
                + _p(
                    "La présente lettre de mission définit, entre les parties "
                    "désignées ci-dessous, l'objet et le périmètre de la mission "
                    "de conseil confiée au cabinet, les obligations réciproques "
                    "des parties et les conditions de rémunération du cabinet.",
                    "intro",
                )
            )),
            Bloc(html=blocs.section("Identification des parties") + blocs.paires(lignes, _t)),
        ],
    )


def _section_objet_cif(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    courtier = mentions.est_courtier(cab)
    mission = donnees.mission_cif
    intro = (
        f"Vous confiez à {nom} une mission de conseil en investissements "
        "financiers, au sens de l'article L. 541-1 du Code monétaire et "
        "financier"
    )
    if courtier:
        intro += (
            ", ainsi qu'une mission de conseil en assurance sur la vie et en "
            "capitalisation, au sens des articles L. 511-1 et L. 521-4 du Code "
            "des assurances"
        )
    elements = [
        "l'établissement d'un bilan de votre situation patrimoniale, à partir "
        "des informations et des pièces que vous communiquez ;",
        "l'analyse de vos objectifs, de votre horizon de placement, de votre "
        "connaissance et de votre expérience en matière financière, de votre "
        "situation financière et de votre capacité à subir des pertes, de "
        "votre tolérance au risque, ainsi que de vos préférences en matière "
        "de durabilité ;",
        "la formulation de recommandations personnalisées portant sur des "
        "instruments financiers ou des produits d'investissement, remises par "
        "écrit avec les raisons qui les motivent"
        + (
            " ; pour l'assurance, l'assistance à la mise en place des "
            "contrats retenus"
            if courtier
            else ""
        ),
    ]
    if mission and mission.suivi_periodique:
        elements.append(
            "le suivi périodique : actualisation de vos informations et "
            "réexamen de l'adéquation des recommandations déjà formulées à "
            "votre situation"
        )
    elements[-1] += "."
    sans_suivi = (
        "Aucun suivi périodique n'est prévu : la mission porte sur les "
        "recommandations remises pendant sa durée, et leur réexamen "
        "ultérieur ferait l'objet d'une nouvelle mission. "
        if mission and not mission.suivi_periodique
        else ""
    )
    fin = sans_suivi + (
        "La mission est une mission de conseil : elle ne comporte ni gestion "
        "de portefeuille sous mandat, ni conseil juridique ou fiscal détaché "
        "des opérations conseillées. Vous restez libre de donner suite ou non "
        "aux recommandations, et seul décisionnaire de vos investissements. "
        "Toute prestation hors de ce périmètre, notamment la réception et la "
        "transmission d'ordres, ferait l'objet d'une convention distincte."
    )
    return Section(
        titre=_article(1, "Objet et périmètre de la mission"),
        detail="",
        blocs=[Bloc(html=(
            blocs.section(_article(1, "Objet et périmètre de la mission"))
            + _p(f"{intro}. La mission comprend :")
            + _liste(elements)
            + _p(fin)
        ))],
    )


def _section_objet(donnees: Donnees) -> Section:
    if donnees.cabinet.agrement_cif:
        return _section_objet_cif(donnees)
    nom = _t(donnees.cabinet.nom_usage)
    return Section(
        titre=_article(1, "Objet et périmètre de la mission"),
        detail="",
        blocs=[Bloc(html=(
            blocs.section(_article(1, "Objet et périmètre de la mission"))
            + _p(
                f"Vous confiez à {nom} une mission de conseil en assurance sur "
                "la vie et en capitalisation, au sens des articles L. 511-1 et "
                "L. 521-4 du Code des assurances. La mission comprend :"
            )
            + _liste([
                "l'établissement d'un bilan de votre situation patrimoniale, "
                "à partir des informations et des pièces que vous communiquez ;",
                "l'analyse de vos exigences et de vos besoins, de vos objectifs, "
                "de votre horizon de placement, de votre connaissance et de "
                "votre expérience en matière financière, de votre situation "
                "financière et de votre capacité à subir des pertes, ainsi que "
                "de vos préférences en matière de durabilité ;",
                "la formulation de recommandations personnalisées et "
                "l'assistance à la mise en place des contrats retenus ;",
                "le suivi de la relation : actualisation de vos informations, "
                "information sur les contrats en cours et, le cas échéant, "
                "propositions d'adaptation.",
            ])
            + _p(
                "La mission ne comporte ni gestion sous mandat, ni "
                "encaissement de fonds pour compte de tiers, ni conseil "
                "juridique ou fiscal détaché des opérations d'assurance ; "
                "toute prestation hors de ce périmètre ferait l'objet d'une "
                "convention distincte."
            )
        ))],
    )


def _activites_cabinet(cab: IdentiteCabinet) -> str:
    """Ce que le cabinet exerce, et qui le contrôle : la phrase d'ouverture
    de l'article 2."""
    nom = _t(cab.nom_usage)
    assurance = (
        "l'activité de courtier d'assurance ou de réassurance, réglementée "
        "par le livre V du Code des assurances et contrôlée par l'Autorité de "
        "contrôle prudentiel et de résolution"
    )
    if not cab.agrement_cif:
        return f"{nom} exerce {assurance} :"
    cif = (
        "l'activité de conseil en investissements financiers, réglementée par "
        "les articles L. 541-1 et suivants du Code monétaire et financier et "
        "contrôlée par l'Autorité des marchés financiers"
    )
    if mentions.est_courtier(cab):
        return f"{nom} exerce {assurance}, ainsi que {cif} :"
    return f"{nom} exerce {cif} :"


def _section_statuts(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    lignes: list[tuple[str, str]] = []
    if cab.code_orias:
        lignes.append((
            "ORIAS",
            _t(
                f"N° {mentions.numero_orias(cab)} {mentions.qualites(cab)}, "
                "registre unique des intermédiaires en assurance, banque et "
                f"finance (ORIAS, {mentions.ADRESSE_ORIAS}), consultable sur "
                f"{mentions.SITE_ORIAS}"
            ),
        ))
    if immatriculation := mentions.immatriculation(cab):
        lignes.append(("Immatriculation", _t(immatriculation)))
    if cab.rcp_assureur or cab.rcp_numero_police:
        rcp = ", ".join(
            p for p in (
                cab.rcp_assureur,
                f"contrat n° {cab.rcp_numero_police}" if cab.rcp_numero_police else "",
            ) if p
        )
        # Les plafonds sont FACULTATIFS dans la fiche : dits quand ils sont
        # connus, jamais un blanc étiqueté (même règle que le tableau de RC
        # pro du DER, qui n'existe qu'avec eux).
        plafonds = " ; ".join(
            p for p in (
                f"garantie de {formats.euros(cab.rcp_montant_sinistre)} par sinistre"
                if cab.rcp_montant_sinistre else "",
                f"{formats.euros(cab.rcp_montant_annee)} par année d'assurance"
                if cab.rcp_montant_annee else "",
            ) if p
        )
        if plafonds:
            rcp += f" ({plafonds})"
        lignes.append(("Responsabilité civile professionnelle", _t(rcp)))
    if mentions.est_courtier(cab):
        lignes.append(("Autorité de contrôle", _t(mentions.ADRESSE_ACPR)))
    if cab.agrement_cif:
        lignes.append((
            "Autorité de contrôle du conseil en investissements financiers",
            _t(mentions.ADRESSE_AMF),
        ))
    if cab.numero_cncef and mentions.est_courtier(cab):
        lignes.append((
            "Association professionnelle",
            _t(f"Adhérent de la CNCEF Assurance, n° {cab.numero_cncef}"),
        ))
    if cab.agrement_cif:
        lignes.append((
            "Association professionnelle du conseil en investissements financiers",
            _t(mentions.association_cif(cab)),
        ))
    return Section(
        titre=_article(2, "Statuts et immatriculations du cabinet"),
        detail="",
        blocs=[Bloc(html=(
            blocs.section(_article(2, "Statuts et immatriculations du cabinet"))
            + _p(_activites_cabinet(cab))
            + blocs.paires(lignes, _t)
        ))],
    )


def _nature_du_conseil(donnees: Donnees) -> str:
    """La nature du conseil CIF, indépendant ou non (article L. 541-8-1 du
    Code monétaire et financier)."""
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    if cab.conseil_cif_independant is True:
        return _p(
            "<strong>Nature du conseil : conseil indépendant.</strong> "
            f"{nom} évalue un éventail suffisamment large d'instruments "
            "financiers disponibles sur le marché, sans se limiter à ceux "
            "émis ou fournis par des entités avec lesquelles il entretient "
            "des liens étroits, et ne conserve aucune rémunération de tiers ; "
            "celles éventuellement reçues sont reversées intégralement au "
            "client."
        )
    if cab.conseil_cif_independant is False:
        return _p(
            "<strong>Nature du conseil : conseil non indépendant.</strong> "
            f"{nom} ne fournit pas son conseil sur une base indépendante : il "
            "peut recommander des instruments financiers émis ou fournis par "
            "des entités avec lesquelles il entretient des liens, sa sélection "
            "peut ne pas porter sur l'ensemble du marché, et il peut percevoir "
            "des rétrocessions de la part de tiers, dans les conditions "
            "décrites à l'article 4."
        )
    return ""


def _information_cif(donnees: Donnees) -> str:
    nom = _t(donnees.cabinet.nom_usage)
    return (
        _p(
            f"En qualité de conseiller en investissements financiers, {nom} "
            "est tenu, par les articles L. 541-8-1 et suivants du Code "
            "monétaire et financier et par le Règlement général de l'AMF "
            "(livre III, articles 325-1 et suivants), de recueillir avant "
            "toute recommandation les informations nécessaires sur vos "
            "objectifs d'investissement, votre situation financière, votre "
            "connaissance et votre expérience des instruments financiers et "
            "votre capacité à subir des pertes, et de ne vous recommander que "
            "ce qui est adapté à votre situation."
        )
        + _nature_du_conseil(donnees)
        + _p(
            "Avant toute recommandation, vous recevez une information claire "
            "et non trompeuse sur la nature du conseil, sur les instruments "
            "financiers envisagés et les risques qui s'y attachent, ainsi que "
            "sur l'ensemble des coûts et frais, directs et indirects, de la "
            "prestation et des produits recommandés. Chaque recommandation "
            "vous est remise par écrit, avec les raisons qui la motivent et "
            "son adéquation à votre profil."
        )
    )


def _section_information_conseil(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    titre = _article(3, "Obligations d'information et de conseil")
    cif = _information_cif(donnees) if donnees.cabinet.agrement_cif else ""
    if donnees.cabinet.agrement_cif and not mentions.est_courtier(donnees.cabinet):
        return Section(
            titre=titre, detail="", blocs=[Bloc(html=blocs.section(titre) + cif)]
        )
    return Section(
        titre=titre,
        detail="",
        blocs=[Bloc(html=(
            blocs.section(titre)
            + _p(
                f"Conformément à l'article 20 de la directive (UE) 2016/97 sur "
                "la distribution d'assurances et aux articles L. 521-4 et "
                f"L. 522-5 du Code des assurances, {nom} recueille, avant la "
                "conclusion de tout contrat, vos exigences et vos besoins, et "
                "vous propose des contrats cohérents avec eux. Toute "
                "proposition est accompagnée d'informations objectives sur le "
                "contrat, présentées sous une forme compréhensible, exacte et "
                "non trompeuse, ainsi que des documents d'information "
                "normalisés prévus par la réglementation."
            )
            + _p(
                f"Lorsqu'un service de recommandation est fourni, {nom} vous "
                "explique en quoi le contrat proposé correspond le mieux à vos "
                "exigences et à vos besoins. Le conseil est formalisé par "
                "écrit et les raisons qui le motivent vous sont remises avant "
                "la souscription."
            )
            + cif
        ))],
    )


_BASE_REMUNERATION = {
    "honoraires": (
        "d'honoraires (rémunération payée directement par le souscripteur "
        "ou l'adhérent)"
    ),
    "commission": "d'une commission (rémunération incluse dans la prime d'assurance)",
    "autre": "d'un autre type de rémunération",
}

# Un texte paramétré se découpe en paragraphes sur ses lignes blanches,
# comme au DER (mention des sur-commissions).
_PARAGRAPHES = re.compile(r"\n\s*\n")


def _remuneration_cif(donnees: Donnees) -> str:
    """Le coût de la mission de conseil en investissements financiers, selon
    le mode retenu avec le client, puis le sort des rémunérations de tiers
    (article L. 541-8-1 du Code monétaire et financier)."""
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    mission = donnees.mission_cif
    html = ""
    if mission:
        montant = _t(mission.honoraires_montant)
        honoraires = (
            f"Pour la mission de conseil en investissements financiers, {nom} "
            f"est rémunéré par des honoraires d'un montant de {montant}, "
            "payés directement par vous."
        )
        commissions = (
            f"Pour la mission de conseil en investissements financiers, {nom} "
            "est rémunéré par des commissions ou des rétrocessions versées "
            "par des tiers, producteurs ou distributeurs des instruments "
            "financiers recommandés."
        )
        if mission.mode_remuneration == "honoraires":
            html += _p(honoraires)
        elif mission.mode_remuneration == "commissions":
            html += _p(commissions)
        else:
            html += _p(
                f"Pour la mission de conseil en investissements financiers, "
                f"{nom} est rémunéré à la fois par des honoraires d'un montant "
                f"de {montant}, payés directement par vous, et par des "
                "commissions ou des rétrocessions versées par des tiers, "
                "producteurs ou distributeurs des instruments financiers "
                "recommandés."
            )
    if cab.conseil_cif_independant is True:
        html += _p(
            f"{nom} fournit un conseil indépendant : il ne conserve aucune "
            "rémunération de tiers ; celles éventuellement reçues à ce titre "
            "sont reversées intégralement au client dans les meilleurs délais."
        )
    elif cab.conseil_cif_independant is False:
        html += _p(
            f"Le conseil n'étant pas indépendant, {nom} peut percevoir des "
            "rétrocessions de commissions ou d'autres avantages de la part de "
            "tiers, à la condition qu'ils visent à améliorer la qualité du "
            "service qui vous est rendu. Leur existence, leur nature et leur "
            "montant ou leur mode de calcul vous sont communiqués avant la "
            "prestation, et, sur demande, de façon plus détaillée."
        )
    return html


def _section_remuneration(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    if cab.agrement_cif and not mentions.est_courtier(cab):
        titre = _article(4, "Rémunération du cabinet")
        return Section(
            titre=titre,
            detail="",
            blocs=[Bloc(html=blocs.section(titre) + _remuneration_cif(donnees))],
        )
    nom = _t(cab.nom_usage)
    introduction = (
        "Pour les contrats d'assurance distribués"
        if cab.agrement_cif
        else "Au titre de la présente mission"
    )
    # Un paragraphe par mode retenu (migration 0146), comme le DER : un
    # cabinet peut être rémunéré de plusieurs façons, la lettre les dit
    # toutes.
    html = "".join(
        _p(
            f"{introduction}, {nom} est rémunéré sur la base "
            f"{_BASE_REMUNERATION[mode]}."
        )
        for mode in cab.modes_remuneration
    )
    if cab.remuneration_precision and cab.modes_remuneration != ("commission",):
        html += _p(f"Précision sur la rémunération : {_t(cab.remuneration_precision)}.")
    # La transparence de la directive distribution : la nature de la
    # rémunération se dit avant la conclusion, son montant se communique
    # sur demande.
    html += _p(
        "Conformément aux articles L. 521-1 et suivants du Code des "
        f"assurances, {nom} vous informe, avant la conclusion de tout "
        "contrat, de la nature de la rémunération qu'il perçoit et de "
        "l'identité de celui qui la verse. Toute information complémentaire "
        "sur cette rémunération vous est communiquée sur simple demande."
    )
    if cab.percoit_sur_commissions:
        html += "".join(
            _p(_t(paragraphe.strip()))
            for paragraphe in _PARAGRAPHES.split(cab.mention_sur_commissions)
            if paragraphe.strip()
        )
    if cab.agrement_cif:
        html += _remuneration_cif(donnees)
    return Section(
        titre=_article(4, "Rémunération du cabinet"),
        detail="",
        blocs=[Bloc(html=blocs.section(_article(4, "Rémunération du cabinet")) + html)],
    )


def _fonds_cif(donnees: Donnees) -> str:
    nom = _t(donnees.cabinet.nom_usage)
    return _p(
        f"Pour son activité de conseil en investissements financiers, {nom} "
        "ne reçoit aucun fonds, effet ou valeur de ses clients, autre que sa "
        "rémunération : les sommes destinées à vos investissements sont "
        "versées directement par vous à l'établissement ou à la société qui "
        "les reçoit, et, au titre de cette activité, le cabinet ne détient "
        "ni fonds ni instruments financiers pour votre compte."
    )


def _section_fonds(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    if cab.agrement_cif and not mentions.est_courtier(cab):
        titre = _article(5, "Encaissement de fonds")
        return Section(
            titre=titre,
            detail="",
            blocs=[Bloc(html=blocs.section(titre) + _fonds_cif(donnees))],
        )
    if cab.encaisse_des_fonds:
        garantie = ", ".join(
            p for p in (
                cab.garantie_financiere_assureur,
                f"n° {cab.garantie_financiere_numero}"
                if cab.garantie_financiere_numero else "",
            ) if p
        )
        corps = _p(
            f"{nom} est habilité à encaisser des fonds destinés à être versés "
            "à une entreprise d'assurance ou à un assuré. À ce titre, il a "
            "souscrit une garantie financière conforme à l'article L. 512-7 "
            "du Code des assurances"
            + (f" auprès de {_t(garantie)}" if garantie else "")
            + "."
        )
    else:
        corps = _p(
            f"{nom} n'encaisse aucun fonds, effet ou valeur pour le compte de "
            "ses clients : les primes sont réglées directement à l'entreprise "
            "d'assurance, et les prestations vous sont versées directement "
            "par elle. La garantie financière de l'article L. 512-7 du Code "
            "des assurances est en conséquence sans objet."
        )
    if cab.agrement_cif:
        corps += _fonds_cif(donnees)
    return Section(
        titre=_article(5, "Encaissement de fonds"),
        detail="",
        blocs=[Bloc(html=blocs.section(_article(5, "Encaissement de fonds")) + corps)],
    )


def _section_obligations_client(donnees: Donnees) -> Section:
    nom = _t(donnees.cabinet.nom_usage)
    return Section(
        titre=_article(6, "Obligations du client"),
        detail="",
        blocs=[Bloc(html=(
            blocs.section(_article(6, "Obligations du client"))
            + _p("Vous vous engagez à :")
            + _liste([
                f"communiquer à {nom} des informations sincères, exactes et "
                "complètes sur votre situation, vos objectifs et vos "
                "connaissances en matière financière, ainsi que les pièces "
                "justificatives nécessaires à la mission, notamment au titre "
                "de la lutte contre le blanchiment de capitaux et le "
                "financement du terrorisme ;",
                f"informer {nom} de tout changement significatif de votre "
                "situation personnelle, professionnelle ou patrimoniale "
                "susceptible d'avoir une incidence sur la mission ;",
                "prendre connaissance des documents qui vous sont remis avant "
                "de les signer.",
            ])
            + _p(
                "La qualité du conseil dépend de la qualité des informations "
                "communiquées : une information inexacte ou incomplète peut "
                "conduire à une recommandation inadaptée."
            )
        ))],
    )


def _section_reclamation(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    interne: list[tuple[str, str]] = []
    if cab.reclamation_adresse:
        interne.append(("Par courrier", _t(mentions.adresse_reclamation(cab))))
    if cab.reclamation_email:
        interne.append(("Par courriel", _t(cab.reclamation_email)))
    if cab.reclamation_responsable:
        interne.append(("Personne en charge du suivi", _t(cab.reclamation_responsable)))
    mediateur: list[tuple[str, str]] = []
    if cab.mediateur_nom:
        mediateur.append(("Médiateur", _t(cab.mediateur_nom)))
    if cab.mediateur_adresse:
        mediateur.append(("Adresse", _t(cab.mediateur_adresse)))
    if cab.mediateur_site:
        mediateur.append(("Site internet", _t(cab.mediateur_site)))
    if cab.mediateur_email:
        mediateur.append(("Courriel", _t(cab.mediateur_email)))
    titre = _article(7, "Réclamations et médiation")
    courtier = mentions.est_courtier(cab)
    modalites = (
        "Les modalités détaillées de traitement des réclamations figurent "
        "dans le document d'entrée en relation qui vous a été remis."
    )
    html = (
        blocs.section(titre)
        + _p(
            "En cas de mécontentement, vous pouvez formuler une réclamation "
            "écrite auprès de notre service interne de réclamation :"
        )
        + blocs.paires(interne, _t)
    )
    if courtier:
        html += (
            _p(
                "Si la réponse apportée ne vous satisfait pas, vous pouvez "
                "saisir gratuitement le médiateur de la consommation "
                "compétent :"
            )
            + blocs.paires(mediateur, _t)
            + _p(
                "Pour les clients consommateurs, le médiateur peut en tout "
                "état de cause être saisi deux mois après l'envoi d'une "
                "première réclamation écrite, quel que soit l'interlocuteur "
                "auprès duquel elle a été formulée et qu'il y ait été ou non "
                "répondu. " + modalites
            )
        )
    if cab.agrement_cif:
        html += _p(
            "Pour le conseil en investissements financiers, vous pouvez "
            "saisir gratuitement le médiateur de l'Autorité des marchés "
            "financiers si vous n'êtes pas satisfait de la réponse apportée "
            "à votre réclamation :"
        ) + blocs.paires(list(mentions.MEDIATEUR_AMF), _t)
        if not courtier:
            html += _p(modalites)
    return Section(titre=titre, detail="", blocs=[Bloc(html=html)])


def _section_donnees(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    responsable = _p(
        "Les données personnelles recueillies dans le cadre de la mission "
        "font l'objet d'un traitement informatisé. "
        + (f"Responsable du traitement : {_t(cab.rgpd_responsable)}. " if cab.rgpd_responsable else "")
        + (f"Délégué à la protection des données : {_t(cab.rgpd_dpo)}. " if cab.rgpd_dpo else "")
        + "Elles sont collectées pour l'exécution de la présente mission, "
        f"pour répondre au besoin {'en assurance ' if mentions.est_courtier(cab) else ''}exprimé et pour permettre au "
        "cabinet de satisfaire à ses obligations légales, notamment la lutte "
        "contre le blanchiment de capitaux et le financement du terrorisme."
    )
    duree = _p(
        "Elles sont conservées pendant toute la durée de la relation "
        "contractuelle, puis archivées pendant un délai de cinq (5) ans, à "
        "défaut des délais plus courts ou plus longs spécialement prévus, "
        "notamment en cas de litige."
    )
    droits = _p(
        "Conformément à la loi Informatique et Libertés du 6 janvier 1978 "
        "modifiée et au règlement (UE) 2016/679 (RGPD), vous disposez d'un "
        "droit d'accès, de rectification, d'effacement, de limitation, "
        "d'opposition et de portabilité de vos données, à exercer auprès du "
        f"responsable du traitement. Vous pouvez également saisir la "
        f"{_t(mentions.ADRESSE_CNIL)}."
    )
    return Section(
        titre=_article(8, "Protection des données personnelles"),
        detail="",
        blocs=[Bloc(html=(
            blocs.section(_article(8, "Protection des données personnelles"))
            + responsable + duree + droits
        ))],
    )


def _section_duree_cif(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    mission = donnees.mission_cif
    titre = _article(9, "Durée, résiliation et droit applicable")
    duree = (
        f"est conclue pour une durée de {_mois(mission.duree_mois)}"
        if mission
        else "est conclue pour une durée indéterminée"
    )
    effet = (
        "contrats d'assurance souscrits par votre intermédiaire et sur les "
        "opérations réalisées sur ses recommandations"
        if mentions.est_courtier(cab)
        else "opérations réalisées sur ses recommandations"
    )
    return Section(
        titre=titre,
        detail="",
        blocs=[Bloc(html=(
            blocs.section(titre)
            + _p(
                "La présente mission prend effet à la date de sa signature et "
                f"{duree}"
                + (
                    ", au terme de laquelle elle prend fin, sauf accord écrit "
                    "des parties pour la prolonger"
                    if mission
                    else ""
                )
                + ". Chacune des parties peut y mettre fin à tout moment, par "
                "lettre recommandée avec accusé de réception, moyennant un "
                "préavis de trente jours. Les prestations réalisées et la "
                "rémunération due jusqu'à la date d'effet de la résiliation "
                "restent acquises."
            )
            + _p(
                f"La fin de la mission est sans effet sur les {effet} : "
                f"{nom} cesse d'en assurer le suivi, et "
                "les produits et instruments détenus se poursuivent auprès "
                "des établissements concernés selon leurs propres "
                "stipulations."
            )
            + _p(
                "La présente lettre de mission est régie par le droit "
                "français et rédigée en langue française. Tout litige relatif "
                "à sa validité, son interprétation ou son exécution relève, à "
                "défaut de résolution amiable ou de médiation, des "
                "juridictions françaises compétentes."
            )
        ))],
    )


def _section_duree(donnees: Donnees) -> Section:
    if donnees.cabinet.agrement_cif:
        return _section_duree_cif(donnees)
    nom = _t(donnees.cabinet.nom_usage)
    return Section(
        titre=_article(9, "Durée, résiliation et droit applicable"),
        detail="",
        blocs=[Bloc(html=(
            blocs.section(_article(9, "Durée, résiliation et droit applicable"))
            + _p(
                "La présente mission prend effet à la date de sa signature et "
                "est conclue pour une durée indéterminée. Chacune des parties "
                "peut y mettre fin à tout moment, par lettre recommandée avec "
                "accusé de réception, moyennant un préavis de trente jours. "
                "Les prestations réalisées et la rémunération due jusqu'à la "
                "date d'effet de la résiliation restent acquises."
            )
            + _p(
                "La résiliation de la mission est sans effet sur les contrats "
                f"d'assurance souscrits par votre intermédiaire : {nom} cesse "
                "d'en assurer le suivi, les contrats se poursuivent auprès "
                "des entreprises d'assurance selon leurs propres stipulations."
            )
            + _p(
                "La présente lettre de mission est régie par le droit "
                "français et rédigée en langue française. Tout litige relatif "
                "à sa validité, son interprétation ou son exécution relève, à "
                "défaut de résolution amiable ou de médiation, des "
                "juridictions françaises compétentes."
            )
        ))],
    )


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
                f"{qui} déclare avoir pris connaissance de la "
                "présente lettre de mission"
                + (
                    ", notamment de la nature du conseil et de la "
                    "rémunération du cabinet,"
                    if donnees.cabinet.agrement_cif
                    else ""
                )
                + " et en accepter les termes. Établie "
                f"en deux exemplaires, dont un remis au client. {fait}.",
                "mention-legale",
            )
            + signataires
        ))],
    )


# ==========================================================================
# LE DOCUMENT
# ==========================================================================


def _pied_couverture(cab: IdentiteCabinet) -> str:
    assurance = (
        "Convention de mission de conseil en assurance, articles L. 511-1 "
        "et L. 521-4 du Code des assurances"
    )
    if not cab.agrement_cif:
        return assurance
    cif = "articles L. 541-1 et suivants du Code monétaire et financier"
    if mentions.est_courtier(cab):
        return (
            "Convention de mission de conseil en assurance et en "
            "investissements financiers, articles L. 511-1 et L. 521-4 du "
            f"Code des assurances et {cif}"
        )
    return f"Convention de mission de conseil en investissements financiers, {cif}"


def _couverture(donnees: Donnees) -> str:
    ligne = f"Remise le {formats.date_longue(donnees.date_edition)}"
    if donnees.conseiller:
        ligne += f" par {donnees.conseiller}"
    return couverture.pleine_page(
        sur_titre="Mission de conseil",
        titre_html="Lettre<br /><em>de mission</em>",
        nom=donnees.client.nom,
        meta_html=f"{_t(ligne)}<br />{_t(donnees.cabinet.nom_usage)}",
        pied=_pied_couverture(donnees.cabinet),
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
    """Une feuille intérieure : en-tête courant, corps, pied portant les
    mentions du cabinet et le numéro de page (même patron que
    `der._envelopper`)."""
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
    """La lettre de mission complète, prête pour
    `services/reglementaire.rendre_pdf`.

    La couverture ouvre, l'acceptation et les signatures ferment ; entre les
    deux, les neuf articles s'enchaînent et se répartissent à la mesure,
    comme le DER.
    """
    sections = [
        _section_parties(donnees),
        _section_objet(donnees),
        _section_statuts(donnees),
        _section_information_conseil(donnees),
        _section_remuneration(donnees),
        _section_fonds(donnees),
        _section_obligations_client(donnees),
        _section_reclamation(donnees),
        _section_donnees(donnees),
        _section_duree(donnees),
        _section_signatures(donnees),
    ]
    # Le pied porte les mentions du cabinet sur deux lignes : même réserve que le
    # DER et le bilan (7,5 mm), mesurée dans Chromium.
    feuilles = pagination.repartir(
        pagination.mesurer(sections, styles()),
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
    # La ponctuation du document ENTIER, couverture et en-têtes courants
    # compris : la mesure a déjà lié celle des blocs (`pagination.mesurer`),
    # et repasser dessus ne change rien - la fonction est idempotente. Ce
    # sont les parties qui ne passent pas par la mesure qui la réclament.
    return formats.lier_ponctuation(
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>{_t(TITRE)}</title>{styles()}</head>"
        f"<body>{''.join(pages)}</body></html>"
    )
