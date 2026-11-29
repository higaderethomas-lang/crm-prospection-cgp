"""Le bilan patrimonial commun à un foyer.

Quand une personne forme un foyer, sa fiche devient commune aux membres,
avec la possibilité de séparer le patrimoine, les revenus et la fiscalité.

CE QUI DEVIENT COMMUN, ET RIEN D'AUTRE : patrimoine, revenus, charges,
fiscalité, objectifs. L'état civil, le questionnaire investisseur et la
conformité restent PAR PERSONNE, le profil de risque étant individuel par
obligation réglementaire, et les contrats aussi.

D'où le mécanisme : **ni fusion de lignes ni copie de données**, mais une
lecture composée. `fiche_patrimoniale` garde une ligne par personne
(`personne_id` en clé primaire, inchangé) ; la fiche servie à un membre est
faite de SES clés personnelles et des clés communes du membre de référence.
L'écriture repart dans les deux lignes par le même partage.

Trois propriétés tombent de ce choix :

- **rien n'est perdu ni écrasé** : les clés communes de la ligne d'un
  membre qui n'est pas la référence ne sont plus jamais réécrites, elles
  restent lisibles telles quelles (`?propre=true`) ;
- **la résolution est symétrique** : elle ne dépend que du foyer, pas de la
  fiche par laquelle on entre ;
- **le détachement laisse un état cohérent** sans aucune reprise : chacun
  retrouve sa propre ligne, celle qu'il n'a jamais cessé de porter.

QUI FAIT RÉFÉRENCE. `foyer.bilan_personne_id` ne stocke QUE le choix
explicite du conseiller, celui qu'on ne peut pas déduire : deux membres
avec chacun un bilan rempli. Tout le reste se déduit ici, ce qui évite
d'écrire en base à l'association et fait que les foyers formés avant le
bilan commun se comportent correctement sans reprise de données.
"""

import copy
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, NamedTuple

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Foyer, Personne
from app.models.organisation import Utilisateur
from app.services.personnes import restreindre_au_perimetre

# --- Le partage des clés ----------------------------------------------------
#
# Couplé au type TS `FicheData` (`frontend/src/pages/FicheClient.tsx`), comme
# tout le reste du bilan : le JSONB est à forme fermée spécifiée par le front
# Une clé AJOUTÉE au front et absente d'ici reste personnelle par
# défaut, ce qui est le comportement d'avant le foyer commun : le défaut ne
# perd rien, il ne partage simplement pas.

# --- Les montants qui se saisissent en TROIS cases ---------------------------
#
# Sur un foyer, un montant scalaire ne se
# saisit pas en une case avec une pastille d'attribution, mais en trois, une
# par membre plus une commune. **La case commune garde le nom historique**,
# deux clés s'ajoutent : `<champ>Personne1` et `<champ>Personne2`.
#
# Elles sont COMMUNES comme le scalaire dont elles viennent : une clé oubliée
# ici resterait personnelle et couperait en deux le bilan d'un foyer, la case
# commune venant de la référence et les deux autres de la ligne du membre.

#
# `valorisationSociete` en est SORTIE : le patrimoine
# professionnel est devenu une LISTE de sociétés, chacune avec sa
# valorisation et son attribution. Ses trois clés restent communes,
# posées à la main plus bas : une fiche d'avant les porte encore, et les
# rendre personnelles ferait lire la valorisation d'un foyer sur la mauvaise
# ligne le jour de sa conversion.
MONTANTS_TROIS_CASES_PATRIMOINE = (
    "liquidites",
    "effortEpargneMensuel",
    # L'épargne de PRÉCAUTION constituée, au même format, avec un encadré
    # pour le chiffre. Un montant saisi, à côté des deux autres,
    # là où un tableau de supports calculait la même chose en dix colonnes
    # que personne ne remplissait.
    "epargnePrecaution",
)
# `impotRevenu` n'y est pas : il est rangé en fiscalité (une déclaration par
# foyer, voir CLES_FISCALITE).
MONTANTS_TROIS_CASES_CHARGES = (
    "taxeFonciere",
    "chargesEmprunt",
    "loyerCharges",
    "pensionsAlimentaires",
    "autresCharges",
    "salariesDomicile",
    "donsAssociations",
    "prevoyanceCharges",
)
MONTANTS_TROIS_CASES = (
    MONTANTS_TROIS_CASES_PATRIMOINE + MONTANTS_TROIS_CASES_CHARGES
)


def cases_du_montant(champ: str) -> tuple[str, str, str]:
    """Les trois clés d'un montant : la commune (nom historique, jamais
    renommée) puis celle de chaque membre. Tout lecteur qui sommait le
    scalaire somme ces trois-là."""
    return (champ, f"{champ}Personne1", f"{champ}Personne2")


def _cases_membres(champs: tuple[str, ...]) -> set[str]:
    return {
        cle for champ in champs for cle in cases_du_montant(champ)[1:]
    }


CLES_PATRIMOINE = frozenset(
    {
        "biensImmobiliers",
        "residencePrincipaleLocataire",
        "loyerRP",
        "placementsFinanciers",
        "liquidites",
        "liquiditesAttribution",
        "effortEpargneMensuel",
        # Le Total foyer de la capacité, saisi à la main.
        "effortEpargneMensuelFoyer",
        "epargnePrecaution",
        # Le patrimoine professionnel. La LISTE est
        # commune au foyer, comme les trois autres tableaux du bilan
        # (biens, placements, crédits) : chaque ligne y porte son
        # attribution, c'est elle qui dit à qui est la société. La laisser
        # personnelle couperait le patrimoine professionnel d'un foyer en
        # deux, chaque membre voyant sa propre liste.
        "societes",
        # LES AGA ET BSPCE : des titres d'une
        # société qui n'est pas forcément celle du foyer (le salarié, le cadre
        # dirigeant). Une liste du patrimoine personnel, commune comme les
        # autres, chaque ligne portant son attribution.
        "titresAttribues",
        # La SYNTHÈSE du groupe : question ouverte,
        # objectifs d'entreprise, lecture de la situation, flux entre
        # sociétés. Communes comme la liste qu'elles résument, et pour la même
        # raison : elles décrivent le groupe du foyer, pas la personne par
        # laquelle on entre dans la fiche. Les laisser personnelles ferait
        # écrire au conjoint une seconde lecture du même groupe.
        "questionOuverteDirigeant",
        "objectifsEntreprise",
        "objectifsEntrepriseCommentaire",
        "lectureSituation",
        "fluxIntersocietes",
        # L'ancienne forme (une société décrite par des champs plats). Plus
        # jamais écrite, LUE pour toujours : c'est elle qui se convertit en
        # liste à l'ouverture de la fiche. Commune comme la liste qui la
        # remplace, sinon la conversion lirait le bilan d'un foyer sur la
        # ligne du membre par lequel on entre.
        "detientSociete",
        "nomSociete",
        "formeSociete",
        "valorisationSociete",
        "valorisationSocietePersonne1",
        "valorisationSocietePersonne2",
        "partsSociete",
        "societeAttribution",
        "creditsEnCours",
    }
    | _cases_membres(MONTANTS_TROIS_CASES_PATRIMOINE)
)

