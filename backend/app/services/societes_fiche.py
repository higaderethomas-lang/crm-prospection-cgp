"""Les sociétés de l'audit du dirigeant, telles que la fiche les stocke
(`donnees.societes[]`).

Le lien de détention (`detenuPar`) est l'IDENTIFIANT d'une autre société de
la liste. L'écran remet « en direct » celles qui désignaient une société
retirée ; l'API fait de même, sans quoi supprimer la holding par l'API
laisserait `detenuPar` orphelin sur les filiales : un noeud fantôme dans le
schéma, une case vide dans le tableau, et rien ne le dirait.

Une société peut porter PLUSIEURS liens :
le principal (`detenuPar` / `parts`) et `autresDetenteurs[]`, chacun avec
son pourcentage. Même règle pour tous : un détenteur absent de la liste
redevient « en direct ».
"""

import re
from dataclasses import dataclass
from typing import Any, NamedTuple, Sequence

from app.services.montants import depuis_saisie, sans_milliers
from app.services.noms import nom_famille, prenom_affiche

#: Jumelle de la regex de `pourcentage` (`lib/groupe-societes`).
_PART_LISIBLE = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)")

PREFIXE_MEMBRE = "personne:"


class Detenteur(NamedTuple):
    """Une RACINE du schéma de détention : la personne physique qui détient
    « en direct », ou le foyer entier quand la détention est commune."""

    # « personne:<uuid> », « foyer », ou « dirigeant » faute de membre connu.
    cle: str
    # « Pascal LAMBERT » ; pour le foyer, ce que la couverture du bilan nomme.
    libelle: str

    @property
    def est_foyer(self) -> bool:
        return self.cle == "foyer"


def _affichage(prenom: str, nom: str) -> str:
    return f"{prenom_affiche(prenom)} {nom_famille(nom)}".strip()


def libelle_foyer(membres: Sequence[tuple[str, str]]) -> str:
    """« Géraldine et Pierre VASSEUR » quand le nom est le même, les deux noms
    complets sinon. Un couple non marié ne partage pas forcément son nom, et
    « Géraldine et Pierre VASSEUR » serait alors un faux sur la couverture.
    Règle unique, lue par la couverture du bilan et par la racine « foyer »
    du schéma de détention."""
    if not membres:
        return ""
    if len(membres) == 1:
        return _affichage(*membres[0])
    noms = {nom_famille(nom) for _, nom in membres}
    if len(noms) == 1:
        prenoms = " et ".join(prenom_affiche(prenom) for prenom, _ in membres if prenom)
        return f"{prenoms} {noms.pop()}".strip()
    return " et ".join(_affichage(prenom, nom) for prenom, nom in membres)


@dataclass(frozen=True)
class Detenteurs:
    """Qui peut détenir « en direct » sur cette fiche : les membres du foyer,
    LE PORTEUR DU DOCUMENT EN TÊTE, et le foyer lui-même.

    Si le schéma et le tableau du bilan partaient tous deux du premier
    membre, la société du conjoint (`attribution: personne2`) s'imprimerait
    comme détenue par lui, sur un document signé.
    L'`attribution` d'une société dit à qui elle est ; c'est elle
    qui désigne la racine, même règle que `bilan_revenus` pour un revenu.
    """

    membres: tuple[Detenteur, ...]
    foyer: Detenteur

    @classmethod
    def des_membres(cls, membres: Sequence[tuple[str, str, str]]) -> "Detenteurs":
        """`(personne_id, prenom, nom)` par membre, porteur en tête."""
        return cls(
            membres=tuple(
                Detenteur(f"{PREFIXE_MEMBRE}{personne_id}", _affichage(prenom, nom))
                for personne_id, prenom, nom in membres
            ),
            foyer=Detenteur("foyer", libelle_foyer([(p, n) for _, p, n in membres])),
        )

    def racine_de(self, societe: dict[str, Any]) -> Detenteur:
        """La racine d'une société : le membre que son `attribution` désigne,
        le foyer quand elle est commune ou qu'on ne sait pas trancher
        (« on ne devine jamais »). Seul, un membre détient tout."""
        if len(self.membres) <= 1:
            return self.membres[0] if self.membres else SANS_DETENTEUR.foyer
        attribution = str(societe.get("attribution") or "")
        if attribution == "personne1":
            return self.membres[0]
        if attribution == "personne2":
            return self.membres[1]
        for membre in self.membres:
            if membre.cle == attribution:
                return membre
        return self.foyer

    def rang_de(self, racine: Detenteur) -> int:
        """L'ordre des racines sur la rangée du haut : les membres dans
        l'ordre du foyer, le foyer en dernier."""
        for rang, membre in enumerate(self.membres):
            if membre.cle == racine.cle:
                return rang
        return len(self.membres)


