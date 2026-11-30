"""Le document d'entrée en relation, composé en code comme le bilan
patrimonial.

Le modèle est celui de la CNCEF Assurance, les mentions celles de la
procédure parcours clients IAS. Un DER est un document légal à
structure fermée : ses sections sont écrites ici, dans l'ordre du modèle,
et la fiche du cabinet les remplit. Ce qu'elle ne porte pas ne s'imprime
pas ; la complétude se juge avant (`services/fiche_cabinet`, 409
`cabinet_incomplet` à la création).

Ce que le cadre par défaut retire du modèle : aucune promesse d'évaluation
périodique, aucun mandant (les cabinets sont courtiers en propre). Le pied
de chaque feuille porte l'immatriculation du cabinet.
"""

import re
from dataclasses import dataclass
from datetime import date
from html import escape

from app.services.bilan_foyer import OBJECTIFS_MONTANT_MENSUEL, LigneObjectif
from app.services.montants import depuis_saisie, est_renseigne
from app.services.rapports import blocs, charte, couverture, formats, mentions, pagination
from app.services.rapports.mentions import IdentiteCabinet
from app.services.rapports.pagination import Bloc, Section

TITRE = "Document d'entrée en relation"
RESERVE_PIED_MENTIONS_MM = 7.5

# Un texte paramétré se découpe en paragraphes sur ses lignes blanches : le
# cabinet écrit du texte, pas du HTML (mention des sur-commissions).
_PARAGRAPHES = re.compile(r"\n\s*\n")

LIBELLES_NIVEAU = {
    1: (
        "conseil de base : le contrat proposé est cohérent avec vos exigences "
        "et vos besoins, et son caractère approprié vous est expliqué"
    ),
    2: (
        "recommandation personnalisée : parmi plusieurs contrats cohérents "
        "avec vos exigences et vos besoins, celui qui y répond le mieux"
    ),
    3: (
        "conseil fondé sur une analyse impartiale et personnalisée d'un "
        "nombre suffisant de contrats offerts sur le marché"
    ),
}

FEUILLE_DER = f"""
/* --- Le DER : un pied qui porte les mentions du cabinet ------------- */
/* Des mentions légales, pas des chiffres : la valeur se lit à gauche, en
   graisse normale, avec un tiers de la largeur pour l'intitulé. */
.paires td:first-child {{ width: 34%; color: {charte.GRIS}; vertical-align: top; }}
.paires td.valeur {{ text-align: left; font-weight: 400; }}
/* Le retrait de la liste, et rien de plus : son air vient de l'échelle
   commune (`charte`, `--e2`), comme dans tous les autres documents. Les
   trois marges locales que ce fichier portait - `p + p` à 2 mm, `table + p`
   à 2,4, la mention légale à 3 - étaient la seule règle d'espacement de
   paragraphe du jeu, et elles ne valaient que pour le DER. */
.der-liste {{ margin-left: 5mm; font-size: 8.2pt; line-height: 1.5; }}
.der-liste li {{ margin-bottom: var(--e1); }}
/* **L'ÉCHELLE COMMUNE, comme les treize autres documents**.
   Le DER posait `--e6` (12 mm) devant tout `h2.section` quand tous les autres
   y mettent `--e5` (9). Le motif d'alors était juste dans son cas (le tableau
   de l'intermédiaire et celui de sa RC pro, dans la même section, se
   touchaient presque), mais il a été payé par le document entier : c'était le seul de la planche à respirer autrement, et un document
   de plus dans la liasse remise au client se voit tout de suite. Vérifié à la
   mesure avant de le changer : la hiérarchie tient toujours - 9 mm entre deux
   intertitres d'une même section, 21 mm quand la section change (l'espace
   d'enchaînement s'ajoute) - et le DER sort du même nombre de feuilles.
   Ce commentaire n'est plus servi dans le document (`charte.feuille` retire
   les commentaires), mais la règle de prudence qui suit reste vraie du HTML
   des blocs : ne pas recopier un titre de section au mot près là où un test
   le cherche en sous-chaîne (`test_sans_plafond_la_ligne_d_avant_suffit`). */
.corps .section {{ margin-top: var(--e5); }}
"""


@dataclass(frozen=True)
class Client:
    """Qui reçoit le document, et qui atteste l'avoir reçu : la personne, ou
    le représentant d'une société (`signataire_de`)."""

    nom: str
    signataire: str
    qualite: str = ""
    # La civilité de QUI SIGNE, « M. » / « Mme » ou vide : elle accorde
    # « Je soussigné(e) ».
    civilite: str = ""
    # Le client est une SOCIÉTÉ : c'est elle qui entre en relation, et la
    # phrase s'accorde sur elle (« entrée »), pas sur son représentant.
    societe: bool = False
    # Le choix RÉEL du support de remise (`personne.support_communication`,
    # migration 0153) : "papier", "electronique", ou None si
    # jamais recueilli. `_section_communication` coche la case correspondante,
    # ou aucune des deux quand rien n'a été demandé.
    support_communication: str | None = None


