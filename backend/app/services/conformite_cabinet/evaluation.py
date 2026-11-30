"""Évaluation de la conformité du cabinet : statut de chaque ligne, contrôles
légaux sur les valeurs validées, formation par personne, score.

Seules les pièces `validee` comptent (aucune valeur lue n'est opposable sans le
geste du CGP). Une pièce d'un agrément non détenu n'apparaît pas : l'évaluation
part de `pieces_exigees(cabinet)`. `aujourdhui` est passé par l'appelant
(`aujourdhui_paris()`), le jour même de l'échéance reste valide.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.conformite_cabinet import PieceCabinet
from app.models.organisation import Cabinet, Utilisateur, UtilisateurCabinet
from app.services.assureurs import assureurs_actifs, nb_assureurs_actifs
from app.services.cadre_conseil import (
    RAISONS_COMBINAISON,
    combinaison,
    controler_cadre,
)
from app.services.conformite_cabinet.mappage import (
    HEURES_CARTE_T_TRIENNAL,
    HEURES_FORMATION,
    SEUILS_GARANTIE,
    SEUILS_RC_PRO,
    PieceExigee,
    agrements_detenus,
    bloc_de,
    pieces_exigees,
)
from app.services.conformite_cabinet.validation import normaliser_valeurs_tolerant, plus_mois
from app.services.horloge import aujourdhui_paris
from app.services.registre_orias import alertes_cabinet, inscription_rangee

STATUTS = ("conforme", "a_renouveler", "perime", "manquant", "non_conforme", "incomplet")

# Du pire au meilleur (règle de la ligne multiple).
_ORDRE_PIRE = ("manquant", "non_conforme", "perime", "incomplet", "a_renouveler", "conforme")

# Délai d'« à renouveler » : 60 jours, 61 (2 mois) pour l'attestation
# d'habilitation, qui porte la carte T.
JOURS_A_RENOUVELER = 60
JOURS_A_RENOUVELER_CARTE_T = 61

LIBELLES_BLOCS = {
    "socle": "Socle commun",
    "cif": "CIF",
    "coa": "COA",
    "carte_t": "Carte T",
    "conseil": "Catégorie et niveau de conseil",
}
_ORDRE_BLOCS = ("socle", "cif", "coa", "carte_t", "conseil")

ROLES_FORMES = ("titulaire", "conseiller")


@dataclass
class LigneEvaluee:
    code: str
    libelle: str
    statut: str
    raisons: list[str] = field(default_factory=list)
    piece_id: uuid.UUID | None = None
    depose_le: datetime | None = None
    date_expiration: date | None = None
    # Par personne ou partenaire : {"libelle", "statut", "raisons", "piece_id"} ;
    # toute entrée par personne (formation, casier) porte en plus
    # "utilisateur_id" (geste de dépôt, personne à prévenir), les conventions
    # "assureur_id" ; la formation porte "progression" (année en cours).
    detail: list[dict] = field(default_factory=list)


@dataclass
class BlocEvalue:
    code: str
    libelle: str
    lignes: list[LigneEvaluee]
    conformes: int
    total: int


@dataclass
class EvaluationCabinet:
    agrements: list[str]
    blocs: list[BlocEvalue]
    conformes: int
    total: int
    verdict: str  # "conforme" | "non_conforme" | "a_declarer"


def _nom_agrement(agrement: str) -> str:
    return agrement.upper().replace("_", " ")


def _montant(n: int) -> str:
    return f"{n:,}".replace(",", " ")


# Pièces de « moins de 3 mois » (socle commun), jugées au dépôt.
_MOINS_TROIS_MOIS = {"kbis": "Kbis", "casier_judiciaire": "Casier judiciaire"}

# Durée de validité par défaut, en mois, d'une pièce sans date d'expiration :
# un an à compter du document (et non le 31 décembre), un an pour Kbis et
# casier (rafraîchissement annuel). `permanente` : pas
# d'échéance.
_MOIS_VALIDITE = {"annuelle": 12, "expiration": 12}

# Pièces calées sur le calendrier de l'ORIAS : sans date de fin saisie ou lue,
# elles valent jusqu'au dernier jour de février de l'année qui suit le
# document. L'inscription se renouvelle au 1er mars, la demande se fait en
# janvier, sinon elle expire fin février (art. A.512-2 C. ass., arrêté du 9
# juin 2016) ; RC pro et garantie financière se reconduisent au 1er janvier
# (R.512-14 II) et les associations exigent une RC valable au 28 février
# N+1 ; leurs campagnes d'adhésion courent jusqu'à fin février. Sans cette
# règle, une attestation de septembre resterait conforme jusqu'en septembre
# suivant, sans alerte en janvier.
# raccourci: une attestation de janvier-février N, antérieure au
# renouvellement du 1er mars N, est lue valable jusqu'en février N+1 (un an
# de trop au plus). Upgrade : lire la date de fin sur l'attestation.
_FIN_FEVRIER_SUIVANT = frozenset(
    {"attestation_orias", "rc_pro", "garantie_financiere", "adhesion_association"}
)


def _fin_fevrier(annee: int) -> date:
    return date(annee, 3, 1) - timedelta(days=1)


def _jour_de_depot(piece: PieceCabinet) -> date:
    """Jour de validation (sinon de dépôt) à Paris, jamais `.date()` UTC."""
    return aujourdhui_paris(piece.valide_le or piece.depose_le)


def controles_legaux(
    code: str,
    valeurs: dict,
    cabinet: Cabinet,
    agrements: list[str],
    aujourdhui: date,
    date_document: date | None = None,
    date_depot: date | None = None,
) -> list[str]:
    """Raisons de non-conformité (français) d'une pièce validée ; vide si elle tient.
    `date_document` : le Kbis et le casier se jugent sur leur date, pas sur
    leurs valeurs, et AU DÉPÔT (`date_depot`, `aujourdhui` à défaut : la
    lecture est le dépôt), pas aujourd'hui."""
    raisons: list[str] = []
    if code == "rc_pro":
        for a in agrements:
            if a not in SEUILS_RC_PRO:
                continue
            sinistre, annee = SEUILS_RC_PRO[a]
            for cle, seuil, sens in (
                ("montant_sinistre", sinistre, "par sinistre"),
                ("montant_annee", annee, "par an"),
            ):
                lu = valeurs.get(cle)
                if lu is None:
                    raisons.append(f"Garantie {sens} non renseignée ({_nom_agrement(a)})")
                elif lu < seuil:
                    raisons.append(
                        f"Garantie {_montant(int(lu))} € {sens} < {_montant(seuil)} € exigés "
                        f"({_nom_agrement(a)})"
                    )
    elif code == "garantie_financiere":
        lu = valeurs.get("montant")
        for a in agrements:
            seuil = SEUILS_GARANTIE.get(a)
            if seuil is None:
                continue
            if lu is None:
                raisons.append(f"Montant de la garantie financière non renseigné ({_nom_agrement(a)})")
            elif lu < seuil:
                raisons.append(
                    f"Garantie financière {_montant(int(lu))} € < {_montant(seuil)} € exigés "
                    f"({_nom_agrement(a)})"
                )
    elif code == "attestation_orias":
        # CIF et COA s'immatriculent à l'ORIAS (la carte T non) : une autre
        # catégorie lue ne compte pour rien.
        couvertes = {str(c).lower() for c in (valeurs.get("categories") or [])}
        for a in ("cif", "coa"):
            if a in agrements and a not in couvertes:
                raisons.append(f"Attestation ORIAS : catégorie {_nom_agrement(a)} absente")
        # Le registre lu à la validation (radié, COA supprimée) prime sur le papier.
        raisons += alertes_cabinet(inscription_rangee(valeurs), agrements)
    elif code in _MOINS_TROIS_MOIS:
        # Le Kbis d'un autre cabinet ne passe pas sans alerte. Un SIRET (14 chiffres) commence par le SIREN : 9 premiers chiffres.
        lu = re.sub(r"\D", "", str(valeurs.get("siren") or ""))[:9]
        fiche = re.sub(r"\D", "", cabinet.siren or "")[:9]
        if code == "kbis" and lu and fiche and lu != fiche:
            raisons.append(f"Kbis d'un autre SIREN ({lu} au lieu de {fiche})")
        depot = date_depot or aujourdhui
        if date_document is not None and date_document < plus_mois(depot, -3):
            raisons.append(f"{_MOINS_TROIS_MOIS[code]} de plus de 3 mois au dépôt")
    return raisons


