"""Application d'une extraction au bilan patrimonial (FicheData, dict JSONB).

Hiérarchie :
- champ VIDE (chaîne vide, false, liste vide, clé absente) : la valeur est
  ÉCRITE, tracée `applique` si la parole est affirmée, `a_confirmer` sinon
  (écrite quand même, pastille côté front) ;
- champ occupé d'une valeur DIFFÉRENTE : le bilan ne bouge pas, ligne
  `conflit` avec la valeur en place, le CGP tranche ;
- champ occupé identique : rien ;
- choix multiples (objectifs, esgExclusions, expériences) : AJOUT, jamais
  de retrait ;
- patrimoine : ajout d'items dédupliqués contre la fiche DU MOMENT (le test
  de doublon se recalcule au moment d'appliquer,
  jamais sur un instantané antérieur).
"""

import math
import uuid
from dataclasses import dataclass, field

from app.services.analyse_rdv.extraction import (
    BeneficiaireAudio,
    BienAudio,
    CreditAudio,
    EnfantAudio,
    ObservationsPatrimoine,
    PlacementAudio,
    ResultatExtraction,
    ResultatExtractionSociete,
    SocieteAudio,
    _en_nombre,
    _montant_en_chaine,
    _nombre_en_texte,
    _proche,
    _proche_etablissement,
    sans_accents,
)
from app.schemas.prospects import LONGUEUR_MAX_COMMENTAIRE
from app.services import bilan_precaution
from app.services.analyse_rdv.vocabulaires import (
    CHAMPS_EXPERIENCE,
    CHAMPS_LISTES_MULTI,
    objectif_de_l_ecran,
    CHAMPS_SCALAIRES,
    CHAMPS_SOCIETE_FICHE,
    CHAMPS_SOCIETE_LISTES,
    MOIS_PAR_AN,
)
from app.services.texte.fausses_contradictions import (
    dates_compatibles,
    montants_proches,
    nationalites_equivalentes,
    telephones_equivalents,
    textes_compatibles,
)

PREFIXE_RESUME = "Résumé du rendez-vous (IA) :"
MARQUEUR_TRONCATURE = "[...]"


@dataclass
class PropositionCalculee:
    """Une ligne `proposition_transcript` à créer."""

    champ: str
    valeur: str
    statut: str  # applique | a_confirmer | conflit
    certitude: str | None = None
    citation: str | None = None
    valeur_actuelle: str | None = None


@dataclass
class Application:
    """Ce que l'analyse a fait au bilan, prêt à persister et à répondre."""

    donnees: dict
    propositions: list[PropositionCalculee] = field(default_factory=list)
    patrimoine_ajoute: int = 0
    connaissance_client: str = ""


# --- Navigation dot-path dans le JSONB --------------------------------------


def _lire(donnees: dict, champ: str):
    cible = donnees
    parties = champ.split(".")
    for partie in parties[:-1]:
        cible = cible.get(partie) if isinstance(cible, dict) else None
        if cible is None:
            return None
    return cible.get(parties[-1]) if isinstance(cible, dict) else None


def _ecrire(donnees: dict, champ: str, valeur) -> None:
    cible = donnees
    parties = champ.split(".")
    for partie in parties[:-1]:
        suivant = cible.get(partie)
        if not isinstance(suivant, dict):
            suivant = {}
            cible[partie] = suivant
        cible = suivant
    cible[parties[-1]] = valeur


# Les routeurs lisent et écrivent un champ du bilan par le MÊME chemin que
# l'analyse : une deuxième navigation dot-path divergerait de celle-ci.
def ecrire_champ(donnees: dict, champ: str, valeur) -> None:
    _ecrire(donnees, champ, valeur)


def lire_champ(donnees: dict, champ: str):
    return _lire(donnees, champ)


def champ_vide(donnees: dict, champ: str) -> bool:
    return _est_vide(_lire(donnees, champ))


# Les parts saisies vivent dans `nbPartsSaisi` ;
# `nbParts` est la valeur RETENUE que l'écran réécrit à chaque enregistrement.
# Une proposition posée avant (avis, rendez-vous) vise encore `nbParts` :
# adoptée telle quelle, elle serait écrasée au premier enregistrement. Elle se
# lit et s'accepte sur la clé saisie.
_CHAMPS_RENOMMES = {"nbParts": "nbPartsSaisi"}


def champ_vise(champ: str) -> str:
    """La clé du bilan où une proposition s'écrit aujourd'hui. Sert aussi aux
    comparaisons (écartées, refusées, pendantes) : une valeur écartée sous
    l'ancien nom ne revient pas sous le nouveau."""
    return _CHAMPS_RENOMMES.get(champ, champ)


def avec_anciens_noms(champs: list[str]) -> list[str]:
    """`champs`, plus l'ancien nom de chacun qui a été renommé : ce qu'une
    relecture remplace inclut les propositions posées sous l'ancien nom."""
    return [*champs, *(a for a, n in _CHAMPS_RENOMMES.items() if n in champs)]


def _est_vide(valeur) -> bool:
    """Vide au sens FicheData : chaîne vide, false, liste vide, absent."""
    return valeur is None or valeur == "" or valeur is False or valeur == []


def _en_texte(valeur) -> str:
    """Forme texte d'une valeur pour `proposition_transcript` (les booléens
    en JSON : true/false)."""
    if isinstance(valeur, bool):
        return "true" if valeur else "false"
    return str(valeur)