@dataclass(frozen=True)
class Donnees:
    client: Client
    conseiller: str
    cabinet: IdentiteCabinet
    date_edition: date
    # La commune du siège, pour « Fait à » ; vide = « Fait le ».
    lieu: str = ""
    # LES OBJECTIFS DU CLIENT, avec leur horizon et leur montant : ils
    # remontent dans le document d'entrée en relation. Vide = la section ne
    # s'imprime pas ; c'est
    # le cas au premier rendez-vous, et le DER se remet quand même.
    objectifs: tuple[LigneObjectif, ...] = ()
    # Les entreprises d'assurance avec lesquelles le cabinet travaille (sa
    # liste d'assureurs, `services/assureurs.py`), imprimées en catégorie a
    # et b. Vide : la liste reste « disponible sur simple demande ».
    assureurs: tuple[str, ...] = ()


def styles() -> str:
    """Un seul jeu de styles, pour la mesure comme pour l'impression (règle
    de `charte.styles`)."""
    return charte.feuille(couverture.FEUILLE_COUVERTURE, FEUILLE_DER)


def _t(valeur: str) -> str:
    return escape(valeur or "", quote=False)


def _p(texte: str, classe: str = "") -> str:
    attribut = f" class='{classe}'" if classe else ""
    return f"<p{attribut}>{texte}</p>"


# ==========================================================================
# LES SECTIONS, dans l'ordre du modèle CNCEF
# ==========================================================================


def _nature_intermediaire(cab: IdentiteCabinet) -> str:
    """Ce que le client lit de son interlocuteur dans l'introduction. Sans
    statut CIF, la phrase d'avant, au mot près."""
    if not cab.agrement_cif:
        return "un intermédiaire en assurance"
    if mentions.est_courtier(cab):
        return "un intermédiaire en assurance et conseiller en investissements financiers"
    return "un conseiller en investissements financiers"


def _bloc_conseil_cif(cab: IdentiteCabinet) -> Bloc:
    """La nature du conseil d'un cabinet CIF : ce qu'est la prestation, puis
    le caractère indépendant ou non (article L. 541-8-1 du Code monétaire
    et financier). Le détail des rémunérations de tiers est à la rémunération."""
    nom = _t(cab.nom_usage)
    html = (
        blocs.section("Le conseil en investissements financiers")
        + _p(
            f"{nom} exerce le conseil en investissements financiers, activité "
            "réglementée par les articles L. 541-1 et suivants du Code monétaire "
            "et financier et contrôlée par l'Autorité des marchés financiers. Il "
            "fournit au client des recommandations personnalisées portant sur des "
            "instruments financiers. Au titre de cette activité, il ne détient "
            "ni fonds ni instruments financiers du client."
        )
    )
    if cab.conseil_cif_independant is True:
        html += _p(
            "<strong>Nature du conseil : conseil indépendant.</strong> "
            f"{nom} évalue un éventail suffisamment large d'instruments "
            "financiers disponibles sur le marché, sans se limiter à ceux émis "
            "ou fournis par des entités avec lesquelles il entretient des liens "
            "étroits."
        )
    elif cab.conseil_cif_independant is False:
        html += _p(
            "<strong>Nature du conseil : conseil non indépendant.</strong> "
            f"{nom} ne fournit pas son conseil sur une base indépendante : il "
            "peut recommander des instruments financiers émis ou fournis par des "
            "entités avec lesquelles il entretient des liens, et sa sélection "
            "peut ne pas porter sur l'ensemble du marché."
        )
    return Bloc(html=html)