# LES QUATRE LISTES DU BLOC 9, COMMUNES ELLES AUSSI (migration `0127`).
#
# `revenus`, `credits`, les trois listes de retraite et les supports de
# liquidités : dans le volet PERSONNEL, la conjointe d'un foyer verrait les
# biens et les sociétés du ménage, et **aucun revenu, aucun crédit** - et un
# bilan généré depuis sa fiche partirait en signature sans eux.
#
# Elles suivent la règle des trois autres tableaux (biens, placements,
# sociétés) : la LISTE est commune, chaque ligne porte son `titulaire`, et
# c'est lui qui dit à qui appartient la ligne. La laisser personnelle couperait
# le bilan du foyer en deux et ferait dépendre le contenu du document de la
# porte par laquelle on entre dans la fiche.
CLES_BLOC9 = frozenset(
    {
        # 9.3 revenus par catégorie fiscale, 9.1 crédits complets.
        "revenus",
        "credits",
        # Une ligne par personne, et le foyer.
        "prevoyances",
        "donations",
        # 9.2 retraite : droits, pensions, produits d'épargne retraite.
        "retraiteDroits",
        "retraitePensions",
        "retraiteProduits",
        # 9.4 épargne de précaution : les supports et la cible. Le tableau
        # des supports ne se rend plus mais ses clés restent
        # lues, et une fiche qui les porte doit les partager comme le reste.
        "liquiditesSupports",
        "precautionCibleMode",
        "precautionCibleManuelle",
    }
)

# Les revenus par personne (`personne1.revenuAnnuel`, `personne2.revenuAnnuel`)
# ne sont PAS ici : ils vivent dans l'état civil, qui reste personnel, et ils
# sont déjà séparés par construction. Ce qui devient commun côté revenus, ce
# sont les charges du foyer, seules à porter des montants non attribués.
CLES_CHARGES = frozenset(
    {
        "impotRevenu",
        # Plus lue ni écrite : l'impôt est celui du
        # foyer fiscal, sans pastille. Gardée en base.
        "impotRevenuAttribution",
        "taxeFonciere",
        "taxeFonciereAttribution",
        "chargesEmprunt",
        "chargesEmpruntAttribution",
        "loyerCharges",
        "loyerChargesAttribution",
        "pensionsAlimentaires",
        "pensionsAlimentairesAttribution",
        "autresCharges",
        "autresChargesAttribution",
        "autresChargesLibelle",
        "autresChargesLignes",
        "salariesDomicile",
        "salariesDomicileAttribution",
        "donsAssociations",
        "donsAssociationsAttribution",
        "prevoyanceCharges",
        "prevoyanceChargesAttribution",
    }
    | _cases_membres(MONTANTS_TROIS_CASES_CHARGES)
)

CLES_FISCALITE = frozenset(
    {
        "tmi",
        "revenuFiscalReference",
        "revenuFiscalReferenceAttribution",
        # Les revenus du foyer saisis, plus lus (le bilan signé ne prend que
        # les saisies ligne à ligne) ; gardés en base, jamais détruits.
        "revenusFoyer",
        "nbParts",
        # Saisis depuis l'avis d'imposition.
        "revenuImposable",
        "nbPartsSaisi",
        "ifi",
        "ifiMontant",
        "ifiMontantAttribution",
        # Contribution sur les hauts revenus.
        "cehr",
        "cehrMontant",
        "dispositifsFiscaux",
        # L'étiquette des leviers. Les quatre suivantes
        # ne sont plus écrites ni lues : gardées en base.
        "impotFonciers",
        "regimeFonciers",
        "impotBic",
        "regimeBic",
        "dispositifsDeductions",
        "dispositifsReductions",
        "dispositifsCredits",
        "plafondEpargneRetraite",
        "plafondsRetraiteAnnees",
        "plafondsRetraiteAnneesDeclarant2",
        "blocsSansObjet",
        "demarches",
        "parentIsole",
    }
)

CLES_OBJECTIFS = frozenset(
    {
        "objectifs", "objectifsPrecisions", "horizonPlacement", "epargneDisponibleInvestir",
        # L'enveloppe confiée de chaque personne ; la clé
        # du foyer ci-dessus en est le Total foyer.
        "epargneDisponibleInvestirPersonne1", "epargneDisponibleInvestirPersonne2",
    }
)

# LES COORDONNÉES DU FOYER : les mêmes, liées entre les membres du foyer.
#
# Dans le volet PERSONNEL, chaque membre aurait la sienne, et corriger
# l'adresse sur une fiche laisserait l'autre afficher l'ancienne.
#
# Un ménage habite à UNE adresse : c'est le sens même du mot foyer, et c'est
# la seule des « coordonnées » qui soit partagée - le téléphone et l'e-mail
# restent dans les blocs d'état civil, personnels, parce que deux conjoints
# n'ont ni le même numéro ni la même boîte.
CLES_COORDONNEES = frozenset({"adresse", "codePostal", "ville"})

# LA SITUATION DU FOYER : adresse, situation matrimoniale et régime,
# personnes à charge, au niveau du foyer. Sinon une fiche de conjoint
# s'ouvrirait sans mariage ni enfants.
#
# LA REPRISE SE FAIT À LA PREMIÈRE ÉCRITURE, sans migration du JSONB : tant que
# la ligne de référence ne porte pas `SITUATION_REPRISE`, ce qu'elle n'a pas se
# lit sur les autres membres (`situation_reprise`). Dès qu'elle est écrite, elle
# fait foi seule : une valeur vidée reste vide, un lecteur ne peut pas
# ressusciter ce que la ligne d'un conjoint gardait d'avant.
SITUATION_REPRISE = "situationFoyerReprise"
CLES_SITUATION_FOYER = frozenset(
    {
        SITUATION_REPRISE,
        "situationMatrimoniale",
        "regimeMatrimonial",
        "dateUnion",
        "ancienConjointNom",
        "ancienConjointPrenom",
        "ancienConjointDateNaissance",
        "enfants",
        "personnesACharge",
    }
)

# Le commentaire libre de chaque étiquette.
CLES_COMMENTAIRES = frozenset(
    {
        "commentairePatrimoine",
        "commentaireCharges",
        "commentaireRevenus",
        "commentaireFiscalite",
        # Les Notes en tête du Journal.
        "commentaireSynthese",
        # Un commentaire en bas de chaque étiquette.
        "commentaireEtatCivil",
        # Celui du patrimoine professionnel,
        # qui remplace ses quatre champs intermédiaires (restés stockés, plus haut).
        "commentairePatrimoinePro",
    }
)