def _expiration(piece_def: PieceExigee, piece: PieceCabinet) -> date | None:
    if piece.date_expiration is not None:
        return piece.date_expiration
    mois = _MOIS_VALIDITE.get(piece_def.echeance)
    if mois is None:
        return None
    base = piece.date_document or aujourdhui_paris(piece.depose_le)
    if piece_def.code in _FIN_FEVRIER_SUIVANT:
        return _fin_fevrier(base.year + 1)
    return plus_mois(base, mois)


def _statut_echeance(expiration: date | None, aujourdhui: date, delai: int) -> str:
    if expiration is None:
        return "conforme"
    if expiration < aujourdhui:
        return "perime"
    if (expiration - aujourdhui).days <= delai:
        return "a_renouveler"
    return "conforme"


def _pire(statuts: list[str]) -> str:
    return min(statuts, key=_ORDRE_PIRE.index)


def _evaluer_piece(
    piece_def: PieceExigee,
    piece: PieceCabinet | None,
    cabinet: Cabinet,
    exigeants: list[str],
    aujourdhui: date,
) -> tuple[str, list[str], date | None]:
    if piece is None:
        return "manquant", [], None
    valeurs, illisibles = normaliser_valeurs_tolerant(piece.valeurs or {})
    raisons = ["Montant illisible, à vérifier"] if illisibles else []
    raisons += controles_legaux(
        piece_def.code, valeurs, cabinet, exigeants, aujourdhui, piece.date_document,
        _jour_de_depot(piece),
    )
    expiration = _expiration(piece_def, piece)
    if raisons:
        return "non_conforme", raisons, expiration
    delai = (
        JOURS_A_RENOUVELER_CARTE_T
        if piece_def.code == "attestation_habilitation"
        else JOURS_A_RENOUVELER
    )
    return _statut_echeance(expiration, aujourdhui, delai), [], expiration


