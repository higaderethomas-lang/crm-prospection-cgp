"""Le bilan patrimonial mis en page pour signature - ce qu'il imprime.

Ce module porte la FORME. Il ne définit que les structures :
`donnees_bilan.rassembler` les remplit, la composition les lit.

**Aucun calcul ici, et aucun dans `donnees_bilan` non plus.** Les chiffres
viennent des services du bloc 9 (`bilan_revenus`, `bilan_credits`,
`bilan_precaution`, `bilan_retraite`) et de `reglementaire.synthese_societes`,
qui sont ceux de l'écran. Un chiffre du document qui ne serait pas celui de
l'écran est un bug, pas une variante.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from html import escape
from typing import Any

from app.services import (
    bilan_credits, bilan_fiscalite, bilan_foyer, bilan_precaution, bilan_revenus,
    moyens_investissement, societes_fiche,
)
from app.services.horloge import aujourdhui_paris
from app.services.montants import depuis_saisie, est_renseigne
from app.services.noms import nom_famille, prenom_affiche
from app.services.rapports import (
    blocs, charte, couverture, formats, graphiques, pagination, schema_detention,
)
from app.services.rapports.pagination import Bloc, Section


@dataclass(frozen=True)
class Membre:
    """Une personne du foyer, dans l'ordre où le bilan les compte.

    L'ordre importe : `bilan_revenus` résout les attributions de la forme
    `personne:<uuid>` contre lui, et un membre mal placé attribuerait un
    revenu au mauvais conjoint.
    """

    personne_id: uuid.UUID
    nom: str
    prenom: str
    # La civilité de la ligne CRM (« M. », « Mme »), comme `MembreBilan` servi
    # à l'écran : elle résout les attributions genrées d'avant
    # (`donnees_bilan._ancrer_attributions_genrees`).
    civilite: str = ""

    @property
    def affichage(self) -> str:
        return f"{prenom_affiche(self.prenom)} {nom_famille(self.nom)}".strip()


@dataclass(frozen=True)
class Identite:
    """Qui, par qui, quand. La couverture ne montre rien d'autre."""

    foyer: str
    membres: tuple[Membre, ...]
    conseiller: str
    cabinet: str
    date_edition: date
    # La ligne de mentions du cabinet (`rapports/mentions`), en pied de
    # chaque feuille. Vide = rien de plus au pied.
    mentions_cabinet: str = ""
    # L'adresse du cabinet, telle que sa fiche réglementaire la porte. Le
    # bilan ne l'imprime pas : le rapport d'adéquation y lit la ville du
    # « Fait à ..., le ... ».
    adresse_cabinet: str = ""


@dataclass(frozen=True)
class Manque:
    """Un bloc du bilan que personne n'a encore rempli.

    La CLÉ, et pas seulement le libellé : l'écran ouvre l'éditeur du bloc
    incomplet, et il lui faut de quoi le désigner. « Revenus du foyer » se
    lit, `revenus` se branche.
    """

    cle: str
    libelle: str


@dataclass(frozen=True)
class Poche:
    """Une part de l'anneau de répartition. Une poche à zéro n'existe pas :
    elle ne se dessine pas plutôt que de se dessiner vide.

    Pas de couleur ici : elle est une décision de mise en page, et la
    résolution des données n'a pas à connaître la charte. La composition
    l'attribue par `COULEURS_POCHES`, dans l'ordre où les poches se lisent -
    même règle que `charte.COULEURS_POCHES` pour la proposition.
    """

    libelle: str
    montant: float


@dataclass(frozen=True)
class Patrimoine:
    """Les totaux de la page de synthèse.

    `passif` n'est pas la somme de tout ce qui ressemble à une dette : voir
    `donnees_bilan._passif`, qui explique pourquoi la dette d'un bien financé
    ne se compte qu'une fois.
    """

    immobilier: float
    financier: float
    professionnel: float
    passif: float
    net: float
    poches: tuple[Poche, ...] = ()
    # Faux quand la fiche ne déclare rien : le net s'imprime alors en tiret,
    # jamais en « 0 € ».
    renseigne: bool = True
    # Dont disponibilités (liquidités déclarées), pour les rapports du modèle
    # CNCGP : « dont disponibilités » sous le patrimoine net.
    liquidites: float = 0.0


@dataclass(frozen=True)
class Donnees:
    """Tout ce que le bilan imprime, résolu une fois.

    Les syntheses sont laissées dans la forme que rendent les services : les
    recopier dans des dataclasses ajouterait une traduction de plus à tenir
    à jour à chaque évolution du bloc 9, pour un gain nul à l'impression.
    """

    identite: Identite
    fiche: dict[str, Any]
    parametres: dict[str, Any]
    patrimoine: Patrimoine
    revenus: dict[str, Any]
    credits: dict[str, Any]
    precaution: dict[str, Any]
    retraite: dict[str, Any]
    societes: dict[str, Any]
    # Les objectifs EN LIGNES (libellé, horizon, montant) : le document
    # imprime le tableau, pas la seule liste.
    objectifs: tuple[bilan_foyer.LigneObjectif, ...] = ()
    # PAR AN, la capacité définie avec le client (douze fois la mensuelle
    # saisie), pas calculée. Nulle quand rien n'est saisi : nul veut dire
    # « pas dit », pas zéro.
    capacite_epargne: float | None = None
    # Ce qui manque au bilan. **Jamais imprimé sur le document signé** :
    # seul l'aperçu de travail du conseiller le pose.
    manques: tuple[Manque, ...] = field(default=())


# ==========================================================================
# LA MISE EN PAGE (couverture, synthèse, signatures)
# ==========================================================================

# Les trois teintes de l'anneau, dans l'ordre où les poches se lisent. La
# résolution des données n'en sait rien (`Poche` n'a pas de couleur) : c'est
# ici, et ici seulement, que la charte s'applique.
# Les placements alternatifs sont comptés dans le financier : trois poches,
# trois teintes.
COULEURS_POCHES = (charte.VERT, charte.OR, charte.VERT_MOYEN)

# Ce que le pied à mentions coûte à la feuille, partagé avec le DER.
RESERVE_PIED_MENTIONS_MM = 7.5


def _texte(valeur: str) -> str:
    """Un noeud de TEXTE échappé, apostrophes laissées telles quelles.

    `escape` échappe aussi les guillemets, ce qui est juste dans un attribut
    et illisible dans du texte : « Capacité d&#x27;épargne » s'imprime bien
    mais ne se cherche plus dans le document ni dans un test. Les attributs,
    eux, continuent de passer par `escape`.
    """
    return escape(valeur or "", quote=False)

MENTION_ENGAGEMENT = (
    "Les informations portées à ce bilan ont été recueillies auprès du client "
    "et sont établies sous sa responsabilité. Elles fondent le conseil délivré "
    "par le cabinet et sa recommandation d'investissement. Toute évolution "
    "significative de la situation personnelle, professionnelle, patrimoniale "
    "ou des objectifs doit être signalée au conseiller."
)

FEUILLE_DU_BILAN = f"""
/* --- Les chiffres clés de la synthèse ---------------------------------- */
.chiffres {{ display: flex; gap: 4mm; }}
.chiffre {{ flex: 1; border-top: 1.2pt solid {charte.OR}; padding-top: 2.5mm; }}
.chiffre-label {{ font-size: 6.8pt; letter-spacing: 0.09em;
                  text-transform: uppercase; color: {charte.GRIS}; }}
/* Inter, pas Playfair : un chiffre s'imprime dans la police des chiffres
   (charte, « La police des chiffres »). */
.chiffre-valeur {{ font-size: 15pt; font-weight: 600; letter-spacing: -0.01em;
                   color: {charte.VERT}; margin-top: 1mm; }}
.chiffre-note {{ font-size: 6.8pt; color: {charte.GRIS}; margin-top: 0.8mm;
                 line-height: 1.35; }}

/* --- Le sommaire ------------------------------------------------------- */
.sommaire-ligne {{ display: flex; align-items: baseline; gap: 5mm; padding: 2.6mm 0;
                   border-bottom: 0.4pt solid {charte.GRIS_FILET}; }}
/* `OR_TEXTE` et non `OR` : 2,14:1 sur blanc, illisible imprimé, et ce sont
   des numéros de page (même règle que `.sommaire-num` de la charte). */
.sommaire-rang {{ font-size: 10pt; font-weight: 600;
                  color: {charte.OR_TEXTE}; width: 8mm; }}
.sommaire-nom {{ flex: 1; font-size: 9.4pt; color: {charte.VERT}; }}
.sommaire-page {{ font-size: 8pt; color: {charte.GRIS}; white-space: nowrap; }}

/* Un net calculé faute de net déclaré. Discret mais lisible : c'est une
   mention de sincérité, pas une alerte. */
/* **Hors du flux, sinon il désaligne toute la colonne.** L'astérisque du net
   estimé vit dans une cellule ferrée à droite : posé dans le flux, il pousse
   le montant vers la gauche de sa propre chasse, et les treize lignes qui le
   portent s'arrêtaient 2,5 mm avant le Total, qui n'en a pas. Le lecteur
   cherche le total dans l'axe des montants qu'il additionne, et il en sortait.
   Largeur nulle : le signe se pose dans la gouttière de 4 mm qui suit, comme
   un appel de note en marge, et le chiffre garde son axe. */
.estime {{ display: inline-block; width: 0; color: {charte.OR_TEXTE};
           font-weight: 400; padding-left: 0.6mm; margin-right: -0.6mm; }}
.rang {{ font-size: 9pt; font-weight: 600; color: {charte.OR_TEXTE}; }}
/* Le plafond d'épargne retraite le plus ancien, perdu au 31 décembre
   s'il n'est pas utilisé, en gras rouge comme à l'écran. */
.a-perdre {{ font-weight: 700; color: {charte.ROUGE}; }}
/* « / trimestre » à côté d'une échéance : le montant reste le chiffre, la
   périodicité est la note qui l'explique. */
.periodicite {{ font-size: 6.6pt; color: {charte.GRIS}; white-space: nowrap; }}
.corps table td .estime {{ white-space: nowrap; }}

/* Le total d'un tableau de paires se lit comme le pied d'un tableau de
   données ; la charge d'emprunt, qui le suit, se lit à part : ce n'est pas
   une charge courante et elle n'entre pas dans le total. */
.paires tr.total td {{ font-weight: 600; color: {charte.VERT};
                      border-top: 0.6pt solid {charte.VERT}; }}
.paires tr.emprunt td {{ padding-top: 2.4mm; }}

/* `.sous-bloc` (un graphique posé sous le tableau d'une colonne) prend sa
   marge de l'échelle commune (`charte`, `--e4`) : la valeur locale de 2 mm
   était de toute façon absorbée par la marge de l'intitulé qui la suivait. */

/* Le recollage des tranches (`.tranche`) vit dans la charte : la fiche d'un produit structuré coupe son échéancier de la
   même façon, et deux copies d'une règle de cascade divergent sur celle
   qu'on oublie. Les largeurs déclarées par `_tableau_secable` y valent
   sans condition, `table-layout: fixed` étant posé là-bas. */

/* --- La complétude, sur l'exemplaire de travail seulement ----------------
   Le libellé du bloc ne s'écrit PAS ici : la feuille de style part dans
   TOUS les documents, y compris ceux qu'on signe, et un test qui vérifie
   son absence lirait le commentaire. */
.completude {{ border-top: 0.5pt solid {charte.GRIS_FILET}; }}
.completude-ligne {{ display: flex; justify-content: space-between;
                     align-items: baseline; padding: 1.8mm 0; font-size: 8.4pt;
                     border-bottom: 0.4pt solid {charte.GRIS_FILET}; }}
.completude-etat {{ font-size: 7.2pt; letter-spacing: 0.06em;
                    text-transform: uppercase; color: {charte.OR_TEXTE};
                    white-space: nowrap; padding-left: 6mm; }}

/* --- Le pied porte les mentions du cabinet, la grille des
   familles de supports et sa mention de formation ---------------------- */
.formation {{ display: block; font-size: 6.6pt; letter-spacing: 0.06em;
              text-transform: uppercase; color: {charte.OR_TEXTE}; }}

"""


def styles() -> str:
    """L'en-tête de style du bilan : la charte, fontes comprises, plus ce que
    ce document seul ajoute.

    **Une seule fonction, et c'est le sujet** : c'est
    elle que `pagination.mesurer` reçoit et elle que le document pose. Deux
    en-têtes composés chacun de leur côté finissent toujours par diverger sur
    celui qu'on oublie, et la mesure croit alors tenir sur une feuille ce que
    l'impression coupe sous le pied.
    """
    return charte.feuille(
        couverture.FEUILLE_COUVERTURE,
        FEUILLE_DU_BILAN,
        schema_detention.FEUILLE_DU_SCHEMA,
    )


# --- La couverture --------------------------------------------------------


def _couverture(donnees: Donnees) -> str:
    """La page de garde, par le module partagé (`rapports/couverture`) : le
    rapport d'adéquation porte la même."""
    identite = donnees.identite
    ligne_conseiller = " par ".join(
        part for part in (
            f"Établi le {formats.date_longue(identite.date_edition)}",
            _texte(identite.conseiller),
        ) if part
    ) if identite.conseiller else (
        f"Établi le {formats.date_longue(identite.date_edition)}"
    )
    return couverture.pleine_page(
        # « Rendez-vous R0 » est le mot du cabinet, pas celui du client, et
        # faux dès la mise à jour annuelle du bilan : le surtitre dit ce que
        # le document est.
        sur_titre="Situation patrimoniale",
        titre_html="Bilan<br /><em>patrimonial</em>",
        nom=identite.foyer,
        meta_html=f"{_texte(ligne_conseiller)}<br />{_texte(identite.cabinet)}",
        pied=(
            "Document établi à partir des éléments communiqués par le "
            "client, à signer par les deux parties"
        ),
    )


# --- La synthèse ----------------------------------------------------------


def _chiffres_cles(donnees: Donnees) -> list[tuple[str, str, str]]:
    """Les trois chiffres de la page de synthèse.

    Ceux que le conseiller nomme en rendez-vous, moins le taux d'endettement :
    un calcul de sensibilisation n'est jamais repris dans un document signé ; il reste à l'écran, marqué « Indicatif ». Une
    tuile de plus ferait descendre l'anneau sous la ligne de flottaison.
    """
    return [
        # NUL N'EST PAS ZÉRO : une fiche sans
        # patrimoine ni revenu déclaré imprimait « 0 € » sous les deux
        # premières tuiles, quand l'écran dit « - ».
        (
            "Patrimoine net",
            formats.euros(donnees.patrimoine.net)
            if donnees.patrimoine.renseigne else formats.TIRET,
            # Les placements alternatifs comptent au net, dans le financier :
            # le sous-titre les nomme.
            "immobilier, financier (placements alternatifs compris) et titres "
            "de sociétés, dettes déduites",
        ),
        (
            "Revenus nets du foyer",
            # Sans net saisi, le tiret (un net estimé depuis un brut seul
            # vaut zéro et ne se dit pas « 0 € »).
            formats.euros(donnees.revenus["net_recurrent"])
            if any(not l["net_estime"] for l in donnees.revenus["lignes"]) else formats.TIRET,
            "par an, hors revenus exceptionnels",
        ),
        (
            # DÉFINIE AVEC LE CLIENT, pas calculée.
            "Capacité d'épargne",
            # « 0 » est une réponse : seule une
            # capacité jamais saisie fait le tiret.
            _capacite_mensuelle(donnees),
            "par mois, définie avec le client",
        ),
    ]


