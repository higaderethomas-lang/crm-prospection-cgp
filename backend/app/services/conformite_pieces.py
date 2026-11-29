"""Conformité d'une pièce déposée : les règles.

**Aucune lecture du contenu.** La lecture automatique des pièces (MRZ,
couche texte, OCR) ne fait pas partie de ce CRM : rien n'est lu d'une pièce,
donc rien n'en est conclu. Deux verdicts seulement, et ce sont des FAITS :

- `cni_face_manquante` : le dossier ne porte qu'une face de pièce d'identité
  (compte STRUCTUREL : pages d'un PDF, une face par image, autres pièces
  d'identité au dossier) ;
- `controle_sans_conclusion` : rien n'a pu être vérifié. Il se dit, pour
  qu'une pièce sans verdict ne se lise pas « rien à signaler ».

**Un CODE stable par règle, le texte n'est que de l'affichage.** Le code vit
en base, il se compte ; `texte_cgp` et `texte_client` se réécrivent
librement. `texte_client` vaut None quand il n'y a rien à redemander au
client.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece

Gravite = Literal["bloquant", "avertissement", "information"]

TYPE_IDENTITE = "piece_identite"

# Une carte d'identité (comme un titre de séjour) porte son état civil d'un
# côté et sa MRZ de l'autre : il en faut DEUX faces. Un passeport se suffit de
# sa page photo, d'où un avertissement et jamais un refus.
FACES_CARTE_IDENTITE = 2

CODE_FACE_MANQUANTE = "cni_face_manquante"

# `information` et non `avertissement` : rien n'est demandé au conseiller.
# Aucun `texte_client` : la pièce du client est bien arrivée.
CODE_SANS_CONCLUSION = "controle_sans_conclusion"
TEXTE_SANS_CONCLUSION = (
    "Contrôle sans conclusion : le contenu des pièces n'est pas lu "
    "automatiquement ; rien n'y a été vérifié."
)

# Types déclarés qui ne prétendent rien.
_TYPES_MUETS = frozenset({"autre", ""})


@dataclass(frozen=True)
class Verdict:
    """Un point de contrôle rendu sur une pièce.

    `code` : l'identité stable de la règle. `gravite` : « avertissement »
    appelle l'arbitrage du CGP, « information » ne demande rien.
    `texte_cgp` : ce que lit le conseiller. `texte_client` : la phrase
    adressée au client, ou None. `champ` : le champ de la fiche visé, s'il y
    en a un."""

    code: str
    gravite: Gravite
    texte_cgp: str
    texte_client: str | None = None
    champ: str | None = None


def _type_declare(piece: Any) -> str | None:
    """Le type annoncé au dépôt : l'id fin du référentiel, sinon l'enum CGP."""
    declare = getattr(piece, "type_piece", None) or getattr(piece, "type", None)
    return None if (declare or "") in _TYPES_MUETS else declare


def est_piece_identite(piece: Any) -> bool:
    return _type_declare(piece) == TYPE_IDENTITE


def compter_faces(contenu: bytes, mime: str) -> int | None:
    """Combien de FACES ce fichier porte : autant que de pages pour un PDF,
    une pour une image. None quand on ne sait pas compter (format inconnu,
    PDF illisible). Rien n'est lu du contenu."""
    mime = (mime or "").lower()
    if "pdf" in mime:
        import pypdfium2

        try:
            document = pypdfium2.PdfDocument(contenu)
        except Exception:  # noqa: BLE001 - pdfium lève large sur un PDF cassé
            return None
        try:
            return len(document)
        finally:
            document.close()
    if mime.startswith("image/"):
        return 1
    return None


def _face_manquante(faces: int | None) -> list[Verdict]:
    """Une carte d'identité déposée à moitié. AVERTISSEMENT et non
    blocage : un recto seul n'est pas une pièce fausse, et une photo de
    passeport se compte comme une face de carte. `faces` nul : on ne conclut
    pas."""
    if faces is None or faces >= FACES_CARTE_IDENTITE:
        return []
    return [
        Verdict(
            code=CODE_FACE_MANQUANTE,
            gravite="avertissement",
            texte_cgp=(
                "Une seule face reçue pour la pièce d'identité : le recto ou "
                "le verso manque (sauf passeport)."
            ),
            texte_client=(
                "Nous n'avons reçu qu'une seule face de votre pièce "
                "d'identité : s'il s'agit d'une carte d'identité, déposez "
                "aussi l'autre face. Un passeport se dépose en une seule "
                "page."
            ),
        )
    ]


def controler(faces_identite: int | None = None) -> list[Verdict]:
    """Tous les verdicts d'une pièce. Fonction PURE. `faces_identite` : le
    nombre de faces de pièce d'identité que porte le dossier, celle-ci
    comprise (nul = pas une pièce d'identité, ou on ne sait pas compter)."""
    return _face_manquante(faces_identite) or [
        Verdict(
            code=CODE_SANS_CONCLUSION,
            gravite="information",
            texte_cgp=TEXTE_SANS_CONCLUSION,
        )
    ]


