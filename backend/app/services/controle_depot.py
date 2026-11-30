"""Contrôle de conformité SYNCHRONE au dépôt public.

Le client final dépose sa pièce et apprend TOUT DE SUITE qu'elle ne va pas,
pour pouvoir la changer aussitôt. Une pièce PÉRIMÉE (ou au nom d'un tiers)
est REFUSÉE au dépôt : l'accepter ne servirait à rien. Les autres verdicts
partent avec l'accusé de dépôt et se relisent sur la page publique.

Le contrôle ne juge pas le seul fichier qui arrive : une carte d'identité se
dépose recto-verso, en un PDF de deux pages ou en deux envois, et le compte
des faces se fait donc sur le DOSSIER (`_faces_identite`,
`identite_incomplete`). D'où la session en entrée, qui ne sert qu'à lire.

DOCTRINE DE PRUDENCE, impérative et testée. On ne refuse QUE sur une
lecture SÛRE : lecture impossible, champ manquant, doute, analyse en
erreur, tout cela ACCEPTE la pièce. Un mauvais document accepté se
rattrape chez le CGP (verdicts de la fiche, il rappelle le client) ; un
client refusé à tort n'a plus AUCUN moyen d'envoyer quoi que ce soit. Le
faux négatif est toujours préférable au faux positif.

Ce module est le SEUL point d'attache du portail au socle de conformité
(`services/lecture_pieces` et `services/conformite_pieces.py`) : un seul
endroit à relire quand ce socle bouge, et un seul endroit à monkeypatcher
dans les tests du portail.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

import sqlalchemy as sa

from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.services.conformite_pieces import (
    CODE_FACE_MANQUANTE,
    CODE_SANS_CONCLUSION,
    TEXTE_SANS_CONCLUSION,
    analyser_et_controler,
    controler,
    faces_identite_au_dossier,
)
from app.services.lecture_pieces import lire_piece

journal = logging.getLogger(__name__)

# Ordre d'affichage des verdicts d'une pièce : le plus grave d'abord (le
# client lit la ligne rouge avant l'ambre), puis le code, pour que deux
# lectures de la même page rendent la même liste.
RANG_GRAVITE = {"bloquant": 0, "avertissement": 1, "information": 2}

# `CODE_SANS_CONCLUSION` et `TEXTE_SANS_CONCLUSION` sont DÉFINIS PAR LE SOCLE
# et importés ici sous les mêmes noms : `conformite_pieces.controler` les rend
# lui-même, donc pour le dépôt du portail comme pour celui du conseiller.


@dataclass(frozen=True)
class Controle:
    """Le résultat du contrôle d'une pièce au moment du dépôt.

    `refus` non nul : la pièce ne doit RIEN laisser derrière elle (ni
    fichier, ni ligne). `verdicts` porte tous les verdicts du contrôle, y
    compris ceux qui ne s'adressent qu'au CGP.

    `a_conclu` : la lecture déterministe a rendu quelque chose. Faux = on
    ne sait rien de ce fichier, ni en bien ni en mal ; c'est ce que
    `persister_verdicts` écrit pour que l'écran ne le confonde pas avec
    « rien à signaler ».
    """

    verdicts: list[Any]
    refus: Any | None
    a_conclu: bool = True


def _aujourdhui() -> date:
    # Le jour de PARIS : le jour UTC jugerait la péremption d'une pièce
    # déposée entre minuit et deux heures sur la veille.
    from app.services.horloge import aujourdhui_paris

    return aujourdhui_paris()


# ---------------------------------------------------------------------------
# Le socle de conformité : dépendance DURE du portail. Pas d'import
# optionnel qui éteindrait les contrôles en silence : une absence doit
# casser au démarrage, jamais laisser passer une pièce périmée sans un mot.
# ---------------------------------------------------------------------------


def _lire_piece(contenu: bytes, mime: str, type_piece: str | None) -> Any | None:
    """Lecture DÉTERMINISTE locale : MRZ d'une CNI (clés de contrôle
    vérifiées), couche texte d'un PDF. Aucun réseau, aucun modèle : elle
    tient dans le temps d'une requête, sans clé Mistral. `None` = « je ne
    conclus pas » (et donc : on n'oppose rien au client)."""
    return lire_piece(contenu, mime, type_piece or "")


def _controler(
    piece: Any, lecture: Any, personne: Any, aujourdhui: date,
    faces_identite: int | None = None,
) -> list[Any]:
    return list(
        controler(piece, lecture, personne, aujourdhui, faces_identite)
    )


def _faces_identite(
    session: Any, piece: Any, lecture: Any, contenu: bytes
) -> int | None:
    """Combien de faces de pièce d'identité le dossier porte, celle-ci
    comprise. Compte structurel (pages du PDF, autres pièces d'identité au
    dossier), aucune lecture du contenu : c'est ce qui le rend possible sur
    la photo qu'on ne sait pas lire.

    SAVEPOINT : cette lecture est la seule requête que le contrôle émet
    avant que la pièce n'existe. Sans point de sauvegarde, une requête qui
    casse laisserait la transaction du dépôt avortée et le client perdrait
    sa pièce pour une question de comptage, exactement l'inverse de ce
    que ce module promet."""
    with session.begin_nested():
        return faces_identite_au_dossier(session, piece, lecture, contenu)


def _analyser_et_controler(session: Any, piece: Any, contenu: bytes) -> list[Any]:
    """Rejoue lecture + contrôle et PERSISTE les verdicts (`verdict_piece`).
    N'a de sens qu'une fois la pièce acceptée : elle doit exister en base."""
    return list(analyser_et_controler(session, piece, contenu))


def _modele_verdict() -> Any:
    """Le modèle des verdicts persistés : la page publique relit l'état
    d'une pièce déjà déposée sans relire son contenu."""
    return VerdictPiece


# ---------------------------------------------------------------------------
# Ce que le portail appelle.
# ---------------------------------------------------------------------------


def controler_au_depot(
    session: Any,
    piece: Any,
    contenu: bytes,
    personne: Any,
    aujourdhui: date | None = None,
) -> Controle:
    """Contrôle une pièce AVANT de l'enregistrer.

    `piece` est l'objet `PieceDossier` qu'on s'apprête à poser, pas encore
    ajouté à la session : rien n'est écrit tant que la pièce n'est pas
    acceptée. `session` ne sert qu'à LIRE : le dossier ne se juge pas sur
    le seul fichier qui arrive (une carte d'identité recto-verso peut
    arriver en deux envois).

    Prudence (voir l'en-tête du module) : sans lecture sûre, aucun refus.
    L'analyse qui casse est un incident interne, jamais un refus opposé au
    client : elle est journalisée et la pièce passe.
    """
    aujourdhui = aujourdhui or _aujourdhui()
    try:
        lecture = _lire_piece(contenu, piece.mime, piece.type_piece)
        faces = _faces_identite(session, piece, lecture, contenu)
        verdicts = _controler(piece, lecture, personne, aujourdhui, faces)
    except Exception:
        journal.exception("controle_depot: analyse en erreur, pièce acceptée")
        return Controle([], None, a_conclu=False)
    if lecture is None:
        # « Je ne conclus pas » : les verdicts éventuels (face manquante)
        # restent dits, mais aucun ne ferme la porte.
        return Controle(verdicts, None, a_conclu=False)
    refus = next((v for v in verdicts if v.gravite == "bloquant"), None)
    return Controle(verdicts, refus)


def dire_l_abstention(session: Any, piece: Any, verdicts: list[Any]) -> None:
    """Écrit « contrôle sans conclusion » quand le contrôle n'a RIEN dit.

    Une pièce sans verdict s'affiche « Contrôlée le ... : rien à signaler »,
    et cette phrase est vraie d'un document lu et conforme comme d'un
    fichier qu'on n'a pas su ouvrir. Rien n'est écrit dès qu'un verdict
    existe : la pièce dit alors déjà quelque chose, et l'abstention
    porterait sur ce qui n'a pas été lu, pas sur la pièce.

    C'EST UN FILET : `conformite_pieces.controler` rend lui-même ce verdict
    quand il s'abstient. Il sert encore quand la pièce n'est pas relue du
    tout (illisible dans la borne), quand une analyse a CASSÉ au contrôle
    (`Controle(a_conclu=False)`) et repasse sans rien dire, et quand le
    recalcul du conseiller ne lit rien."""
    if verdicts:
        return
    session.add(
        VerdictPiece(
            piece_id=piece.id,
            personne_id=piece.personne_id,
            code=CODE_SANS_CONCLUSION,
            gravite="information",
            texte_cgp=TEXTE_SANS_CONCLUSION,
            texte_client=None,
            champ=None,
        )
    )


def persister_verdicts(
    session: Any, piece: Any, contenu: bytes, a_conclu: bool = True
) -> list[Any]:
    """Enregistre les verdicts de la pièce ACCEPTÉE (elle doit être flushée).

    Rejoue la lecture déterministe : c'est local et rapide, et cela évite
    d'imposer au socle une API d'écriture séparée. Une erreur ici ne remet
    jamais le dépôt en cause : la pièce est déjà au dossier, le CGP la
    verra, l'analyse repassera dessus.

    D'où le SAVEPOINT : une écriture qui casse en cours de route laisse
    sinon la transaction du dépôt avortée, et le commit qui suit ferait
    perdre la pièce elle-même. Il suppose la convention du repo (seul le
    routeur commite) : un socle qui commiterait lui-même relâcherait ce
    point de sauvegarde sous nos pieds.

    `a_conclu` vient du contrôle qui précède (`Controle.a_conclu`) : faux, la
    pièce ne s'est pas laissé lire, et l'abstention s'écrit noir sur blanc
    plutôt que de se lire « rien à signaler » sur la fiche.
    """
    try:
        with session.begin_nested():
            verdicts = _analyser_et_controler(session, piece, contenu)
            if not a_conclu:
                dire_l_abstention(session, piece, verdicts)
            # La liste rendue ne porte PAS l'abstention : elle sert la
            # réponse au client, à qui cette phrase ne s'adresse pas.
            return verdicts
    except Exception:
        journal.exception("controle_depot: verdicts non persistés")
        return []


def identite_incomplete(session: Any, personne_id: uuid.UUID) -> bool:
    """Le dossier attend-il encore une face de pièce d'identité ?

    Lu sur l'ÉTAT déjà calculé (un verdict `cni_face_manquante` vivant),
    jamais recalculé : la page publique ne retélécharge aucun contenu.

    À quoi ça sert, et c'est le point le plus important : sans
    cela, la pièce d'identité sort des attendues dès le premier fichier
    (« une pièce non supprimée portant ce type_piece »), le
    sélecteur de type du portail ne la propose plus, et le client à qui on
    vient de réclamer l'autre face n'a plus AUCUN moyen de la déposer sous
    le bon type. On lui rouvre donc la case, et elle se referme quand la
    seconde face arrive.

    Une pièce supprimée par le CGP n'entretient rien : ses verdicts
    survivent à la suppression douce, le dossier non.
    """
    try:
        # SAVEPOINT, même raison que la relecture des verdicts : une
        # lecture qui casse ne doit pas avorter la transaction de la page.
        with session.begin_nested():
            return bool(
                session.execute(
                    sa.select(VerdictPiece.id)
                    .join(PieceDossier, PieceDossier.id == VerdictPiece.piece_id)
                    .where(
                        VerdictPiece.personne_id == personne_id,
                        VerdictPiece.code == CODE_FACE_MANQUANTE,
                        PieceDossier.supprime_le.is_(None),
                    )
                    .limit(1)
                ).first()
            )
    except Exception:
        journal.exception("controle_depot: état des faces illisible")
        return False


def verdict_client(verdict: Any) -> dict[str, str] | None:
    """Ce qu'un verdict DIT AU CLIENT, et rien d'autre : jamais `texte_cgp`,
    jamais le champ visé, jamais le nom du conseiller (un lien volé
    ne rend aucune donnée personnelle). Un verdict sans texte client ne
    sort pas du tout : il ne regarde que le CGP."""
    texte = getattr(verdict, "texte_client", None)
    if not texte:
        return None
    return {
        "code": verdict.code,
        "gravite": verdict.gravite,
        "texte": texte,
    }


def verdicts_clients(verdicts: list[Any]) -> list[dict[str, str]]:
    rendus = [v for v in (verdict_client(verdict) for verdict in verdicts) if v]
    rendus.sort(key=lambda v: (RANG_GRAVITE.get(v["gravite"], 9), v["code"]))
    return rendus


def verdicts_clients_par_piece(
    session: Any, piece_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[dict[str, str]]]:
    """Les verdicts déjà persistés, par pièce, en langue client :
    le client revient sur son lien et retrouve l'état de ce qu'il a envoyé.
    Aucune réanalyse : on relit ce que le dépôt (ou le CGP) a posé."""
    modele = _modele_verdict()
    if not piece_ids:
        return {}
    try:
        # SAVEPOINT : une lecture qui casse (table pas encore migrée) ne
        # doit pas avorter la transaction de la page, sinon le lien se
        # lirait « mort » pour une raison qui n'a rien à voir.
        with session.begin_nested():
            lignes = list(
                session.execute(
                    sa.select(modele).where(modele.piece_id.in_(piece_ids))
                ).scalars()
            )
    except Exception:
        journal.exception("controle_depot: verdicts illisibles, page rendue sans")
        return {}
    par_piece: dict[uuid.UUID, list[dict[str, str]]] = {}
    for verdict in lignes:
        rendu = verdict_client(verdict)
        if rendu is None:
            continue
        par_piece.setdefault(verdict.piece_id, []).append(rendu)
    for liste in par_piece.values():
        liste.sort(key=lambda v: (RANG_GRAVITE.get(v["gravite"], 9), v["code"]))
    return par_piece