def _bloc_chiffres(donnees: Donnees) -> Bloc:
    cases = "".join(
        f"<div class='chiffre'><div class='chiffre-label'>{_texte(label)}</div>"
        f"<div class='chiffre-valeur'>{valeur}</div>"
        f"<div class='chiffre-note'>{_texte(note)}</div></div>"
        for label, valeur, note in _chiffres_cles(donnees)
    )
    return Bloc(html=f"<div class='chiffres'>{cases}</div>")


def _bloc_repartition(donnees: Donnees) -> Bloc | None:
    """L'anneau et sa légende. Rien du tout quand le patrimoine est vide :
    un anneau à zéro poche est un rond gris qui n'apprend rien."""
    poches = donnees.patrimoine.poches
    if not poches:
        return None
    total = sum(poche.montant for poche in poches)
    parts = [
        (poche.libelle, Decimal(str(poche.montant)), COULEURS_POCHES[rang % len(COULEURS_POCHES)])
        for rang, poche in enumerate(poches)
    ]
    # L'anneau est plein : ses parts somment 100 (plus fort reste).
    poids = formats.pourcentages_entiers([poche.montant for poche in poches])
    lignes = "".join(
        f"<div class='legende-ligne'>"
        f"<span class='pastille' style='background:{couleur}'></span>"
        f"<span class='legende-nom'>{_texte(libelle)}</span>"
        f"<span class='legende-poids'>{formats.pourcent(part, 0)}</span>"
        f"<span class='legende-montant'>{formats.euros(montant)}</span></div>"
        for (libelle, montant, couleur), part in zip(parts, poids)
    )
    anneau = graphiques.donut(parts, Decimal(str(total)), "Patrimoine brut")
    return Bloc(
        html=(
            f"{blocs.section('Répartition du patrimoine brut')}"
            f"<div class='repartition'>{anneau}<div class='legende'>{lignes}</div></div>"
        )
    )


def _bloc_sommaire(titres: list[str]) -> Bloc | None:
    """Le sommaire, avec un jeton à la place de chaque numéro de page.

    Les numéros sont substitués APRÈS la répartition
    (`_poser_les_pages`), parce qu'ils dépendent d'elle et qu'elle dépend de
    la hauteur du sommaire. Mesurer deux fois coûterait un second lancement
    de Chromium par document pour un texte dont seule la largeur change.
    Plafond : au-delà de 99 pages, un numéro à trois chiffres élargirait la
    colonne - le bilan le plus dense en fait douze.
    """
    if not titres:
        return None
    lignes = "".join(
        f"<div class='sommaire-ligne'><span class='sommaire-rang'>{rang:02d}</span>"
        f"<span class='sommaire-nom'>{_texte(titre)}</span>"
        f"<span class='sommaire-page'>{_JETON_PAGE % titre}</span></div>"
        for rang, titre in enumerate(titres, start=2)
    )
    return Bloc(
        html=f"{blocs.section('Le détail, page par page')}<div>{lignes}</div>"
    )


_JETON_PAGE = "{{page:%s}}"


def _bloc_completude(donnees: Donnees) -> Bloc | None:
    """Ce que le bilan n'a pas encore, sur l'exemplaire du CONSEILLER.

    Il ne sort JAMAIS sur le document signé : un document remis au client
    ne montre pas ses trous. Il
    sort sur l'aperçu de travail, avant la signature, quand il est encore
    temps de poser les questions - c'est toute sa valeur.

    Rien du tout quand rien ne manque : un encadré « rien ne manque » est un
    encadré de trop.
    """
    if not donnees.manques:
        return None
    lignes = "".join(
        f"<div class='completude-ligne'><span>{_texte(manque.libelle)}</span>"
        f"<span class='completude-etat'>à compléter</span></div>"
        for manque in donnees.manques
    )
    return Bloc(html=(
        blocs.section("Ce qui reste à compléter", "exemplaire de travail")
        + f"<div class='completude'>{lignes}</div>"
        + "<div class='note compacte'>Ce bloc ne figure pas sur le document "
          "remis au client : il n'existe que sur cet aperçu.</div>"
    ))


def _section_synthese(
    donnees: Donnees, titres_suivants: list[str], travail: bool = False
) -> Section:
    contenu = [
        Bloc(
            html=(
                f"<h1 class='titre'>Votre situation patrimoniale</h1>"
                # La source des chiffres est dite en couverture : la redire
                # ici ne sert à rien.
                f"<div class='sous-titre'>Situation au "
                f"{formats.date_longue(donnees.identite.date_edition)}</div>"
                f"<div class='filet-or'></div>"
            )
        ),
        _bloc_chiffres(donnees),
    ]
    suite = [_bloc_repartition(donnees), _bloc_sommaire(titres_suivants)]
    if travail:
        suite.append(_bloc_completude(donnees))
    for bloc in suite:
        if bloc is not None:
            contenu.append(bloc)
    return Section(titre="Synthèse", detail="", blocs=contenu)


# --- L'engagement et les signatures ---------------------------------------


def _section_signatures(donnees: Donnees) -> Section:
    """La dernière page : ce que le client engage en signant, et les deux
    cases. Le conseiller signe aussi : le
    bilan n'est pas qu'une déclaration du client, c'est la base du conseil.
    """
    signataires = couverture.cases_signature([
        ("Le client", donnees.identite.foyer),
        ("Le conseiller", donnees.identite.conseiller),
    ])
    return Section(
        titre="Engagement et signatures",
        detail="",
        blocs=[
            Bloc(
                html=(
                    f"<h1 class='titre-suite'>Engagement</h1>"
                    f"<div class='filet-or court'></div>"
                    f"<p class='mention-legale'>{MENTION_ENGAGEMENT}</p>"
                    f"{signataires}"
                )
            )
        ],
    )


# --- Le document ----------------------------------------------------------


def _envelopper(
    corps: str,
    numero: int,
    total: int,
    donnees: Donnees,
    titre_entete: str,
    suite: bool = False,
    compression: float = 1.0,
) -> str:
    """Une page intérieure : en-tête courant, corps, pied numéroté.

    Le rappel « (suite) » n'est pas décoratif : sans lui, le lecteur qui
    tourne la page tombe sur un tableau sans savoir de quelle section il
    relève. `zoom` et non `transform: scale` pour le resserrement, comme la
    proposition : le premier recompose la page, le second l'imprime déformée.
    """
    rappel = (
        f"<h1 class='titre-suite'>{_texte(titre_entete)} (suite)</h1>"
        f"<div class='filet-or court'></div>"
        if suite
        else ""
    )
    serrage = f" style='zoom:{compression:.4f}'" if compression < 1 else ""
    return (
        f"<article class='page'>"
        f"<header class='entete'><span>Bilan patrimonial</span>"
        f"<span class='entete-titre'>{_texte(titre_entete)}</span></header>"
        f"<div class='corps corps-suite'{serrage}>{rappel}{corps}</div>"
        f"<footer class='pied'>"
        f"<span class='pied-mentions'>Bilan patrimonial · {_texte(donnees.identite.foyer)}"
        + (f"<br />{_texte(donnees.identite.mentions_cabinet)}"
           if donnees.identite.mentions_cabinet else "")
        + f"</span><span>{numero} / {total}</span></footer>"
        f"</article>"
    )


def _poser_les_pages(html: str, plages: list[tuple[str, str]]) -> str:
    """Remplace les jetons du sommaire par les pages réellement occupées.

    Après la répartition, donc : c'est elle qui les connaît. Une section qui
    court sur deux feuilles est annoncée par sa plage (« 5-6 ») ; un jeton
    sans plage - une section vide, écartée en chemin - se vide plutôt que de
    laisser son accolade à l'impression.
    """
    for titre, plage in plages:
        html = html.replace(_JETON_PAGE % titre, pagination.annonce(plage))
    reste = _JETON_PAGE.split("%s")[0]
    if reste in html:
        html = _MOTIF_JETON.sub("", html)
    return html


_MOTIF_JETON = re.compile(r"\{\{page:[^}]*\}\}")


def construire_html(donnees: Donnees, travail: bool = False) -> str:
    """Le bilan complet, prêt pour `services/reglementaire.rendre_pdf`.

    `travail` rend l'exemplaire du CONSEILLER : le même document, plus le
    bloc de ce qui reste à compléter. Il ne s'écrit nulle part et ne se
    signe pas ; le document généré, lui, ne le porte jamais.

    L'ordre est fixe aux deux extrémités seulement : la couverture ouvre, les
    signatures ferment. **Entre les deux, aucune page n'est câblée** : les
    sections sont mesurées puis réparties par `pagination`, parce que la
    longueur d'un bilan dépend du client - quatre biens ou zéro, dix lignes
    de revenu ou deux. Une coupure câblée tronque des pages.

    **Les sections s'enchaînent** (pas d'espaces vides : plus c'est
    condensé, plus c'est lu) : une section
    commence sur la feuille de la précédente quand son amorce y tient - l'état
    civil sous le sommaire, le patrimoine sous la fiscalité - et les
    signatures ferment la dernière feuille plutôt que d'en ouvrir une pour
    deux cases. Mesuré sur le dossier dense de `test_rapport_bilan` : huit
    feuilles et 731 mm de blanc avant, sept feuilles et 456 mm après. L'anneau
    garde sa place : les schémas peuvent prendre de la place, le texte non.
    """
    detail = [
        section
        for section in (
            _section_etat_civil(donnees),
            _section_patrimoine(donnees),
            _section_flux(donnees),
            _section_projet(donnees),
        )
        if section is not None
    ]
    sections = [
        _section_synthese(
            donnees, [section.titre for section in detail], travail=travail
        ),
        *detail,
        _section_signatures(donnees),
    ]

    # Le pied porte les mentions du cabinet sous la ligne du foyer : deux
    # lignes de 6,2 pt sur 168 mm (jusqu'à trois cents caractères), soit
    # 6,5 mm de plus qu'un pied d'une ligne, mesuré dans Chromium. La feuille perd 7,5 mm de hauteur utile, la marge de
    # sécurité de `HAUTEUR_UTILE_MM` comprise ; `test_rapport_bilan_kyc`
    # mesure qu'aucun corps ne passe sous le filet du pied.
    hauteur_utile = pagination.HAUTEUR_UTILE_MM - (
        RESERVE_PIED_MENTIONS_MM if donnees.identite.mentions_cabinet else 0.0
    )
    feuilles = pagination.repartir(
        pagination.mesurer(sections, styles()),
        hauteur_utile_mm=hauteur_utile,
        enchainer=True,
    )
    total = len(feuilles) + 1
    plages = pagination.plages(feuilles, premiere=2)

    pages = [_couverture(donnees)]
    for index, feuille in enumerate(feuilles, start=2):
        pages.append(
            _envelopper(
                feuille.html,
                index,
                total,
                donnees,
                titre_entete=feuille.titre,
                suite=feuille.suite,
                compression=feuille.compression,
            )
        )

    return _poser_les_pages(
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>Bilan patrimonial</title>{styles()}</head>"
        f"<body>{''.join(pages)}</body></html>",
        [(titre, plage) for plage, titre in plages],
    )


# ==========================================================================
# LES SECTIONS DE DÉTAIL
# ==========================================================================
#
# QUATRE SECTIONS, PAS ONZE, et c'est une décision de pagination autant que
# de lecture : `pagination.repartir` ouvre une feuille par section. Onze
# sections auraient fait onze feuilles, dont celle de la fiscalité avec ses
# cinq lignes suivies de vingt-cinq centimètres de blanc. Regroupées, elles
# se remplissent, et une section trop longue continue d'elle-même en feuille
# « (suite) ».
#
# Le détail est ENTIER : une ligne par bien,
# par contrat, par revenu, par crédit. C'est le bilan mis en page, pas un
# résumé - et c'est ce que le client signe.


def _jour_mois_annee(valeur: Any) -> str:
    """« 02/04/1971 » plutôt que « 1971-04-02 ».

    Une date de naissance ISO sur un document remis au client se lit comme
    une clé de base de données. Le jour
    compte ici, contrairement à une fin de prêt : la date entière est
    reformatée, et ce qui n'est pas une date ISO passe tel quel - le champ
    est libre, un conseiller y écrit parfois « 12/1971 » ou « vers 1970 ».
    """
    return _texte(_date_lisible(valeur))


def _date_lisible(valeur: Any) -> str:
    """`_jour_mois_annee` sans l'échappement, pour un texte composé qui sera
    échappé d'un bloc (la liste des enfants passe par `_saisi`)."""
    texte = str(valeur or "").strip()
    if len(texte) == 10 and texte[4] == "-" and texte[7] == "-":
        return f"{texte[8:10]}/{texte[5:7]}/{texte[:4]}"
    return texte


def _mois_et_annee(valeur: Any) -> str:
    """« 04/2039 » plutôt que « 2039-04-01 ».

    Une date ISO sur un document remis au client se lit comme une référence
    technique. Le jour ne dit rien de plus
    qu'un mois sur une fin de prêt : ce qui compte, c'est quand la
    mensualité se libère.
    """
    texte = str(valeur or "").strip()
    if len(texte) >= 7 and texte[4] == "-":
        return f"{texte[5:7]}/{texte[:4]}"
    return _texte(texte) if texte else formats.TIRET


def _quote_part(societe: dict[str, Any]) -> float:
    """La valorisation ramenée à la part détenue.

    Même règle que `donnees_bilan._quote_part_societe`, qui alimente la page
    de synthèse : une part hors ]0 ; 100] laisse la valorisation entière -
    c'est une saisie qu'on ne sait pas interpréter, pas une raison de
    réduire le patrimoine. Deux règles différentes redonneraient les deux
    totaux contradictoires.
    """
    valorisation = float(societe.get("valorisation") or 0)
    # La part EN DIRECT seule : une société détenue
    # seulement via une holding est déjà dans la valorisation de celle-ci.
    if societe.get("part_directe") is None:
        return 0.0
    # La part en nombre (`synthese_societes`), jamais relue sur le texte
    # arrondi à deux décimales qu'imprime la colonne « Part ».
    part = societe.get("part_directe_nombre")
    if part is None:
        part = depuis_saisie(societe.get("part_directe"))
    if not part and societe.get("societeFicheId"):
        return 0.0
    if part <= 0 or part > 100:
        return valorisation
    return valorisation * part / 100.0