# Aucune personne connue (variables rendues sans fiche) : une racine muette,
# « En direct » sans nom, comme avant.
SANS_DETENTEUR = Detenteurs(membres=(), foyer=Detenteur("dirigeant", ""))


def detentions(societe: dict[str, Any]) -> list[dict[str, str]]:
    """Tous les liens de détention d'une société, le principal en tête :
    `[{"detenuPar": id ou "", "parts": "95"}, ...]`. C'est la lecture que le
    schéma et les tableaux partagent avec `lib/groupe-societes` du front."""
    liens = [
        {
            "detenuPar": str(societe.get("detenuPar") or ""),
            "parts": str(societe.get("parts") or ""),
        }
    ]
    for autre in societe.get("autresDetenteurs") or []:
        if not isinstance(autre, dict):
            continue
        liens.append(
            {
                "detenuPar": str(autre.get("detenuPar") or ""),
                "parts": str(autre.get("parts") or ""),
            }
        )
    return liens


def part_saisie(valeur: Any) -> float:
    """Un pourcentage saisi (« 95 », « 95 % », « 33,3 ») en nombre : le signe
    se retire avant la lecture du montant, comme `pourcentage` du front
    (`lib/groupe-societes`). Sans lui, « 95 % » vaudrait 0 et le bilan
    imprimé compterait la société entière."""
    if isinstance(valeur, str):
        # Une part ENTIÈRE ou rien, comme la regex de `pourcentage` : « 1_0 »
        # ou « 10 abc » ne sont pas des parts et valent 0 des deux côtés.
        sans_signe = re.sub(r"\s|%", "", valeur)
        if not _PART_LISIBLE.fullmatch(sans_milliers(sans_signe).replace(",", ".")):
            return 0.0
        return depuis_saisie(sans_signe)
    return depuis_saisie(valeur)


def part_directe(societe: dict[str, Any]) -> float | None:
    """Le pourcentage détenu EN DIRECT par le foyer, somme des liens sans
    `detenuPar` : c'est lui, et lui seul, que la quote-part du patrimoine
    professionnel lit (les niveaux ne s'additionnent pas).
    Ce qui est détenu via une holding est déjà dans la valorisation de
    celle-ci. `None` sans aucun lien direct ; `0.0` quand les liens directs
    existent mais qu'aucun pourcentage n'est saisi (« pas dit », que
    l'appelant lit comme la société entière)."""
    directs = [lien for lien in detentions(societe) if not lien["detenuPar"]]
    if not directs:
        return None
    return sum(part_saisie(lien["parts"]) for lien in directs if lien["parts"].strip())


def _liens_de(societe: dict[str, Any]) -> list[dict[str, Any]]:
    """Les dictionnaires qui PORTENT un lien, le principal (la société
    elle-même) en tête : c'est sur eux qu'on écrit."""
    return [societe] + [
        autre for autre in (societe.get("autresDetenteurs") or [])
        if isinstance(autre, dict)
    ]