def _meme_valeur(a, b, champ: str = "") -> bool:
    """Même chose écrite autrement : ce n'est pas une contradiction, on n'en
    fait pas un conflit, et la valeur du bilan reste.

    Voir `texte/fausses_contradictions.py` (sur un dossier réel, cinq badges
    de conflit dont aucun ne disait un vrai désaccord). Selon
    la nature du champ : un montant à 10 % près de celui du bilan (à l'oral on
    arrondit, tolérance tranchée par le produit), un téléphone sur ses neuf
    derniers chiffres, une date écrite autrement ou partielle, une nationalité
    par son code ou son genre, un texte libre dont l'un dit l'autre plus
    longuement. Un nombre hors montant (code postal, parts) reste strict ; une
    liste fermée et un e-mail aussi."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    genre = (CHAMPS_SCALAIRES.get(champ) or CHAMPS_SOCIETE_FICHE.get(champ) or (None,))[0]
    feuille = champ.rsplit(".", 1)[-1]
    if genre in ("montant", "montant_annuel", "montant_mensuel"):
        return montants_proches(a, b)
    if feuille == "telephone":
        return telephones_equivalents(a, b)
    if feuille.startswith("date"):
        return dates_compatibles(a, b) or sans_accents(str(a)) == sans_accents(str(b))
    if feuille == "nationalite":
        return nationalites_equivalentes(a, b)
    na, nb = _en_nombre(a), _en_nombre(b)
    if na is not None and nb is not None:
        return na == nb
    if genre == "texte" and feuille != "email":
        return textes_compatibles(a, b)
    return sans_accents(str(a)) == sans_accents(str(b))


def cle_ecartee(valeur) -> str:
    """La forme sous laquelle une valeur ÉCARTÉE par le conseiller se reconnaît
    à l'analyse suivante : un nombre par sa valeur (« 200 000 », « 200000 »),
    un texte à la casse et aux accents près."""
    nombre = _en_nombre(valeur)
    if nombre is not None and not isinstance(valeur, bool) and math.isfinite(nombre):
        return _nombre_en_texte(nombre)
    return sans_accents(_en_texte(valeur))


def valeur_typee(champ: str, valeur_texte: str):
    """Valeur à écrire dans le bilan depuis le texte d'une proposition
    (adoption d'un conflit) : les booléens redeviennent des booléens."""
    genre = CHAMPS_SCALAIRES.get(champ, (None, None))[0]
    if genre == "booleen" or champ in CHAMPS_EXPERIENCE:
        return valeur_texte == "true"
    return valeur_texte


# Les choix multiples dont une entrée est une LIGNE et non une chaîne :
# `{libelle, horizon, montant}`. Un seul aujourd'hui ;
# `objectifsContrat` de la fiche société reste une liste de libellés.
CHAMPS_LISTES_LIGNES = frozenset({"objectifs"})


def _libelle_de(valeur: object) -> object:
    """Le libellé d'une entrée de choix multiple, ligne ou chaîne nue."""
    return valeur.get("libelle") if isinstance(valeur, dict) else valeur


def retirer_si_intacte(donnees: dict, champ: str, valeur_texte: str) -> bool:
    """Écarter une proposition a_confirmer : la valeur que
    l'analyse avait écrite est RETIRÉE si le champ la porte encore
    exactement (retour à vide au sens FicheData : chaîne vide, false ; un
    élément de liste est retiré de la liste). Modifiée entre-temps par le
    CGP, rien ne bouge : sa correction prime. Rend True si le bilan a
    changé.

    LE RETRAIT SE FAIT PAR LIBELLÉ dans les choix multiples, jamais par
    égalité d'entrée : une entrée d'`objectifs` est une LIGNE
    `{libelle, horizon, montant}`, et une comparaison de chaîne n'y
    trouverait rien ; écarter une proposition d'objectif la laisserait dans
    le bilan, donc sur le DER et le bilan PDF.
    Symétrique de l'ajout (`_libelle_de`)."""
    if champ in CHAMPS_LISTES_MULTI:
        actuelle = _lire(donnees, champ)
        if isinstance(actuelle, list) and valeur_texte in map(_libelle_de, actuelle):
            _ecrire(
                donnees,
                champ,
                [x for x in actuelle if _libelle_de(x) != valeur_texte],
            )
            return True
        return False
    if champ == CHAMP_AUTRES_CHARGES_LIGNES:
        # La ligne posée par l'analyse : intacte = libellé par défaut
        # et montant proposé. Renommée ou rechiffrée par le CGP, elle reste.
        lignes = _liste_items(donnees, champ)
        restantes = [
            ligne for ligne in lignes
            if not (
                isinstance(ligne, dict)
                and ligne.get("libelle") == LIBELLE_AUTRE_CHARGE_DICTEE
                and cle_ecartee(ligne.get("montant")) == cle_ecartee(valeur_texte)
                # Une part posée au nom d'une personne la dit corrigée.
                and all(_est_vide(ligne.get(cle)) for cle in ("montantPersonne1", "montantPersonne2"))
            )
        ]
        if len(restantes) == len(lignes):
            return False
        donnees[champ] = restantes
        return True
    attendue = valeur_typee(champ, valeur_texte)
    if _lire(donnees, champ) != attendue:
        return False
    _ecrire(donnees, champ, False if isinstance(attendue, bool) else "")
    return True


# --- Application des scalaires, expériences et listes -----------------------


def _statut_ecriture(certitude: str | None) -> str:
    # Écrit dans les deux cas ; la certitude décide de la pastille.
    return "applique" if certitude == "affirme" else "a_confirmer"


#: Le modèle rend toujours `autresCharges` (registre, prompt), mais la fiche ne la lit qu'en
#: LIGNES `autresChargesLignes` (`{id, libelle, montant}`, montant annuel) : sur une fiche
#: neuve, l'ancienne clé s'afficherait « Autre (ancienne saisie) ». La charge dictée est
#: donc écrite en ligne, proposée sous la clé des lignes, et c'est cette clé que le
#: conseiller écarte ou corrige.
CHAMP_AUTRES_CHARGES = "autresCharges"
CHAMP_AUTRES_CHARGES_LIGNES = "autresChargesLignes"
#: L'analyse n'entend pas de libellé : « Autres charges », à préciser par le CGP.
LIBELLE_AUTRE_CHARGE_DICTEE = "Autres charges"


def _appliquer_autre_charge(
    app: Application, obs: dict, ecartees: set[tuple[str, str]]
) -> None:
    valeur = obs["valeur"]
    if (CHAMP_AUTRES_CHARGES_LIGNES, cle_ecartee(valeur)) in ecartees:
        return
    lignes = _liste_items(app.donnees, CHAMP_AUTRES_CHARGES_LIGNES)
    # Déjà portée, en ligne ou par l'ancienne saisie scalaire : rien à ajouter,
    # et pas un conflit non plus (une autre charge d'un autre montant est une
    # charge de plus, pas une contradiction).
    # Une ligne se compare par son total (Monsieur + Madame + Commun).
    if any(
        montants_proches(bilan_precaution.montant_autre_charge(ligne), valeur)
        for ligne in lignes if isinstance(ligne, dict)
    ):
        return
    ancienne = app.donnees.get(CHAMP_AUTRES_CHARGES)
    if not _est_vide(ancienne) and montants_proches(ancienne, valeur):
        return
    app.donnees[CHAMP_AUTRES_CHARGES_LIGNES] = [
        *lignes,
        {"id": str(uuid.uuid4()), "libelle": LIBELLE_AUTRE_CHARGE_DICTEE, "montant": _en_texte(valeur)},
    ]
    app.propositions.append(
        PropositionCalculee(
            CHAMP_AUTRES_CHARGES_LIGNES, _en_texte(valeur), _statut_ecriture(obs.get("certitude")),
            obs.get("certitude"), obs.get("citation"),
        )
    )


def _appliquer_scalaires(
    app: Application, champs: dict, ecartees: set[tuple[str, str]] = frozenset()
) -> None:
    """`ecartees` : les couples (champ, `cle_ecartee`) que le conseiller a
    déjà écartés pour cette personne. Une valeur écartée ne revient pas : ni
    écrite, ni reproposée (sinon un audio
    redéposé réécrirait les valeurs écartées ; `schemas/commun.est_refusee`)."""
    for champ, obs in champs.items():
        valeur = obs["valeur"]
        certitude, citation = obs.get("certitude"), obs.get("citation")
        if champ == CHAMP_AUTRES_CHARGES:
            _appliquer_autre_charge(app, obs, ecartees)
            continue
        if (champ, cle_ecartee(valeur)) in ecartees:
            continue
        actuel = _lire(app.donnees, champ)
        if champ in CHAMPS_EXPERIENCE:
            # Ajout seul : `true` coche une case vide, rien d'autre.
            if _est_vide(actuel):
                _ecrire(app.donnees, champ, True)
                app.propositions.append(
                    PropositionCalculee(
                        champ, "true", _statut_ecriture(certitude), certitude, citation
                    )
                )
            continue
        if champ == "nbPartsSaisi" and _est_vide(actuel):
            # Saisie vide : les parts RETENUES (état civil) font foi ;
            # des parts entendues différentes se tranchent, elles ne
            # s'écrivent pas seules.
            actuel = _lire(app.donnees, "nbParts")
            if _meme_valeur(actuel, valeur, champ):
                continue
        if _est_vide(actuel):
            _ecrire(app.donnees, champ, valeur)
            app.propositions.append(
                PropositionCalculee(
                    champ, _en_texte(valeur), _statut_ecriture(certitude),
                    certitude, citation,
                )
            )
        elif not _meme_valeur(actuel, valeur, champ):
            # Le bilan porte autre chose : il ne bouge pas, le CGP tranche.
            app.propositions.append(
                PropositionCalculee(
                    champ, _en_texte(valeur), "conflit", certitude, citation,
                    valeur_actuelle=_en_texte(actuel),
                )
            )


def _appliquer_listes(
    app: Application,
    listes: dict,
    registre: dict | None = None,
    ecartees: set[tuple[str, str]] = frozenset(),
) -> None:
    """Choix multiples : chaque valeur absente est AJOUTÉE, rien n'est
    jamais retiré (un objectif acté à un rendez-vous précédent ne disparaît
    pas parce que le client n'en reparle pas).

    Le registre est un PARAMÈTRE : la fiche société a
    le sien (`objectifsContrat`), et la règle d'ajout est la même.

    LES OBJECTIFS SONT DES LIGNES : un libellé,
    un horizon, un montant. L'analyse ne sait dire que le libellé, elle pose
    donc une ligne dont l'horizon et le montant restent à remplir au
    rendez-vous. La déduplication se fait sur le LIBELLÉ, sinon un objectif
    déjà porté par une ligne serait rajouté en double sous forme de chaîne à
    chaque analyse."""
    registre = CHAMPS_LISTES_MULTI if registre is None else registre
    for champ, entrees in listes.items():
        if champ not in registre:
            continue
        actuelle = _lire(app.donnees, champ)
        if not isinstance(actuelle, list):
            actuelle = []
        nouvelle = list(actuelle)
        deja = {_libelle_de(valeur) for valeur in actuelle}
        if champ in CHAMPS_LISTES_LIGNES:
            # Un ancien libellé au bilan (« Préparer la retraite ») vaut
            # l'objectif de l'écran qu'il désigne : l'analyse ne le double pas.
            deja |= {objectif_de_l_ecran(x) for x in deja} - {None}
        for entree in entrees:
            if entree["valeur"] in deja:
                continue
            if (champ, cle_ecartee(entree["valeur"])) in ecartees:
                # Un objectif écarté ne revient pas, même garde que les scalaires.
                continue
            deja.add(entree["valeur"])
            nouvelle.append(
                {"libelle": entree["valeur"], "horizon": "", "montant": ""}
                if champ in CHAMPS_LISTES_LIGNES
                else entree["valeur"]
            )
            app.propositions.append(
                PropositionCalculee(
                    champ, entree["valeur"], _statut_ecriture(entree.get("certitude")),
                    entree.get("certitude"), entree.get("citation"),
                )
            )
        if nouvelle != actuelle:
            _ecrire(app.donnees, champ, nouvelle)


# --- Patrimoine : ajout d'items dédupliqués ---------------------------------


def _liste_items(donnees: dict, cle: str) -> list:
    valeur = donnees.get(cle)
    return valeur if isinstance(valeur, list) else []


def _types_compatibles(a: str | None, b: str | None) -> bool:
    """Deux types dits ne désignent le même contrat que s'ils sont égaux
    (même règle que `_dedupliquer`) ; un type absent d'un côté ne permet
    pas de trancher : compatible (dupliquer un montant est plus grave
    qu'omettre)."""
    return not a or not b or a == b


def _placement_present(existants: list, item: PlacementAudio) -> bool:
    """Le contrat dont parle le client est-il DÉJÀ au bilan ? Le même
    établissement ne suffit pas : le TYPE doit être compatible (un PEA
    chez Fortuneo ne bloque pas l'ajout d'une assurance-vie chez
    Fortuneo). Sans établissement, le TYPE tranche : c'est le même
    contrat, sauf preuve du contraire (« mon PEA » ne double pas un PEA
    existant). Dupliquer un montant est bien plus grave qu'omettre une
    ligne que le conseiller peut ajouter à la main."""
    if any(
        _types_compatibles(item.type, x.get("type"))
        and _proche_etablissement(item.etablissement, x.get("etablissement"))
        for x in existants
    ):
        return True
    if item.etablissement:
        return False
    return bool(item.type) and any(item.type == x.get("type") for x in existants)


def _bien_present(existants: list, item: BienAudio) -> bool:
    """Le bien dont parle le client est-il DÉJÀ au bilan ?

    Le LIBELLÉ tranche, seul. La règle des montants contradictoires
    (`_valeurs_contradictoires`) ne vaut PAS ici, et l'asymétrie est
    délibérée :

    - dans un MÊME transcript, le client énumère ce qu'il possède : deux
      chiffres dits coup sur coup sont deux biens, et `_dedupliquer` les
      garde tous les deux ;
    - contre la FICHE, on compare des rendez-vous différents, où le même
      bien se fait RÉÉVALUER (« mon appartement étudiant, je l'estime
      plutôt à 80 000 »). Un libellé qui se recoupe et un montant qui a
      bougé y décrivent le même appartement, et en faire deux lignes
      gonflerait le patrimoine sans que personne le voie.

    Le cas de deux appartements étudiants au même rendez-vous est traité à l'extraction :
    les deux lignes arrivent ici distinctes et entrent toutes les deux."""
    if any(_proche(item.description, x.get("description")) for x in existants):
        return True
    if item.description:
        return False
    return bool(item.type) and any(item.type == x.get("type") for x in existants)


def _credit_present(existants: list, item: CreditAudio) -> bool:
    # Pas de libellé de prêteur dans la forme du front : le type tranche.
    return bool(item.type) and any(item.type == x.get("type") for x in existants)


def _enfant_present(existants: list, item: EnfantAudio) -> bool:
    """Égalité du prénom, pas inclusion : « Julie » est contenu dans
    « Julien » et les deux enfants n'en feraient qu'un."""
    normalise = sans_accents(item.prenom) if item.prenom else ""
    return bool(normalise) and any(
        normalise == sans_accents(str(x.get("prenom") or "")) for x in existants
    )


def _montant_texte(nombre: float | None) -> str:
    return "" if nombre is None else _montant_en_chaine(nombre)


def _mensualiser(nombre: float | None, periodicite: str | None) -> float | None:
    """Un montant dit à l'année pour un champ mensuel (loyer, mensualité)
    est divisé par 12, arrondi entier : en code, jamais par le modèle."""
    if nombre is None:
        return None
    return nombre / MOIS_PAR_AN if periodicite == "annuel" else nombre


def _appliquer_patrimoine(app: Application, patrimoine: ObservationsPatrimoine) -> None:
    """Ajoute les items entendus au RDV, dédupliqués contre la fiche telle
    qu'elle est AU MOMENT D'APPLIQUER.

    « Au moment d'appliquer » veut dire : après le réseau, sur la fiche
    relue et verrouillée, jamais sur un instantané pris avant les appels au
    modèle. Ce que le test NE voit pas, c'est ce que cette analyse-ci vient
    d'ajouter : ces items-là
    ont déjà passé la déduplication de l'extraction, qui sait, elle, que
    deux montants dits coup sur coup dans le même entretien sont deux
    choses. Les re-tester les uns contre les autres ferait disparaître le
    second appartement étudiant du client."""
    donnees = app.donnees
    avant = {
        cle: list(_liste_items(donnees, cle))
        for cle in (
            "placementsFinanciers",
            "biensImmobiliers",
            "creditsEnCours",
            "societes",
            "enfants",
        )
    }
    for item in patrimoine.placementsFinanciers:
        if not (item.type or item.etablissement or item.encours):
            continue
        if _placement_present(avant["placementsFinanciers"], item):
            continue
        donnees.setdefault("placementsFinanciers", []).append(
            {
                "type": item.type or "",
                "etablissement": item.etablissement or "",
                "encours": _montant_texte(item.encours),
                "dateOuverture": item.dateOuverture or "",
                "attribution": "Commun",
            }
        )
        app.patrimoine_ajoute += 1
    for item in patrimoine.biensImmobiliers:
        if not (item.type or item.description or item.valeur):
            continue
        if _bien_present(avant["biensImmobiliers"], item):
            continue
        donnees.setdefault("biensImmobiliers", []).append(
            {
                "type": item.type or "",
                "description": item.description or "",
                "valeur": _montant_texte(item.valeur),
                "creditRestant": _montant_texte(item.creditRestant),
                "loyerMensuel": _montant_texte(
                    _mensualiser(item.loyerMensuel, item.periodicite)
                ),
                "attribution": "Commun",
            }
        )
        app.patrimoine_ajoute += 1
    for item in patrimoine.creditsEnCours:
        if not (item.type or item.capitalRestant or item.mensualite):
            continue
        if _credit_present(avant["creditsEnCours"], item):
            continue
        donnees.setdefault("creditsEnCours", []).append(
            {
                "type": item.type or "",
                "capitalRestant": _montant_texte(item.capitalRestant),
                "mensualite": _montant_texte(
                    _mensualiser(item.mensualite, item.periodicite)
                ),
                "echeanceFin": item.echeanceFin or "",
                "attribution": "Commun",
            }
        )
        app.patrimoine_ajoute += 1
    _appliquer_societes_entendues(app, patrimoine.societes, avant["societes"])
    for item in patrimoine.enfants:
        if not item.prenom:
            continue
        if _enfant_present(avant["enfants"], item):
            continue
        donnees.setdefault("enfants", []).append(
            {
                "prenom": item.prenom,
                "anneeNaissance": str(item.anneeNaissance or ""),
                # Défaut du front (addEnfant) quand le RDV ne le dit pas.
                "aCharge": item.aCharge if item.aCharge is not None else True,
            }
        )
        app.patrimoine_ajoute += 1


# --- Le patrimoine professionnel : une LIGNE, jamais des champs plats -------
#
# Le patrimoine professionnel est une LISTE de sociétés,
# chacune avec son nom, sa forme, sa valorisation, son pourcentage de
# détention et son ATTRIBUTION. Les quatre champs plats historiques
# (`nomSociete`, `formeSociete`, `valorisationSociete`, `detientSociete`) ne
# sont plus lus par l'écran : y écrire, c'est écrire dans le vide.
#
# Les deux sources machine du bilan visent donc la liste : l'analyse d'un
# rendez-vous (ici) et la lecture d'un Kbis (`routers/depot`).
# Le modèle, lui, continue de répondre par champ : c'est la seule chose
# qu'un transcript sait dire, et la recomposition se fait en code.

CHAMPS_SOCIETE: dict[str, str] = {
    "nomSociete": "nom",
    "formeSociete": "forme",
    "valorisationSociete": "valorisation",
    # Trois clés apportées par les STATUTS et la LIASSE FISCALE. Elles
    # visent des cases que le front porte : l'activité (« ce que l'entreprise fait, en clair »),
    # et les deux montants qui font le revenu d'un TNS.
    #
    # L'activité lue sur un Kbis entre ici par le même chemin.
    "activiteSociete": "activite",
    "remunerationDirigeantSociete": "remunerationDirigeant",
    "dividendesPercusSociete": "dividendesPercus",
    # Les trois champs d'EXERCICE (apportés par la liasse fiscale). Leurs cibles ne sont PAS
    # des cases plates de la ligne : elles vivent dans le tableau positionnel `exercices`,
    # au rang du dernier exercice clos (`CLES_EXERCICE` ci-dessous).
    "exerciceSociete": "annee",
    "chiffreAffairesSociete": "chiffreAffaires",
    "resultatNetSociete": "resultatNet",
}

# Le tableau d'exercices du front est POSITIONNEL : quatre colonnes N-3,
# N-2, N-1, en cours (`frontend/src/lib/exercices-societe.ts`), et
# `exercices[2]` est le dernier exercice clos - celui qu'une liasse
# fiscale décrit. Les clés ci-dessous ne se versent donc jamais à plat
# dans la ligne : elles rejoignent `exercices[RANG_DERNIER_EXERCICE_CLOS]`.
RANG_DERNIER_EXERCICE_CLOS = 2
CLES_EXERCICE = ("annee", "chiffreAffaires", "resultatNet")

LIGNE_SOCIETE_VIDE = {
    "nom": "",
    "forme": "",
    "valorisation": "",
    "parts": "",
    # Défaut du front (`addSociete`) : ce qu'on ne sait pas attribuer est
    # commun, jamais chez un conjoint au hasard.
    "attribution": "Commun",
}


def ligne_societe(valeurs: dict[str, str]) -> dict:
    """La LIGNE de société d'un jeu de valeurs plates (les cibles de
    `CHAMPS_SOCIETE`) : les clés d'exercice partent dans le tableau
    positionnel, les autres dans les cases plates de la ligne."""
    plats = {cle: val for cle, val in valeurs.items() if cle not in CLES_EXERCICE}
    ligne = {**LIGNE_SOCIETE_VIDE, **plats}
    exercice = {cle: val for cle, val in valeurs.items() if cle in CLES_EXERCICE}
    if exercice:
        ligne["exercices"] = _exercices_avec(exercice)
    return ligne


def _exercices_avec(valeurs: dict[str, str]) -> list[dict]:
    """Un tableau d'exercices qui porte `valeurs` au rang du dernier
    exercice clos, et rien d'autre : le front complète lui-même les
    colonnes manquantes à l'affichage (`exercicesDe`)."""
    return [
        dict(valeurs) if rang == RANG_DERNIER_EXERCICE_CLOS else {}
        for rang in range(RANG_DERNIER_EXERCICE_CLOS + 1)
    ]


def appliquer_societe(donnees: dict, observee: dict[str, str]) -> bool:
    """Verse une société observée dans la liste `societes` du bilan.

    Rend True quand une LIGNE a été ajoutée (ce que compte le patrimoine
    ajouté) ; compléter une ligne existante change le bilan mais n'ajoute
    rien, et ne se compte donc pas.

    Trois règles, dans cet ordre :

    - un NOM déjà présent (comparaison normalisée) désigne la ligne à
      compléter : deux rendez-vous qui parlent de la même société ne font
      pas deux entreprises ;
    - sans nom, une seule société au bilan reçoit ce qui est observé : il
      n'y a pas d'ambiguïté à lever. Plusieurs, on ne devine pas. C'est la
      règle du KBIS, qui parle d'UNE société ; les sociétés entendues en
      rendez-vous passent par `_appliquer_societes_entendues`, qui en
      attend plusieurs ;
    - **un MONTANT seul ne crée jamais une société.** Un nom ou une forme,
      oui : ils décrivent une entreprise, quand une valorisation orpheline
      ne ferait que gonfler un patrimoine sous une ligne sans identité
      (dupliquer un montant coûte plus cher qu'omettre). Un
      EXERCICE seul (chiffre d'affaires, résultat net, millésime) suit la
      même règle : c'est un montant, pas une identité.

    Un champ déjà rempli n'est JAMAIS écrasé, comme un scalaire occupé du
    bilan : ce que le conseiller a saisi prime sur ce qu'on a entendu. Les
    clés d'exercice (`CLES_EXERCICE`, apportées par la liasse fiscale) ne
    se posent pas à plat : elles rejoignent le tableau positionnel
    `exercices`, au rang du dernier exercice clos, mêmes règles de
    non-écrasement case par case.
    """
    valeurs = {cle: val.strip() for cle, val in observee.items() if val.strip()}
    exercice = {
        cle: valeurs.pop(cle) for cle in CLES_EXERCICE if cle in valeurs
    }
    if not valeurs and not exercice:
        return False
    existantes = _liste_items(donnees, "societes")
    cible: dict | None = None
    nom = valeurs.get("nom")
    if nom:
        normalise = sans_accents(nom)
        cible = next(
            (
                ligne
                for ligne in existantes
                if isinstance(ligne, dict)
                and sans_accents(str(ligne.get("nom") or "")) == normalise
            ),
            None,
        )
    elif len(existantes) == 1 and isinstance(existantes[0], dict):
        cible = existantes[0]
    elif existantes:
        return False
    if cible is not None:
        _completer(cible, valeurs)
        _completer_exercice(cible, exercice)
        donnees["societes"] = existantes
        return False
    if not (valeurs.get("nom") or valeurs.get("forme")):
        return False
    donnees.setdefault("societes", []).append(
        ligne_societe({**valeurs, **exercice})
    )
    return True


def _completer(cible: dict, valeurs: dict[str, str]) -> None:
    """Remplit les cases VIDES d'une ligne, jamais les autres : ce que le
    conseiller a saisi prime sur ce qu'on a entendu."""
    for cle, val in valeurs.items():
        if not str(cible.get(cle) or "").strip():
            cible[cle] = val


def _completer_exercice(cible: dict, valeurs: dict[str, str]) -> None:
    """Remplit les cases VIDES du dernier exercice clos d'une ligne, jamais
    les autres : la règle de `_completer`, un rang plus bas."""
    if not valeurs:
        return
    _completer_exercices(cible, _exercices_avec(valeurs))


def _completer_exercices(cible: dict, exercices) -> None:
    """Fusionne un tableau d'exercices dans celui d'une ligne, rang par
    rang et cases VIDES seulement : le positionnel du front est la clé
    d'appariement, une case saisie ne bouge jamais."""
    if not isinstance(exercices, list):
        return
    en_place = cible.get("exercices")
    if not isinstance(en_place, list):
        en_place = []
    while len(en_place) < len(exercices):
        en_place.append({})
    for rang, exercice in enumerate(exercices):
        if isinstance(exercice, dict) and isinstance(en_place[rang], dict):
            _completer(
                en_place[rang],
                {cle: val for cle, val in exercice.items() if str(val).strip()},
            )
    cible["exercices"] = en_place


def fusionner_ligne_societe(donnees: dict, ligne: dict) -> None:
    """Verse une LIGNE de société acceptée (exercices imbriqués compris).

    Une société NOMMÉE retrouve sa ligne et la COMPLÈTE, cases vides
    seulement (deux pièces qui parlent de la même société ne font
    pas deux entreprises - le Kbis pose la ligne, la liasse la complète).
    Sans jumelle, la ligne s'ajoute telle quelle.
    """
    existantes = _liste_items(donnees, "societes")
    nom = str(ligne.get("nom") or "")
    jumelle = None
    if nom.strip():
        normalise = sans_accents(nom)
        jumelle = next(
            (
                x
                for x in existantes
                if isinstance(x, dict)
                and sans_accents(str(x.get("nom") or "")) == normalise
            ),
            None,
        )
    if jumelle is None:
        donnees.setdefault("societes", []).append(ligne)
        return
    plats = {
        cle: val
        for cle, val in ligne.items()
        if cle != "exercices" and isinstance(val, str) and val.strip()
    }
    _completer(jumelle, plats)
    _completer_exercices(jumelle, ligne.get("exercices"))
    donnees["societes"] = existantes


def ligne_societe_apporte(existante: dict, ligne: dict) -> bool:
    """La ligne proposée apporte-t-elle une valeur que la ligne en place
    n'a pas ? C'est ce qui sépare la pièce REDÉPOSÉE (rien à trancher) de
    la pièce COMPLÉMENTAIRE (la liasse après le Kbis : mêmes nom et forme,
    mais le revenu du dirigeant et les exercices en plus).

    `attribution` ne compte pas : « Commun » est le défaut de toute ligne
    composée, pas une lecture.
    """
    for cle, val in ligne.items():
        if cle in ("exercices", "attribution"):
            continue
        if (
            isinstance(val, str)
            and val.strip()
            and not str(existante.get(cle) or "").strip()
        ):
            return True
    en_place = existante.get("exercices")
    if not isinstance(en_place, list):
        en_place = []
    for rang, exercice in enumerate(ligne.get("exercices") or []):
        if not isinstance(exercice, dict):
            continue
        rang_en_place = (
            en_place[rang]
            if rang < len(en_place) and isinstance(en_place[rang], dict)
            else {}
        )
        for cle, val in exercice.items():
            if str(val).strip() and not str(rang_en_place.get(cle) or "").strip():
                return True
    return False


def _appliquer_societes_entendues(
    app: Application, societes: list[SocieteAudio], avant: list
) -> None:
    """Les sociétés d'UN rendez-vous (une liste).

    Deux règles :

    - une société NOMMÉE retrouve sa ligne par son nom, comme partout
      ailleurs ;
    - sans nom, c'est la FORME qui l'identifie (« j'ai aussi une SCI »),
      mais UNIQUEMENT parmi les lignes déjà au bilan AVANT cette analyse
      (`avant`). Sinon « j'ai deux SCI, une à 300 000 et une à 150 000 »
      verserait la seconde dans la première, dont la valorisation est déjà
      remplie : la seconde SCI disparaîtrait sans laisser de trace.

    Un montant seul ne crée jamais de ligne, ici comme ailleurs.
    """
    donnees = app.donnees
    for item in societes:
        ligne = _ligne_societe(item)
        valeurs = {cle: val.strip() for cle, val in ligne.items() if val.strip()}
        if not valeurs:
            continue
        if valeurs.get("nom"):
            if appliquer_societe(donnees, ligne):
                app.patrimoine_ajoute += 1
            continue
        forme = valeurs.get("forme")
        if not forme:
            continue
        jumelle = next(
            (
                x
                for x in avant
                if isinstance(x, dict)
                and sans_accents(str(x.get("forme") or "")) == sans_accents(forme)
            ),
            None,
        )
        if jumelle is not None:
            _completer(jumelle, valeurs)
            continue
        donnees.setdefault("societes", []).append({**LIGNE_SOCIETE_VIDE, **valeurs})
        app.patrimoine_ajoute += 1


def _texte_des_parts(parts: str | float | None) -> str:
    """Le pourcentage de détention en texte, sans décimale inutile."""
    if parts is None:
        return ""
    nombre = _en_nombre(parts)
    return _nombre_en_texte(nombre) if nombre is not None else str(parts).strip()


def _ligne_societe(item: SocieteAudio) -> dict[str, str]:
    """Ce qu'une société ENTENDUE vaut en vocabulaire de ligne.

    Les sociétés arrivent en liste : un client peut en
    citer plusieurs (sa SAS et sa SCI). Chacune passe par `appliquer_societe`,
    qui dédoublonne par le nom contre le bilan du moment et refuse toujours
    de créer une ligne pour un montant sans identité.
    """
    return {
        "nom": item.nom or "",
        "forme": item.forme or "",
        "valorisation": _montant_texte(item.valorisation),
        # « 50 » et non « 50.0 » : la case du front est un texte libre que le
        # conseiller relit (même règle que nbParts et personnesACharge).
        "parts": _texte_des_parts(item.parts),
    }


def _societe_observee(champs: dict) -> dict[str, str]:
    """Ce qu'une extraction dit de la société, en vocabulaire de LIGNE."""
    return {
        cible: str(champs[champ]["valeur"])
        for champ, cible in CHAMPS_SOCIETE.items()
        if champ in champs
    }


# --- Connaissance client : fusion additive ----------------------------------


def _sections(texte: str) -> list[tuple[str, list[str]]]:
    """Découpe un bloc « Titre\n- puce » en sections ordonnées. Une ligne
    qui ne commence pas par un tiret ouvre une section."""
    sections: list[tuple[str, list[str]]] = []
    for ligne in texte.splitlines():
        propre = ligne.strip()
        if not propre:
            continue
        if propre.startswith("-"):
            if not sections:
                sections.append(("", []))
            sections[-1][1].append(propre)
        else:
            sections.append((propre, []))
    return sections


def _fusionner_connaissance(existant: str, nouveau: str) -> str:
    """N'ajoute que les puces absentes, rubrique par rubrique : un deuxième
    rendez-vous complète les notes, il ne les répète ni ne les écrase."""
    if not nouveau.strip():
        return existant
    if not existant.strip():
        return nouveau.strip()
    sections = _sections(existant)
    titres = {sans_accents(titre): i for i, (titre, _) in enumerate(sections)}
    for titre, puces in _sections(nouveau):
        rang = titres.get(sans_accents(titre))
        if rang is None:
            sections.append((titre, puces))
            titres[sans_accents(titre)] = len(sections) - 1
            continue
        connues = {sans_accents(p.lstrip("-").strip()) for p in sections[rang][1]}
        sections[rang][1].extend(
            p for p in puces if sans_accents(p.lstrip("-").strip()) not in connues
        )
    return "\n\n".join(
        "\n".join([titre, *puces]) if titre else "\n".join(puces)
        for titre, puces in sections
    )


# --- Résumé : append au compte rendu, jamais de remplacement ----------------


def appendre_resume(commentaire: str | None, resume: str) -> str | None:
    """Le résumé s'AJOUTE au commentaire du rendez-vous, séparé par une
    ligne vide et préfixé : ce que le CGP a écrit ne s'efface jamais. Un
    bloc strictement identique déjà présent n'est pas réappendu (re-dépôt
    du même transcript : jamais deux fois le même résumé). Le total reste
    sous la borne du PATCH commentaire pour que le CGP puisse
    toujours resauver : le RÉSUMÉ se tronque (marqueur en fin), jamais ce
    que le CGP a écrit ; sans place utile, rien n'est appendu."""
    if not resume.strip():
        return commentaire
    bloc = f"{PREFIXE_RESUME}\n{resume.strip()}"
    existant = (commentaire or "").strip()
    if bloc in existant:
        return commentaire
    place = LONGUEUR_MAX_COMMENTAIRE - (len(existant) + 2 if existant else 0)
    if len(bloc) > place:
        entame = place - len(MARQUEUR_TRONCATURE) - 1
        if entame <= len(PREFIXE_RESUME):
            return commentaire
        bloc = f"{bloc[:entame].rstrip()} {MARQUEUR_TRONCATURE}"
    return f"{existant}\n\n{bloc}" if existant else bloc


# --- Le point d'entrée ------------------------------------------------------


def appliquer_analyse(
    donnees: dict,
    resultat: ResultatExtraction,
    ecartees: set[tuple[str, str]] = frozenset(),
) -> Application:
    """Applique une extraction au bilan (dict FicheData, muté en place).
    `ecartees` : ce que le conseiller a déjà écarté (`cle_ecartee`)."""
    app = Application(donnees=donnees)
    # La société sort des scalaires : elle est une LIGNE de patrimoine
    # pas quatre champs plats. `resultat` n'est pas muté :
    # l'appelant le relit pour tracer ce que l'analyse a vu.
    _appliquer_scalaires(
        app,
        {cle: obs for cle, obs in resultat.champs.items() if cle not in CHAMPS_SOCIETE},
        ecartees,
    )
    _appliquer_listes(app, resultat.listes, ecartees=ecartees)
    _appliquer_patrimoine(app, resultat.patrimoine)
    if appliquer_societe(app.donnees, _societe_observee(resultat.champs)):
        app.patrimoine_ajoute += 1
    app.connaissance_client = resultat.connaissance
    if resultat.connaissance.strip():
        # Nouvelle clé de FicheData : écrite même si absente du JSON
        # existant, le front l'ajoute à son type de son côté.
        donnees["connaissanceClient"] = _fusionner_connaissance(
            str(donnees.get("connaissanceClient") or ""), resultat.connaissance
        )
    return app


# --- L'application à une fiche PERSONNE MORALE ------------------------------
#
# Les règles ne changent PAS : champ vide, on
# écrit et on trace ; champ occupé d'autre chose, on ne touche à rien et le
# conseiller tranche ; choix multiples, on ajoute et on ne retire jamais. Ce
# qui change, c'est ce sur quoi elles s'appliquent - et deux formes que la
# fiche physique ne connaît pas :
#
# - LES TABLEAUX À LIGNES FIXES (trésorerie, dettes). Ce ne sont pas des
#   listes qui s'allongent comme les placements d'un particulier : le
#   référentiel du PDF fixe les lignes (« Compte à terme / DAT »,
#   « Crédit-bail mobilier »...), le conseiller remplit leurs cases. On
#   COMPLÈTE donc la ligne du bon support, on n'en empile pas une seconde ;
# - LES BÉNÉFICIAIRES EFFECTIFS, qui ne sont pas du JSONB du tout : ce sont
#   des personnes du CRM reliées par table. L'analyse ne les crée jamais,
#   elle les PROPOSE.

# Le champ que porte une proposition de bénéficiaire effectif. Ce n'est PAS
# un chemin dans le bilan : rien ne s'y écrit, et c'est `valeur_json` qui
# porte de quoi créer la personne à la confirmation.
CHAMP_BENEFICIAIRE = "beneficiairesEffectifs"


@dataclass
class ApplicationSociete:
    """Ce que l'analyse a fait à une fiche société, prêt à persister.

    `beneficiaires` ne sont PAS appliqués : ce sont des propositions à
    trancher, la seule forme qu'un bénéficiaire effectif puisse prendre ici
    (il devient une personne du CRM, pas une valeur du JSONB).
    """

    donnees: dict
    propositions: list[PropositionCalculee] = field(default_factory=list)
    lignes_completees: int = 0
    beneficiaires: list[dict] = field(default_factory=list)
    connaissance_client: str = ""


def _texte_montant(valeur) -> str:
    """Un montant entendu vers la CHAÎNE que le front stocke."""
    nombre = _en_nombre(valeur)
    return _montant_en_chaine(nombre) if nombre is not None else ""


def _texte_libre(valeur) -> str:
    """Un taux ou un pourcentage entendu, recopié sans perte : le front les
    saisit en texte libre (« 3,2 % », « Euribor + 1 »)."""
    if valeur is None:
        return ""
    nombre = _en_nombre(valeur) if not isinstance(valeur, str) else None
    return _nombre_en_texte(nombre) if nombre is not None else str(valeur).strip()


def _completer_tableau(
    app: ApplicationSociete,
    cle: str,
    cle_ligne: str,
    libelle: str | None,
    valeurs: dict[str, str],
) -> None:
    """Complète les cases VIDES de la ligne du référentiel, ou l'ajoute.

    Rien n'est jamais écrasé : une case déjà saisie par le conseiller prime
    sur ce qu'on a entendu, exactement comme un scalaire occupé. Et rien
    n'est écrit du tout si l'entendu ne porte aucune valeur : une ligne
    vide de plus n'apprendrait rien.
    """
    valeurs = {c: v for c, v in valeurs.items() if v}
    if not libelle or not valeurs:
        return
    lignes = _liste_items(app.donnees, cle)
    cible = next(
        (
            ligne
            for ligne in lignes
            if isinstance(ligne, dict)
            and sans_accents(str(ligne.get(cle_ligne) or "")) == sans_accents(libelle)
        ),
        None,
    )
    if cible is None:
        cible = {cle_ligne: libelle}
        lignes.append(cible)
        app.donnees[cle] = lignes
    avant = dict(cible)
    _completer(cible, valeurs)
    if cible != avant:
        app.donnees[cle] = lignes
        app.lignes_completees += 1


def _proposer_beneficiaires(
    app: ApplicationSociete, beneficiaires: list[BeneficiaireAudio]
) -> None:
    """Les bénéficiaires effectifs entendus deviennent des PROPOSITIONS.

    Jamais des fiches : créer une personne physique sans que personne l'ait
    voulu ferait entrer au CRM un homonyme, un associé cité en passant ou
    un prénom mal transcrit - et cette personne-là porterait ensuite une
    conformité, un feuillet assureur et une pièce d'identité à réclamer.
    Le conseiller confirme, et c'est la confirmation qui crée.

    UN NOM SUFFIT À PROPOSER, une part seule ne suffit pas : « 60 % pour
    mon associé » ne nomme personne.
    """
    for item in beneficiaires:
        nom = (item.nom or "").strip()
        if not nom:
            continue
        prenom = (item.prenom or "").strip()
        part = _texte_libre(item.partDetenue)
        # Le texte que le conseiller LIT dans le bandeau : identité d'abord,
        # part ensuite, le reste seulement s'il est connu.
        morceaux = [f"{prenom} {nom.upper()}".strip()]
        if part:
            morceaux.append(f"{part} %")
        if item.dateNaissance:
            morceaux.append(str(item.dateNaissance).strip())
        app.beneficiaires.append(
            {
                "valeur": " · ".join(morceaux),
                "charge": {
                    "nom": nom,
                    "prenom": prenom or None,
                    "date_naissance": (item.dateNaissance or "").strip() or None,
                    "lieu_naissance": (item.lieuNaissance or "").strip() or None,
                    "part_detenue": part or None,
                },
            }
        )


def appliquer_analyse_societe(
    donnees: dict,
    resultat: ResultatExtractionSociete,
    ecartees: set[tuple[str, str]] = frozenset(),
) -> ApplicationSociete:
    """Applique une extraction société au JSONB d'une fiche société.

    `donnees` est un `DonneesSociete` (blocs 03 à 06), muté en place, jamais
    un bilan de particulier : c'est toute la raison d'être de ce second
    chemin.
    """
    app = ApplicationSociete(donnees=donnees)
    # Les règles scalaires sont EXACTEMENT celles de la fiche physique : on
    # réutilise leur implémentation plutôt que de la réécrire, en lui
    # passant un porteur compatible.
    porteur = Application(donnees=donnees)
    _appliquer_scalaires(porteur, resultat.champs, ecartees)
    _appliquer_listes(porteur, resultat.listes, CHAMPS_SOCIETE_LISTES, ecartees)
    app.propositions.extend(porteur.propositions)

    for ligne in resultat.observations.tresorerie:
        _completer_tableau(
            app, "tresorerie", "support", ligne.support,
            {
                "etablissement": (ligne.etablissement or "").strip(),
                "montant": _texte_montant(ligne.montant),
                "rendement": _texte_libre(ligne.rendement),
                "echeance": (ligne.echeance or "").strip(),
            },
        )
    for ligne in resultat.observations.dettes:
        _completer_tableau(
            app, "dettes", "concours", ligne.concours,
            {
                "etablissement": (ligne.etablissement or "").strip(),
                "crd": _texte_montant(ligne.crd),
                "taux": _texte_libre(ligne.taux),
                "echeance": (ligne.echeance or "").strip(),
                "mensualite": _texte_montant(ligne.mensualite),
            },
        )
    _proposer_beneficiaires(app, resultat.observations.beneficiaires)
    # LE PORTRAIT VAUT AUSSI POUR UNE SOCIÉTÉ. L'onglet Rendez-vous d'une morale porte la
    # même carte que celui d'une physique ; sans cette écriture, elle serait montée pour ne
    # jamais rien recevoir. Même clé, même fusion additive : seules les puces absentes
    # s'ajoutent, ce qui a été noté à un rendez-vous précédent ne disparaît pas.
    app.connaissance_client = resultat.connaissance
    if resultat.connaissance.strip():
        donnees["connaissanceClient"] = _fusionner_connaissance(
            str(donnees.get("connaissanceClient") or ""), resultat.connaissance
        )
    return app