def _lignes(fiche: dict[str, Any], cle: str) -> list[dict[str, Any]]:
    return [ligne for ligne in (fiche.get(cle) or []) if isinstance(ligne, dict)]


def _societe_du_titre(titre: dict[str, Any], societes: list[dict[str, Any]]) -> str:
    """La société d'une AGA ou d'un BSPCE : celle du foyer qu'il
    désigne (`societeId`), lue à jour, sinon le nom saisi."""
    propre = next(
        (s for s in societes if titre.get("societeId") and s.get("id") == titre.get("societeId")),
        None,
    )
    return str((propre or {}).get("nom") or titre.get("societe") or "")


# Les quatre statuts sociaux du cabinet. Une valeur longue plus ancienne
# (« TNS (gérant majoritaire de SARL/EURL, ...) ») se
# lit par son début, comme `statutSocialCourt` du front.
_STATUTS_SOCIAUX = ("TNS", "Assimilé salarié", "Facturation", "Aucun")
_TYPES_DE_REVENU = {
    "TNS": "Rémunération de gérance",
    "Assimilé salarié": "Salaire de mandataire",
    "Facturation": "Montant facturé",
    "Aucun": "",
}


def _statut_court(statut: str) -> str:
    propre = (statut or "").strip()
    return next((s for s in _STATUTS_SOCIAUX if propre.startswith(s)), propre)


def _type_de_revenu(statut: str) -> str:
    """Le type de revenu se DÉDUIT du statut : facturation fait du
    montant un montant facturé, TNS ou assimilé salarié une rémunération."""
    court = _statut_court(statut)
    return _TYPES_DE_REVENU.get(court, "Rémunération ou facturation" if statut else "")


def _saisi(valeur: Any) -> str:
    """Une valeur saisie, ou le tiret. Un blanc dans un tableau se lit comme
    un oubli de mise en page ; le tiret dit « pas renseigné ».

    L'espace qui précède un signe est liée (`formats.lier_au_signe`) : ce que le
    conseiller tape arrive avec une espace ordinaire, et « 15 % » se coupait en
    fin de ligne au milieu d'un tableau où tous les autres chiffres tenaient à
    leur signe."""
    texte = str(valeur or "").strip()
    return formats.lier_au_signe(_texte(texte)) if texte else formats.TIRET


def _montant(valeur: Any) -> str:
    """Un montant SAISI, ou le tiret. Négatif, il est aussi un tiret :
    aucun des montants qui passent ici
    (valeur d'un bien, encours, dette, revenu fiscal, IFI, objectif) ne peut
    l'être, et « −20 000 € » sur un document signé est une faute de frappe
    imprimée comme un engagement. L'impôt sur le revenu, qui peut l'être
    (restitution), ne passe pas ici."""
    if not est_renseigne(valeur) or depuis_saisie(valeur) < 0:
        return formats.TIRET
    return formats.euros(depuis_saisie(valeur))


# Seules ces situations portent un régime (jumelle de `SITUATIONS_AVEC_REGIME`,
# `pages/FicheClient`). Le champ a quitté l'écran pour les autres : une valeur
# restée d'avant ne s'imprime pas sur un document signé.
SITUATIONS_AVEC_REGIME = frozenset(
    {"", "Marié(e)", "Pacsé(e)", "Remarié(e)", "Divorce en cours"}
)


def _leviers_fiscaux(fiche: dict[str, Any]) -> list[tuple[str, str]]:
    """Ce que l'étiquette « Fiscalité » porte, seulement ce
    qui est renseigné : une fiche qui n'en dit rien n'imprime pas sept tirets."""
    # Les fonciers et BIC imposables ne s'impriment plus (`impotFonciers`,
    # `impotBic` d'avant : ils figurent dans « Revenus »
    # et dans le total des revenus du foyer) ; le plafond d'épargne
    # retraite scalaire (`plafondEpargneRetraite`) a quitté l'écran, le détail
    # par année s'imprime en tableau (`_plafonds_retraite`).
    lignes = [
        ("Déductions", _dispositifs(fiche, "dispositifsDeductions")),
        ("Réductions d'impôt", _dispositifs(fiche, "dispositifsReductions")),
        ("Crédits d'impôt", _dispositifs(fiche, "dispositifsCredits")),
        # Plus d'anciennes lignes de prévoyance (la prévoyance est une
        # charge récurrente, imprimée aux charges) ni de « Donations
        # réalisées » (ni visibles ni corrigeables à l'écran). Les lignes
        # restent stockées.
        ("Commentaire", _saisi(fiche.get("commentaireFiscalite"))),
    ]
    return _si_renseigne(lignes)


# Les années du tableau des plafonds : l'année N et les trois précédentes
# (`NOMBRE_ANNEES`, `lib/plafonds-retraite`).
_ANNEES_PLAFONDS = 4


def _nom_du_declarant(code: str, identite: Identite, fiche: dict[str, Any]) -> str:
    """Chaque déclarant par son prénom. Un conjoint saisi sur la seule
    fiche (pas au CRM) n'est pas membre : son bloc d'état civil le nomme, là où
    `_libelle_titulaire` rendait « Foyer »."""
    if code == "personne2" and len(identite.membres) < 2:
        prenom = str((fiche.get("personne2") or {}).get("prenom") or "").strip()
        return prenom or "Déclarant 2"
    return _libelle_titulaire(code, identite, fiche)


def _plafonds_retraite(donnees: Donnees) -> str:
    """Le plafond
    d'épargne retraite de l'année N et des trois précédentes, une rangée par
    déclarant, le cumul par déclarant, le plus ancien en évidence (perdu au
    31 décembre s'il n'est pas utilisé). L'enveloppe de chacun reste la
    sienne ; une ligne « Total foyer » les additionne, comme l'écran, pour
    un couple soumis à imposition commune seulement : la mutualisation des plafonds (CGI
    art. 163 quatervicies) ne vaut pas entre deux foyers fiscaux. Jumelle de
    `TableauPlafonds` (`PlafondEpargneRetraiteCard`), les années comptées à
    la date d'édition comme l'écran les compte à aujourd'hui.

    Rien de renseigné chez aucun déclarant : rien d'imprimé. L'écran montre
    alors des cases vides et « Cumul disponible 0 € » ; sur un document signé,
    un zéro est une déclaration du client."""
    fiche = donnees.fiche
    identite = donnees.identite
    annees = [str(identite.date_edition.year - rang) for rang in range(_ANNEES_PLAFONDS)]
    # Des plafonds saisis pour le second déclarant
    # s'impriment, même si son nom manque encore (l'écran les montre dès que
    # la seconde personne a un volet).
    plafonds2 = fiche.get("plafondsRetraiteAnneesDeclarant2")
    deux_declarants = (
        len(identite.membres) > 1
        or bool((fiche.get("personne2") or {}).get("nom"))
        or (isinstance(plafonds2, dict) and any(est_renseigne(v) for v in plafonds2.values()))
    )
    rangees = [("personne1", fiche.get("plafondsRetraiteAnnees"))]
    if deux_declarants:
        rangees.append(("personne2", fiche.get("plafondsRetraiteAnneesDeclarant2")))
    rangees = [(code, p if isinstance(p, dict) else {}) for code, p in rangees]
    if not any(est_renseigne(p.get(a)) for _, p in rangees for a in annees):
        return ""
    plus_ancienne = annees[-1]
    lignes = []
    une_expire = False
    total_foyer = 0.0
    for code, plafonds in rangees:
        cellules = []
        for annee in annees:
            if not est_renseigne(plafonds.get(annee)):
                cellules.append(formats.TIRET)
                continue
            montant = formats.euros(depuis_saisie(plafonds.get(annee)))
            if annee == plus_ancienne and depuis_saisie(plafonds.get(annee)) > 0:
                montant = f"<span class='a-perdre'>{montant}</span>"
                une_expire = True
            cellules.append(montant)
        cumul = sum(depuis_saisie(plafonds.get(a)) for a in annees)
        total_foyer += cumul
        lignes.append([
            _texte(_nom_du_declarant(code, identite, fiche)) if deux_declarants else "Plafond disponible",
            *cellules,
            formats.euros(cumul),
        ])
    mutualisation = deux_declarants and (
        str(fiche.get("situationMatrimoniale") or "").strip() in bilan_revenus.SITUATIONS_DEUX_PARTS
    )
    # Insécable : « Total » et « foyer » ne se séparent pas dans la colonne étroite.
    pied = ["Total\u00a0foyer", *([""] * len(annees)), formats.euros(total_foyer)] if mutualisation else None
    note = (
        f"<div class='note compacte'>{plus_ancienne} : plafond perdu au 31 décembre "
        "s'il n'est pas utilisé.</div>"
        if une_expire else ""
    )
    return (
        "<div class='sous-bloc'>"
        + blocs.section("Plafonds d'épargne retraite", "par déclarant")
        + _tableau(["", *annees, "Cumul"], lignes, pied, classe="donnees compacte")
        + note
        + "</div>"
    )


def _dispositifs(fiche: dict[str, Any], cle: str) -> str:
    """Une liste de dispositifs en place : nom, montant annuel, année de fin."""
    morceaux = []
    for ligne in _lignes(fiche, cle):
        nom = str(ligne.get("dispositif") or "").strip()
        if not nom:
            continue
        detail = [formats.euros(depuis_saisie(ligne["montant"]))] if est_renseigne(ligne.get("montant")) else []
        if str(ligne.get("anneeFin") or "").strip():
            detail.append(f"jusqu'en {ligne['anneeFin']}")
        morceaux.append(f"{nom} ({', '.join(detail)})" if detail else nom)
    return _saisi(" ; ".join(morceaux))


def _revenus_du_foyer(donnees: Donnees) -> str:
    """« Revenus du foyer » de la situation fiscale : le total des lignes de
    « Revenus ». Un total négatif (déficit) s'imprime tel quel, comme à
    l'écran ; sans total, le tiret. Sans les nets estimés, que le tableau des revenus n'imprime
    plus ; les deux totaux du document lisent les mêmes lignes."""
    imprimees = {
        **donnees.revenus,
        "lignes": [l for l in donnees.revenus.get("lignes", []) if not l.get("net_estime")],
    }
    total = bilan_fiscalite.revenus_du_foyer_calcules(imprimees)
    return formats.euros(total) if total else formats.TIRET


def _parts_imprimees(parts: float) -> str:
    """« 2,5 », « 3 » : la virgule française, pas de zéro de fin, comme
    `formaterParts` (`lib/parts-fiscales`)."""
    return f"{parts:g}".replace(".", ",")


def _regime_matrimonial(fiche: dict[str, Any]) -> str:
    situation = str(fiche.get("situationMatrimoniale") or "")
    return _saisi(fiche.get("regimeMatrimonial") if situation in SITUATIONS_AVEC_REGIME else "")


def _personnes_a_charge(fiche: dict[str, Any]) -> str:
    """Le nombre de personnes à charge, ou le tiret.

    Négatif, c'est une faute de frappe. ZÉRO À CÔTÉ D'ENFANTS À CHARGE, c'est
    la valeur que l'écran posait par défaut (« 0 » pré-rempli, écrit au
    premier enregistrement) : le bilan imprimait « Damien - à charge,
    Viviane - à charge · Personnes à charge 0 ». Un zéro que la liste des
    enfants contredit n'a pas été saisi, il s'imprime comme un nul (nul
    n'est pas zéro)."""
    # LA LISTE FAIT FOI : le nombre s'en calcule, comme à
    # l'écran. Le nombre stocké ne parle que pour une fiche sans liste.
    enfants = _lignes(fiche, "enfants")
    if enfants:
        return str(sum(1 for enfant in enfants if enfant.get("aCharge")))
    texte = str(fiche.get("personnesACharge") or "").strip()
    try:
        nombre = int(texte)
    except ValueError:
        return _saisi(texte)
    enfants_a_charge = any(
        enfant.get("aCharge") for enfant in _lignes(fiche, "enfants")
    )
    if nombre < 0 or (nombre == 0 and enfants_a_charge):
        return formats.TIRET
    return str(nombre)


def _tableau(
    entetes: list[str],
    lignes: list[list[str]],
    pied: list[str] | None = None,
    classe: str = "donnees",
) -> str:
    tete = "".join(f"<th>{_texte(entete)}</th>" for entete in entetes)
    corps = "".join(
        "<tr>" + "".join(f"<td>{cellule}</td>" for cellule in ligne) + "</tr>"
        for ligne in lignes
    )
    bas = (
        "<tfoot><tr>" + "".join(f"<td>{cellule}</td>" for cellule in pied) + "</tr></tfoot>"
        if pied
        else ""
    )
    return f"<table class='{classe}'><thead><tr>{tete}</tr></thead><tbody>{corps}</tbody>{bas}</table>"


# Le plafond d'une tranche, en lignes. Dix lignes font environ 95 mm : une
# tranche entre alors dans ce qu'une feuille bien remplie laisse encore, et
# c'était le but. Les tranches sont ensuite ÉGALISÉES sur ce plafond (14
# lignes font deux tranches de sept, pas dix puis quatre) : une dernière
# tranche de quatre lignes ne place rien de plus et coûte un en-tête.
LIGNES_MAX_PAR_TRANCHE = 10
# En deçà, le tableau reste d'une pièce : deux tranches qui tiennent de toute
# façon sur la même feuille ne sont qu'un tableau coupé pour rien, et chaque
# coupure coûte un en-tête à la mesure (voir `_tableau_secable`).
SECABLE_A_PARTIR_DE = 8