def _section_intermediaire(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    courtier = mentions.est_courtier(cab)
    lignes: list[tuple[str, str]] = [
        ("Intermédiaire", _t(mentions.denomination(cab))),
    ]
    if immatriculation := mentions.immatriculation(cab):
        lignes.append(("Immatriculation", _t(immatriculation)))
    if cab.adresse:
        lignes.append(("Siège social", _t(cab.adresse)))
    coordonnees = " · ".join(p for p in (cab.telephone, cab.email, cab.site_internet) if p)
    if coordonnees:
        lignes.append(("Coordonnées", _t(coordonnees)))
    if cab.code_naf:
        lignes.append(("Code NAF", _t(cab.code_naf)))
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
    if cab.rcp_assureur or cab.rcp_numero_police:
        rcp = ", ".join(
            p for p in (
                cab.rcp_assureur,
                f"contrat n° {cab.rcp_numero_police}" if cab.rcp_numero_police else "",
            ) if p
        )
        lignes.append(("Responsabilité civile professionnelle", _t(rcp)))
    lignes.append((
        "Garantie financière",
        _t(
            ", ".join(
                p for p in (
                    cab.garantie_financiere_assureur,
                    f"n° {cab.garantie_financiere_numero}"
                    if cab.garantie_financiere_numero else "",
                ) if p
            )
            if cab.encaisse_des_fonds
            else "Sans objet : l'intermédiaire n'encaisse pas de fonds"
        ),
    ))
    if courtier:
        lignes.append(("Autorité de contrôle", _t(mentions.ADRESSE_ACPR)))
    if cab.agrement_cif:
        lignes.append((
            "Autorité de contrôle du conseil en investissements financiers",
            _t(mentions.ADRESSE_AMF),
        ))
    if cab.numero_cncef and courtier:
        lignes.append((
            "Association professionnelle",
            _t(f"Adhérent de la CNCEF Assurance, n° {cab.numero_cncef}"),
        ))
    if cab.agrement_cif:
        lignes.append((
            "Association professionnelle du conseil en investissements financiers",
            _t(mentions.association_cif(cab)),
        ))

    nom = _t(cab.nom_usage)
    if cab.liens_financiers:
        liens = _p(
            f"{nom} informe le client qu'il a des liens financiers avec "
            f"{_t(cab.liens_financiers)} (participation, directe ou indirecte, "
            "égale ou supérieure à 10 % des droits de vote ou du capital)."
        )
    elif courtier and cab.agrement_cif:
        # Courtier et CIF : les deux familles de producteurs. Le seuil de
        # 10 % est celui du Code des assurances, il ne vaut que pour
        # l'entreprise d'assurance.
        liens = _p(
            f"{nom} n'entretient pas de relation significative de nature "
            "capitalistique ou commerciale avec une entreprise d'assurance "
            "(participation, directe ou indirecte, supérieure à 10 % des droits "
            "de vote ou du capital) ou avec un producteur d'instruments "
            "financiers."
        )
    elif courtier:
        liens = _p(
            f"{nom} n'entretient pas de relation significative de nature "
            "capitalistique ou commerciale avec une entreprise d'assurance "
            "(participation, directe ou indirecte, supérieure à 10 % des droits "
            "de vote ou du capital)."
        )
    else:
        liens = _p(
            f"{nom} n'entretient pas de relation significative de nature "
            "capitalistique ou commerciale avec un producteur d'instruments "
            "financiers."
        )
    return Section(
        titre="Votre intermédiaire",
        detail="",
        blocs=[
            Bloc(html=(
                f"<h1 class='titre'>{_t(TITRE)}</h1>"
                "<div class='filet-or'></div>"
                + _p(
                    # Accordé sur la civilité du client : sans elle, le DER
                    # d'une cliente disait « entré ». Épicène quand elle n'est
                    # pas connue.
                    formats.accorder(
                        "Vous êtes entré(e)",
                        "Mme" if donnees.client.societe else donnees.client.civilite,
                    )
                    + f" en relation avec {_nature_intermediaire(donnees.cabinet)} "
                    "dont l'activité est réglementée et contrôlée. Le présent document "
                    "réunit les informations légales que cet intermédiaire doit "
                    "vous communiquer lors de l'entrée en relation.",
                    "intro",
                )
            )),
            Bloc(html=blocs.section("Votre intermédiaire") + blocs.paires(lignes, _t)),
            *_blocs_rc_pro(donnees),
            Bloc(html=liens),
            *([_bloc_conseil_cif(cab)] if cab.agrement_cif else []),
        ],
    )


def _tableau(entetes: list[str], lignes: list[list[str]]) -> str:
    """Un tableau de TEXTE (garanties, objectifs) : tout aligné à gauche,
    contrairement aux tableaux de chiffres de la charte."""
    tete = "".join(f"<th class='gauche'>{_t(e)}</th>" for e in entetes)
    corps = "".join(
        "<tr>" + "".join(f"<td class='gauche'>{_t(c)}</td>" for c in ligne) + "</tr>"
        for ligne in lignes
    )
    return f"<table class='donnees'><thead><tr>{tete}</tr></thead><tbody>{corps}</tbody></table>"


def _activite_assuree(cab: IdentiteCabinet) -> str:
    if not cab.agrement_cif:
        return "Intermédiation en assurance"
    if mentions.est_courtier(cab):
        return "Intermédiation en assurance et conseil en investissements financiers"
    return "Conseil en investissements financiers"


def _blocs_rc_pro(donnees: Donnees) -> list[Bloc]:
    """La RC pro en TABLEAU quand la fiche porte les plafonds ou la période
    (activité assurée, montant par sinistre, par année d'assurance,
    période de garantie). Sans eux, la
    ligne de la section suffit et rien ne s'ajoute."""
    cab = donnees.cabinet
    if not (cab.rcp_montant_sinistre or cab.rcp_montant_annee or cab.rcp_date_debut):
        return []
    if cab.rcp_date_debut and cab.rcp_date_expiration:
        periode = (
            f"Du {formats.date_longue(cab.rcp_date_debut)} "
            f"au {formats.date_longue(cab.rcp_date_expiration)}"
        )
    elif cab.rcp_date_expiration:
        periode = f"Jusqu'au {formats.date_longue(cab.rcp_date_expiration)}"
    elif cab.rcp_date_debut:
        periode = f"Depuis le {formats.date_longue(cab.rcp_date_debut)}"
    else:
        # Trait d'union nu, pas le `formats.TIRET` balisé : `_tableau`
        # échappe ses cellules, le span s'imprimait en toutes lettres dans
        # le PDF.
        periode = "-"
    montant = lambda valeur: formats.euros(valeur) if valeur else "-"  # noqa: E731
    return [Bloc(html=(
        blocs.section("Montants de garantie de la responsabilité civile professionnelle")
        + _tableau(
            ["Activité assurée", "Par sinistre", "Par année d'assurance", "Période de garantie"],
            [[
                _activite_assuree(cab),
                montant(cab.rcp_montant_sinistre),
                montant(cab.rcp_montant_annee),
                periode,
            ]],
        )
    ))]


def _section_durabilite(donnees: Donnees) -> Section:
    """La politique en matière de durabilité (règlement (UE) 2019/2088,
    article 2 point 24) : un texte fixe, obligatoire."""
    nom = _t(donnees.cabinet.nom_usage)
    return Section(
        titre="Politique en matière de durabilité",
        detail="",
        blocs=[Bloc(html=(
            blocs.section("Politique en matière de durabilité")
            + _p(
                f"{nom} a mis en place un processus de sélection des produits "
                "référencés tenant compte des facteurs de durabilité au sens de "
                "l'article 2, point 24, du règlement (UE) 2019/2088 du Parlement "
                "européen et du Conseil du 27 novembre 2019. Pour ce faire, "
                f"{nom} analyse les produits qu'il entend référencer sur la base "
                "de plusieurs critères :"
            )
            + "<ul class='der-liste'>"
            "<li>le fait qu'ils constituent des investissements durables au sens "
            "du règlement SFDR ;</li>"
            "<li>le fait qu'ils constituent des investissements durables à "
            "vocation environnementale au sens du règlement Taxonomie ;</li>"
            "<li>le fait qu'ils prennent ou non en compte les principales "
            "incidences négatives en matière de durabilité (PAI).</li>"
            "</ul>"
            + _p("Ces éléments sont expliqués au client au cours de la mission.")
        ))],
    )


def _section_communication(donnees: Donnees) -> Section:
    """Les modes de communication et le support durable (article 325-5 du
    règlement général de l'AMF), puis les moyens de communication : deux
    blocs du DER. Le choix du support coché est
    le choix RÉEL du client (`personne.support_communication`, migration
    0153), jamais une case électronique cochée en dur pour tout le monde.
    Sans choix recueilli, aucune case n'est cochée, et le document
    le dit en toutes lettres plutôt que d'inventer un choix électronique.

    LES CANAUX NE SE DISENT QU'UNE FOIS : pas de phrase « les
    communications peuvent intervenir par courrier postal, courrier
    électronique, téléphone... » devant une liste des mêmes canaux. Tous
    les canaux sont dans la liste."""
    choix = donnees.client.support_communication
    if choix == "papier":
        proposition = (
            _p(
                "Le client reconnaît s'être vu proposer le choix entre la "
                "fourniture de ces informations sur support papier et leur "
                "fourniture sur support durable électronique. Après avoir été "
                "informé de ce choix, le client déclare opter pour :"
            )
            + "<ul class='der-liste'>"
            "<li>[X] le support papier (le présent document lui est remis sur "
            "support papier).</li>"
            "<li>[ ] le support durable électronique.</li>"
            "</ul>"
        )
    elif choix == "electronique":
        proposition = (
            _p(
                "Le client reconnaît s'être vu proposer le choix entre la "
                "fourniture de ces informations sur support papier et leur "
                "fourniture sur support durable électronique. Après avoir été "
                "informé de ce choix, le client déclare opter pour :"
            )
            + "<ul class='der-liste'>"
            "<li>[ ] le support papier ;</li>"
            "<li>[X] le support durable électronique (le présent document lui "
            "est remis et signé par voie électronique ; un exemplaire papier "
            "reste disponible sur simple demande).</li>"
            "</ul>"
        )
    else:
        proposition = _p(
            "Le choix du support de remise n'a pas encore été recueilli "
            "auprès du client."
        )
    support = (
        blocs.section("Modes de communication et support durable")
        + _p(
            "Les informations réglementaires et contractuelles devant être "
            "fournies sur un support durable, conformément à l'article 325-5 du "
            "règlement général de l'AMF, peuvent être remises au client sur "
            "support papier ou sur support durable électronique, notamment par "
            "fichier PDF adressé par courrier électronique ou mis à disposition "
            "dans un espace permettant leur conservation et leur reproduction à "
            "l'identique."
        )
        + proposition
    )
    moyens = (
        blocs.section("Moyens de communication")
        + _p(
            "Afin d'assurer une relation claire, suivie et personnalisée, "
            "plusieurs moyens de communication sont à disposition selon la "
            "nature des échanges et les préférences du client, dans le respect "
            "des obligations professionnelles et de confidentialité :"
        )
        + "<ul class='der-liste'>"
        "<li>réunions physiques ;</li>"
        "<li>courrier ;</li>"
        "<li>courriels : les échanges se font sur l'adresse personnelle du "
        "client, de préférence sécurisée ; le client veille à éviter les "
        "adresses professionnelles et les adresses partagées ;</li>"
        "<li>téléphone ;</li>"
        "<li>visioconférence ;</li>"
        "<li>plateforme de signature électronique et, le cas échéant, espace "
        "client sécurisé.</li>"
        "</ul>"
    )
    return Section(
        titre="Communication",
        detail="",
        blocs=[Bloc(html=support), Bloc(html=moyens)],
    )


def _section_mise_a_jour(donnees: Donnees) -> Section:
    """La mise à jour des informations et la convention sur la preuve
    (articles 1366 et 1367 du Code civil, règlement eIDAS) : le DER part en
    signature électronique, cette convention compte double."""
    nom = _t(donnees.cabinet.nom_usage)
    mise_a_jour = (
        blocs.section("Mise à jour des informations")
        + _p(
            f"{nom} fait parvenir au client toute mise à jour de ces "
            "informations, par courrier ou par courrier électronique. Le client "
            "peut également les obtenir à tout moment sur simple demande auprès "
            f"{formats.de(nom)}."
        )
        + _p(
            "Nous vous remercions de prendre connaissance de ce document, d'en "
            "conserver un exemplaire signé par nos soins et de nous en remettre "
            "un exemplaire contresigné par vous-même. En cas de signature "
            f"électronique, {nom} conserve un exemplaire faisant foi, disponible "
            "sur simple demande."
        )
    )
    # « LORSQUE », ET NON UN CONSTAT : le DER se compose avant de savoir
    # comment il sera signé, et un cabinet sans compte Yousign le fait
    # signer sur papier. La clause n'affirme pas une signature électronique
    # qui n'a pas eu lieu ; elle vaut pour le cas où elle a lieu.
    preuve = (
        blocs.section("Convention sur la preuve")
        + _p(
            "Lorsque le présent document est signé électroniquement, les parties "
            "reconnaissent, conformément aux articles 1366 et 1367 du Code civil, "
            "qu'il l'est conformément aux exigences du règlement (UE) 910/2014 "
            "(eIDAS), et l'avoir signé par voie électronique en toute connaissance de la "
            "technologie utilisée et de ses conditions générales. Elles renoncent "
            "en conséquence à toute réclamation ou action visant à remettre en "
            "cause la fiabilité de ce système de signature électronique ou leur "
            "intention de signer le présent document."
        )
        + _p(
            "L'acceptation du présent document par voie de signature électronique "
            "a la même valeur probante que l'accord sur support papier. Les "
            f"registres informatiques sont conservés dans les systèmes {formats.de(nom)} "
            "dans des conditions raisonnables de sécurité et considérés comme les "
            f"preuves des communications intervenues entre {nom} et le client."
        )
    )
    return Section(
        titre="Mise à jour et preuve",
        detail="",
        blocs=[Bloc(html=mise_a_jour), Bloc(html=preuve)],
    )


def _section_fourniture(donnees: Donnees) -> Section | None:
    cab = donnees.cabinet
    # Catégorie, niveau de conseil et assureurs sont ceux du courtier : un
    # cabinet CIF seul n'a pas cette section.
    if not mentions.est_courtier(cab):
        return None
    nom = _t(cab.nom_usage)
    liste = (
        "<ul class='der-liste'>"
        + "".join(f"<li>{_t(a)}</li>" for a in donnees.assureurs)
        + "</ul>"
    ) if donnees.assureurs else ""
    if cab.categorie_courtier == "a":
        cadre = _p(
            f"{nom} est tenu contractuellement de travailler exclusivement avec "
            + (
                "la ou les entreprises d'assurance suivantes :"
                if liste
                else "une ou plusieurs entreprises d'assurance, dont la liste est "
                "disponible sur simple demande."
            )
        ) + liste
    elif cab.categorie_courtier == "c":
        cadre = _p(
            f"{nom} n'est pas soumis à une obligation contractuelle de travailler "
            "exclusivement avec une ou plusieurs entreprises d'assurance et se "
            "prévaut d'une analyse impartiale et personnalisée d'un nombre "
            "suffisant de contrats offerts sur le marché."
        )
    else:
        cadre = _p(
            f"{nom} n'est pas soumis à une obligation contractuelle de travailler "
            "exclusivement avec une ou plusieurs entreprises d'assurance. Il fonde "
            "son analyse sur un nombre restreint de contrats présents sur le "
            "marché ; "
            + (
                "les entreprises d'assurance avec lesquelles il travaille sont "
                "les suivantes :"
                if liste
                else "la liste des entreprises d'assurance avec lesquelles il "
                "travaille est disponible sur simple demande."
            )
        ) + liste
    # L'article de la catégorie (modèle CNCEF d'avril 2026) : a, b ou c du
    # II, 1° de l'article L. 521-2. Une catégorie inconnue prend le b, comme
    # le texte ci-dessus.
    lettre = cab.categorie_courtier if cab.categorie_courtier in ("a", "c") else "b"
    cadre += _p(
        f"Référence : article L. 521-2, II, 1°, {lettre}, du Code des assurances."
    )
    # Catégorie c : l'assureur qui pèse plus d'un tiers du chiffre d'affaires
    # de distribution de l'année précédente se nomme (modèle CNCEF).
    if cab.categorie_courtier == "c" and cab.assureurs_plus_33_pct:
        pluriel = len(cab.assureurs_plus_33_pct) > 1
        cadre += _p(
            f"{nom} a enregistré, au cours de l'année précédente, un chiffre "
            "d'affaires au titre de son activité d'intermédiaire supérieur à 33 % "
            "du chiffre d'affaires total réalisé au titre de l'ensemble de son "
            "activité de distribution avec "
            + ("les entreprises d'assurance " if pluriel else "l'entreprise d'assurance ")
            + _t(", ".join(cab.assureurs_plus_33_pct))
            + "."
        )
    niveau = cab.niveau_conseil or 1
    recommandation = "est en mesure" if niveau >= 2 else "n'est pas en mesure"
    # Aucune phrase sur l'évaluation périodique : le cabinet ne souscrit pas
    # ce service, et une phrase contresignée par le client
    # créerait une obligation que personne ne rend.
    return Section(
        titre="La fourniture du contrat",
        detail="",
        blocs=[
            Bloc(html=blocs.section("La fourniture du contrat") + cadre),
            Bloc(html=_p(
                f"<strong>Service de recommandation personnalisée.</strong> {nom} "
                f"{recommandation} de fournir un service de recommandation "
                "personnalisée concernant les contrats distribués. Ce service est "
                "optionnel et payant."
            ) + _p(
                f"<strong>Niveau de conseil {niveau}</strong>, "
                f"{_t(LIBELLES_NIVEAU.get(niveau, LIBELLES_NIVEAU[1]))}."
            )),
        ],
    )


_BASE_REMUNERATION = {
    "honoraires": (
        "d'honoraires (rémunération payée directement par le souscripteur "
        "ou l'adhérent)"
    ),
    "commission": "d'une commission (rémunération incluse dans la prime d'assurance)",
    "autre": "d'un autre type de rémunération",
}


# La rémunération d'un cabinet CIF qui n'est pas assureur : les honoraires
# sont payés par le client (il n'y a ni souscripteur ni adhérent d'un
# contrat d'assurance), la commission est versée par le producteur du
# produit, pas incluse dans une prime.
_BASE_REMUNERATION_CIF = {
    **_BASE_REMUNERATION,
    "honoraires": "d'honoraires (rémunération payée directement par le client)",
    "commission": "d'une commission (rémunération versée par le producteur ou le distributeur du produit)",
}


def _remuneration_tiers_cif(cab: IdentiteCabinet) -> str:
    """Ce que le cabinet fait des avantages versés par des tiers sur son
    activité de conseil, selon sa nature (article L. 541-8-1 du Code
    monétaire et financier)."""
    nom = _t(cab.nom_usage)
    if cab.conseil_cif_independant is True:
        return _p(
            f"Pour son activité de conseil en investissements financiers, {nom} "
            "ne conserve aucune rémunération de tiers ; celles éventuellement "
            "reçues sont reversées intégralement au client."
        )
    if cab.conseil_cif_independant is False:
        return _p(
            f"Pour son activité de conseil en investissements financiers, {nom} "
            "peut percevoir des rétrocessions de commissions ou d'autres "
            "avantages de la part de tiers, producteurs des instruments "
            "financiers. Leur existence, leur nature et leur montant ou leur "
            "mode de calcul sont communiqués au client avant la prestation."
        )
    return ""


def _section_remuneration(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    nom = _t(cab.nom_usage)
    # Un paragraphe par mode retenu (migration 0146) : un cabinet peut être
    # rémunéré de plusieurs façons, le DER les dit toutes.
    courtier = mentions.est_courtier(cab)
    bases = _BASE_REMUNERATION if courtier else _BASE_REMUNERATION_CIF
    objet = "contrats distribués" if courtier else "prestations de conseil"
    html = "".join(
        _p(
            f"Pour les {objet}, {nom} est rémunéré sur la base "
            f"{bases[mode]}."
        )
        for mode in cab.modes_remuneration
    )
    # La précision une seule fois, quels que soient les modes : c'est un
    # champ unique de la fiche, la répéter sous chaque mode ne dirait rien
    # de plus. La commission seule se décrit d'elle-même.
    if cab.remuneration_precision and cab.modes_remuneration != ("commission",):
        html += _p(f"Précision sur la rémunération : {_t(cab.remuneration_precision)}.")
    # La mention des sur-commissions, après
    # les modes : un paragraphe par ligne blanche du texte paramétré
    # (`services/fiche_cabinet.MENTION_SUR_COMMISSIONS`, surchargeable).
    if cab.percoit_sur_commissions and courtier:
        html += "".join(
            _p(_t(paragraphe.strip()))
            for paragraphe in _PARAGRAPHES.split(cab.mention_sur_commissions)
            if paragraphe.strip()
        )
    if cab.categorie_courtier == "c" and courtier:
        html += _p(
            "Pour une souscription répondant à des besoins professionnels dont la "
            f"prime annuelle excède {formats.euros(20000)}, le montant de la "
            "rémunération perçue est communiqué sur demande du client."
        )
    if cab.agrement_cif:
        html += _remuneration_tiers_cif(cab)
    return Section(
        titre="La rémunération",
        detail="",
        blocs=[Bloc(html=blocs.section("La rémunération") + html)],
    )


# Les deux délais que l'intermédiaire s'engage à tenir, mot pour mot. Ils
# portent la recommandation ACPR 2022-R-01 sur
# le traitement des réclamations : leur absence est le manquement le plus
# facilement constatable en contrôle, à la seule lecture du document.
DELAIS_RECLAMATION: tuple[str, ...] = (
    "Dix jours ouvrables maximum à compter de la date d'envoi de la "
    "réclamation, pour accuser réception, sauf si la réponse elle-même est "
    "apportée au client dans ce délai.",
    "Deux mois maximum entre la date d'envoi de la réclamation et la date "
    "d'envoi de la réponse au client, sauf survenance de circonstances "
    "particulières dûment justifiées.",
)

# La durée de conservation des données personnelles, mot pour mot. C'est
# une information obligatoire à la collecte, article 13.2.a
# du RGPD.
DUREE_CONSERVATION = (
    "Les données collectées vous concernant vous et vos proches seront "
    "conservées pendant toute la durée de nos relations contractuelles et "
    "ensuite en archive pendant un délai de cinq (5) ans, à défaut des délais "
    "plus courts ou plus longs spécialement prévus notamment en cas de litige."
)


def _bloc_mediateur_amf(cab: IdentiteCabinet) -> Bloc:
    """Le médiateur du conseil en investissements financiers : celui de l'AMF,
    gratuit pour le client, qui s'ajoute à celui de l'assurance quand le
    cabinet a les deux statuts."""
    return Bloc(html=(
        _p(
            "Pour le conseil en investissements financiers, vous pouvez saisir "
            "gratuitement le médiateur de l'Autorité des marchés financiers "
            + (
                "si vous n'êtes pas satisfait de la réponse apportée à votre "
                "réclamation :"
                if mentions.est_courtier(cab)
                else "si vous n'êtes pas satisfait de la réponse apportée à votre "
                "réclamation, après avoir épuisé les voies de recours internes :"
            )
        )
        + blocs.paires(list(mentions.MEDIATEUR_AMF), _t)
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
    if cab.reclamation_procedure_url:
        interne.append(("Procédure de traitement", _t(cab.reclamation_procedure_url)))
    courtier = mentions.est_courtier(cab)
    mediateur: list[tuple[str, str]] = []
    if cab.mediateur_nom and courtier:
        mediateur.append(("Médiateur", _t(cab.mediateur_nom)))
    if cab.mediateur_adresse and courtier:
        mediateur.append(("Adresse", _t(cab.mediateur_adresse)))
    if cab.mediateur_site and courtier:
        mediateur.append(("Site internet", _t(cab.mediateur_site)))
    if cab.mediateur_email and courtier:
        mediateur.append(("Courriel", _t(cab.mediateur_email)))
    return Section(
        titre="Réclamations et médiation",
        detail="",
        blocs=[
            Bloc(html=(
                blocs.section("Réclamations et médiation")
                + _p(
                    "En cas de mécontentement, vous pouvez formuler une réclamation "
                    "écrite auprès de notre service interne de réclamation :"
                )
                + blocs.paires(interne, _t)
                + _p(
                    f"{_t(cab.nom_usage)} s'engage à traiter votre réclamation "
                    "dans les délais suivants :"
                )
                # `der-liste` et non un `<ul>` nu : le reset de la charte
                # (`* { margin: 0; padding: 0 }`) laisse une liste sans classe
                # sans retrait et à la taille de police du navigateur, donc
                # PLUS GROSSE que le texte qui l'entoure, puces à cheval sur
                # la marge. Les quatre autres listes du DER portent la classe.
                + "<ul class='der-liste'>"
                + "".join(f"<li>{delai}</li>" for delai in DELAIS_RECLAMATION)
                + "</ul>"
                + (
                    _p(
                        "Pour les clients consommateurs, le médiateur de la consommation "
                        "peut en tout état de cause être saisi deux mois après l'envoi "
                        "d'une première réclamation écrite, quel que soit l'interlocuteur "
                        "ou le service auprès duquel elle a été formulée et qu'il y ait "
                        "été ou non répondu."
                    )
                    if courtier
                    else _p(
                        "Le médiateur de l'AMF peut en tout état de cause être saisi "
                        "deux mois après l'envoi d'une première réclamation écrite, "
                        "qu'il y ait été ou non répondu."
                    )
                )
            )),
            *([] if not courtier else [Bloc(html=(
                _p(
                    "Si vous n'êtes pas satisfait de la réponse apportée à votre "
                    "réclamation, vous pouvez saisir gratuitement le médiateur de la "
                    "consommation compétent :"
                )
                + blocs.paires(mediateur, _t)
                + _p(
                    "Le médiateur se saisit "
                    + ("par son formulaire en ligne, " if cab.mediateur_site else "")
                    + "par courrier électronique ou par courrier postal. Cette "
                    "saisine ne peut intervenir qu'après épuisement des voies de "
                    "recours internes, doit préciser l'objet du litige et être "
                    "accompagnée des pièces justificatives."
                )
            ))]),
            *([_bloc_mediateur_amf(cab)] if cab.agrement_cif else []),
        ],
    )


def _section_donnees(donnees: Donnees) -> Section:
    cab = donnees.cabinet
    responsable = _p(
        "Les données personnelles recueillies dans le cadre de la relation font "
        "l'objet d'un traitement informatisé. "
        + (f"Responsable du traitement : {_t(cab.rgpd_responsable)}. " if cab.rgpd_responsable else "")
        + (f"Délégué à la protection des données : {_t(cab.rgpd_dpo)}. " if cab.rgpd_dpo else "")
        + f"Elles sont collectées pour répondre au besoin {'en assurance ' if mentions.est_courtier(cab) else ''}exprimé et "
        "pour permettre à l'intermédiaire de satisfaire à ses obligations légales, "
        "notamment la lutte contre le blanchiment de capitaux et le financement "
        "du terrorisme."
    )
    droits = _p(
        "Conformément à la loi Informatique et Libertés du 6 janvier 1978 modifiée "
        "et au règlement (UE) 2016/679 (RGPD), vous disposez d'un droit d'accès, de "
        "rectification, d'effacement, de limitation, d'opposition et de "
        "portabilité de vos données, à exercer auprès du responsable du "
        f"traitement. Vous pouvez également saisir la {_t(mentions.ADRESSE_CNIL)}."
    )
    return Section(
        titre="Données personnelles",
        detail="",
        blocs=[Bloc(html=(
            blocs.section("Données personnelles")
            + responsable
            + _p(DUREE_CONSERVATION)
            + droits
        ))],
    )


def _section_objectifs(donnees: Donnees) -> Section | None:
    """Les objectifs du client, en tableau, avec leur horizon et leur montant.

    La SEULE section du DER qui parle du client et non du cabinet. Elle est
    OMISE quand le bilan ne porte aucun objectif, titre compris : un DER se
    remet à l'entrée en relation, souvent avant que la fiche soit remplie,
    et un titre suivi d'un tableau vide ferait un document incomplet là où
    il n'y a simplement rien à dire. La complétude du cabinet
    (`cabinet_incomplet`) ne s'en trouve pas changée : elle ne juge que la
    fiche réglementaire."""
    if not donnees.objectifs:
        return None
    return Section(
        titre="Vos objectifs",
        detail="",
        blocs=[Bloc(html=(
            blocs.section("Vos objectifs", "horizon et montant envisagé")
            + _tableau(
                ["Objectif", "Horizon de placement", "Montant envisagé"],
                [
                    [
                        # La précision saisie, entre parenthèses.
                        objectif.libelle_complet,
                        # `_tableau` échappe tout : la case vide est un
                        # trait d'union nu, pas le `formats.TIRET` balisé
                        # des tableaux de chiffres, qui s'imprimerait
                        # littéralement.
                        objectif.horizon or "-",
                        formats.euros(depuis_saisie(objectif.montant))
                        # Un revenu visé se lit par mois.
                        + ("/mois" if objectif.libelle in OBJECTIFS_MONTANT_MENSUEL else "")
                        if est_renseigne(objectif.montant)
                        else "-",
                    ]
                    for objectif in donnees.objectifs
                ],
            )
            + _p(
                "Ces objectifs sont ceux exprimés lors de l'entretien. Ils "
                "servent de base au conseil et se corrigent à tout moment."
            )
        ))],
    )


def _section_attestation(donnees: Donnees) -> Section:
    client = donnees.client
    qui = _t(formats.soussigne(
        client.signataire, client.nom, client.qualite, civilite=client.civilite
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
        titre="Attestation et signatures",
        detail="",
        blocs=[
            Bloc(html=(
                "<h1 class='titre-suite'>Attestation</h1>"
                "<div class='filet-or court'></div>"
                + _p(
                    f"{qui} atteste avoir reçu le présent document, avoir pris "
                    "connaissance des informations qu'il contient et les avoir "
                    "comprises. Établi en deux exemplaires, dont un remis au client. "
                    f"{fait}.",
                    "mention-legale",
                )
                + signataires
            )),
        ],
    )


# ==========================================================================
# LE DOCUMENT
# ==========================================================================


def _base_legale(cab: IdentiteCabinet) -> str:
    assurance = "articles L. 521-2 et suivants du Code des assurances"
    if not cab.agrement_cif:
        return assurance
    cif = "articles L. 541-1 et suivants du Code monétaire et financier"
    return f"{assurance} et {cif}" if mentions.est_courtier(cab) else cif


def _couverture(donnees: Donnees) -> str:
    ligne = f"Remis le {formats.date_longue(donnees.date_edition)}"
    if donnees.conseiller:
        ligne += f" par {donnees.conseiller}"
    return couverture.pleine_page(
        sur_titre="Entrée en relation",
        titre_html="Document<br /><em>d'entrée en relation</em>",
        nom=donnees.client.nom,
        meta_html=f"{_t(ligne)}<br />{_t(donnees.cabinet.nom_usage)}",
        pied=(
            "Informations légales communiquées lors de l'entrée en relation, "
            + _base_legale(donnees.cabinet)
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
    """Une feuille intérieure : en-tête courant, corps, pied portant les
    mentions du cabinet et le numéro de page."""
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
    """Le DER complet, prêt pour `services/reglementaire.rendre_pdf`.

    La couverture ouvre, l'attestation et les signatures ferment ; entre les
    deux, les sections s'enchaînent (le document tient d'ordinaire sur deux
    feuilles) et se répartissent à la mesure, comme le bilan.
    """
    # L'ordre du DER : l'intermédiaire et sa RC
    # pro, ses partenaires, la fourniture du contrat, la rémunération, la
    # durabilité, les réclamations, les données, la communication, la mise
    # à jour et la preuve, l'attestation.
    sections = [
        section for section in (
            _section_intermediaire(donnees),
            _section_fourniture(donnees),
            _section_remuneration(donnees),
            _section_durabilite(donnees),
            _section_reclamation(donnees),
            _section_donnees(donnees),
            _section_communication(donnees),
            _section_mise_a_jour(donnees),
            # Les objectifs du client viennent APRÈS les sections
            # réglementaires et avant l'attestation : l'ordre
            # du DER ne se déplace pas pour une section qui
            # n'en fait pas partie, et le client signe en ayant sous les
            # yeux ce pour quoi il est venu.
            _section_objectifs(donnees),
            _section_attestation(donnees),
        ) if section is not None
    ]
    # Le pied porte les mentions du cabinet sur deux lignes : la même réserve que
    # le bilan (`bilan.RESERVE_PIED_MENTIONS_MM`, 7,5 mm), mesurée dans
    # Chromium, pour que le corps ne passe jamais sous le filet du pied.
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