def _personnes(session: SessionSql, cabinet_id) -> list[tuple[uuid.UUID, str]]:
    """Utilisateurs actifs rattachés au cabinet comme titulaire ou conseiller."""
    return [(uid, f"{prenom} {nom}") for uid, prenom, nom in _personnes_detaillees(session, cabinet_id)]


def _personnes_detaillees(session: SessionSql, cabinet_id) -> list[tuple[uuid.UUID, str, str]]:
    """`(id, prénom, nom)` des mêmes personnes : le dépôt groupé cherche le nom
    de famille et le prénom séparément (une seule source)."""
    lignes = session.execute(
        sa.select(Utilisateur.id, Utilisateur.prenom, Utilisateur.nom)
        .join(UtilisateurCabinet, UtilisateurCabinet.utilisateur_id == Utilisateur.id)
        .where(
            UtilisateurCabinet.cabinet_id == cabinet_id,
            UtilisateurCabinet.role.in_(ROLES_FORMES),
            Utilisateur.actif.is_(True),
        )
        .order_by(Utilisateur.nom, Utilisateur.prenom)
    ).all()
    return [(uid, prenom, nom) for uid, prenom, nom in lignes]


def _partenaires(session: SessionSql, cabinet_id) -> list[tuple[uuid.UUID, str]]:
    """Assureurs actifs du cabinet (conventions à détenir)."""
    return [(a.id, a.nom) for a in assureurs_actifs(session, cabinet_id)]


def _heures_par_annee(pieces: list[PieceCabinet], uid, statut: str) -> dict[int, Decimal]:
    total: dict[int, Decimal] = {}
    for p in pieces:
        if p.utilisateur_id != uid or statut not in (p.statuts_couverts or []):
            continue
        annee = (p.date_document or aujourdhui_paris(p.depose_le)).year
        total[annee] = total.get(annee, Decimal(0)) + (p.heures or Decimal(0))
    return total


def _heures(h: Decimal) -> str:
    """« 4 », « 7.5 » : la colonne Numeric(6, 2) rend « 4.00 » avec `:g`."""
    return f"{h.normalize():f}"


# À partir de ce mois, une année en cours sous le seuil passe « à compléter ».
MOIS_A_COMPLETER = 10


def _formation_atteinte(agrement: str, par_annee: dict[int, Decimal], annee: int) -> tuple[bool, Decimal, Decimal | None]:
    """(atteinte, heures de l'année, heures sur trois ans pour la carte T sinon
    None). Carte T : 14 h dans l'année OU 42 h sur les trois années civiles
    finissant par `annee`."""
    h = par_annee.get(annee, Decimal(0))
    if h >= HEURES_FORMATION[agrement]:
        return True, h, None
    if agrement != "carte_t":
        return False, h, None
    triennal = sum((par_annee.get(a, Decimal(0)) for a in range(annee - 2, annee + 1)), Decimal(0))
    return triennal >= HEURES_CARTE_T_TRIENNAL, h, triennal