def _tableau_secable(
    entetes: list[str],
    largeurs: list[str],
    lignes: list[list[str]],
    pied: list[str] | None = None,
    gauche: set[int] | None = None,
) -> list[str]:
    """Le même tableau, en morceaux que la répartition peut poser sur deux
    feuilles - ou recoller sur une seule, sans que rien ne le dise.

    ## Le défaut que ceci corrige

    Un tableau est UN bloc, et un bloc ne se coupe jamais : c'est ce qui
    garantit qu'un en-tête ne se sépare pas de ses lignes. Sur un dossier
    dense, le tableau des revenus faisait 162 mm d'un seul
    tenant. La feuille d'avant en laissait 112 libres, le tableau n'y entrait
    pas, il partait entier à la suivante : **112 millimètres de blanc sous un
    titre de section**, et la cascade coûtait une feuille au document. C'est
    exactement ce qu'il faut éviter (trop d'espaces vides : plus c'est
    condensé, plus c'est lu), et l'en-tête de `pagination` l'annonçait
    déjà : « découper plus fin est possible (une ligne de tableau est un
    bloc) mais se décide au cas par cas, dans le document ».

    ## Ce que les tranches garantissent

    - **Recollées, elles ne se voient pas.** Deux tranches voisines sur la
      même feuille sont deux `<table>` adjacents : la charte masque alors
      l'en-tête de la seconde et sa marge haute, et le lecteur voit un seul
      tableau continu. Séparées, la seconde ouvre la feuille, n'a plus de
      voisine, et reprend son en-tête - une suite de tableau sans en-tête
      est illisible sur six colonnes.
    - **Les colonnes ne bougent pas d'une tranche à l'autre.** `largeurs` les
      fixe et `table-layout: fixed` les impose : deux tranches recollées dont
      les colonnes se décalent de trois millimètres se verraient plus qu'un
      en-tête répété.
    - **La mesure ne ment jamais par excès de confiance.** La feuille de
      mesure porte la classe `mesure` (`pagination.mesurer`), qui désarme le
      recollage : chaque tranche s'y mesure AVEC son en-tête, donc à sa
      hauteur de pire cas. Une tranche recollée occupe alors un peu moins que
      mesuré - la feuille se remplit un peu moins, elle ne déborde jamais.
    - **Une colonne qui s'enroule se lit à gauche** (`gauche`). La charte
      aligne à droite tout ce qui n'est pas la première colonne, ce qui est
      juste pour des nombres et faux pour du texte long : « Location de biens
      meubles (véhicule, matériel) » sortait sur trois lignes en drapeau
      gauche, sous un en-tête « CATÉGORIE » lui aussi à droite (mesuré sur
      un dossier dense). Un mur de texte ferré à droite se lit
      mal, et il ne s'aligne sur rien.
    """
    gauche = gauche or set()
    colonnes = "".join(f"<col style='width:{largeur}' />" for largeur in largeurs)

    def _classe(rang: int) -> str:
        return " class='gauche'" if rang in gauche else ""

    tete = "".join(
        f"<th{_classe(rang)}>{_texte(entete)}</th>"
        for rang, entete in enumerate(entetes)
    )
    if len(lignes) >= SECABLE_A_PARTIR_DE:
        nombre = -(-len(lignes) // LIGNES_MAX_PAR_TRANCHE)
        par_tranche = -(-len(lignes) // nombre)
    else:
        par_tranche = len(lignes)
    tranches = [
        lignes[debut:debut + par_tranche]
        for debut in range(0, len(lignes), par_tranche)
    ] or [[]]
    morceaux = []
    for rang, tranche in enumerate(tranches):
        corps = "".join(
            "<tr>"
            + "".join(
                f"<td{_classe(rang)}>{cellule}</td>"
                for rang, cellule in enumerate(ligne)
            )
            + "</tr>"
            for ligne in tranche
        )
        bas = (
            "<tfoot><tr>"
            + "".join(
                f"<td{_classe(rang)}>{cellule}</td>"
                for rang, cellule in enumerate(pied)
            )
            + "</tr></tfoot>"
            if pied and rang == len(tranches) - 1
            else ""
        )
        morceaux.append(
            f"<table class='donnees tranche'><colgroup>{colonnes}</colgroup>"
            f"<thead><tr>{tete}</tr></thead><tbody>{corps}</tbody>{bas}</table>"
        )
    return morceaux


def _si_saisi(saisi: bool, montant: float) -> str:
    """Le montant d'une donnée saisie, le tiret sinon (« nul n'est pas
    zéro »)."""
    return formats.euros(montant) if saisi else formats.TIRET


def _paires(lignes: list[tuple[str, str]]) -> str:
    """Le tableau de paires du partage, échappé en NOEUD DE TEXTE.

    Il ne différait de `blocs.paires` que par l'échappement. Le partage prend
    désormais la fonction en paramètre : un seul rendu, deux doctrines.
    """
    return blocs.paires(lignes, echapper=_texte)


def detenteurs_de(identite: Identite) -> societes_fiche.Detenteurs:
    """Qui détient « en direct » sur ce document : les membres du foyer, le
    porteur en tête, et le foyer lui-même (le schéma et le tableau ne
    partent pas du seul premier membre, quelle que soit l'`attribution` de
    la société)."""
    return societes_fiche.Detenteurs.des_membres(
        [(str(m.personne_id), m.prenom, m.nom) for m in identite.membres]
    )


# Le titulaire commun d'un bien, d'un placement, d'un crédit ou d'un revenu :
# le mot de l'écran (`lib/detenteur`,
# BlocRevenus, fenêtre du crédit). Il s'imprimait « Foyer ». La clé stockée
# reste `foyer`.
COMMUN = "Commun"


def _libelle_titulaire(code: str, identite: Identite, fiche: dict[str, Any]) -> str:
    """« personne1 » n'est pas un nom. Le document nomme les gens.

    Un conjoint saisi sur la seule fiche (« marié, conjoint pas au CRM ») n'est
    pas membre : son bloc d'état civil le nomme, comme `_titulaires` (sinon
    le BNC de la conjointe s'imprimerait « Foyer »).
    Les deux : `COMMUN`, pour un actif, un crédit comme pour un revenu."""
    membres = identite.membres
    if code == "personne1" and membres:
        return prenom_affiche(membres[0].prenom) or membres[0].affichage
    if code == "personne2" and len(membres) > 1:
        return prenom_affiche(membres[1].prenom) or membres[1].affichage
    if code == "personne2":
        bloc = fiche.get("personne2") or {}
        nom = prenom_affiche(str(bloc.get("prenom") or "")) or nom_famille(str(bloc.get("nom") or ""))
        if nom:
            return nom
    return COMMUN


PREFIXE_ENFANT = "enfant:"


def _libelle_detenteur(
    attribution: Any, membres_ids: list[str], identite: Identite, fiche: dict[str, Any]
) -> str:
    """Le détenteur imprimé d'un bien ou d'un placement. Un contrat au nom d'un enfant (`enfant:<id>`, jumelle de
    `lib/detenteur` au front) porte le prénom de l'enfant ; il compte au
    patrimoine du foyer et ne se lit jamais comme l'un des deux adultes
    (`titulaire_depuis_attribution` le range au foyer). Un enfant retiré de la
    fiche : « Enfant »."""
    if isinstance(attribution, str) and attribution.startswith(PREFIXE_ENFANT):
        identifiant = attribution[len(PREFIXE_ENFANT):]
        for enfant in fiche.get("enfants") or []:
            if isinstance(enfant, dict) and str(enfant.get("id") or "") == identifiant:
                return prenom_affiche(str(enfant.get("prenom") or "")) or "Enfant"
        return "Enfant"
    return _libelle_titulaire(
        bilan_revenus.titulaire_depuis_attribution(attribution, membres_ids), identite, fiche
    )


def _detenteur_du_bien(
    bien: dict[str, Any], membres_ids: list[str], identite: Identite, fiche: dict[str, Any]
) -> str:
    """Le détenteur imprimé d'un bien, celui de sa ligne à l'écran :
    - des parts exploitables entre les deux personnes du foyer (une
      indivision 70 / 30, hors communauté) s'impriment comme la sous-ligne de
      l'écran (`repartitionDuBien`) : « Hervé 70 % · Maud 30 % », plus « Commun » ;
    - sinon l'attribution effective, celle de la SCI choisie, à défaut
      celle du bien (`bilan_revenus.attribution_effective_du_bien`)."""
    if bilan_revenus.repartition_des_detenteurs(bien, membres_ids) is not None:
        parts = []
        for detenteur in bien.get("detenteurs") or []:
            if not isinstance(detenteur, dict) or bilan_revenus._ligne_vide(detenteur):
                continue
            nom = _libelle_titulaire(
                bilan_revenus.titulaire_depuis_attribution(detenteur.get("ref"), membres_ids),
                identite, fiche,
            )
            part = str(detenteur.get("part") or "").strip().removesuffix("%").strip()
            parts.append(f"{nom} {part}\u00a0%")
        return " · ".join(parts)
    return _libelle_detenteur(
        bilan_revenus.attribution_effective_du_bien(bien, fiche), membres_ids, identite, fiche
    )


# --- 1. État civil, famille et fiscalité ----------------------------------


# Les libellés de l'écran (`RESIDENCES_FISCALES`, `FicheClient.tsx`).
_LIBELLES_RESIDENCE_FISCALE: dict[str, str] = {
    "france": "France",
    "ue_eee": "Union européenne ou EEE, hors France",
    "hors_ue": "Hors Union européenne",
}


def _adresse_fiscale(personne: dict[str, Any]) -> str:
    """L'adresse de résidence fiscale, seulement quand la case « Résidence
    fiscale à une autre adresse » est cochée."""
    if not personne.get("residenceFiscaleAutreAdresse"):
        return formats.TIRET
    rue = str(personne.get("adresseFiscale") or "").strip()
    ville = " ".join(
        part for part in (
            str(personne.get("codePostalFiscal") or "").strip(),
            str(personne.get("villeFiscale") or "").strip(),
        ) if part
    )
    return _saisi(", ".join(part for part in (rue, ville) if part))


def _si_renseigne(lignes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Une ligne vide ne s'imprime pas : sept tirets allongent le document pour
    dire qu'une fiche ne parle pas d'un sujet."""
    return [ligne for ligne in lignes if ligne[1] != formats.TIRET]


def _situations_particulieres(personne: dict[str, Any]) -> str:
    # Une seule case « Tutelle / curatelle », pour
    # un mineur comme pour un majeur. Les anciennes cases `sousTutelle` et
    # `sousCuratelle` s'impriment sous la même mention, une fois.
    libelles = [
        libelle
        for cle, libelle in (
            ("handicap", "personne en situation de handicap"),
            ("ppe", "personne politiquement exposée"),
        )
        if personne.get(cle)
    ]
    if personne.get("sousTutelle") or personne.get("sousCuratelle"):
        libelles.append("tutelle / curatelle")
    if personne.get("habilitationFamiliale"):
        libelles.append("habilitation familiale")
    return ", ".join(libelles)


def _commentaire(fiche: dict[str, Any], cle: str) -> list[Bloc]:
    """Le commentaire libre d'une étiquette, seulement s'il est écrit."""
    texte = str(fiche.get(cle) or "").strip()
    if not texte:
        return []
    return [Bloc(html=f"<div class='note'>{_texte(texte)}</div>")]


def _bloc_membre(personne: dict[str, Any], titre: str) -> str:
    naissance = " à ".join(
        part for part in (
            _jour_mois_annee(personne.get("dateNaissance")),
            _texte(str(personne.get("lieuNaissance") or "").strip()),
        ) if part
    )
    return (
        f"{blocs.section(titre)}"
        + _paires([
            ("Nom et prénom", _saisi(
                " ".join(part for part in (
                    prenom_affiche(str(personne.get("prenom") or "")),
                    nom_famille(str(personne.get("nom") or "")),
                ) if part)
            )),
            # Accordé sur la civilité du bloc.
            (formats.accorder("Né(e) le", personne.get("civilite")), naissance or formats.TIRET),
            ("Nationalité", _saisi(personne.get("nationalite"))),
            ("Téléphone", _saisi(formats.telephone(personne.get("telephone")))),
            ("Courriel", _saisi(personne.get("email"))),
            # La résidence fiscale de l'écran, et son adresse quand elle
            # diffère du domicile du foyer. Plus de « Lieu de domicile » par personne (ancien champ,
            # l'écran ne garde que celui du foyer) ; une valeur reste en base.
            *_si_renseigne([("Résidence fiscale", _saisi(
                _LIBELLES_RESIDENCE_FISCALE.get(str(personne.get("residenceFiscale") or ""))
            ))]),
            *_si_renseigne([("Adresse de résidence fiscale", _adresse_fiscale(personne))]),
            ("Statut professionnel", _saisi(personne.get("statutPro"))),
            ("Profession", _saisi(personne.get("profession"))),
            ("Employeur", _saisi(personne.get("employeur"))),
            # Ce qui ne concerne qu'une partie des fiches ne s'imprime que
            # renseigné. Les contrats d'assurance détenus ne s'impriment
            # plus : ils se saisissent dans les actifs et la
            # prévoyance. Une ancienne valeur reste sur la fiche, jamais au PDF.
            # L'âge de départ et la
            # pension estimée s'impriment dans les revenus (`_retraite_envisagee`).
            *_si_renseigne([
                ("Ancienne profession", _saisi(personne.get("ancienneProfession"))),
                # Plus de « Niveau d'études », sans
                # champ à l'écran ; une valeur stockée reste en base.
                ("Situations particulières", _saisi(_situations_particulieres(personne))),
            ]),
        ])
    )


def _section_etat_civil(donnees: Donnees) -> Section:
    fiche = donnees.fiche
    membres = donnees.identite.membres
    colonnes = [
        _bloc_membre(fiche.get("personne1") or {}, membres[0].affichage if membres else "Client")
    ]
    if len(membres) > 1 or fiche.get("personne2", {}).get("nom"):
        colonnes.append(
            _bloc_membre(
                fiche.get("personne2") or {},
                membres[1].affichage if len(membres) > 1 else "Conjoint",
            )
        )

    enfants = _lignes(fiche, "enfants")
    libelle_enfants = (
        ", ".join(
            " ".join(part for part in (
                str(enfant.get("prenom") or "").strip(),
                f"({_date_lisible(enfant.get('anneeNaissance'))})"
                if str(enfant.get("anneeNaissance") or "").strip()
                else "",
            ) if part)
            + (" - à charge" if enfant.get("aCharge") else "")
            for enfant in enfants
        )
        if enfants
        else ""
    )
    # Le code postal et sa ville tiennent par une insécable : la valeur est
    # ferrée à droite dans une colonne de 34 mm au plus, et « 12 rue des
    # Remparts, 69006 » puis « Lyon » seul à la ligne suivante est ce que le
    # bilan imprimait. Une adresse se coupe après la
    # virgule, jamais entre le code et la commune.
    adresse = ", ".join(
        part for part in (
            str(fiche.get("adresse") or "").strip(),
            "\u00a0".join(part for part in (
                str(fiche.get("codePostal") or "").strip(),
                str(fiche.get("ville") or "").strip(),
            ) if part),
        ) if part
    )
    famille = (
        f"{blocs.section('Situation familiale')}"
        + _paires([
            ("Situation matrimoniale", _saisi(formats.accorder_foyer(
                str(fiche.get("situationMatrimoniale") or ""),
                [
                    (fiche.get(cle) or {}).get("civilite")
                    for cle in ("personne1", "personne2")[:len(colonnes)]
                ],
            ))),
            ("Régime matrimonial", _regime_matrimonial(fiche)),
            ("Enfants", _saisi(libelle_enfants)),
            ("Personnes à charge", _personnes_a_charge(fiche)),
            ("Adresse du foyer", _saisi(adresse)),
        ])
    )

    tmi = bilan_fiscalite.tmi_retenue(fiche)
    fiscalite = (
        f"{blocs.section('Situation fiscale du foyer')}"
        + _paires([
            # La virgule décimale française : la fiche stocke « 2.5 », le
            # document imprimerait « 2.5 ». Les parts se recalculent comme à
            # l'écran (saisie depuis l'avis, sinon l'état civil) ; le
            # `nbParts` stocké peut être périmé (handicap du conjoint coché
            # après coup). Rien n'est réécrit.
            # Le libellé de l'écran, plus « Parts fiscales ».
            # Rien de saisi (ni situation, ni avis, ni enfant) : un
            # tiret, pas « 1 ».
            ("Nombre de parts", _saisi(
                _parts_imprimees(bilan_fiscalite.parts_retenues(fiche))
                # `nbParts` n'en est pas : l'écran l'écrit à chaque sauvegarde.
                if any(str(fiche.get(c) or "").strip() for c in ("situationMatrimoniale", "nbPartsSaisi"))
                or fiche.get("enfants")
                or bilan_fiscalite._declarants_handicapes(fiche)
                else ""
            )),
            # Les revenus du foyer à la place du revenu fiscal de référence,
            # ce que le champ de l'écran montre : le total des lignes de
            # « Revenus », sans saisie qui prime ni RFR stocké.
            # Négatif (un déficit), il s'imprime
            # tel quel, comme à l'écran ; seul zéro fait le tiret.
            ("Revenus du foyer", _revenus_du_foyer(donnees)),
            # La TMI saisie depuis l'avis, jamais calculée.
            # La fiche stocke la tranche AVEC son signe (« 41% », valeur du
            # sélecteur) : imprimée telle quelle suivie du signe, elle se
            # lirait « 41% % ».
            ("Tranche marginale d'imposition",
             f"{_texte(tmi)} %"
             if tmi else formats.TIRET),
            # Seul montant du bilan qui PEUT être négatif (une restitution) :
            # il échappe au tiret de `_montant`.
            ("Impôt sur le revenu",
             formats.euros(depuis_saisie(fiche.get("impotRevenu")))
             if est_renseigne(fiche.get("impotRevenu")) else formats.TIRET),
            # Case IFI décochée,
            # « rien ne s'affiche » ; plus de « Non redevable », une conclusion
            # que le client n'a pas donnée.
            *([("Impôt sur la fortune immobilière", _montant(fiche.get("ifiMontant")))]
              if fiche.get("ifi") else []),
            # La CEHR sous l'IFI, cochée
            # seulement ; décochée, le montant resté saisi est ignoré.
            *([("Contribution sur les hauts revenus", _montant(fiche.get("cehrMontant")))]
              if fiche.get("cehr") else []),
            # Le libellé de l'écran : le texte libre d'avant.
            *_si_renseigne([("Autres dispositifs", _saisi(fiche.get("dispositifsFiscaux")))]),
            *_leviers_fiscaux(fiche),
        ])
        # Les plafonds d'épargne retraite en tableau, s'il y en a.
        + _plafonds_retraite(donnees)
    )

    return Section(
        titre="État civil, famille et fiscalité",
        detail="",
        blocs=[
            Bloc(html=_tete("État civil, famille et fiscalité")),
            Bloc(html="<div class='deux-colonnes'>"
                      + "".join(f"<div>{colonne}</div>" for colonne in colonnes)
                      + "</div>"),
            # Famille et fiscalité côte à côte : deux tableaux de cinq
            # et six paires n'ont pas besoin de la largeur de la feuille, et
            # l'un sous l'autre ils laissaient neuf centimètres de blanc.
            Bloc(html=f"<div class='deux-colonnes'><div>{famille}</div>"
                      f"<div>{fiscalite}</div></div>",
                 coupure_preferee=True),
            # Le commentaire de l'étiquette, comme
            # ceux du patrimoine, des revenus et des charges.
            *_commentaire(fiche, "commentaireEtatCivil"),
        ],
    )


def _tete(titre: str) -> str:
    return f"<h1 class='titre-suite'>{_texte(titre)}</h1><div class='filet-or court'></div>"


# --- 2. Patrimoine --------------------------------------------------------


def _detail_des_biens(biens: list[dict[str, Any]], saisies: list[Any] = ()) -> list[list[str]]:
    """Le projet bien par bien, pour les seuls biens qui
    portent ce détail : une fiche d'avant n'imprime pas un tableau de tirets."""
    modes = {
        "pleine_propriete": "Pleine propriété", "communaute": "Communauté",
        "indivision": "Indivision", "nue_propriete": "Nue-propriété",
        "usufruit": "Usufruit", "sci": "Via une SCI",
    }
    # Le mode de location, puis le dispositif ; libellés jumeaux
    # de `DISPOSITIFS_LOCATIFS` (DetailBien.tsx).
    locations = {"fonciers": "Location nue", "bic": "Location meublée"}
    dispositifs = {
        "droit_commun": "droit commun", "robien": "Robien", "scellier": "Scellier", "pinel": "Pinel",
        "denormandie": "Denormandie", "malraux": "Malraux", "monuments_historiques": "Monuments historiques",
        "deficit_foncier": "Déficit foncier", "lmnp": "LMNP", "lmp": "LMP", "censi_bouvard": "Censi-Bouvard",
    }
    lignes = []
    for bien in biens:
        # Les charges déductibles au réel, seules charges d'un bien ;
        # au réel de droit aussi, comme les revenus.
        charges = bilan_revenus.charges_retenues_du_bien(bien, biens, saisies)
        mode = modes.get(str(bien.get("modeDetention") or ""), "")
        if bien.get("modeDetention") == "indivision" and bien.get("quotePart"):
            mode = f"{mode} ({bien['quotePart']} %)"
        detenteurs = ", ".join(
            f"{d.get('nom')} ({d.get('part')} %)" if d.get("part") else str(d.get("nom"))
            for d in bien.get("detenteurs") or []
            if isinstance(d, dict) and str(d.get("nom") or "").strip()
        )
        detention = " ; ".join(part for part in (mode, detenteurs) if part)
        location = locations.get(str(bien.get("regimeLocatif") or ""), "")
        dispositif = dispositifs.get(str(bien.get("dispositifLocatif") or ""), "")
        # L'ordre de la fiche (prix d'achat, date d'achat, détention) ; la valorisation
        # est au tableau « Immobilier » juste au-dessus.
        ligne = [
            _saisi(bien.get("adresse")),
            _montant(bien.get("prixAchat")),
            _jour_mois_annee(bien.get("dateAcquisition")) or _saisi(bien.get("dateAcquisition")),
            _saisi(detention),
            _saisi(f"{location} ({dispositif})" if location and dispositif else location),
            formats.euros(charges) if charges else formats.TIRET,
        ]
        if any(valeur != formats.TIRET for valeur in ligne):
            lignes.append([_saisi(bien.get("description") or bien.get("type")), *ligne])
    return lignes


def _section_patrimoine(donnees: Donnees) -> Section | None:
    """Immobilier, financier, professionnel. Une famille sans ligne ne
    s'imprime pas : un tableau à en-têtes seuls fait chercher au lecteur des
    lignes qui n'existent pas."""
    fiche = donnees.fiche
    identite = donnees.identite
    # MÊME RÉSOLUTION QUE LES REVENUS : ce qui appartient à l'un et à
    # l'autre, comme dans revenus, charges et crédit. `attribution` est la
    # forme SAISIE (`personne1`/`personne2`/`Commun`/`personne:<uuid>`) ; la même
    # fonction que `bilan_revenus` résout contre l'ordre du foyer, pour ne
    # pas tenir un second calcul qui pourrait diverger.
    membres_ids = [str(membre.personne_id) for membre in identite.membres]
    contenu: list[Bloc] = [Bloc(html=_tete("Patrimoine"))]

    # DU BRUT AU NET, en cascade : les trois familles montent,
    # la dette descend, la dernière barre est le net de la synthèse. Les
    # mêmes chiffres que l'anneau et les tableaux, lus comme une addition.
    patrimoine = donnees.patrimoine
    cascade = graphiques.cascade(
        [
            ("Immobilier", patrimoine.immobilier),
            # Le nom de l'écran.
            ("Patrimoine financier", patrimoine.financier),
            ("Titres de sociétés", patrimoine.professionnel),
            ("Dettes", -patrimoine.passif),
        ],
        "Patrimoine net",
        patrimoine.net,
    )
    if cascade:
        contenu.append(Bloc(html=blocs.section("Du patrimoine brut au patrimoine net") + cascade))

    biens = _lignes(fiche, "biensImmobiliers")
    if biens:
        # La règle du passif, et pas « tout crédit rattaché » : un crédit qui
        # ne connaît pas son capital restant dû ne finance pas le bien, la
        # case du bien reste comptée au net et doit s'imprimer ici (sinon un
        # montant compté au net manque à tout tableau).
        # Import local : `donnees_bilan` importe ce module.
        from app.services.rapports import donnees_bilan

        finances = donnees_bilan.biens_finances_par_le_bloc(fiche, donnees.credits)
        lignes = []
        for rang, bien in enumerate(biens):
            # La dette d'un bien financé est celle du bloc crédits, tenue à
            # jour ; la case du bien ne sert que pour les biens qu'aucun
            # crédit ne porte (cf. `donnees_bilan._passif`).
            dette = (
                "au tableau des crédits"
                if f"bien:{rang}" in finances
                else _montant(bien.get("creditRestant"))
            )
            loyers = bilan_revenus.loyer_annuel_du_bien(bien)
            lignes.append([
                _saisi(bien.get("description") or bien.get("type")),
                _saisi(bien.get("type")),
                _texte(_detenteur_du_bien(bien, membres_ids, identite, fiche)),
                _montant(bien.get("valeur")),
                dette,
                formats.euros(loyers) if loyers else formats.TIRET,
            ])
        contenu.append(
            Bloc(html=(
                # Les mots de l'écran, le
                # titre de sa carte, « Type », « Valorisation », « Restant dû »
                # (liste des crédits).
                blocs.section("Patrimoine immobilier", "valorisation, restant dû, loyers par an")
                + _tableau(
                    ["Bien", "Type", "Détenteur", "Valorisation", "Restant dû", "Loyers"],
                    lignes,
                    ["Total", "", "", formats.euros(donnees.patrimoine.immobilier), "", ""],
                )
            ), coupure_preferee=True)
        )
        detail = _detail_des_biens(biens, fiche.get("revenus") or [])
        if detail:
            contenu.append(Bloc(html=(
                blocs.section("Détail des biens", "achat, détention, location, charges par an")
                + _tableau(
                    ["Bien", "Adresse", "Prix d'achat", "Date d'achat", "Détention", "Location", "Charges"],
                    detail,
                )
            )))

    placements = _lignes(fiche, "placementsFinanciers")
    liquidites = sum(
        depuis_saisie(fiche.get(cle))
        for cle in ("liquidites", "liquiditesPersonne1", "liquiditesPersonne2")
    )
    def titulaire_de(placement: dict[str, Any]) -> str:
        return _texte(_libelle_detenteur(placement.get("attribution"), membres_ids, identite, fiche))

    def nom_de(placement: dict[str, Any]) -> str:
        return _saisi(placement.get("libelle") or placement.get("type"))

    def type_de(placement: dict[str, Any]) -> str:
        """La colonne « Type » : le type de la fenêtre,
        sa précision quand il vaut « Autre » (« Précisez » à l'écran), le
        libellé d'une ligne d'avant qui en porte un à la suite (« Assurance-vie :
        Contrat Exemple 2 »)."""
        type_ = str(placement.get("type") or "").strip()
        libelle = str(placement.get("libelle") or "").strip()
        if not type_ or type_ == "Autre" or not libelle or libelle == type_:
            return nom_de(placement)
        return _saisi(f"{type_} : {libelle}")

    # LES QUATRE BLOCS FINANCIERS, dans l'ordre de
    # l'écran. Un bloc sans ligne ne s'imprime pas ; leur somme reste le
    # patrimoine financier de la synthèse.
    disponibles = [p for p in placements if bilan_precaution.bloc_du_placement(p) == "disponibilites"]
    if disponibles or liquidites:
        # Plus de colonne « Versement par mois » (pas de versements
        # réguliers sur les livrets).
        # Un découvert s'imprime et se déduit, comme à l'écran.
        lignes = [
            [type_de(p), _saisi(p.get("etablissement")), titulaire_de(p),
             formats.euros(bilan_precaution.encours_du_placement(p))
             if bilan_precaution.encours_du_placement(p) < 0 else _montant(p.get("encours"))]
            for p in disponibles
        ]
        if liquidites:
            # Sommée sur jusqu'à trois cases : un titulaire unique la trahirait.
            # Commun, comme un actif commun.
            lignes.append([
                "Liquidités et comptes courants", formats.TIRET, COMMUN,
                formats.euros(liquidites),
            ])
        total = liquidites + sum(bilan_precaution.encours_du_placement(p) for p in disponibles)
        contenu.append(Bloc(html=(
            blocs.section("Disponibilités bancaires", "épargne de précaution")
            + _tableau(
                # « Type » comme la fenêtre de l'actif.
                ["Type", "Établissement", "Détenteur", "Montant"],
                lignes, ["Total", "", "", formats.euros(total)],
            )
        ), coupure_preferee=True))
    for bloc, titre in (("investie", "Supports financiers"), ("retraite", "Épargne retraite")):
        lignes_bloc = [p for p in placements if bilan_precaution.bloc_du_placement(p) == bloc]
        if not lignes_bloc:
            continue
        contenu.append(Bloc(html=(
            blocs.section(titre)
            + _tableau(
                ["Type", "Établissement", "Détenteur", "Ouverture", "Versement initial",
                 "Par mois", "Rendement", "Valorisation"],
                [
                    [type_de(p), _saisi(p.get("etablissement")), titulaire_de(p),
                     # JJ/MM/AAAA comme le reste du document.
                     _jour_mois_annee(p.get("dateOuverture")) or formats.TIRET,
                     _montant(p.get("totalVersements")), _montant(p.get("versementMensuel")),
                     _saisi(f"{p['rendement']} %") if p.get("rendement") else formats.TIRET,
                     _montant(p.get("encours"))]
                    for p in lignes_bloc
                ],
                ["Total", "", "", "", "", "", "",
                 formats.euros(sum(bilan_precaution.valeur_d_actif(p.get("encours")) for p in lignes_bloc))],
            )
        ), coupure_preferee=True))
    alternatifs = [p for p in placements if bilan_precaution.bloc_du_placement(p) == "alternatifs"]
    if alternatifs:
        contenu.append(Bloc(html=(
            blocs.section("Placements alternatifs")
            + _tableau(
                ["Désignation", "Type", "Détenteur", "Valorisation"],
                [
                    [_saisi(p.get("libelle")), _saisi(p.get("type")), titulaire_de(p),
                     _montant(p.get("encours"))]
                    for p in alternatifs
                ],
                ["Total", "", "",
                 formats.euros(sum(bilan_precaution.valeur_d_actif(p.get("encours")) for p in alternatifs))],
            )
        )))

    # LES TITRES DÉTENUS EN DIRECT : jamais la valorisation
    # d'une société portée par une holding, qui est dans celle de la holding.
    # Le schéma et le tableau du dirigeant, eux, couvrent toutes les sociétés :
    # une filiale de holding verse aussi une rémunération.
    societes = donnees.societes["lignes"]
    titres = [societe for societe in societes if _quote_part(societe) > 0]
    # LES AGA ET BSPCE : une ligne chacun, sous les
    # sociétés, dans le même total. La colonne Forme dit le type de titre.
    attribues = [
        titre for titre in _lignes(fiche, "titresAttribues")
        if depuis_saisie(titre.get("valeur")) > 0
    ]
    if titres or attribues:
        contenu.append(
            Bloc(html=(
                blocs.section("Titres de sociétés", "détenus en direct")
                + _tableau(
                    ["Société", "Forme", "Part détenue", "Valorisation",
                     "Quote-part"],
                    [
                        [
                            _saisi(societe["nom"]),
                            _saisi(societe["forme"]),
                            # La part EN DIRECT, lue en nombre : celle que la
                            # quote-part de la ligne pèse (sinon « 95 % % »,
                            # et 100 % pour une SCI détenue à 5 % en direct).
                            f"{_texte(societe['part_directe'])} %"
                            if societe["part_directe"] else formats.TIRET,
                            formats.euros(societe["valorisation"]),
                            formats.euros(_quote_part(societe)),
                        ]
                        for societe in titres
                    ] + [
                        [
                            _saisi(_societe_du_titre(titre, _lignes(fiche, "societes"))),
                            _saisi(titre.get("type")),
                            f"{formats.entier_groupe(int(depuis_saisie(titre.get('nombre'))))} titres"
                            if depuis_saisie(titre.get("nombre")) > 0 else formats.TIRET,
                            _montant(titre.get("valeur")),
                            _montant(titre.get("valeur")),
                        ]
                        for titre in attribues
                    ],
                    # LE TOTAL EST CELUI DE LA QUOTE-PART, pas des
                    # valorisations. Sinon le document afficherait
                    # 2 300 000 EUR ici et 1 705 000 EUR
                    # en page de synthèse : deux totaux du même patrimoine,
                    # à 595 000 EUR d'écart, dans un document qu'on signe.
                    # Ce que le foyer POSSÈDE, c'est sa part - et c'est ce
                    # que la synthèse compte depuis le premier jour.
                    ["Total", "", "", "",
                     formats.euros(donnees.patrimoine.professionnel)],
                )
                + "<div class='note'>Les valorisations professionnelles sont "
                  "déclaratives et ne constituent pas une évaluation "
                  "d'entreprise. La quote-part est la valorisation ramenée à "
                  "la part détenue en direct ; ce qui est détenu via une "
                  "holding compte dans la valorisation de celle-ci. C'est la "
                  "quote-part qui entre dans le patrimoine du foyer.</div>"
            ))
        )
    if societes:
        # LE SCHÉMA DE DÉTENTION ENTRE DANS LE DOCUMENT. Même lecture qu'à
        # l'écran, de haut en bas depuis la personne physique, et dès deux
        # sociétés comme à l'écran : une boîte sous une autre ne dessine
        # aucun groupe. Un bloc insécable : un schéma coupé entre deux
        # feuilles ne se lit plus.
        brutes = _lignes(fiche, "societes")
        if len(brutes) >= 2:
            # UNE RACINE PAR MEMBRE DU FOYER, selon l'attribution de chaque
            # société : la société du conjoint ne se dessine pas sous le
            # premier membre.
            contenu.append(
                Bloc(html=(
                    blocs.section("Schéma de détention", "qui détient quoi, de haut en bas")
                    + schema_detention.svg(brutes, detenteurs_de(donnees.identite))
                    + "<div class='note compacte'>Trait plein : détention et "
                      "pourcentage. Une société tenue par plusieurs associés "
                      "du foyer reçoit une flèche par lien ; une société "
                      "commune part du foyer.</div>"
                ))
            )
        # LE STATUT, PAS LE MANDAT : ce qui compte est le statut du
        # dirigeant. Une ligne dès qu'un statut, une rémunération ou des
        # dividendes sont dits : des dividendes sans mandat sont un revenu
        # du foyer, ils s'impriment.
        revenus = [
            societe for societe in societes
            if societe["statut_social"] or societe["remuneration"] or societe["dividendes"]
        ]
        if revenus:
            contenu.append(
                Bloc(html=(
                    blocs.section("Statut et rémunération du dirigeant",
                                  "ce que le dirigeant en retire")
                    + _tableau(
                        ["Société", "Statut social", "Type de revenu",
                         "Montant", "Dividendes"],
                        [
                            [
                                _saisi(societe["nom"]),
                                _saisi(_statut_court(societe["statut_social"])),
                                _saisi(_type_de_revenu(societe["statut_social"])),
                                formats.euros(societe["remuneration"])
                                if not bilan_revenus.sans_revenu_de_dirigeant(societe["statut_social"])
                                else formats.TIRET,
                                formats.euros(societe["dividendes"]),
                            ]
                            for societe in revenus
                        ],
                        [
                            "Total", "", "",
                            formats.euros(donnees.societes["remuneration_totale"]),
                            formats.euros(donnees.societes["dividendes_totaux"]),
                        ],
                    )
                ))
            )

    if len(contenu) == 1:
        return None
    contenu.extend(_commentaire(fiche, "commentairePatrimoine"))
    # Le commentaire unique du patrimoine
    # professionnel, comme celui de chaque étiquette. Ses quatre champs d'avant
    # (`lectureSituation`, `fluxIntersocietes`...) ne se sont jamais imprimés.
    # Nommé : il suit celui du patrimoine personnel, sans titre entre eux.
    pro = str(fiche.get("commentairePatrimoinePro") or "").strip()
    if pro:
        contenu.append(Bloc(html=f"<div class='note'>Patrimoine professionnel : {_texte(pro)}</div>"))
    return Section(titre="Patrimoine", detail="", blocs=contenu)


# --- 3. Revenus, charges et crédits ---------------------------------------

# Les charges RÉCURRENTES, libellés et ordre de la carte « Charges récurrentes »
# de l'écran (`CHARGES`, `FicheClient.tsx`). Chacune porte trois cases. Les
# taxes foncières restent dans les charges récurrentes, l'impôt va à la
# fiscalité.
_LIBELLES_CHARGES: dict[str, str] = {
    "loyerCharges": "Loyer",
    "salariesDomicile": "Employé à domicile",
    "prevoyanceCharges": "Prévoyance",
    "pensionsAlimentaires": "Pension alimentaire",
    "autresCharges": "Autre (ancienne saisie)",
    # Plus de dons d'avant, hors du total des charges
    # (`bilan_precaution.CHARGES_RECURRENTES`) ; Fiscalité les lit.
}


def _charges_du_foyer(donnees: Donnees) -> dict[str, float]:
    """Les trois lignes de l'écran : la charge d'emprunt du document
    (`_charge_emprunt_imprimee`) fait la ligne « Emprunts »."""
    return bilan_precaution.charges_du_foyer(donnees.fiche, _charge_emprunt_imprimee(donnees) or 0.0)


def _tableau_charges(donnees: Donnees) -> str:
    """La même structure
    que l'écran. D'abord la carte « Charges récurrentes », ligne par ligne,
    puis « Charges annuelles du foyer » en trois lignes (récurrentes, taxes
    foncières comprises ; emprunts : mensualités x 12 assurance comprise ;
    fiscalité) et leur total. Sans elle, le document n'imprimerait que
    l'impôt quand l'écran dit le total des charges.

    Le loyer de la résidence principale entre dans les récurrentes : il
    se saisit au patrimoine immobilier et remonte ici.
    """
    fiche = donnees.fiche
    precaution = donnees.precaution
    recurrentes: list[tuple[str, str]] = []
    loyer_rp = precaution["loyer_residence_principale_annuel"]
    if loyer_rp:
        recurrentes.append(("Loyer de la résidence principale", formats.euros(loyer_rp)))
    for cle, libelle in _LIBELLES_CHARGES.items():
        montant = _somme_des_trois_cases(fiche, cle)
        if montant:
            recurrentes.append((libelle, formats.euros(montant)))
        # La carte de l'écran porte les taxes foncières sous le loyer : la
        # ligne du foyer, reprise des biens tant qu'elle est vide. Elles
        # comptent aux charges récurrentes.
        if cle == "loyerCharges" and bilan_precaution.taxes_foncieres_annuelles(fiche):
            recurrentes.append(("Taxes foncières", formats.euros(bilan_precaution.taxes_foncieres_annuelles(fiche))))
    # Les lignes « Autre » ajoutées, chacune sous son libellé.
    # La somme des trois cases (Monsieur, Madame, Commun) de la ligne.
    for ligne in _lignes(fiche, "autresChargesLignes"):
        montant_ligne = bilan_precaution.montant_autre_charge(ligne)
        if montant_ligne:
            nom = str(ligne.get("libelle") or "").strip()
            recurrentes.append((f"Autre : {nom}" if nom else "Autre charge", formats.euros(montant_ligne)))
    # Plus de ligne « Charges déductibles des biens (réel) » : non comptées
    # dans le budget. Le loyer est brut ; ces frais sont surtout la taxe foncière et les intérêts, déjà
    # dans Taxes foncières et Emprunts.
    synthese = _charges_du_foyer(donnees)
    return (
        (blocs.section("Charges récurrentes") + blocs.paires(recurrentes, echapper=_texte)
         if recurrentes else "")
        + blocs.section("Charges annuelles du foyer")
        + blocs.paires([
            # Les libellés de l'écran, mot pour mot, sans précision entre
            # parenthèses.
            ("Charges récurrentes", formats.euros(synthese["recurrentes"]), ""),
            ("Emprunts", formats.euros(synthese["emprunts"]), ""),
            ("Fiscalité", formats.euros(synthese["fiscales"]), ""),
            ("Total", formats.euros(synthese["total"]), "total"),
        ], echapper=_texte)
    )


def _charge_emprunt_imprimee(donnees: Donnees) -> float | None:
    """La charge d'emprunt annuelle du document signé. Seules les saisies
    l'alimentent. Bloc crédits rempli : douze
    fois le total « Mensualités » du tableau des crédits (mensualités saisies, ou
    calculées des quatre données saisies ; prime comprise),
    nul sans aucune ; une mensualité proposée sur des données incomplètes n'y
    entre pas. Sinon les trois cases `chargesEmprunt` saisies
    (`bilan_precaution.charge_emprunt_annuelle`)."""
    if donnees.credits["lignes"]:
        par_mois = donnees.credits["mensualites_saisies_par_mois"]
        return par_mois * 12 if par_mois is not None else None
    return donnees.precaution["charge_emprunt_annuelle"]


def _section_flux(donnees: Donnees) -> Section | None:
    """Ce qui entre, ce qui sort, ce qui est dû. Les trois se lisent
    ensemble : c'est de leur écart que sort la capacité d'épargne."""
    fiche = donnees.fiche
    identite = donnees.identite
    contenu: list[Bloc] = [Bloc(html=_tete("Revenus, charges et crédits"))]

    lignes_revenus = donnees.revenus["lignes"]
    if lignes_revenus:
        # LES COLONNES DE L'ÉCRAN :
        # catégorie, détenteur, net annuel avant impôt et avant abattement,
        # régime (abattement par défaut, ou réel), et les frais réels dans
        # leur colonne, seulement si une ligne est aux frais réels. Plus de
        # brut ni de revenu après abattement : l'écran ne les montre plus.
        # Une ligne REMONTÉE d'une société n'a ni régime ni frais : elle se
        # corrige à sa source. Le loyer
        # d'un bien s'imprime à son brut, ses frais réels dans leur colonne
        # (l'écran les dit entre parenthèses dans le régime).
        saisies = {
            l.get("id"): l for l in (fiche.get("revenus") or []) if isinstance(l, dict)
        }

        def _frais_de(ligne: dict[str, Any]) -> float | None:
            # Les frais saisis, non bornés aux recettes (un déficit se lit), comme l'écran.
            if ligne["abattement"]["methode"] != "frais_reels" or ligne["origine"] == "patrimoine_pro":
                return None
            return ligne.get("frais_reels") or ligne["abattement"]["montant"]

        au_reel = any(_frais_de(ligne) is not None for ligne in lignes_revenus)
        lignes = []
        total_frais = 0.0
        total_net = 0.0
        for ligne in lignes_revenus:
            categorie = bilan_revenus.CATEGORIES.get(ligne["categorie"] or "", {})
            # Un libellé vide ou qui redit la
            # catégorie ne se répète pas (« Traitements et salaires |
            # Traitements et salaires ») ; la colonne garde son tiret.
            libelle = str(ligne["libelle"] or "").strip()
            if libelle.casefold() == str(categorie.get("libelle", "")).strip().casefold():
                libelle = ""
            # Une ligne DÉRIVÉE le dit : elle vient d'une société ou d'un
            # bien, et se corrige là-bas, pas ici.
            remontee = ligne["origine"] in ("patrimoine_pro", "bien_locatif")
            origine = " (reprise du patrimoine)" if remontee else ""
            # Un net ESTIMÉ (tiré du brut d'une fiche
            # d'avant par un taux de passage) ne s'imprime plus, même avec son
            # astérisque : un tiret ; le total ne compte que les nets imprimés.
            net = formats.TIRET if ligne["net_estime"] else formats.euros(ligne["net"])
            total_net += 0.0 if ligne["net_estime"] else ligne["net"]
            frais = _frais_de(ligne)
            total_frais += frais or 0.0
            # Le détenteur en premier, comme l'écran.
            lignes.append([
                _texte(_libelle_titulaire(ligne["titulaire"], identite, fiche)),
                (_texte(libelle) + _texte(origine)) if libelle else formats.TIRET,
                _texte(categorie.get("libelle", "")),
                net,
                _regime_du_loyer(ligne, fiche) if ligne["origine"] == "bien_locatif"
                else formats.TIRET if remontee else _regime_de_la_ligne(ligne, saisies),
                *([formats.euros(frais) if frais is not None else formats.TIRET] if au_reel else []),
            ])
        # SÉCABLE, et c'est le tableau qui coûtait une feuille au document :
        # 162 mm d'un seul tenant sur le dossier dense, devant une feuille qui
        # en laissait 112. En tranches, la première
        # remplit la feuille en cours et le reste continue sur la suivante ;
        # recollées, elles ne se distinguent pas d'un tableau d'une pièce.
        # Les colonnes sont fixées pour que deux tranches s'alignent : les
        # proportions sont celles que le tableau prenait de lui-même sur le
        # dossier dense (29,8 / 26,4 / 10,4 / 10,8 / 11,2 / 11,4 %).
        tranches = _tableau_secable(
            # « Net imposable », le terme de l'avis.
            ["Détenteur", "Libellé", "Catégorie", "Net imposable",
             "Régime", *(["Frais réels"] if au_reel else [])],
            (["12%", "24%", "20%", "18%", "13%", "13%"] if au_reel
             else ["14%", "27%", "23%", "20%", "16%"]),
            lignes,
            ["Total", "", "", formats.euros(total_net) if total_net else formats.TIRET, "",
             *([formats.euros(total_frais)] if au_reel else [])],
            # Le libellé, la catégorie et le régime sont du texte, et la
            # catégorie est la seule colonne qui s'enroule : ils se lisent à
            # gauche.
            gauche={1, 2, 4},
        )
        for rang, tranche in enumerate(tranches):
            premiere = rang == 0
            contenu.append(
                Bloc(
                    html=(
                        (blocs.section(
                            "Revenus annuels", "net imposable, régime"
                        ) if premiere else "")
                        + tranche
                    ),
                    # Sur la PREMIÈRE seulement : la coupure préférée dit à la
                    # section où commencer sur la feuille d'une autre, elle ne
                    # se répète pas à chaque tranche.
                    coupure_preferee=premiere,
                )
            )

    retraite_envisagee = _retraite_envisagee(donnees)
    if retraite_envisagee:
        contenu.append(Bloc(html=retraite_envisagee))

    charge_emprunt = _charge_emprunt_imprimee(donnees)
    # Les revenus et les charges ne se redisent pas dans les moyens (ils
    # sont en synthèse et à gauche) ; le libellé de l'écran.
    bloc_moyens = (
        blocs.section("Moyens d'investissement", "définis avec le client") + _moyens_imprimes(donnees)
    )
    # Une mensualité proposée sur des données incomplètes n'ouvre pas
    # le bloc à elle seule (il imprimait « 0 € » et un tiret) ; une mensualité
    # saisie, ou calculée des quatre données saisies, oui.
    if bilan_precaution.charges_renseignees(fiche, avec_credits=False) or (
        donnees.credits["lignes"] and charge_emprunt is not None
    ):
        contenu.append(
            Bloc(html=(
                "<div class='deux-colonnes'><div>"
                + _tableau_charges(donnees)
                + "</div><div>"
                + bloc_moyens
                # Les grandeurs côte à côte, sur le total des charges
                # annuelles du foyer.
                + "<div class='sous-bloc'>"
                + graphiques.barres_horizontales([
                    # Sans net saisi, un tiret comme la tuile, pas une barre
                    # à « 0 € ».
                    ("Revenus nets",
                     donnees.revenus["net_recurrent"]
                     if any(not l["net_estime"] for l in donnees.revenus["lignes"]) else None,
                     charte.VERT),
                    # « du foyer » est dans le titre de la section : le libellé
                    # entier passait sous la barre.
                    ("Charges annuelles", _charges_du_foyer(donnees)["total"], charte.OR),
                ], largeur=260)
                + "</div>"
                + "</div></div>"
            ))
        )
    elif (
        _capacite_mensuelle(donnees) != formats.TIRET
        or _montant(moyens_investissement.enveloppe_confiee(donnees.fiche)) != formats.TIRET
    ):
        # Les charges sont facultatives ; les moyens
        # d'investissement saisis s'impriment sans elles, seuls.
        contenu.append(Bloc(html=bloc_moyens))

    lignes_credits = donnees.credits["lignes"]
    if lignes_credits:
        # Le tableau garde ce que le CGP
        # a saisi, sous le libellé généré (`bilan_credits.libelle_du_credit`) :
        # prêteur, capital emprunté, taux, fin, capital dû, mensualité. Plus de
        # colonne Type (le libellé la dit). La jauge d'endettement et « Ce qui
        # se libère » quittent le document signé : ce sont des calculs de
        # sensibilisation, indicatifs à l'écran seulement. Capital, taux, fin
        # et mensualité se lisent sur les SAISIES (`bilan_credits.
        # saisies_du_credit`) : ce que l'outil en déduit s'imprime en tiret.
        # La répartition (le
        # titulaire, nommé comme le détenteur des placements), la date de
        # début et la durée saisies dans la fenêtre s'impriment aussi. Une
        # personne seule n'a qu'un titulaire possible : pas de colonne.
        avec_titulaire = len(_titulaires(donnees)) > 1
        # Le rang `bien:<i>` est celui de la liste stockée, telle quelle.
        biens_des_credits = fiche.get("biensImmobiliers") or []
        membres_ids = [str(membre.personne_id) for membre in donnees.identite.membres]

        def detenteur_du_credit(credit: dict[str, Any]) -> str:
            # Un crédit immobilier rattaché à un bien porte
            # le détenteur du bien, comme l'écran (BlocCredits : `detenteurEnfant`,
            # puis la position du bien) : le prénom d'un enfant, la personne ou le
            # Commun de l'attribution effective (SCI choisie comprise) ; sinon, et
            # sans bien, le titulaire stocké.
            rang = re.match(r"bien:(\d+)$", str(credit.get("bien_id") or ""))
            if (
                rang and credit.get("type") in bilan_credits.TYPES_IMMOBILIERS
                and int(rang.group(1)) < len(biens_des_credits)
                and isinstance(biens_des_credits[int(rang.group(1))], dict)
            ):
                attribution = bilan_revenus.attribution_effective_du_bien(
                    biens_des_credits[int(rang.group(1))], fiche
                )
                if isinstance(attribution, str) and attribution.startswith(PREFIXE_ENFANT):
                    return _libelle_detenteur(attribution, membres_ids, donnees.identite, fiche)
                if attribution == COMMUN:
                    return COMMUN
                position = bilan_revenus.titulaire_depuis_attribution(attribution, membres_ids)
                if position in ("personne1", "personne2"):
                    return _libelle_titulaire(position, donnees.identite, fiche)
            # « indivision », titulaire d'avant, se nomme comme la fenêtre.
            if credit["titulaire"] == "indivision":
                return "Indivision"
            return _libelle_titulaire(credit["titulaire"], donnees.identite, fiche)

        # Les saisies brutes, au même rang que les lignes (`bilan_credits.synthese`
        # les détaille dans cet ordre) : un identifiant absent ou doublé ne les
        # mélange pas.
        saisis = bilan_credits.credits_du_bilan(fiche)

        def mensualite_a_venir(credit: dict[str, Any], rang_credit: int) -> str:
            # Un crédit à venir dit « à venir » et sa
            # mensualité future, comme la sous-ligne de l'écran (BlocCredits :
            # « à venir : 483 €/mois à partir du 01/03/2027 ») ; sa date est
            # déjà dans la colonne Début. Mêmes saisies que la colonne.
            brut = saisis[rang_credit] if rang_credit < len(saisis) else None
            future = bilan_credits.saisies_du_credit(
                brut, aujourdhui_paris(), termine=False,
                calculee=(
                    credit["mensualite_avec_assurance_equivalente"]
                    if credit["reconstituable"] and not credit["mensualite_forcee"] else None
                ),
            )["mensualite_par_mois"] if brut is not None else None
            return f"à venir : {formats.euros(future)}/mois" if future else "à venir"

        lignes = []
        for rang_credit, credit in enumerate(lignes_credits):
            saisi = credit["saisi"]
            par_mois = saisi["mensualite_par_mois"]
            lignes.append([
                _saisi(credit.get("libelle")),
                _saisi(credit.get("preteur")),
                *([_texte(detenteur_du_credit(credit))] if avec_titulaire else []),
                formats.euros(saisi["capital_initial"])
                if saisi["capital_initial"] else formats.TIRET,
                _mois_et_annee(saisi["date_debut"]),
                f"{saisi['duree_mois']} mois" if saisi["duree_mois"] else formats.TIRET,
                # Un taux à 0 saisi (PTZ) est une réponse.
                formats.pourcent(saisi["taux_nominal_pct"], 2)
                if saisi["taux_nominal_pct"] is not None else formats.TIRET,
                _mois_et_annee(saisi["date_fin"]),
                # Un crédit à venir ne doit rien encore,
                # un tiret comme à l'écran (pas « 0 € »).
                formats.TIRET if credit["a_venir"] else formats.euros(credit["capital_restant_du"]),
                # L'ÉCHÉANCE RAMENÉE AU MOIS, assurance comprise comme à
                # l'écran : la seule colonne comparable d'un crédit à l'autre,
                # et la seule qui totalise (un trimestriel lu comme une
                # mensualité ferait afficher 92,6 % d'endettement). Un crédit
                # terminé ne prélève plus rien : tiret,
                # et la colonne retombe sur son total, qui l'exclut déjà.
                mensualite_a_venir(credit, rang_credit) if credit["a_venir"]
                else formats.euros(par_mois) if par_mois is not None else formats.TIRET,
            ])
        par_mois_total = donnees.credits["mensualites_saisies_par_mois"]
        contenu.append(
            Bloc(html=(
                blocs.section("Crédits en cours")
                + _tableau(
                    # « Détenteur » comme la fenêtre du crédit, « Restant dû »
                    # comme la liste des crédits à l'écran, « Mensualités »
                    # comme l'en-tête de l'écran (ex-« Par mois »).
                    ["Objet", "Prêteur", *(["Détenteur"] if avec_titulaire else []),
                     "Capital emprunté", "Début", "Durée", "Taux", "Fin",
                     "Restant dû", "Mensualités"],
                    lignes,
                    ["Total", "", *([""] if avec_titulaire else []), "", "", "", "", "",
                     formats.euros(donnees.credits["passif_total"]),
                     formats.euros(par_mois_total) if par_mois_total is not None
                     else formats.TIRET],
                    classe="donnees credits",
                )
            ), coupure_preferee=True)
        )

    if len(contenu) == 1:
        return None
    contenu.extend(_commentaire(fiche, "commentaireRevenus"))
    contenu.extend(_commentaire(fiche, "commentaireCharges"))
    return Section(titre="Revenus, charges et crédits", detail="", blocs=contenu)


def _retraite_envisagee(donnees: Donnees) -> str:
    """L'âge de départ envisagé et la pension de retraite estimée (Info
    Retraite, par mois), une ligne par personne,
    comme sous les répartitions de l'étiquette Revenus. Ils s'imprimaient
    dans l'état civil. Chaque bloc est celui de SA fiche en foyer
    (`donnees_bilan._etat_civil_des_membres`). Rien de saisi : rien
    d'imprimé ; une personne sans rien, à côté d'une autre renseignée, porte
    le tiret."""
    lignes = []
    for cle, nom in _titulaires(donnees):
        personne = donnees.fiche.get(cle) or {}
        age = str(personne.get("ageDepartRetraite") or "").strip()
        # Stockée en €/an, dite en €/mois comme à l'écran.
        pension = _montant(personne.get("pensionRetraiteEstimee"))
        if pension != formats.TIRET:
            pension = formats.euros(depuis_saisie(personne.get("pensionRetraiteEstimee")) / 12)
        parts = [
            *([f"départ à {_texte(age)} ans"] if age else []),
            *([f"pension estimée {pension} par mois"] if pension != formats.TIRET else []),
        ]
        # L'intitulé s'échappe dans `_paires`, la valeur est déjà échappée.
        lignes.append((nom, " · ".join(parts)))
    if not any(valeur for _, valeur in lignes):
        return ""
    return blocs.section("Retraite envisagée", "selon Info Retraite") + _paires(
        [(nom, valeur or formats.TIRET) for nom, valeur in lignes]
    )


def _regime_du_loyer(ligne: dict[str, Any], fiche: dict[str, Any]) -> str:
    """Le régime d'un loyer remonté, nommé comme l'écran (`libelleRegimeDuLoyer`,
    `BlocRevenus`) : « Micro-foncier (30 %) », « Micro-BIC (50 %) » ou
    « Réel » ; l'écran dit les frais réels entre parenthèses, l'imprimé dans
    leur colonne. Sans lui, l'imprimé dirait « - », et le loyer brut d'un
    micro se lirait sans son abattement. Quand le régime n'est choisi nulle part sur le bien : celui que le calcul retient
    (de droit), « Régime à choisir · réel retenu », comme l'écran ; sans régime
    retenu, le tiret."""
    rang = re.match(r"bien:(\d+):", str(ligne.get("source") or ""))
    biens = fiche.get("biensImmobiliers") or []
    bien = biens[int(rang.group(1))] if rang and int(rang.group(1)) < len(biens) else None
    taux = ligne["abattement"].get("taux_pct")
    pourcent = f" ({formats.nombre_lisible(Decimal(str(taux)))}\u00a0%)" if taux else ""
    noms = {"micro_foncier": "Micro-foncier", "micro_bic": "Micro-BIC", "reel": "Réel"}
    regime = str(ligne.get("regime") or "")
    nom = noms.get(regime)
    abattu = pourcent if regime in ("micro_foncier", "micro_bic") else ""
    if not isinstance(bien, dict) or not bien.get("regimeFiscalLoyers"):
        if nom is None:
            return formats.TIRET
        return f"Régime à choisir · {nom[0].lower()}{nom[1:]} retenu{abattu}"
    return f"{nom}{abattu}" if nom else "Réel"


# Jumeau de `MICRO_NOMMES` (`frontend/src/lib/revenus-saisie.ts`).
_MICRO_NOMMES = {"micro_foncier": "Micro-foncier", "micro_bic": "Micro-BIC"}


def _regime_de_la_ligne(ligne: dict[str, Any], saisies: dict[Any, dict[str, Any]]) -> str:
    """Le régime tel que l'écran le nomme (`libelleRegime`) : « Frais
    réels » quand ils sont choisis, « Aucun » quand l'abattement est écarté,
    « Micro-foncier (N %) » ou « Micro-BIC (N %) » au micro,
    « Abattement N % » sinon (« Abattement » sans barème), clé absente comprise. Le mode se lit sur
    la ligne saisie (`abattement`), jamais sur la méthode appliquée du détail
    chiffré : elle vaut « aucun » pour toute catégorie sans barème, et
    l'écran y dit « Abattement »."""
    mode = (saisies.get(ligne["id"]) or {}).get("abattement") or "auto"
    if mode == "frais_reels":
        return "Frais réels"
    if mode == "aucun":
        return "Aucun"
    # Le taux du barème, comme la liste de l'écran
    # (`libelleRegime`) ; au réel, la ligne n'en a pas.
    taux = ligne["abattement"].get("taux_pct") if ligne["abattement"]["methode"] != "frais_reels" else None
    # Un micro foncier ou BIC se nomme comme la ligne
    # d'un loyer (`_regime_du_loyer`), « Micro-foncier (30 %) ».
    micro = _MICRO_NOMMES.get(str(ligne.get("regime") or "")) if ligne["abattement"]["methode"] == "micro" else None
    if micro and taux:
        return f"{micro} ({formats.nombre_lisible(Decimal(str(taux)))}\u00a0%)"
    # Insécable avant « % » : le nombre ne se détache pas de son signe (charte).
    return f"Abattement {formats.nombre_lisible(Decimal(str(taux)))}\u00a0%" if taux else "Abattement"


def _somme_des_trois_cases(fiche: dict[str, Any], champ: str) -> float:
    return sum(depuis_saisie(fiche.get(cle)) for cle in bilan_foyer.cases_du_montant(champ))


def _moyens_imprimes(donnees: Donnees) -> str:
    """Les moyens d'investissement, comme l'écran.

    L'enveloppe confiée, saisie par le CGP ; vide, un tiret. Son Total
    foyer, saisi à la main sinon Monsieur + Madame
    (`moyens_investissement`). Le libellé de l'écran, « Enveloppe confiée »
    (plutôt que « Montant confié pour la préconisation ») ; dès qu'une case de personne est saisie dans un couple,
    le tableau de l'écran, Monsieur · Madame · Total foyer (sans case de
    personne, les deux totaux seuls : une fiche d'avant n'imprime pas deux
    colonnes de tirets) ; dessous, « soit X % du patrimoine financier ·
    indicatif », la part de l'écran (`part_du_patrimoine_financier`)."""
    fiche = donnees.fiche
    enveloppe = moyens_investissement.enveloppe_confiee(fiche)
    part = moyens_investissement.part_du_patrimoine_financier(enveloppe, donnees.patrimoine.financier)
    note = (
        "<div class='note compacte'>Enveloppe confiée : soit "
        + ("moins de 1 %" if part == 0 else formats.pourcent(part, 0))
        + " du patrimoine financier · indicatif</div>"
        if part is not None else ""
    )
    titulaires = _titulaires(donnees)
    cles = {
        "capacite": ("effortEpargneMensuelPersonne1", "effortEpargneMensuelPersonne2"),
        "enveloppe": moyens_investissement.CLES_ENVELOPPE,
    }
    saisies = {
        moyen: [moyens_investissement.par_personne(fiche, cle) for cle in paire]
        for moyen, paire in cles.items()
    }
    if len(titulaires) < 2 or all(v is None for valeurs in saisies.values() for v in valeurs):
        return _paires([
            ("Capacité d'épargne mensuelle", _capacite_mensuelle(donnees)),
            ("Enveloppe confiée", _montant(enveloppe)),
        ]) + note

    def case(valeur: float | None, enveloppe: bool) -> str:
        if valeur is None:
            return formats.TIRET
        # Une enveloppe ne se confie pas en négatif (`sansSigne` à l'écran).
        return _montant(valeur) if enveloppe else formats.euros(valeur)

    membres = donnees.identite.membres
    prenoms = [
        prenom_affiche(membres[rang].prenom) if rang < len(membres)
        else prenom_affiche(str((fiche.get(bloc) or {}).get("prenom") or ""))
        for rang, (bloc, _nom) in enumerate(titulaires[:2])
    ]
    noms = [prenom or nom for prenom, (_bloc, nom) in zip(prenoms, titulaires)]
    return _tableau(
        ["", *noms, "Total foyer"],
        [
            ["Capacité d'épargne mensuelle", *(case(v, False) for v in saisies["capacite"]),
             _capacite_mensuelle(donnees)],
            ["Enveloppe confiée", *(case(v, True) for v in saisies["enveloppe"]), _montant(enveloppe)],
        ],
        classe="donnees compacte",
    ) + note


def _capacite_mensuelle(donnees: Donnees) -> str:
    """La capacité d'épargne définie avec le client, par mois : la même aux
    chiffres clés, aux moyens d'investissement et à la retraite."""
    if donnees.capacite_epargne is None:
        return formats.TIRET
    return formats.euros(donnees.capacite_epargne / 12)


# --- 4. Retraite, précaution, objectifs et profil -------------------------


def _blocs_profil_investisseur(donnees: Donnees) -> list[str]:
    """Le profil investisseur tel que la fiche le porte : horizon, tolérance
    au risque, connaissance des marchés, perte maximale acceptée."""
    fiche = donnees.fiche
    # L'horizon unique ne s'imprime plus quand le tableau des objectifs porte
    # un horizon par ligne : il ne reste imprimé que pour une fiche d'avant.
    horizon_par_objectif = any(objectif.horizon for objectif in donnees.objectifs)
    profil = [
        *([] if horizon_par_objectif else
          [("Horizon de placement", _saisi(fiche.get("horizonPlacement")))]),
        ("Tolérance au risque exprimée", _saisi(fiche.get("q1Risque"))),
        ("Connaissance des marchés", _saisi(fiche.get("q1Connaissances"))),
        ("Perte maximale acceptée", _saisi(fiche.get("q1PerteMax"))),
    ]
    return [blocs.section("Connaissance et expérience", "profil investisseur") + _paires(profil)]


#: La valeur du sélecteur de statut professionnel (`statutProOptions`,
#: `FicheClient.tsx`) qui dit qu'un membre touche déjà sa pension.
STATUT_RETRAITE = "Retraité(e)"


def _titulaires(donnees: Donnees) -> list[tuple[str, str]]:
    """Les titulaires du bilan, (bloc de la fiche, nom affiché), selon la
    règle de l'état civil (`_section_etat_civil`) : `personne1` est le premier
    membre ; `personne2` le second, ou hors foyer le conjoint que porte son
    bloc (« marié, conjoint pas au CRM », `donnees_bilan`)."""
    fiche = donnees.fiche
    membres = donnees.identite.membres
    titulaires = [("personne1", membres[0].affichage if membres else "Client")]
    bloc2 = fiche.get("personne2") or {}
    if len(membres) > 1:
        titulaires.append(("personne2", membres[1].affichage))
    elif bloc2.get("nom"):
        nom = " ".join(
            part for part in (
                prenom_affiche(str(bloc2.get("prenom") or "")),
                nom_famille(str(bloc2.get("nom") or "")),
            ) if part
        )
        titulaires.append(("personne2", nom))
    return titulaires


def _membres_retraites(donnees: Donnees) -> list[str]:
    """Les titulaires déjà retraités, nommés."""
    return [
        nom
        for bloc, nom in _titulaires(donnees)
        if (donnees.fiche.get(bloc) or {}).get("statutPro") == STATUT_RETRAITE
    ]


def _precaution_saisie(precaution: dict[str, Any]) -> bool:
    """Le bilan signé n'imprime que des saisies. L'épargne de précaution
    souhaitée saisie (même « 0 »), ou la cible d'une fiche d'avant (`precautionCibleMode` manuelle) ;
    jamais la proposée (6 mois de revenus), une aide de l'écran."""
    return precaution["cible_mode"] in ("souhaitee", "manuelle")


def _precaution_souhaitee(precaution: dict[str, Any]) -> str:
    """Le montant saisi, ou le tiret. Une saisie
    négative (faute de frappe, donnée d'avant) s'imprime en tiret, comme à
    l'écran (`FicheClient.tsx`, Objectifs : « vide ou négative : - »)."""
    if not _precaution_saisie(precaution) or (precaution["cible"] or 0) < 0:
        return formats.TIRET
    return formats.euros(precaution["cible"])


def _annees_avant_depart_saisies(donnees: Donnees) -> list[tuple[str, int | None]]:
    """Les années avant le départ de chaque titulaire encore en activité, nommé,
    sur les seules saisies : son âge et son âge de départ SAISI (pas
    l'âge par défaut du réglage), sinon `None`. Un retraité n'y entre pas : son
    « 0 » masquerait le départ de l'autre. Une valeur par personne : le
    minimum du couple s'imprimerait « 22 » sans dire de qui."""
    par_titulaire = donnees.retraite["par_titulaire"]
    lignes: list[tuple[str, int | None]] = []
    for bloc, nom in _titulaires(donnees):
        if (donnees.fiche.get(bloc) or {}).get("statutPro") == STATUT_RETRAITE:
            continue
        titulaire = par_titulaire.get(bloc) or {}
        saisi = titulaire.get("annees_avant_depart") is not None and est_renseigne(
            (titulaire.get("droits") or {}).get("age_depart_souhaite")
        )
        lignes.append((nom, titulaire["annees_avant_depart"] if saisi else None))
    return lignes


def _lignes_annees_avant_depart(donnees: Donnees) -> list[tuple[str, str]]:
    """« Années avant le départ (Romy MARTIN) 24 », une ligne par titulaire actif
    d'un couple, le tiret quand rien n'est saisi ; une personne seule n'est pas
    nommée."""
    lignes = [
        (nom, str(valeur) if valeur is not None else formats.TIRET)
        for nom, valeur in _annees_avant_depart_saisies(donnees)
    ]
    if len(_titulaires(donnees)) < 2:
        return [("Années avant le départ", lignes[0][1] if lignes else formats.TIRET)]
    return [(f"Années avant le départ ({nom})", valeur) for nom, valeur in lignes]


def _section_projet(donnees: Donnees) -> Section | None:
    """Ce que le bilan prépare : la retraite, le matelas, les objectifs et
    ce que le client sait des marchés. La dernière section avant la
    signature, et la seule qui parle d'avenir."""
    fiche = donnees.fiche
    retraite = donnees.retraite
    precaution = donnees.precaution
    contenu: list[Bloc] = [Bloc(html=_tete("Retraite, objectifs et profil"))]

    colonnes = []
    # UNE PROJECTION N'EST JAMAIS REPRISE DANS
    # UN DOCUMENT SIGNÉ. Le revenu cible (un taux de remplacement appliqué au
    # revenu), l'écart à combler, le capital projeté au départ et l'effort
    # d'épargne qui en sort (`bilan_retraite.synthese`) ne s'impriment plus,
    # ni leurs hypothèses ni la « Capacité d'épargne actuelle » qui leur
    # faisait face (elle est en synthèse). Restent les saisies : encours et
    # versements, et l'âge (les années avant le départ) ; les pensions sont
    # sous les revenus (`_retraite_envisagee`).
    # RIEN DE SAISI N'EST PAS ZÉRO : sans aucun produit retraite, le bilan
    # imprimerait « Épargne retraite constituée 0 € ». Un produit à zéro
    # reste un zéro.
    # L'épargne retraite est celle du Patrimoine
    # personnel (`bilan_retraite.epargne_retraite`), comme à l'écran ; un PER
    # saisi sans versement programmé n'imprime pas « 0 € » de versements.
    produits_saisis = any(
        titulaire["produits"] for titulaire in retraite["par_titulaire"].values()
    )
    versements_saisis = produits_saisis and retraite["versements_renseignes"]
    # UN RETRAITÉ NE PRÉPARE PLUS SA RETRAITE : le bilan d'un retraité ne
    # projette pas de départ.
    # Foyer entièrement retraité : ses pensions. Un seul des deux : le départ
    # vaut pour l'autre, et le document nomme celui qui touche déjà sa pension.
    retraites = _membres_retraites(donnees)
    annees_avant_depart = any(
        valeur is not None for _, valeur in _annees_avant_depart_saisies(donnees)
    )
    # LA PENSION NE S'IMPRIME QU'UNE FOIS : par personne, sous les revenus
    # (« Retraite envisagée ») ; plus de
    # « Pensions perçues » ni de « Pensions estimées » ici.
    if retraites and len(retraites) == len(_titulaires(donnees)):
        if produits_saisis:
            colonnes.append(
                blocs.section("Retraite")
                + _paires([
                    ("Épargne retraite constituée",
                     _si_saisi(produits_saisis, retraite["encours_retraite"])),
                ])
            )
    elif retraite["encours_retraite"] or annees_avant_depart:
        colonnes.append(
            blocs.section("Retraite")
            + _paires([
                *([("Déjà retraité(e)", ", ".join(retraites))] if retraites else []),
                *_lignes_annees_avant_depart(donnees),
                ("Épargne retraite constituée",
                 _si_saisi(produits_saisis, retraite["encours_retraite"])),
                ("Versements mensuels en cours",
                 _si_saisi(versements_saisis, retraite["versement_mensuel_actuel"])),
            ])
        )
    # LA RÈGLE DE L'ÉCRAN : l'épargne de précaution
    # souhaitée saisie, sinon proposée à `mois_de_revenus` mois de revenus. Le
    # document ne doit pas imprimer « Cible … (3 mois de charges) » et
    # « Insuffisante » quand l'écran montre un excédent.
    # Plus de montant à réorienter calculé ; l'enveloppe que le client confie est
    # saisie et s'imprime dans les moyens d'investissement. Le patrimoine
    # financier, qui n'y servait que de base, part avec lui : la
    # synthèse imprime le même chiffre (« Patrimoine financier »), celui du
    # total de l'anneau des Objectifs à l'écran (une seule définition : hors
    # immobilier et titres de sociétés, placements alternatifs compris).
    # L'excédent
    # sur les seules disponibilités ne s'imprime pas non plus.
    # Seule l'épargne de précaution souhaitée s'imprime, sans soustraction :
    # le CGP sait faire la différence lui-même. L'écran n'oppose plus la précaution aux disponibilités : plus de statut
    # (« Épargne de précaution excédentaire ») ni de jauge disponibilités
    # contre souhaitée ici non plus. Les deux montants restent, tels quels.
    disponibilites_dites = bool(precaution["supports"])
    colonnes.append(
        blocs.section("Épargne de précaution")
        + _paires([
            # Rien de déclaré s'imprime en tiret, jamais en « 0 € » : le
            # service compte zéro, le document ne
            # le signe pas.
            ("Épargne de précaution souhaitée", _precaution_souhaitee(precaution)),
            ("Disponibilités bancaires",
             formats.euros(precaution["liquidites_totales"])
             if disponibilites_dites else formats.TIRET),
        ])
    )
    contenu.append(
        Bloc(
            html="<div class='deux-colonnes'>"
                 + "".join(f"<div>{colonne}</div>" for colonne in colonnes)
                 + "</div>",
            coupure_preferee=True,
        )
    )
    # LE PROFIL INVESTISSEUR N'EXISTE QU'APRÈS LE R1 (process de vente du
    # cabinet) : au R0, la section dit qu'il reste à établir plutôt que
    # d'imprimer des cases vides ou de disparaître sans rien dire. Il vient
    # SOUS la précaution (le bloc exigences et profil passe en dessous pour
    # condenser), en pleine largeur et
    # en blocs séparés : voir `_blocs_profil_investisseur`.
    for partie in _blocs_profil_investisseur(donnees):
        contenu.append(Bloc(html=partie))

    if donnees.objectifs:
        precisions = str(fiche.get("objectifsPrecisions") or "").strip()
        contenu.append(
            Bloc(html=(
                blocs.section("Vos objectifs", "par ordre de priorité")
                # UN TABLEAU : l'horizon se lit PAR objectif.
                # Plus de colonne « Montant envisagé », l'écran ne le saisit
                # plus ; un montant d'avant reste stocké.
                + _tableau(
                    ["Objectif", "Horizon de placement"],
                    [
                        [_texte(objectif.libelle_complet), _saisi(objectif.horizon)]
                        for objectif in donnees.objectifs
                    ],
                )
                + (f"<div class='note'>{_texte(precisions)}</div>" if precisions else "")
            ), coupure_preferee=True)
        )

    return Section(titre="Retraite, objectifs et profil", detail="", blocs=contenu)
