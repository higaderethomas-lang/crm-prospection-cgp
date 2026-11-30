"""Lecture des pièces déposées.

Deux familles vivent ici. Les outils communs de lecture (normalisation du
texte, ancrage des valeurs rendues par le modèle au texte lu) et la lecture
DÉTERMINISTE d'une pièce, exposée par ce paquet : zéro IA, zéro réseau.

Pourquoi une lecture déterministe : une carte d'identité PÉRIMÉE ou un
justificatif de domicile AU NOM DE QUELQU'UN D'AUTRE doivent se voir dès le
dépôt. Le contrôle se fait À L'INSTANT DU DÉPÔT (une pièce périmée y est
refusée). Un aller-retour chez un fournisseur d'OCR prend des dizaines de
secondes, coûte, peut tomber en panne et peut halluciner : on ne bloque pas
un client là-dessus. D'où une lecture locale, en quelques millisecondes,
dont les valeurs sont VÉRIFIÉES (clés de contrôle de la MRZ) ou lues sur des
ancres imprimées.

Doctrine, la même partout : **None veut dire « je ne conclus pas », jamais
« rien à signaler ».** Aucune valeur n'est devinée. Pas de lecture, pas de
verdict (cf. `app/services/conformite_pieces.py`) : l'IA prend le relais
pour proposer des champs au conseiller.

Répartition interne :

- `texte_pdf` : la couche texte d'un PDF (rien pour une image) ;
- `mrz` : la bande de lecture automatique d'une pièce d'identité, clés de
  contrôle comprises ;
- `justificatif` : titulaire, adresse et date d'émission d'une facture ou
  d'une quittance, par motifs de libellés ;
- `avis_imposition` : les rubriques de l'avis, lues sur la couche texte de
  l'avis natif d'impots.gouv.fr ;
- `nature_document` : ce que le document DIT ÊTRE, lu sur son titre. Il
  tranche avant le bloc d'adresse, et sait aussi nommer des documents
  qu'aucune case du référentiel n'accueille, pour ne pas les ranger faux.

La règle passe TOUJOURS avant l'IA : elle est gratuite, instantanée,
reproductible, et ne fait sortir aucun octet du serveur.
`services/mistral_ocr.py` ne prend le relais que sur ce que la règle n'a pas
conclu.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Literal

from app.services.lecture_pieces import justificatif as _justificatif
from app.services.lecture_pieces import mrz as _mrz
from app.services.lecture_pieces import nature_document as _nature
from app.services.lecture_pieces import texte_pdf as _texte_pdf
from app.services.lecture_pieces.avis_imposition import lire_avis_imposition

__all__ = ["LecturePiece", "compter_faces", "lire_piece", "lecture_en_json"]

# Les types de pièce que la lecture déterministe sait reconnaître par leur
# contenu. Ce sont les ids du référentiel des pièces : `type_lu` se compare
# directement au type déclaré au dépôt.
TYPE_IDENTITE = "piece_identite"
TYPE_DOMICILE = "justificatif_domicile"
TYPE_AVIS = "avis_imposition"


@dataclass(frozen=True)
class LecturePiece:
    """Ce qui a été lu sur la pièce, et par quel moyen.

    `source` dit la CONFIANCE : « mrz » est une lecture auto-vérifiée par
    des clés de contrôle, « texte » une lecture par ancres imprimées, plus
    faillible. Un champ nul n'a pas été lu ; il n'est jamais deviné.

    `type_declare` est le type annoncé au dépôt, `type_lu` celui que la
    pièce dit d'elle-même. Leur écart est un verdict à lui seul
    (`type_inattendu`) : c'est ainsi qu'on attrape un avis d'imposition
    déposé en case « justificatif de domicile ».
    """

    source: Literal["mrz", "texte"]
    type_lu: str
    type_declare: str | None = None
    # LA CERTITUDE DU TYPE : « sure » quand un signal de forme le prouve
    # (clés de la bande MRZ, revenu fiscal de référence de l'avis, intitulé
    # du document en tête) ; « probable » quand seul le bloc d'adresse, motif
    # large que tout papier nominatif déclenche, le suggère. Seule une
    # lecture sûre classe une pièce sans type ou dit un écart de type. Le nom
    # du fichier n'entre jamais ici.
    certitude: Literal["sure", "probable"] = "sure"
    # État civil (pièce d'identité).
    nom: str | None = None
    prenoms: str | None = None
    date_naissance: date | None = None
    date_expiration: date | None = None
    numero_document: str | None = None
    nationalite: str | None = None
    type_document: str | None = None
    # Domicile (justificatif).
    titulaire: str | None = None
    adresse: str | None = None
    code_postal: str | None = None
    ville: str | None = None
    date_document: date | None = None
    emetteur: str | None = None
    nature: str | None = None


def _code_postal_de(adresse: str | None) -> str | None:
    """Le code postal français d'une adresse lue (cinq chiffres isolés), ou
    None."""
    trouve = re.search(r"(?<!\d)\d{5}(?!\d)", adresse or "")
    return trouve.group(0) if trouve else None


def _emission_de_l_avis(date_etablissement: str | None, annee_revenus: int | None) -> date | None:
    """La date d'établissement lue, sinon sa borne vraie : l'avis des revenus
    N n'est jamais établi avant le 1er janvier N+1. Une borne plus ancienne
    que la vraie date ne rend jamais recevable un avis qui ne l'est pas."""
    try:
        return date.fromisoformat(str(date_etablissement or "")[:10])
    except ValueError:
        pass
    try:
        return date(int(annee_revenus) + 1, 1, 1) if annee_revenus else None
    except (TypeError, ValueError):
        return None