def faces_identite_au_dossier(
    session: SessionSql, piece: PieceDossier, contenu: bytes
) -> int | None:
    """Combien de faces de pièce d'identité le dossier porte, `piece` comprise.

    Les pages du fichier qu'on tient, plus une face par AUTRE pièce
    d'identité déjà au dossier (le client photographie chaque côté). Un
    minorant suffit : la question posée est « atteint-on deux faces ? ».

    None quand ce n'est pas une pièce d'identité ou qu'on ne sait pas
    compter."""
    if not est_piece_identite(piece):
        return None
    faces = compter_faces(contenu, piece.mime)
    if faces is None:
        return None
    autres = session.execute(
        sa.select(sa.func.count(PieceDossier.id)).where(
            PieceDossier.personne_id == piece.personne_id,
            PieceDossier.id != piece.id,
            PieceDossier.supprime_le.is_(None),
            # Deux branches et non un COALESCE : `type` est un type énuméré
            # Postgres, il ne se mélange pas au texte de `type_piece`.
            sa.or_(
                PieceDossier.type_piece == TYPE_IDENTITE,
                sa.and_(
                    PieceDossier.type_piece.is_(None),
                    PieceDossier.type == TYPE_IDENTITE,
                ),
            ),
        )
    ).scalar_one()
    return faces + autres


def oublier_faces_manquantes(session: SessionSql, personne_id: uuid.UUID) -> None:
    """Efface le verdict `cni_face_manquante` de TOUT le dossier dès qu'une
    seconde face arrive : il dit que le DOSSIER n'a qu'une face, il est donc
    faux partout, y compris sur la pièce déposée en premier. Une pièce qui
    perd ainsi son seul verdict reprend l'abstention, pour ne pas se lire
    « rien à signaler »."""
    pieces = set(
        session.execute(
            sa.delete(VerdictPiece)
            .where(
                VerdictPiece.personne_id == personne_id,
                VerdictPiece.code == CODE_FACE_MANQUANTE,
            )
            .returning(VerdictPiece.piece_id)
        ).scalars()
    )
    if not pieces:
        return
    avec_verdict = set(
        session.execute(
            sa.select(VerdictPiece.piece_id).where(VerdictPiece.piece_id.in_(pieces))
        ).scalars()
    )
    for piece in session.execute(
        sa.select(PieceDossier).where(
            PieceDossier.id.in_(pieces - avec_verdict),
            PieceDossier.supprime_le.is_(None),
        )
    ).scalars():
        session.add(
            VerdictPiece(
                piece_id=piece.id,
                personne_id=piece.personne_id,
                code=CODE_SANS_CONCLUSION,
                gravite="information",
                texte_cgp=TEXTE_SANS_CONCLUSION,
            )
        )


def analyser_et_controler(
    session: SessionSql, piece: PieceDossier, contenu: bytes
) -> list[Verdict]:
    """Verdicts de la pièce, persistance idempotente : ils sont REMPLACÉS,
    jamais accumulés (un ÉTAT recalculable, pas un journal)."""
    faces = faces_identite_au_dossier(session, piece, contenu)
    verdicts = controler(faces)
    if faces is not None and faces >= FACES_CARTE_IDENTITE:
        oublier_faces_manquantes(session, piece.personne_id)
    session.execute(sa.delete(VerdictPiece).where(VerdictPiece.piece_id == piece.id))
    for verdict in verdicts:
        session.add(
            VerdictPiece(
                piece_id=piece.id,
                personne_id=piece.personne_id,
                code=verdict.code,
                gravite=verdict.gravite,
                texte_cgp=verdict.texte_cgp,
                texte_client=verdict.texte_client,
                champ=verdict.champ,
            )
        )
    piece.analyse_le = datetime.now(timezone.utc)
    session.flush()
    return verdicts


def verdicts_par_piece(
    session: SessionSql, piece_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[VerdictPiece]]:
    """Les verdicts des pièces données, groupés, en UNE requête, par gravité
    décroissante."""
    if not piece_ids:
        return {}
    lignes = session.execute(
        sa.select(VerdictPiece)
        .where(VerdictPiece.piece_id.in_(piece_ids))
        .order_by(VerdictPiece.piece_id, VerdictPiece.calcule_le, VerdictPiece.id)
    ).scalars()
    ordre = {"bloquant": 0, "avertissement": 1, "information": 2}
    groupes: dict[uuid.UUID, list[VerdictPiece]] = {}
    for ligne in lignes:
        groupes.setdefault(ligne.piece_id, []).append(ligne)
    for verdicts in groupes.values():
        verdicts.sort(key=lambda v: ordre.get(v.gravite, 9))
    return groupes