CLES_COMMUNES = (
    CLES_PATRIMOINE | CLES_BLOC9 | CLES_CHARGES | CLES_FISCALITE | CLES_OBJECTIFS
    | CLES_COORDONNEES | CLES_SITUATION_FOYER | CLES_COMMENTAIRES
)

# Les attributions ne TÉMOIGNENT de rien : elles valent « Commun » par défaut
# sur une fiche vierge, les compter ferait passer tout bilan pour rempli.
#
# Leur VALEUR nomme une personne (`personne:<uuid>`) : elle vit dans le
# volet commun, son sens se lisait dans les deux
# blocs d'état civil, qui sont personnels. Rien à faire ici, et c'est le
# point : le serveur ne les interprète pas, il sert avec la fiche la liste
# des membres qui les nomme (`membres_bilan`, `routers/fiche_patrimoniale`).
CLES_ATTRIBUTION = frozenset(
    cle for cle in CLES_COMMUNES if cle.endswith("Attribution")
)

# UNE ADRESSE NE TÉMOIGNE PAS D'UN BILAN REMPLI, pas plus qu'une attribution.
# Elle arrive du CRM, du portail de dépôt ou d'une saisie de deux minutes à
# l'entrée en relation : la compter ferait passer pour « bilan rempli » un
# dossier où personne n'a rien renseigné, et déclencherait le choix de la
# ligne de référence sur les deux membres d'un foyer tout neuf.
# Même raison pour la situation du foyer : un mariage déclaré n'est pas un bilan.
# Ni les Notes du Journal (`commentaireSynthese`) : une note de
# rendez-vous sur un contact ne doit pas, au rattachement, faire demander
# « Deux bilans remplis : lequel garder ? ».
CLES_TEMOIN = (
    CLES_COMMUNES - CLES_ATTRIBUTION - CLES_COORDONNEES - CLES_SITUATION_FOYER
    - {"commentaireSynthese"}
)


def bilan_commun_rempli(donnees: dict[str, Any] | None) -> bool:
    """Le volet COMMUN de ce bilan porte-t-il quelque chose ?

    Rien à voir avec « la fiche existe » : le front envoie la forme complète
    de `FicheData` à chaque enregistrement, une fiche où seul l'état civil a
    été saisi porte donc toutes les clés communes à leur valeur par défaut.
    C'est la VALEUR qui tranche : liste non vide, texte non blanc, booléen
    vrai."""
    if not donnees:
        return False
    for cle in CLES_TEMOIN:
        valeur = donnees.get(cle)
        if isinstance(valeur, bool):
            if valeur:
                return True
        elif isinstance(valeur, (list, dict)):
            if valeur:
                return True
        elif isinstance(valeur, str):
            if valeur.strip():
                return True
        elif isinstance(valeur, (int, float)):
            return True
    return False