def nettoyer_detentions(donnees: dict[str, Any]) -> dict[str, Any]:
    """Rend `detenuPar` à « en direct » (vide) quand il désigne une société
    absente de la liste, la société elle-même, ou quand il FERME UN CYCLE ;
    les liens complémentaires suivent la même règle. Ne touche à rien
    d'autre, et rend le dictionnaire reçu.

    Le cycle : l'écran refuse à la saisie qu'une descendante se propose
    comme détentrice de son aïeule (`detientEnAmont`), mais l'API pourrait
    recevoir `a détenue par b, b détenue par a`, et ni
    le tableau ni le schéma ne savent dessiner une boucle. Dans l'ordre de
    la liste, le premier lien dont le détenteur descend déjà de la société
    est celui qui ferme la boucle : il redevient « en direct », l'autre
    reste. Une règle et non un refus (422) : la fiche s'enregistre toute
    seule toutes les deux secondes, un refus la laisserait sans sauvegarde.
    """
    societes = donnees.get("societes")
    if not isinstance(societes, list):
        return donnees
    par_id = {
        s.get("id"): s for s in societes if isinstance(s, dict) and s.get("id")
    }
    for societe in societes:
        if not isinstance(societe, dict):
            continue
        for lien in _liens_de(societe):
            detenteur = lien.get("detenuPar")
            if detenteur and (detenteur not in par_id or detenteur == societe.get("id")):
                lien["detenuPar"] = ""

    def descend_de(candidat: str, cible: str) -> bool:
        """`cible` est-elle en amont de `candidat`, par n'importe quel lien ?"""
        vus: set[str] = set()
        a_visiter = [candidat]
        while a_visiter:
            courant = a_visiter.pop()
            if courant in vus:
                continue
            vus.add(courant)
            if courant == cible:
                return True
            a_visiter.extend(
                lien.get("detenuPar")
                for lien in _liens_de(par_id.get(courant) or {})
                if lien.get("detenuPar")
            )
        return False

    for societe in societes:
        if not isinstance(societe, dict) or not societe.get("id"):
            continue
        for lien in _liens_de(societe):
            detenteur = lien.get("detenuPar")
            if detenteur and descend_de(detenteur, societe["id"]):
                lien["detenuPar"] = ""
    return donnees


# Les cases qui font qu'une ligne DIT quelque chose, par tableau de la fiche
# société : la trésorerie (bloc 04) et les dettes (bloc 05). Le libellé de la
# ligne (support, concours) n'en fait pas partie : seul, il ne dit rien de la
# société. Mêmes listes qu'à l'écran (`components/societe/donnees.ts`).
_CASES_PAR_TABLEAU = {
    "tresorerie": ("etablissement", "montant", "rendement", "echeance"),
    "dettes": ("etablissement", "crd", "taux", "echeance", "mensualite"),
}


def epurer_lignes_vides(donnees: dict[str, Any]) -> dict[str, Any]:
    """Retire de `tresorerie` et de `dettes` (blocs 04 et 05, fiche société)
    les lignes qui ne portent aucune valeur.

    Pas de trous, et surtout pas de lignes vides dans l'export PDF. Les
    supports et les dettes se saisissent un par un (bouton « + »). Les fiches
    anciennes portent les grilles du PDF - sept supports, neuf concours -,
    presque toutes vides, et
    c'est ICI qu'elles se reprennent, à la première écriture : une ligne sans
    aucune case saisie n'apprend rien, elle sort. Tout ce qui a été saisi
    reste. Ne touche à rien d'autre, rend le dictionnaire reçu."""
    for cle, cases in _CASES_PAR_TABLEAU.items():
        lignes = donnees.get(cle)
        if not isinstance(lignes, list):
            continue
        donnees[cle] = [
            ligne
            for ligne in lignes
            if isinstance(ligne, dict)
            and any(str(ligne.get(case) or "").strip() for case in cases)
        ]
    return donnees
