"""Contrôle de conformité au dépôt public.

Le client dépose sa pièce et lit tout de suite ce que le contrôle en dit
(une face de carte d'identité qui manque). Aucune lecture du contenu : le
contrôle n'oppose AUCUN refus, il compte des faces (`conformite_pieces`).
Les verdicts partent avec l'accusé de dépôt et se relisent sur la page
publique.

Ce module est le SEUL point d'attache du portail au module de conformité
(`services/conformite_pieces.py`) : un seul endroit à relire quand ce module
bouge.
"""

import logging
import uuid
from typing import Any

import sqlalchemy as sa

from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.services.conformite_pieces import (
    CODE_FACE_MANQUANTE,
    CODE_SANS_CONCLUSION,
    TEXTE_SANS_CONCLUSION,
    analyser_et_controler,
)

journal = logging.getLogger(__name__)

# Ordre d'affichage des verdicts d'une pièce : le plus grave d'abord (le
# client lit la ligne rouge avant l'ambre), puis le code, pour que deux
# lectures de la même page rendent la même liste.
RANG_GRAVITE = {"bloquant": 0, "avertissement": 1, "information": 2}


def dire_l_abstention(session: Any, piece: Any) -> None:
    """Écrit « contrôle sans conclusion » sur une pièce qu'on n'a pas pu
    compter (PDF illisible dans la borne) : sans verdict, elle se lirait
    « rien à signaler » sur la fiche."""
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


def persister_verdicts(session: Any, piece: Any, contenu: bytes) -> list[Any]:
    """Enregistre les verdicts de la pièce ACCEPTÉE (elle doit être flushée).

    SAVEPOINT : une écriture qui casse laisse sinon la transaction du dépôt
    avortée, et le commit qui suit ferait perdre la pièce elle-même. Une
    erreur ici ne remet jamais le dépôt en cause : elle est journalisée."""
    try:
        with session.begin_nested():
            return analyser_et_controler(session, piece, contenu)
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
    modele = VerdictPiece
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