def _ligne_formation(
    agrement: str,
    personnes: list[tuple[uuid.UUID, str]],
    formations: list[PieceCabinet],
    aujourdhui: date,
) -> LigneEvaluee:
    """L'année JUGÉE est
    l'année civile précédente, obligation close (conforme ou incomplet, compte
    au score) ; l'année en cours s'affiche en progression dans le détail et,
    à partir du 1er octobre, sous le seuil, passe `a_renouveler` (« À
    compléter avant le 31/12 », compte conforme et alerte)."""
    seuil = HEURES_FORMATION[agrement]
    jugee = aujourdhui.year - 1
    courante = aujourdhui.year
    detail = []
    for uid, nom in personnes:
        par_annee = _heures_par_annee(formations, uid, agrement)
        ok, h, triennal = _formation_atteinte(agrement, par_annee, jugee)
        if ok:
            statut, raisons = "conforme", []
        else:
            statut = "incomplet"
            texte = f"{_heures(h)} h sur {seuil} h en {jugee}"
            if triennal is not None:
                texte += f" ({_heures(triennal)} h sur {HEURES_CARTE_T_TRIENNAL} h en trois ans)"
            raisons = [texte]
        en_cours_ok, h_courante, _ = _formation_atteinte(agrement, par_annee, courante)
        if ok and not en_cours_ok and aujourdhui.month >= MOIS_A_COMPLETER:
            statut, raisons = "a_renouveler", ["À compléter avant le 31/12"]
        detail.append(
            {"libelle": nom, "statut": statut, "raisons": raisons,
             "piece_id": None, "utilisateur_id": uid,
             "progression": f"{courante} : {_heures(h_courante)} h sur {seuil} h"}
        )
    atteints = sum(1 for d in detail if d["statut"] != "incomplet")
    # Français : singulier jusqu'à 1 inclus (« 0 personne », « 1 personne »).
    mot = "personne" if atteints < 2 else "personnes"
    libelle = (
        # « Carte T » et non « CARTE T » : la ligne et l'alerte se lisent.
        f"Formation {LIBELLES_BLOCS[agrement]} {jugee} : {atteints} {mot} sur {len(detail)} à {seuil} h"
    )
    if not detail:
        statut, raisons = "incomplet", ["Aucune personne rattachée au cabinet"]
    else:
        statut = _pire([d["statut"] for d in detail])
        raisons = [f"{d['libelle']} : {r}" for d in detail for r in d["raisons"]]
    return LigneEvaluee(f"formation_{agrement}", libelle, statut, raisons, detail=detail)


def _ligne_calculee(code: str, libelle: str, statut: str, raisons: list[str] | None = None) -> LigneEvaluee:
    return LigneEvaluee(code, libelle, statut, raisons or [])


def _lignes_conseil(session: SessionSql, cabinet: Cabinet) -> list[LigneEvaluee]:
    cat_orias = cabinet.categorie_orias_assurance
    cat = cabinet.categorie_courtier
    niveau = cabinet.niveau_conseil
    lignes = []
    declare = cat_orias is not None and cat is not None and niveau is not None
    lignes.append(
        _ligne_calculee(
            "cadre_declare",
            "Statut, catégorie et niveau de conseil déclarés",
            "conforme" if declare else "manquant",
        )
    )
    etat = combinaison(cat, niveau)
    if etat in RAISONS_COMBINAISON:
        lignes.append(
            _ligne_calculee(
                "combinaison", "Combinaison catégorie et niveau de conseil", "non_conforme",
                [RAISONS_COMBINAISON[etat]],
            )
        )
    else:
        lignes.append(
            _ligne_calculee(
                "combinaison", "Combinaison catégorie et niveau de conseil",
                "conforme" if etat == "possible" else "manquant",
            )
        )
    if cat in ("a", "b"):
        vide = nb_assureurs_actifs(session, cabinet.id) == 0
        lignes.append(
            _ligne_calculee(
                "assureurs_der", "Assureurs partenaires déclarés (document d'entrée en relation)",
                "manquant" if vide else "conforme",
            )
        )
    if cat == "c":
        lignes.append(
            _ligne_calculee(
                "assureurs_33_pct", "Assureurs de plus de 33 % du chiffre d'affaires",
                "conforme" if cabinet.assureurs_plus_33_pct else "manquant",
            )
        )
    if cat_orias == "mia":
        refus = controler_cadre(cat_orias, cat, niveau, bool(cabinet.evaluation_periodique_souscrite))
        raison = refus.get("categorie_courtier")
        lignes.append(
            _ligne_calculee(
                "cadre_mandant", "Cadre repris du courtier mandant",
                "non_conforme" if raison else "conforme", [raison] if raison else [],
            )
        )
    return lignes