def compter_faces(contenu: bytes, mime: str) -> int | None:
    """Combien de FACES de pièce ce fichier porte.

    Une face, c'est un côté de document : le recto d'une carte, la page
    photo d'un passeport. Un PDF en porte autant que de pages, une image
    une seule (un téléphone photographie un côté à la fois).

    À NE PAS CONFONDRE AVEC LA LECTURE : rien n'est lu ici, rien n'est
    reconnu. Le compte est structurel, donc il se rend sur une photo comme
    sur un scan, là où `lire_piece` ne conclut pas. C'est ce qui permet de
    dire au client qu'il n'a envoyé qu'une face de sa carte d'identité
    alors qu'aucune MRZ n'a pu être décodée.

    None quand on ne sait pas compter (format inconnu, PDF illisible) : la
    règle qui s'appuie dessus se tait alors, comme partout ici.
    """
    if "pdf" in (mime or "").lower():
        return _texte_pdf.compter_pages(contenu, mime)
    if (mime or "").lower().startswith("image/"):
        return 1
    return None


def lire_piece(
    contenu: bytes,
    mime: str,
    type_piece: str,
    aujourdhui: date | None = None,
) -> LecturePiece | None:
    """Lecture locale de la pièce, ou None quand on ne conclut pas.

    None couvre tout ce qui n'aboutit pas : image (aucun OCR local), PDF
    sans couche texte, MRZ absente ou dont une clé de contrôle tombe faux,
    justificatif dont l'adresse ne se lit pas. Aucune valeur partielle
    n'est rendue « au cas où ».

    **La lecture ne suit pas le type déclaré, elle le confronte.** On tente
    la MRZ puis le justificatif, quel que soit `type_piece` : une lecture
    pilotée par la déclaration ne pourrait jamais voir qu'une pièce a été
    déposée dans la mauvaise case, et c'est précisément un des contrôles
    demandés. `type_piece` est conservé tel quel dans `type_declare`, pour
    que le service de conformité tranche.
    """
    texte = _texte_pdf.extraire_texte(contenu, mime)
    if texte is None:
        return None

    lue_mrz = _mrz.lire_mrz(texte, aujourdhui)
    if lue_mrz is not None:
        return LecturePiece(
            source="mrz",
            type_lu=TYPE_IDENTITE,
            type_declare=type_piece,
            nom=lue_mrz.nom,
            prenoms=lue_mrz.prenoms,
            date_naissance=lue_mrz.date_naissance,
            date_expiration=lue_mrz.date_expiration,
            numero_document=lue_mrz.numero_document,
            nationalite=lue_mrz.nationalite,
            type_document=lue_mrz.type_document,
        )

    # L'avis d'imposition AVANT le justificatif : un avis porte une adresse
    # et se lit très bien comme un justificatif, alors que l'inverse est
    # impossible (le revenu fiscal de référence est la signature de l'avis,
    # aucun autre document ne le porte). Le plus spécifique passe donc en
    # premier, sinon un avis se classerait en justificatif de domicile et
    # n'alimenterait jamais le bilan.
    avis = lire_avis_imposition(texte)
    if avis is not None:
        # Le TYPE, et ce qui le fait tenir lieu de justificatif de domicile
        # (`conformite_pieces.avis_tient_lieu_de_domicile`) : l'adresse, son
        # code postal et la date d'émission. Les montants de l'avis (revenu
        # fiscal, impôt, parts) sont extraits par le chemin d'analyse, qui
        # les propose au conseiller.
        return LecturePiece(
            source="texte",
            type_lu=TYPE_AVIS,
            type_declare=type_piece,
            adresse=avis.adresse,
            code_postal=_code_postal_de(avis.adresse),
            date_document=_emission_de_l_avis(avis.date_etablissement, avis.annee_revenus),
        )

    # LE TITRE AVANT LE BLOC D'ADRESSE. Un document dit ce qu'il est, en
    # haut, en toutes lettres ; le bloc d'adresse, lui, est un motif très
    # large que tout papier nominatif déclenche. Dans l'ordre inverse, un RIB
    # et un relevé de portefeuille se rangeraient en justificatif de
    # domicile, et un justificatif de domicile qui n'en est pas éteint la
    # relance du client sur une pièce qu'il n'a jamais envoyée. Détail :
    # `nature_document`.
    par_le_titre = _nature.type_par_le_titre(texte)
    if par_le_titre is not None and par_le_titre != TYPE_DOMICILE:
        return LecturePiece(
            source="texte", type_lu=par_le_titre, type_declare=type_piece
        )

    lu_domicile = _justificatif.lire_justificatif(texte)
    # Le bloc d'adresse ne conclut QUE si aucun autre document ne se nomme :
    # un document sans case au référentiel est reconnu pour ne pas être
    # rangé faux.
    par_l_adresse = lu_domicile is not None and not _nature.nomme_un_autre_document(
        texte
    )
    # Sûr : l'intitulé le dit (titre en tête, ou nature reconnue : facture
    # d'énergie, quittance, attestation d'assurance). Probable : le bloc
    # d'adresse et l'émetteur seuls.
    certitude = (
        "sure"
        if par_le_titre == TYPE_DOMICILE or (lu_domicile is not None and lu_domicile.nature)
        else "probable"
    )
    if par_le_titre == TYPE_DOMICILE or par_l_adresse:
        if lu_domicile is None:
            # Titrée « quittance de loyer » mais dont l'adresse ne se lit
            # pas : le type est sûr, les champs manquent. C'est déjà ce
            # qu'il faut pour la classer et pour éteindre la relance.
            return LecturePiece(
                source="texte", type_lu=TYPE_DOMICILE, type_declare=type_piece,
                certitude=certitude,
            )
        return LecturePiece(
            source="texte",
            type_lu=TYPE_DOMICILE,
            type_declare=type_piece,
            certitude=certitude,
            titulaire=lu_domicile.titulaire,
            adresse=lu_domicile.adresse,
            code_postal=lu_domicile.code_postal,
            ville=lu_domicile.ville,
            date_document=lu_domicile.date_document,
            emetteur=lu_domicile.emetteur,
            nature=lu_domicile.nature,
        )

    return None


def lecture_en_json(lecture: LecturePiece | None) -> dict[str, Any] | None:
    """La lecture rangée en JSON pour l'audit (`piece_dossier.lecture_json`).

    Dates en ISO, champs nuls retirés : la colonne dit ce qui a été LU, pas
    la liste de ce qui ne l'a pas été.
    """
    if lecture is None:
        return None
    return {
        cle: (valeur.isoformat() if isinstance(valeur, date) else valeur)
        for cle, valeur in asdict(lecture).items()
        if valeur is not None
    }