def composer(propres: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    """La fiche servie : les clés personnelles du membre, les clés communes
    de la référence.

    Une clé commune ABSENTE de la référence ne se rattrape jamais sur la
    ligne propre : sans ça, un bien immobilier retiré du bilan du foyer
    ressusciterait depuis l'ancien bilan conservé du conjoint."""
    compose = {cle: val for cle, val in propres.items() if cle not in CLES_COMMUNES}
    compose.update(
        {cle: val for cle, val in reference.items() if cle in CLES_COMMUNES}
    )
    return compose


def part_personnelle(donnees: dict[str, Any]) -> dict[str, Any]:
    return {cle: val for cle, val in donnees.items() if cle not in CLES_COMMUNES}


def part_commune(donnees: dict[str, Any]) -> dict[str, Any]:
    return {cle: val for cle, val in donnees.items() if cle in CLES_COMMUNES}


def fusionner_part_personnelle(
    ancien: dict[str, Any], recu: dict[str, Any]
) -> dict[str, Any]:
    """Ligne propre d'un membre qui n'est pas la référence : ses clés
    personnelles prennent ce qui arrive, ses clés communes NE BOUGENT PAS.
    C'est là que vit le bilan conservé, celui que le foyer n'a pas retenu."""
    garde = {cle: val for cle, val in ancien.items() if cle in CLES_COMMUNES}
    return {**part_personnelle(recu), **garde}


def fusionner_part_commune(
    ancien: dict[str, Any], recu: dict[str, Any]
) -> dict[str, Any]:
    """Ligne de référence écrite par un AUTRE membre : seules ses clés
    communes bougent, son état civil et son questionnaire lui restent."""
    garde = {cle: val for cle, val in ancien.items() if cle not in CLES_COMMUNES}
    return {**garde, **part_commune(recu)}


# --- Qui porte le bilan du foyer -------------------------------------------


@dataclass(frozen=True)
class ReferenceBilan:
    """`personne_id` : la fiche dont les clés communes font foi. Vaut la
    personne interrogée quand il n'y a pas de foyer, quand elle est
    elle-même la référence, et tant qu'un choix est en attente."""

    foyer_id: uuid.UUID | None
    personne_id: uuid.UUID
    choix_requis: bool
    membres: list[Personne]
    remplis: dict[uuid.UUID, bool]

    @property
    def partage(self) -> bool:
        return self.foyer_id is not None and len(self.membres) > 1


def membres_visibles(
    session: SessionSql, utilisateur: Utilisateur | None, foyer_id: uuid.UUID
) -> list[Personne]:
    """Les membres du foyer que CET utilisateur peut voir, la personne
    interrogée comprise.

    `utilisateur` nul : le canal PUBLIC (portail de dépôt), qui n'a
    pas de conseiller derrière lui et pour qui le périmètre ne veut rien
    dire. Le foyer entier fait alors foi, ce qui est le seul choix sûr :
    poser une restriction au hasard ferait atterrir une clé commune sur la
    mauvaise ligne, exactement le défaut que ce chemin ferme.

    Filtré par le périmètre comme `GET /personnes/{id}/foyer` : un foyer peut
    réunir des personnes de cabinets différents si quelqu'un les a
    rattachées, et servir le bilan d'un membre invisible reviendrait à
    montrer le patrimoine du client d'un autre cabinet. Conséquence assumée :
    un conseiller qui ne voit qu'un membre lit et écrit la fiche de ce
    membre, exactement comme avant le foyer commun.

    Ordre déterministe (ancienneté puis identifiant) : c'est lui qui désigne
    la référence quand aucun bilan n'est rempli, il ne doit dépendre de rien
    d'autre."""
    requete = sa.select(Personne).where(Personne.foyer_id == foyer_id)
    if utilisateur is not None:
        requete = restreindre_au_perimetre(session, requete, utilisateur)
    requete = requete.order_by(Personne.created_at.asc(), Personne.id.asc())
    return list(session.execute(requete).scalars().all())


def autres_membres_du_bilan(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> list[uuid.UUID]:
    """Les autres membres visibles du foyer, qui partagent le DOCUMENT du
    bilan comme ils en partagent les données. Sans quoi, un bilan finalisé
    depuis la fiche de l'un, la fiche de l'autre dirait « Générer », et le
    clic créerait un second bilan finalisé, divergent, sous la même
    signature. Vide pour une personne morale ou sans
    foyer."""
    if personne.nature == "morale" or personne.foyer_id is None:
        return []
    return [
        membre.id
        for membre in membres_visibles(session, utilisateur, personne.foyer_id)
        if membre.id != personne.id and membre.nature != "morale"
    ]


def _donnees_par_personne(
    session: SessionSql, identifiants: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    if not identifiants:
        return {}
    lignes = session.execute(
        sa.select(FichePatrimoniale.personne_id, FichePatrimoniale.donnees).where(
            FichePatrimoniale.personne_id.in_(identifiants)
        )
    ).all()
    return {ligne.personne_id: ligne.donnees or {} for ligne in lignes}


def resoudre(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> ReferenceBilan:
    """Quelle fiche porte le bilan de cette personne.

    L'ordre des règles est la spécification :

    1. pas de foyer, ou un seul membre visible : sa propre fiche ;
    2. un choix explicite déjà posé et toujours membre : lui, sans discuter ;
    3. un seul membre a un bilan commun rempli : lui, rien à demander ;
    4. aucun n'en a : le membre le plus ancien, rien à demander non plus (le
       choix serait sans objet, et laisser chacun sur sa ligne ferait deux
       bilans divergents dès la première frappe) ;
    5. plusieurs en ont un : CHOIX REQUIS. En attendant, chacun garde sa
       propre fiche, c'est-à-dire l'état d'avant le foyer commun : rien ne
       se mélange tant que le conseiller n'a pas tranché."""
    if personne.foyer_id is None:
        return ReferenceBilan(None, personne.id, False, [personne], {})
    membres = membres_visibles(session, utilisateur, personne.foyer_id)
    if len(membres) <= 1:
        return ReferenceBilan(personne.foyer_id, personne.id, False, membres, {})
    donnees = _donnees_par_personne(session, [m.id for m in membres])
    remplis = {
        membre.id: bilan_commun_rempli(donnees.get(membre.id)) for membre in membres
    }
    foyer = session.get(Foyer, personne.foyer_id)
    choisi = foyer.bilan_personne_id if foyer is not None else None
    if choisi is not None and choisi in remplis:
        return ReferenceBilan(personne.foyer_id, choisi, False, membres, remplis)
    avec_bilan = [membre.id for membre in membres if remplis[membre.id]]
    if len(avec_bilan) == 1:
        return ReferenceBilan(
            personne.foyer_id, avec_bilan[0], False, membres, remplis
        )
    if not avec_bilan:
        return ReferenceBilan(
            personne.foyer_id, membres[0].id, False, membres, remplis
        )
    return ReferenceBilan(personne.foyer_id, personne.id, True, membres, remplis)


def situation_reprise(
    session: SessionSql, reference: ReferenceBilan, donnees: dict[str, Any]
) -> dict[str, Any]:
    """La ligne de référence, complétée de ce que les autres membres portaient
    tant que la situation du foyer n'y a pas été écrite (voir
    `SITUATION_REPRISE`). Sans effet ailleurs, et rien n'est écrit ici."""
    if not reference.partage or reference.choix_requis or donnees.get(SITUATION_REPRISE):
        return donnees
    autres = _donnees_par_personne(
        session, [m.id for m in reference.membres if m.id != reference.personne_id]
    )
    completee = dict(donnees)
    for cle in CLES_SITUATION_FOYER:
        if not completee.get(cle):
            valeur = next((d[cle] for d in autres.values() if d.get(cle)), None)
            if valeur:
                completee[cle] = valeur
    return completee


def archiver_avant_foyer(
    session: SessionSql, personne_id: uuid.UUID, remplacement: dict[str, Any]
) -> None:
    """Recopie la ligne propre de cette personne dans `bilan_avant_foyer`,
    avant que la séparation du foyer ne la remplace par `remplacement`.

    Dès que son volet COMMUN porte une valeur non vide que le remplacement
    change, et pas seulement un « bilan rempli » au sens de
    `bilan_commun_rempli` : les notes du Journal, une adresse, une situation
    ne témoignent pas d'un bilan, mais elles seraient perdues (« rien ne se
    perd » prime). Une ligne qui ne porte que l'état
    civil n'a rien à conserver : il reste en place. Une archive plus ancienne
    est remplacée, c'est le dernier bilan d'avant le foyer qui compte. Ici et
    non dans le service de séparation : la garde d'écriture du bilan
    (`tools/test_garde_ecriture_bilan.py`) ne laisse que ce module prendre une
    ligne en `FOR UPDATE`."""
    fiche = _ligne_de_bilan(session, personne_id, verrouiller=True)
    if fiche is None or not any(
        valeur not in (None, "", [], {}, False) and remplacement.get(cle) != valeur
        for cle, valeur in part_commune(fiche.donnees or {}).items()
    ):
        return
    fiche.bilan_avant_foyer = copy.deepcopy(fiche.donnees)
    fiche.bilan_avant_foyer_le = datetime.now(timezone.utc)
    # Écrit tout de suite : le `FOR UPDATE` de `ecrire_bilan` qui suit relit
    # la ligne (`populate_existing`) et effacerait une affectation en attente.
    session.flush()


def cle_membre(personne_id: uuid.UUID) -> str:
    """L'attribution ancrée sur l'identité (`personne:<uuid>`)."""
    return f"personne:{personne_id}"


# Ce qu'une ligne rattachée relit sur le bilan de la société : alimentée
# depuis le bilan société, jamais ressaisie.
# Ce qui appartient à la SOCIÉTÉ, et non à qui la détient : relu à la source
# sur chaque fiche qui la rattache, écrit à la source depuis n'importe laquelle
# (une société rattachée garde les mêmes champs qu'une société non
# rattachée). Le rôle, la détention et le mandat restent propres à chaque
# détenteur et ne figurent pas ici.
CLES_SOCIETE_RELUES = (
    "forme",
    "activite",
    "nature",
    "valorisation",
    "siret",
    "siegeAdresse",
    "siegeCodePostal",
    "siegeCommune",
    "dateCreation",
    "dateCloture",
    "banquePrincipale",
    "exercices",
    "holdingRevenusCommerciaux",
    "holdingRevenusDividendes",
    "holdingPartCommerciale",
)


def _renseignee(valeur: Any) -> bool:
    """La source porte-t-elle vraiment une valeur ?

    Une ligne d'audit naît avec toutes ses cases vides (siège, quatre
    exercices vierges) : relire ces vides recouvrirait ce que la fiche du
    détenteur porte, un SIRET lu sur une pièce déposée par exemple.
    """
    if isinstance(valeur, list):
        return any(_renseignee(v) for v in valeur)
    if isinstance(valeur, dict):
        return any(_renseignee(v) for v in valeur.values())
    return valeur not in (None, "")


def societes_rattachees_a_jour(
    session: SessionSql, cabinet_id: uuid.UUID, donnees: dict[str, Any]
) -> dict[str, Any]:
    """Les lignes `societes[]` rattachées à une société existante
    (`societeFicheId`), relues à leur source : la ligne d'audit du dirigeant.

    Une LECTURE : rien ne s'écrit, et une valeur corrigée sur le bilan société
    se lit donc partout dès la relecture. Sans ligne rattachée, le document
    revient tel quel, sans une requête de plus.

    `societeFicheId` arrive du client par le PUT du bilan : seule une société
    du cabinet de la fiche se relit, sinon cet identifiant ouvrirait la lecture
    d'une fiche hors périmètre."""
    lignes = donnees.get("societes")
    if not isinstance(lignes, list):
        return donnees
    identifiants = []
    for ligne in lignes:
        fiche = ligne.get("societeFicheId") if isinstance(ligne, dict) else None
        if fiche:
            try:
                identifiants.append(uuid.UUID(str(fiche)))
            except ValueError:
                continue
    if not identifiants:
        return donnees
    morales = session.execute(
        sa.select(Personne).where(
            Personne.id.in_(identifiants),
            Personne.cabinet_id == cabinet_id,
            Personne.nature == "morale",
        )
    ).scalars().all()
    relues: dict[str, dict[str, Any]] = {}
    for morale in morales:
        source: dict[str, Any] = {}
        dirigeant = (
            session.get(Personne, morale.dirigeant_id) if morale.dirigeant_id else None
        )
        if dirigeant is not None and morale.societe_origine_id:
            porteur = resoudre(session, None, dirigeant)
            bilan = _donnees(_ligne_de_bilan(session, porteur.personne_id))
            source = next(
                (
                    ligne for ligne in bilan.get("societes") or []
                    if isinstance(ligne, dict)
                    and ligne.get("id") == morale.societe_origine_id
                ),
                {},
            )
        relues[str(morale.id)] = {
            "nom": morale.nom,
            **{
                cle: source[cle]
                for cle in CLES_SOCIETE_RELUES
                if cle in source and _renseignee(source[cle])
            },
        }
    return {
        **donnees,
        "societes": [
            {**ligne, **relues.get(str(ligne.get("societeFicheId")), {})}
            if isinstance(ligne, dict) else ligne
            for ligne in lignes
        ],
    }


def ordre_du_foyer(
    session: SessionSql, foyer_id: uuid.UUID | None, membres: Sequence[Personne]
) -> list[Personne]:
    """Les membres dans l'ordre d'AFFICHAGE du foyer : le premier membre
    (`foyer.premier_membre_id`) s'il est dans `membres`, puis les autres par
    ancienneté (`created_at`, puis `id`).

    Distinct de `membres_porteur_en_tete`, qui reste l'ordre
    d'INTERPRÉTATION des clés positionnelles du bilan (`personne1`,
    `<champ>Personne1`) : le document vit sur la ligne du porteur et se lit
    contre lui. Celui-ci ne sert qu'à l'écran (titre, onglets d'état civil,
    pastilles, Base client). Sans premier membre, ou si le premier n'est pas
    dans `membres` (parti, supprimé, hors périmètre), l'ordre retombe sur
    l'ancienneté : il ne dépend alors que des données."""
    premier = None
    if foyer_id is not None:
        foyer = session.get(Foyer, foyer_id)
        premier = foyer.premier_membre_id if foyer is not None else None
    return sorted(
        membres,
        key=lambda m: (m.id != premier, m.created_at, str(m.id)),
    )


def membres_porteur_en_tete(reference: ReferenceBilan) -> list[Personne]:
    """Les membres que le bilan nomme, LE PORTEUR DU BILAN EN TÊTE.

    C'est contre cet ordre que se lisent les positions héritées du volet
    commun (`personne1`, `<champ>Personne1`, le `titulaire` des lignes) : le
    document vit sur la ligne de la référence, et c'est là qu'elles ont été
    saisies. Il ne dépend que du foyer, donc les deux fiches d'un couple
    rendent la même liste : l'écran (`membres_bilan`) et le bilan imprimé la
    lisent ici. Sans cet ordre, le bilan tiré depuis le conjoint placerait la
    personne ouverte
    en tête, et la gérance du porteur s'imprimait au nom de son conjoint."""
    porteur = [m for m in reference.membres if m.id == reference.personne_id]
    return porteur + [m for m in reference.membres if m.id != reference.personne_id]


# --- Le chemin d'écriture UNIQUE ---------------------------------------------
#
# Le partage ci-dessus n'a de valeur que si TOUT le monde l'emprunte. Un
# module qui écrirait `fiche_patrimoniale.donnees` de la personne en direct
# donnerait, sur un foyer, trois pertes distinctes :
#
# - la valeur écrite n'apparaîtrait sur aucun des deux écrans (ils servent
#   le volet commun de la référence) et ferait un second bilan ;
# - ce second bilan basculerait la résolution en « choix requis » (règle 5),
#   donc DÉFERAIT le partage sans que personne n'ait touché au foyer ;
# - le conseiller trancherait ensuite pour la fiche la plus fraîche, et le
#   bilan du couple disparaîtrait des deux écrans.
#
# D'où ces deux primitives, et la garde exécutable qui interdit de les
# contourner (`tools/test_garde_ecriture_bilan.py`) : hors d'ici, plus
# aucun module de `backend/app` ne construit une `FichePatrimoniale`, ne la
# prend en `FOR UPDATE`, ni n'affecte son `donnees`.


def _ligne_de_bilan(
    session: SessionSql,
    personne_id: uuid.UUID,
    *,
    creer: bool = False,
    verrouiller: bool = False,
) -> FichePatrimoniale | None:
    # Sous verrou, SQLAlchemy relit la ligne même déjà chargée dans la
    # session (`FOR UPDATE` vaut `populate_existing`) : le contrôle de
    # version voit donc ce que l'écriture concurrente a posé
    # (mesuré par `test_deux_enregistrements_croises_...`).
    fiche = session.get(
        FichePatrimoniale, personne_id, with_for_update=verrouiller
    )
    if fiche is None and creer:
        fiche = FichePatrimoniale(personne_id=personne_id, donnees={})
        session.add(fiche)
    return fiche


def _donnees(fiche: FichePatrimoniale | None) -> dict[str, Any]:
    return (fiche.donnees if fiche is not None else None) or {}


def lire_bilan(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> dict[str, Any]:
    """Le bilan de cette personne TEL QUE L'ÉCRAN LE MONTRE : ses clés
    personnelles et le volet commun de la référence du foyer.

    C'est la seule lecture qu'un traitement serveur a le droit de faire
    pour décider quelque chose : ce qui est déjà en place, ce qui ferait
    doublon, ce qu'un gabarit imprime, ce qui entre en conflit avec la
    parole d'un rendez-vous. Lire la ligne propre revient à comparer à un
    document que personne n'a sous les yeux.

    Copie profonde : le résultat se mute sans jamais toucher au JSONB
    suivi par SQLAlchemy (l'écriture, elle, passe par `ecrire_bilan`)."""
    reference = resoudre(session, utilisateur, personne)
    propres = _donnees(_ligne_de_bilan(session, personne.id))
    if reference.personne_id == personne.id:
        return copy.deepcopy(societes_rattachees_a_jour(
            session, personne.cabinet_id, situation_reprise(session, reference, propres)
        ))
    donnees_reference = _donnees(
        _ligne_de_bilan(session, reference.personne_id)
    )
    return copy.deepcopy(societes_rattachees_a_jour(session, personne.cabinet_id, composer(
        propres, situation_reprise(session, reference, donnees_reference)
    )))


# Le montant de ces objectifs est un revenu
# visé, saisi en €/mois (jumelle de `OBJECTIFS_MONTANT_MENSUEL`,
# frontend/src/lib/objectifs.ts). Les documents l'impriment « /mois ».
OBJECTIFS_MONTANT_MENSUEL = frozenset({
    "Préparer sa retraite",
    "Percevoir des revenus complémentaires",
})


# Les objectifs qui portent une précision
# (jumelle de `OBJECTIFS_AVEC_PRECISION`, frontend/src/lib/objectifs.ts).
OBJECTIFS_AVEC_PRECISION = frozenset({
    "Financer un projet",
    "Acquérir sa résidence principale ou secondaire",
})


class LigneObjectif(NamedTuple):
    """Un objectif du bilan : ce qu'on veut, à quel horizon, pour combien.

    L'horizon se lit par objectif, pour le particulier comme pour
    l'entreprise. Un même client peut viser cinq ans
    sur un projet et dix sur un autre, ce qui justifie deux contrats ; un
    horizon unique pour toute la fiche ne le disait pas.

    Le montant reste la CHAÎNE saisie à l'écran, comme tout montant du
    bilan (`services/montants`) : la conversion se fait à la
    lecture, jamais au stockage."""

    libelle: str
    horizon: str = ""
    montant: str = ""
    # La ligne libre et facultative sous
    # « Financer un projet » et « Acquérir sa résidence » (« Études des
    # enfants »). Jumelle de `LigneObjectif.precision` (lib/objectifs.ts).
    precision: str = ""

    @property
    def libelle_complet(self) -> str:
        """Le libellé tel que les documents l'impriment : la précision, quand
        elle est saisie, entre parenthèses (« Financer un projet (Études des
        enfants) »). Comme l'écran, seulement sous les objectifs qui en
        portent une : une précision ailleurs, invisible, ne s'imprime pas."""
        if self.precision and self.libelle in OBJECTIFS_AVEC_PRECISION:
            return f"{self.libelle} ({self.precision})"
        return self.libelle


# Les libellés d'objectif renommés, lus sous leur nom d'aujourd'hui (jumelle de
# `LIBELLES_REPRIS`, `frontend/src/lib/objectifs.ts`) : un document imprimé avant
# que la fiche soit réenregistrée dit le même mot que l'écran.
LIBELLES_OBJECTIF_REPRIS = {"Placer la trésorerie disponible": "Placement de trésorerie"}


def _libelle_repris(libelle: str) -> str:
    return LIBELLES_OBJECTIF_REPRIS.get(libelle, libelle)


def _ligne_objectif(valeur: Any) -> LigneObjectif | None:
    """Une entrée du JSONB en ligne, quelle que soit sa forme.

    DEUX FORMES COEXISTENT et coexisteront : la chaîne nue des fiches
    anciennes, et la ligne complète que l'écran écrit aujourd'hui.
    Aucune reprise de données n'est prévue : le JSONB est ouvert, une fiche
    ancienne se relit telle quelle et se réécrit complète à la première
    correction.

    UNE LIGNE SANS LIBELLÉ NE SORT PAS. C'est la lecture des DOCUMENTS :
    « - · 5 ans · 50 000 EUR » n'apprend rien à qui signe. Elle n'est pas
    perdue pour autant, elle est en base (`epurer_objectifs_vides` ne jette
    que les lignes entièrement vides) et l'écran la montre : c'est une
    saisie en cours, elle s'imprimera quand elle sera nommée."""
    if isinstance(valeur, str):
        libelle = _libelle_repris(valeur.strip())
        return LigneObjectif(libelle) if libelle else None
    if isinstance(valeur, dict):
        libelle = _libelle_repris(str(valeur.get("libelle") or "").strip())
        if not libelle:
            return None
        return LigneObjectif(
            libelle,
            str(valeur.get("horizon") or "").strip(),
            str(valeur.get("montant") or "").strip(),
            str(valeur.get("precision") or "").strip(),
        )
    return None


# Les listes d'objectifs de la fiche : celle de la personne, celle de ses
# entreprises (`FicheClient`), celle de l'opération d'une société.
CLES_TABLEAUX_OBJECTIFS = ("objectifs", "objectifsEntreprise", "objectifsOperation")


def epurer_objectifs_vides(donnees: dict[str, Any]) -> dict[str, Any]:
    """Retire des tableaux d'objectifs les lignes qui ne portent AUCUNE
    valeur, à l'écriture (`PUT .../fiche-patrimoniale`).

    Même règle et même raison que les supports et les dettes de la fiche
    société (`societes_fiche.epurer_lignes_vides`) : le bouton « + » pose
    une ligne vide, l'écran la garde le temps qu'on la remplisse, et ce qui
    n'a jamais été rempli n'a pas à rester en base ni à ressortir sur un
    document. **N'IMPORTE LAQUELLE DES CASES SUFFIT À GARDER LA LIGNE**
    (libellé, horizon, montant, précision) : un montant saisi avant le libellé est une saisie en cours, la
    jeter la ferait disparaître au rechargement sans que personne le voie.

    Les libellés nus des fiches anciennes traversent intacts.
    Ne touche à rien d'autre, rend le dictionnaire reçu."""
    for cle in CLES_TABLEAUX_OBJECTIFS:
        lignes = donnees.get(cle)
        if not isinstance(lignes, list):
            continue
        donnees[cle] = [
            ligne
            for ligne in lignes
            if not isinstance(ligne, dict)
            or any(
                str(ligne.get(case) or "").strip()
                for case in ("libelle", "horizon", "montant", "precision")
            )
        ]
    return donnees


def objectifs_detailles(donnees: dict[str, Any]) -> list[LigneObjectif]:
    """Les objectifs d'un bilan DÉJÀ lu, avec leur horizon et leur montant.

    C'est la lecture des DOCUMENTS (bilan patrimonial, DER) : eux impriment
    le tableau entier. Les écrans et les API qui n'ont besoin que des
    libellés passent par `objectifs_du_bilan`."""
    valeur = donnees.get("objectifs")
    if not isinstance(valeur, list):
        return []
    return [ligne for ligne in map(_ligne_objectif, valeur) if ligne is not None]


def objectifs_du_bilan(donnees: dict[str, Any]) -> list[str]:
    """Les objectifs cochés dans un bilan DÉJÀ lu (onglet Objectifs).

    Source unique de `profil.objectifs` : la colonne `personne.objectifs`
    n'est écrite par aucun écran, seuls les seeds la remplissent.

    **REND TOUJOURS DES LIBELLÉS**, quelle que soit la forme stockée : c'est
    le contrat de cette fonction, et tout ce qui lit les objectifs par
    ailleurs (profil, potentiels, questionnaire de risque) s'y appuie.

    Rien n'est filtré contre un référentiel : le bilan porte des libellés
    libres (`objectifsList`, `FicheClient.tsx`) et on ne fait que réafficher
    ce qui a été saisi."""
    return [ligne.libelle for ligne in objectifs_detailles(donnees)]


def objectifs_identifies(donnees: dict[str, Any]) -> list[tuple[str, LigneObjectif]]:
    """Les objectifs du bilan avec un identifiant stable, pour tout ce qui
    doit RÉFÉRENCER un objectif précis (ligne de business potentiel)
    plutôt que d'en recopier le libellé.

    Même construction que côté écran (`frontend/src/lib/objectifs.ts`,
    `reprendreObjectifs`) : un identifiant réel s'il a été écrit (`id` du
    JSONB), sinon un identifiant de repli fondé sur
    le RANG dans le tableau BRUT (`legacy:{rang}`, même précédent que les
    crédits historiques), jamais écrit ici.

    Ne sort que des lignes NOMMÉES (même filtre que `objectifs_detailles`) :
    une ligne sans libellé n'a rien à référencer, mais son RANG compte
    quand même dans la numérotation des lignes suivantes."""
    valeur = donnees.get("objectifs")
    if not isinstance(valeur, list):
        return []
    resultat: list[tuple[str, LigneObjectif]] = []
    for rang, brut in enumerate(valeur):
        ligne = _ligne_objectif(brut)
        if ligne is None:
            continue
        identifiant = (
            str(brut["id"])
            if isinstance(brut, dict) and brut.get("id")
            else f"legacy:{rang}"
        )
        resultat.append((identifiant, ligne))
    return resultat


def libelles_objectifs_lies(
    donnees: dict[str, Any], objectifs_lies: list[str]
) -> list[str]:
    """Les libellés des objectifs référencés par une ligne de potentiel,
    dans l'ordre où le CGP les a cochés. Un identifiant qui
    ne correspond plus à rien (objectif supprimé depuis) est simplement
    absent du résultat - jamais une erreur : la référence reste sur la
    ligne de potentiel, seule la lecture l'ignore."""
    par_id = dict(objectifs_identifies(donnees))
    return [par_id[i].libelle for i in objectifs_lies if i in par_id]


def references_par_foyer(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personnes: Sequence[Personne],
) -> dict[uuid.UUID, ReferenceBilan]:
    """La référence de bilan de chaque foyer d'un LOT, résolue une fois : la
    liste et le kanban la passent à `objectifs_par_personne` et à
    `membres_foyer_par_personne`, sans que chacune la résolve de son côté.
    La résolution est symétrique : le premier
    membre du lot vaut pour tout son foyer."""
    references: dict[uuid.UUID, ReferenceBilan] = {}
    for personne in personnes:
        if personne.foyer_id is not None and personne.foyer_id not in references:
            references[personne.foyer_id] = resoudre(session, utilisateur, personne)
    return references


def membres_foyer_par_personne(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personnes: Sequence[Personne],
    references: dict[uuid.UUID, ReferenceBilan] | None = None,
) -> dict[uuid.UUID, list[dict[str, str | None]]]:
    """Les membres du foyer de chaque personne d'un LOT, dans l'ordre du
    foyer (`ordre_du_foyer`), pour que les listes nomment le foyer comme sa
    fiche (« Géraldine et Pierre VASSEUR » dans la fiche comme dans la liste
    Prospects).

    Mêmes conditions que le titre de la fiche (« foyer unifié ») : au moins
    deux membres visibles et aucun choix de bilan en attente ; sinon la
    personne n'a pas d'entrée et se nomme seule. `resoudre` une fois par
    foyer, comme `objectifs_par_personne`."""
    par_foyer: dict[uuid.UUID, list[Personne]] = {}
    for personne in personnes:
        if personne.foyer_id is not None and personne.nature != "morale":
            par_foyer.setdefault(personne.foyer_id, []).append(personne)
    resultat: dict[uuid.UUID, list[dict[str, str | None]]] = {}
    for foyer_id, membres in par_foyer.items():
        reference = (references or {}).get(foyer_id) or resoudre(
            session, utilisateur, membres[0]
        )
        if reference.choix_requis or len(reference.membres) < 2:
            continue
        noms = [
            {"prenom": membre.prenom, "nom": membre.nom}
            for membre in ordre_du_foyer(session, foyer_id, reference.membres)
        ]
        for personne in membres:
            resultat[personne.id] = noms
    return resultat


def objectifs_par_personne(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personnes: Sequence[Personne],
    references: dict[uuid.UUID, ReferenceBilan] | None = None,
) -> dict[uuid.UUID, list[str]]:
    """Les objectifs du bilan pour un LOT de personnes.

    Pourquoi un lot plutôt que `lire_bilan` ligne à ligne : `profil` est servi
    sur des LISTES (prospects, clients) dont le kanban, qui
    n'est pas paginé. Une lecture de bilan par carte ferait un N+1 sur l'écran
    le plus chargé du CRM.

    Ce qui rend le lot possible sans réécrire les cinq règles de `resoudre` : la
    résolution est SYMÉTRIQUE, elle ne dépend que du foyer et jamais de la
    personne par laquelle on entre. `resoudre` est donc appelée une fois par
    FOYER, pas une fois par personne, et le reste est une seule lecture des
    lignes porteuses. Le cas « choix requis » est le seul à échapper à la
    symétrie, et c'est précisément celui où chacun reste sur sa propre ligne :
    le traiter ne coûte qu'une condition.

    Une personne sans foyer, cas de très loin le plus fréquent, ne déclenche
    aucune résolution du tout : elle porte son bilan elle-même."""
    porteurs: dict[uuid.UUID, uuid.UUID] = {}
    par_foyer: dict[uuid.UUID, list[Personne]] = {}
    for personne in personnes:
        if personne.foyer_id is None:
            porteurs[personne.id] = personne.id
        else:
            par_foyer.setdefault(personne.foyer_id, []).append(personne)
    for foyer_id, membres in par_foyer.items():
        # `references` : déjà résolue par l'appelant qui sert
        # aussi `membres_foyer_par_personne`.
        reference = (references or {}).get(foyer_id) or resoudre(
            session, utilisateur, membres[0]
        )
        for personne in membres:
            porteurs[personne.id] = (
                personne.id if reference.choix_requis else reference.personne_id
            )
    donnees = _donnees_par_personne(session, sorted(set(porteurs.values())))
    return {
        personne_id: objectifs_du_bilan(donnees.get(porteur, {}))
        for personne_id, porteur in porteurs.items()
    }


@dataclass
class EcritureBilan:
    """Ce qu'un bloc `with ecrire_bilan(...)` reçoit et laisse derrière lui.

    `donnees` est le bilan COMPOSÉ, à muter librement dans le bloc ; la
    répartition sur les deux lignes se fait à la sortie."""

    reference: ReferenceBilan
    donnees: dict[str, Any]
    ligne_propre: FichePatrimoniale | None = None
    ligne_reference: FichePatrimoniale | None = None


def _module_denormalise():
    """Import tardif : `bilan_denormalise` lit `bilan_precaution`, qui lit
    `cases_du_montant` d'ici. En tête, ce serait un cycle."""
    from app.services import bilan_denormalise

    return bilan_denormalise


@contextmanager
def ecrire_bilan(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    *,
    materialiser: bool = False,
    verifier_version: Callable[[uuid.UUID, datetime | None], None] | None = None,
) -> Iterator[EcritureBilan]:
    """La SEULE écriture d'un bilan patrimonial.

    Le bloc reçoit le bilan composé, celui de l'écran, et le mute. À la
    sortie, les clés communes partent sur la ligne de référence du foyer et
    le reste sur la ligne propre de la personne, exactement comme le `PUT`
    de la fiche. Hors foyer, ou quand la personne EST la référence, une
    seule ligne bouge et prend tout : cas de très loin le plus fréquent.

    **Rien n'est écrit si rien n'a changé.** Une écriture machine sans
    effet (une analyse qui ne rend que des conflits, un questionnaire
    rejoué à l'identique, un écart de proposition sur un champ déjà
    corrigé) ne doit pas faire bouger `updated_at` : ce jeton est celui du
    verrou optimiste, et le faire bouger pour rien périmerait
    l'écran d'un conseiller qui n'a aucun moyen de comprendre pourquoi.

    `materialiser` : réservé au `PUT` de la fiche, qui est un
    enregistrement complet. Les deux lignes concernées existent après
    l'appel, même vides, et sont réécrites même à contenu identique. Un
    canal automatique ne le pose jamais : il n'a pas à créer une ligne de
    bilan pour un champ qu'il n'écrit finalement pas.

    Verrous `FOR UPDATE` pris par identifiant croissant : deux écritures
    concurrentes du même foyer se sérialisent au lieu de se perdre, et
    l'ordre fixe les empêche de se bloquer l'une l'autre.

    Une exception levée dans le bloc n'écrit rien.

    `verifier_version` : le verrou optimiste du `PUT`, appelé SOUS
    les verrous et avant toute création de ligne, avec la version que ces
    lignes portent (le membre qui porte le bilan, l'horodatage le plus
    récent). Contrôlée avant le `FOR UPDATE`, la version de deux
    enregistrements croisés serait la même, le second attendrait le verrou
    puis écraserait la saisie du premier, et les deux écrans afficheraient
    « Enregistré ».
    """
    reference = resoudre(session, utilisateur, personne)
    partage = reference.personne_id != personne.id
    a_verrouiller = sorted({personne.id, reference.personne_id})
    lignes = {
        identifiant: _ligne_de_bilan(session, identifiant, verrouiller=True)
        for identifiant in a_verrouiller
    }
    if verifier_version is not None:
        dates = [
            ligne.updated_at for ligne in lignes.values() if ligne is not None
        ]
        verifier_version(reference.personne_id, max(dates) if dates else None)
    if materialiser:
        lignes = {
            identifiant: ligne or _ligne_de_bilan(session, identifiant, creer=True)
            for identifiant, ligne in lignes.items()
        }
    ligne_propre = lignes[personne.id]
    ligne_reference = lignes[reference.personne_id]
    propres, donnees_reference = _donnees(ligne_propre), _donnees(ligne_reference)
    reprise = situation_reprise(session, reference, donnees_reference)
    composees = composer(propres, reprise) if partage else reprise

    ecriture = EcritureBilan(
        reference=reference,
        donnees=copy.deepcopy(composees),
        ligne_propre=ligne_propre,
        ligne_reference=ligne_reference,
    )
    yield ecriture

    if not partage:
        cibles = [(personne.id, ecriture.donnees, propres)]
    else:
        cibles = [
            (
                personne.id,
                fusionner_part_personnelle(propres, ecriture.donnees),
                propres,
            ),
            (
                reference.personne_id,
                fusionner_part_commune(donnees_reference, ecriture.donnees),
                donnees_reference,
            ),
        ]
    for identifiant, nouvelles, anciennes in cibles:
        # La reprise est lue, pas écrite : une écriture sans effet la compare
        # à ce que l'écran montrait, sinon elle réécrirait la ligne pour rien.
        lues = reprise if identifiant == reference.personne_id else anciennes
        if not materialiser and nouvelles in (anciennes, lues):
            continue
        if reference.partage and identifiant == reference.personne_id:
            nouvelles = {**nouvelles, SITUATION_REPRISE: True}
        ligne = lignes[identifiant] or _ligne_de_bilan(
            session, identifiant, creer=True
        )
        # Réaffectation, jamais une mutation en place : le JSONB n'est pas
        # suivi en mutation par SQLAlchemy, un dict muté ne partirait pas
        # en base.
        ligne.donnees = nouvelles
        if identifiant == personne.id:
            ecriture.ligne_propre = ligne
        if identifiant == reference.personne_id:
            ecriture.ligne_reference = ligne
    # LES MONTANTS RECOPIÉS SUR `personne` (bloc 9.5) : ils sont ce
    # qui rend la base client filtrable sans relire un JSONB par ligne. Ils
    # se rafraîchissent ICI et nulle part ailleurs, parce que c'est le seul
    # chemin d'écriture du bilan : deux endroits, ce serait deux
    # occasions de désynchroniser.
    #
    # Le bilan COMPOSÉ (`ecriture.donnees`) et non la ligne propre : c'est
    # ce que la fiche affiche, liquidités et charges étant des clés
    # communes au foyer.
    _module_denormalise().rafraichir(
        session, [identifiant for identifiant, _, _ in cibles], ecriture.donnees
    )