def evaluer(session: SessionSql, cabinet: Cabinet, aujourdhui: date) -> EvaluationCabinet:
    detenus = agrements_detenus(cabinet)
    if not detenus:
        return EvaluationCabinet([], [], 0, 0, "a_declarer")

    validees = list(
        session.execute(
            sa.select(PieceCabinet)
            .where(PieceCabinet.cabinet_id == cabinet.id, PieceCabinet.etat == "validee")
            .order_by(PieceCabinet.depose_le)
        ).scalars()
    )
    # Dernière pièce validée par (type, personne, assureur) : l'index unique en
    # garantit une seule hors formation, `depose_le` départage sinon.
    index: dict[tuple, PieceCabinet] = {}
    for p in validees:
        index[(p.type_piece, p.utilisateur_id, p.assureur_id)] = p
    formations = [p for p in validees if p.type_piece == "formation"]
    personnes = _personnes(session, cabinet.id)

    par_bloc: dict[str, list[LigneEvaluee]] = {}

    def ajouter(bloc: str, ligne: LigneEvaluee) -> None:
        par_bloc.setdefault(bloc, []).append(ligne)

    for piece_def, exigeants in pieces_exigees(cabinet):
        if piece_def.code == "formation":
            for a in detenus:
                if a in exigeants:
                    ajouter(a, _ligne_formation(a, personnes, formations, aujourdhui))
            continue
        # Override : la traçabilité de l'analyse de marché est un contrôle de la
        # catégorie c, elle appartient au bloc « conseil » et non à celui de
        # l'agrément COA que `bloc_de` lui donnerait.
        bloc = "conseil" if piece_def.code == "analyse_marche" else bloc_de(exigeants, detenus, piece_def)

        if piece_def.par_personne or piece_def.par_partenaire:
            cibles = personnes if piece_def.par_personne else _partenaires(session, cabinet.id)
            detail = []
            for cible_id, nom in cibles:
                cle = (piece_def.code, cible_id if piece_def.par_personne else None,
                       None if piece_def.par_personne else cible_id)
                piece = index.get(cle)
                statut, raisons, _ = _evaluer_piece(piece_def, piece, cabinet, exigeants, aujourdhui)
                entree = {"libelle": nom, "statut": statut, "raisons": raisons,
                          "piece_id": piece.id if piece else None}
                if piece_def.par_partenaire:
                    # La convention se dépose par assureur : le front adresse le geste.
                    entree["assureur_id"] = cible_id
                else:
                    # Casier et toute pièce par personne : sans la personne, le
                    # front n'offre aucun geste de dépôt.
                    entree["utilisateur_id"] = cible_id
                detail.append(entree)
            if detail:
                statut = _pire([d["statut"] for d in detail])
                raisons = [f"{d['libelle']} : {r}" for d in detail for r in d["raisons"]]
            else:
                statut, raisons = "manquant", ["Aucune personne ou aucun partenaire à couvrir"]
            ajouter(bloc, LigneEvaluee(piece_def.code, piece_def.libelle, statut, raisons, detail=detail))
            continue

        piece = index.get((piece_def.code, None, None))
        statut, raisons, expiration = _evaluer_piece(piece_def, piece, cabinet, exigeants, aujourdhui)
        ajouter(
            bloc,
            LigneEvaluee(
                piece_def.code, piece_def.libelle, statut, raisons,
                piece.id if piece else None, piece.depose_le if piece else None,
                expiration if piece else None,
            ),
        )

    if "coa" in detenus:
        par_bloc.setdefault("conseil", [])
        # Lignes calculées en tête du bloc, avant `analyse_marche` (pièce).
        par_bloc["conseil"] = _lignes_conseil(session, cabinet) + par_bloc["conseil"]

    blocs = []
    for code in _ORDRE_BLOCS:
        lignes = par_bloc.get(code)
        if not lignes:
            continue
        conformes = sum(1 for l in lignes if l.statut in ("conforme", "a_renouveler"))
        blocs.append(BlocEvalue(code, LIBELLES_BLOCS[code], lignes, conformes, len(lignes)))
    conformes = sum(b.conformes for b in blocs)
    total = sum(b.total for b in blocs)
    return EvaluationCabinet(
        detenus, blocs, conformes, total, "conforme" if conformes == total else "non_conforme"
    )
