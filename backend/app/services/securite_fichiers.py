"""Détection de type par octets d'en-tête (portail de dépôt).

Le content-type déclaré à l'upload n'est JAMAIS fiable : il est fourni par
le client, sur la seule surface de l'application qui n'exige pas de session.
Un fichier qui prétend être un PDF peut être du HTML ou du SVG et, servi
inline sur l'origine de l'app, s'exécuterait dans la session du CGP (XSS
stocké). On ne tranche donc que sur les octets d'en-tête (magic bytes).
Allowlist réduite : PDF, JPEG, PNG (scans et photos), rien d'autre : le portail ne
reçoit pas de tableurs.

La politique de SERVICE n'est pas ici : les pièces sortent par
`GET /pieces/{id}/contenu`, toujours en `Content-Disposition:
attachment`, jamais rendues inline.

`detecter_type` ne sert pas qu'au portail public :
le contrôle commun des dépôts authentifiés (`services/depot_fichier`) s'en
sert aussi, non pour refuser mais pour CORRIGER le type déclaré avant
stockage - deux portes, une seule table de signatures, et un
`Content-Type` servi qui décrit les octets servis.

DEUX ALLOWLISTS, à ne jamais fusionner : celle du portail (PDF, JPEG, PNG)
et celle des images de signature de mail (JPEG, PNG, GIF, WEBP,
`detecter_type_image_signature`). Elles gardent deux surfaces différentes
et n'ont aucune raison d'évoluer ensemble.

`verdict_pdf` : refus des PDF actifs au portail. `verdict_pdf_borne` isole
l'analyse dans un sous-processus plafonné (bombe zlib sur une route
publique). Un SEUL passage rend l'un des verdicts (`sain`, `actif`,
`protege`, `illisible`) : deux passages rouvriraient le PDF une seconde
fois, SANS borne, dans le worker de l'API.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import quote

logger = logging.getLogger(__name__)

# (préfixe d'octets, mime normalisé, extension de la clé Storage)
_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
]


# Allowlist SÉPARÉE des images de signature de mail : photo du
# conseiller et logo. Distincte de celle du portail au-dessus, et pas une
# extension de celle-ci : élargir `_SIGNATURES` élargirait du même geste ce
# que le portail public accepte d'un client non authentifié, ce que personne
# n'a demandé. Le GIF et le WEBP n'ont de sens QUE pour un logo.
#
# Le SVG est volontairement absent, et le restera : un SVG est un document
# XML qui porte du script, et celui-ci est servi par une route PUBLIQUE.
_SIGNATURES_IMAGE: list[tuple[bytes, str, str]] = [
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
]

# WEBP : « RIFF » + 4 octets de taille + « WEBP ». Le préfixe seul ne suffit
# pas (RIFF porte aussi du WAV et de l'AVI), d'où le contrôle en deux temps.
_RIFF = b"RIFF"
_WEBP = b"WEBP"


def _detecter(entete: bytes, table: list[tuple[bytes, str, str]]) -> tuple[str, str] | None:
    for prefixe, mime, extension in table:
        if entete.startswith(prefixe):
            return mime, extension
    return None


def detecter_type(entete: bytes) -> tuple[str, str] | None:
    """(mime sûr, extension) d'après les octets d'en-tête, ou None si le
    type n'est pas de l'allowlist. Un None -> la pièce est refusée (415)."""
    return _detecter(entete, _SIGNATURES)


# PDF actifs. Des PDF d'assureur courants (bulletin de souscription, mandat
# SEPA, annexes) seraient refusés par une règle trop large : un
# formulaire PDF porte presque toujours du JavaScript (calcul et format des
# champs), une action à l'ouverture ou des actions de champ (/AA). Le
# produit n'exécute jamais un PDF, il en lit le texte. Ces marqueurs ne
# refusent donc plus : ils laissent une trace au journal, sans nom de pièce.
#
# RESTENT ACTIFS, parce qu'ils portent autre chose qu'un document : le
# lancement d'un programme (/Launch), un fichier embarqué (/EmbeddedFiles,
# /EF, annotation /FileAttachment), un contenu multimédia (/RichMedia), et
# une action qui va chercher ou envoyer un fichier sur le réseau.
_CLES_ACTIVES = frozenset({"EmbeddedFiles", "EmbeddedFile", "EF", "RichMedia"})
_ACTIONS_ACTIVES = frozenset({"Launch"})
_SOUS_TYPES_ACTIFS = frozenset({"FileAttachment", "RichMedia"})
# `/Type /EmbeddedFile` : la valeur, gardée par prudence en plus de la clé.
_TYPES_ACTIFS = frozenset({"EmbeddedFile"})

# Relevés pour la trace interne seulement. /OpenAction n'y entre que si sa
# valeur n'est pas une destination (règle GoTo) : Word et LibreOffice
# écrivent `/OpenAction [page /Fit]`.
_CLES_DE_FORMULAIRE = frozenset({"JS", "JavaScript", "AA", "XFA"})
_ACTIONS_DE_FORMULAIRE = frozenset(
    {"SubmitForm", "ImportData", "GoToR", "GoToE", "JavaScript"}
)

# UNE ACTION QUI VA CHERCHER UN FICHIER SUR LE RÉSEAU EST ACTIVE :
# /GoToR, /GoToE, /ImportData ou /SubmitForm
# vers un partage réseau fait présenter au poste Windows qui ouvre le PDF
# son empreinte d'identifiants à l'hôte nommé. Un formulaire qui s'envoie en
# clair (`http:`) aussi. Vers un fichier voisin (« annexe.pdf ») ou une
# adresse https : trace interne seulement.
_ACTIONS_VERS_UN_FICHIER = frozenset({"GoToR", "GoToE", "ImportData", "SubmitForm"})
# Un BOM ou un NUL en tête, et le mélange `\\/hôte` que Windows lit comme un
# chemin réseau, ne doivent pas passer la règle.
_CIBLE_RESEAU = re.compile(r"^[\s\ufeff\x00]*(?:[\\/]{2}|file:|smb:|cifs:|nfs:)", re.IGNORECASE)
_CIBLE_EN_CLAIR = re.compile(r"^[\s\ufeff\x00]*http:", re.IGNORECASE)

# Le repli sur octets bruts (PDF que pdfminer n'ouvre pas) cherche les mêmes
# marqueurs : un nom suivi d'un caractère qui ne prolonge pas le nom (`/EF`
# n'est pas `/EFoo`), et pour les actions vers un fichier, une chaîne qui
# commence par une cible réseau (`(\\hôte`, `(//`, `(file:`...) ou, pour un
# formulaire, par `http:`.
_OCTETS_ACTIFS = re.compile(
    rb"/(?:Launch|EmbeddedFiles?|EF|FileAttachment|RichMedia)(?![A-Za-z0-9])"
)
_OCTETS_ACTION_VERS_UN_FICHIER = re.compile(
    rb"/(?:GoToR|GoToE|ImportData|SubmitForm)(?![A-Za-z0-9])"
)
_OCTETS_ENVOI_FORMULAIRE = re.compile(rb"/SubmitForm(?![A-Za-z0-9])")
_OCTETS_CIBLE_RESEAU = re.compile(
    rb"\(\s*(?:[\\/]{2,}|file:|smb:|cifs:|nfs:)", re.IGNORECASE
)
_OCTETS_CIBLE_EN_CLAIR = re.compile(rb"\(\s*http:", re.IGNORECASE)

# Un nom PDF peut échapper un octet en hexadécimal
# (`/Open#41ction` = `/OpenAction`) ; pdfminer les décode pour les PDF qu'il
# sait ouvrir, mais le repli sur octets bruts, ci-dessous, doit le faire
# lui-même - sinon `/Lau#6Ech` échappe à la recherche alors qu'un lecteur
# tolérant le lirait comme `/Launch`.
_ECHAPPEMENT = re.compile(rb"#([0-9A-Fa-f]{2})")


def _decoder_echappements(contenu: bytes) -> bytes:
    return _ECHAPPEMENT.sub(lambda correspondance: bytes([int(correspondance[1], 16)]), contenu)


def _octets_actifs(contenu: bytes) -> bool:
    """Le verdict du repli sur octets bruts, mêmes règles que l'inspection
    des objets."""
    brut = _decoder_echappements(contenu)
    if _OCTETS_ACTIFS.search(brut):
        return True
    if _OCTETS_ACTION_VERS_UN_FICHIER.search(brut) and _OCTETS_CIBLE_RESEAU.search(brut):
        return True
    return bool(_OCTETS_ENVOI_FORMULAIRE.search(brut) and _OCTETS_CIBLE_EN_CLAIR.search(brut))


# Les verdicts de `verdict_pdf`. Un SEUL passage : deux booléens
# (`pdf_actif`, `pdf_protege`) rouvriraient le PDF une seconde fois hors du
# sous-processus borné, dans le worker de l'API (une bombe + JavaScript en
# clair y décompresserait 1 Go SANS plafond).
VERDICT_SAIN = "sain"
VERDICT_ACTIF = "actif"
VERDICT_PROTEGE = "protege"
# Un PDF que pdfminer ne sait pas ouvrir, même par son repli qui reconstruit
# la table des objets (tronqué, sans `/Root`), ne doit pas se juger « sain »
# sur ses octets : le client lirait « bien reçue », le conseiller recevrait
# une pièce qui ne s'ouvre pas.
VERDICT_ILLISIBLE = "illisible"


def verdict_pdf(contenu: bytes) -> str:
    """Le verdict de `inspecter_pdf`, sans les marqueurs relevés."""
    return inspecter_pdf(contenu)[0]


def inspecter_pdf(contenu: bytes) -> tuple[str, frozenset[str]]:
    """(verdict, marqueurs de formulaire relevés).

    `VERDICT_PROTEGE` si le PDF est protégé par un mot de passe UTILISATEUR
    non vide (pdfminer ne peut alors rien inspecter) ; `VERDICT_ACTIF` s'il
    lance un programme, embarque un fichier ou du multimédia, ou porte une
    action vers un partage réseau (formulaire envoyé en clair compris), où
    que ce soit dans ses objets (flux d'objets compris, noms échappés
    décodés par pdfminer) ; `VERDICT_SAIN` sinon - y compris un mot de passe
    VIDE, qui n'est pas une protection réelle, et un formulaire à script.
    Les marqueurs de script et de formulaire
    rencontrés (JS, AA, XFA, OpenAction qui n'est pas une destination,
    actions de formulaire) sont rendus pour la trace interne.

    Un PDF que pdfminer ne sait pas ouvrir se juge sur ses octets bruts,
    échappements `#xx` décodés, mêmes règles : un marqueur actif s'y lit
    `VERDICT_ACTIF`, son absence `VERDICT_ILLISIBLE`.

    Une `MemoryError` (bombe zlib sous plafond mémoire) n'est JAMAIS avalée
    par un `except Exception` : avalée, une bombe de 1 Go rendrait
    `VERDICT_SAIN` sous la limite au lieu d'échouer. Elle doit remonter telle quelle, faire
    sortir le sous-processus de `verdict_pdf_borne` en erreur, et donner
    None au routeur (415 `pdf_illisible_refuse`)."""
    import io

    from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFObjRef, PDFStream
    from pdfminer.psparser import PSLiteral

    releves: set[str] = set()

    def resolu(valeur):
        if isinstance(valeur, PDFObjRef):
            try:
                return valeur.resolve()
            except MemoryError:
                raise
            except Exception:
                return None
        return valeur

    def nom(valeur) -> str | None:
        valeur = resolu(valeur)
        return valeur.name if isinstance(valeur, PSLiteral) else None

    def texte(valeur) -> str:
        if isinstance(valeur, bytes):
            if valeur.startswith(b"\xfe\xff"):
                return valeur[2:].decode("utf-16-be", "replace")
            if valeur.startswith(b"\xff\xfe"):
                return valeur[2:].decode("utf-16-le", "replace")
            if valeur.startswith(b"\xef\xbb\xbf"):
                return valeur[3:].decode("utf-8", "replace")
            return valeur.decode("latin-1")
        return str(valeur)

    def vise_le_reseau(action: dict, type_action: str) -> bool:
        # La cible : /F en texte, ou ceux de sa spécification de fichier
        # (/F, /UF, /DOS, /Unix, /Mac).
        cible = resolu(action.get("F"))
        if isinstance(cible, dict):
            cibles = [resolu(cible.get(k)) for k in ("F", "UF", "DOS", "Unix", "Mac")]
        else:
            cibles = [cible]
        for valeur in cibles:
            if valeur is None:
                continue
            lue = texte(valeur)
            if _CIBLE_RESEAU.match(lue):
                return True
            if type_action == "SubmitForm" and _CIBLE_EN_CLAIR.match(lue):
                return True
        return False

    def est_une_destination(valeur) -> bool:
        valeur = resolu(valeur)
        if valeur is None or isinstance(valeur, list):
            return True
        return isinstance(valeur, dict) and nom(valeur.get("S")) == "GoTo"

    def actif(valeur) -> bool:
        # Récursif : une action peut être écrite EN LIGNE dans le catalogue
        # (`/OpenAction << /S /Launch ... >>`), et `/EmbeddedFiles` vit
        # dans le dictionnaire `/Names`. Les références indirectes ne sont
        # pas suivies : chaque objet numéroté est parcouru par la boucle.
        if isinstance(valeur, PDFStream):
            valeur = valeur.attrs
        if isinstance(valeur, dict):
            if _CLES_ACTIVES & valeur.keys():
                return True
            releves.update(_CLES_DE_FORMULAIRE & valeur.keys())
            if "OpenAction" in valeur and not est_une_destination(valeur["OpenAction"]):
                releves.add("OpenAction")
            action = nom(valeur.get("S"))
            if action in _ACTIONS_ACTIVES:
                return True
            if action in _ACTIONS_VERS_UN_FICHIER and vise_le_reseau(valeur, action):
                return True
            if action in _ACTIONS_DE_FORMULAIRE:
                releves.add(action)
            if nom(valeur.get("Subtype")) in _SOUS_TYPES_ACTIFS:
                return True
            if nom(valeur.get("Type")) in _TYPES_ACTIFS:
                return True
            return any(actif(v) for v in valeur.values())
        if isinstance(valeur, list):
            return any(actif(v) for v in valeur)
        return False

    try:
        document = PDFDocument(PDFParser(io.BytesIO(contenu)))
    except PDFPasswordIncorrect:
        return VERDICT_PROTEGE, frozenset()
    except MemoryError:
        raise
    except Exception:
        if _octets_actifs(contenu):
            return VERDICT_ACTIF, frozenset()
        return VERDICT_ILLISIBLE, frozenset()
    objet_illisible = False
    try:
        for table in document.xrefs:
            # Le trailer aussi : il est
            # parcouru comme un objet.
            if actif(table.get_trailer()):
                return VERDICT_ACTIF, frozenset(releves)
            for numero in table.get_objids():
                try:
                    objet = document.getobj(numero)
                except MemoryError:
                    raise
                except Exception:
                    # Un objet corrompu ou introuvable
                    # n'empêche pas d'inspecter les autres - fail-open PAR
                    # OBJET, jamais par fichier. Mais une
                    # entrée de table qui pointe à côté peut cacher un /Launch
                    # qu'un lecteur qui répare retrouve ; un objet illisible
                    # fait donc relire les octets bruts, mêmes règles.
                    objet_illisible = True
                    continue
                if actif(objet):
                    return VERDICT_ACTIF, frozenset(releves)
    except RecursionError:
        # Imbrication pathologique, fabriquée pour faire tomber le contrôle :
        # refusée plutôt qu'une 500. Profondeur réelle avant l'exception,
        # mesurée : environ 330 niveaux - refus de trop, sans danger.
        return VERDICT_ACTIF, frozenset(releves)
    if objet_illisible and _octets_actifs(contenu):
        return VERDICT_ACTIF, frozenset(releves)
    return VERDICT_SAIN, frozenset(releves)


# Cette route est PUBLIQUE, non authentifiée, et
# `verdict_pdf` peut décompresser un flux arbitrairement gros - pdfminer lit
# le flux de cross-reference des PDF 1.5+ (compressé) AVANT même le premier
# objet, une bombe zlib de quelques Mo peut donc décompresser en plusieurs
# Go rien qu'à l'ouverture. On borne donc l'analyse dans un sous-processus
# dédié, mémoire ET temps.
LIMITE_MEMOIRE_OCTETS = 512 * 1024 * 1024
DELAI_BORNE_SECONDES = 10.0


def _executer_borne(cible, args: tuple, *, delai_secondes: float):
    """Exécute `cible(*args, resultat)` dans un sous-processus (spawn),
    borné en temps par `delai_secondes`. `cible` DOIT être une fonction de
    MODULE (picklable par spawn) qui écrit son résultat via
    `resultat.put(...)`. Rend None sur timeout, code de sortie non nul (y
    compris une exception non rattrapée dans le fils) ou
    file vide - jamais une exception à l'appelant.

    LA FILE SE LIT AVANT D'ATTENDRE LA FIN DU FILS (PDF aplati) :
    un fils qui pose dans la file plus que le tampon du tube (64 Ko) ne sort
    pas tant que personne ne lit - `join` puis `get` attendrait donc le délai
    entier et rendrait None sur un résultat pourtant prêt. Les verdicts et le
    booléen de lecture tiennent en quelques octets, un PDF aplati non."""
    import multiprocessing
    import queue
    import time

    contexte = multiprocessing.get_context("spawn")
    resultat = contexte.Queue()
    processus = contexte.Process(target=cible, args=(*args, resultat))
    processus.start()
    echeance = time.monotonic() + delai_secondes
    valeur, recue = None, False
    while not recue:
        try:
            valeur, recue = resultat.get(timeout=0.05), True
        except queue.Empty:
            if not processus.is_alive() or time.monotonic() >= echeance:
                break
        except Exception:
            # Fils tué en pleine écriture (EOFError, tube coupé) : rien de lu,
            # jamais une 500.
            break
    processus.join(max(0.0, echeance - time.monotonic()))
    if processus.is_alive():
        processus.terminate()
        processus.join()
        return None
    if processus.exitcode != 0:
        return None
    if not recue:
        # Le fils a pu écrire puis sortir entre la dernière lecture et le
        # constat de sa fin.
        try:
            valeur = resultat.get(timeout=0.5)
        except Exception:
            return None
    return valeur


def _plafonner_memoire(limite_octets: int) -> None:
    """RLIMIT_AS du sous-processus courant."""
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limite_octets, limite_octets))
    except (ImportError, ValueError, OSError):
        # macOS refuse souvent de POSER cette limite (le module
        # `resource` existe mais `setrlimit` y lève `ValueError`), Windows
        # n'a pas le module. La borne de temps reste alors la seule garde ;
        # Linux (production) honore RLIMIT_AS (vérifié sous python:3.12-slim,
        # RLIMIT_AS 512 Mo).
        pass


def _cible_verdict_pdf(contenu: bytes, limite_octets: int, resultat) -> None:
    """Cible du sous-processus de `verdict_pdf_borne`. Fonction de MODULE,
    et non une fermeture : `multiprocessing.get_context("spawn")` la
    reprend par import, il lui faut un nom qualifié picklable."""
    _plafonner_memoire(limite_octets)
    resultat.put(inspecter_pdf(contenu))


def verdict_pdf_borne(
    contenu: bytes,
    *,
    limite_octets: int = LIMITE_MEMOIRE_OCTETS,
    delai_secondes: float = DELAI_BORNE_SECONDES,
) -> str | None:
    """`verdict_pdf`, dans un sous-processus plafonné :
    mémoire (`limite_octets`) et temps (`delai_secondes`). Un timeout, une
    exception non rattrapée dans le fils (dont `MemoryError`) ou tout code
    de sortie non nul rend None : impossible à vérifier,
    le routeur refuse alors par prudence - jamais n'accepte un PDF qui n'a
    pas pu être inspecté.

    UN SEUL passage dans le fils : `verdict_pdf` rend déjà
    `VERDICT_PROTEGE` ou `VERDICT_ACTIF`, aucune seconde ouverture hors du
    sous-processus (qui rouvrirait le PDF SANS borne dans le worker de l'API).

    Les marqueurs de script et de formulaire relevés dans le fils (qui ne
    ne refusent pas) partent au journal ici,
    dans le process de l'API : le fils n'a pas de journalisation configurée.
    Sans nom de pièce, il peut nommer le client.

    Limite connue : analyse synchrone dans la requête, plafond 512 Mo / 10 s ;
    passer par une file si le portail prend du volume."""
    lu = _executer_borne(
        _cible_verdict_pdf, (contenu, limite_octets), delai_secondes=delai_secondes
    )
    if lu is None:
        return None
    verdict, releves = lu
    if releves and verdict != VERDICT_ACTIF:
        logger.info(
            "PDF à script ou formulaire accepté (%s)",
            ", ".join(sorted(releves)),
            extra={"evenement": {"evenement": "pdf_formulaire_accepte"}},
        )
    return verdict


# Pages lues par la vérification bornée : au moins autant que tout lecteur
# en aval qui relirait le contenu en process sans cette borne.
PAGES_MAX_LECTURE = 200


def _cible_lecture_pdf(contenu: bytes, limite_octets: int, resultat) -> None:
    """Cible de `lecture_pdf_bornee` : lit la couche texte de chaque page,
    SANS rattraper aucune exception. pdfplumber ré-emballe `MemoryError` en
    `PdfminerException` : un `except Exception` ferait
    passer une bombe pour lisible. Chaque page est fermée dès qu'elle est lue
    (`Page.close`), sinon le pic mémoire croît avec le nombre de pages."""
    _plafonner_memoire(limite_octets)
    import io

    import pdfplumber

    with pdfplumber.open(io.BytesIO(contenu)) as document:
        for page in document.pages[:PAGES_MAX_LECTURE]:
            try:
                page.extract_text()
            finally:
                page.close()
    resultat.put(True)


def lecture_pdf_bornee(
    contenu: bytes,
    *,
    limite_octets: int = LIMITE_MEMOIRE_OCTETS,
    delai_secondes: float = DELAI_BORNE_SECONDES,
) -> bool:
    """Vrai si pdfplumber lit ce PDF dans la borne (512 Mo, 10 s) ; faux sur
    timeout, plafond mémoire ou toute erreur de lecture. Le portail ne relit
    en process que ce qui a passé cette borne.

    Le compte des faces (`conformite_pieces.compter_faces`) n'ouvre en
    process que ce qui a passé cette borne."""
    return (
        _executer_borne(_cible_lecture_pdf, (contenu, limite_octets), delai_secondes=delai_secondes)
        is True
    )


# UN PDF ACTIF S'APLATIT, IL NE SE REFUSE PAS.
# L'original n'est pas gardé : ses pages rendues en images le sont. pdfium
# dessine les pages sans rien exécuter (ni action, ni fichier joint, aucun
# moteur de script). Rendu lisible à l'écran (144 points par pouce), borné.
ECHELLE_APLATI = 2.0
MAX_PIXELS_PAR_PAGE = 20_000_000
MAX_PAGES_APLATIES = 60
QUALITE_JPEG = 85
# Le rendu tient dans le même plafond mémoire que le verdict : une page à la
# fois en pixels (20 Mpx au plus), les précédentes déjà en JPEG. Mesuré sous
# Linux (RLIMIT_AS 512 Mo) : 60 pages A4 en 1 s, 15,9 Mo. Mais 10 pages de
# bruit (12 Mo, un /Launch) rendaient 104 Mo
# en 11,6 s, au-delà de tout plafond de dépôt. Le rendu s'arrête donc dès
# que le cumul JPEG dépasse le plafond du portail (25 Mo), ce qui borne aussi
# son temps sur la route publique ; un tel PDF actif est refusé comme avant.
TAILLE_MAX_APLATI_OCTETS = 25 * 1024 * 1024
DELAI_APLATI_SECONDES = 20.0


def _pdf_d_images(pages: list[tuple[float, float, int, int, bytes]]) -> bytes:
    """Un PDF fait des seules images JPEG données (largeur et hauteur de la
    page en points, largeur et hauteur de l'image en pixels, octets JPEG).

    Écrit à la main plutôt que par Pillow, qui garde toutes les pages en
    pixels jusqu'à l'écriture (mesuré : 400 Mo pour 15 pages, hors du
    plafond du sous-processus à 60). Aucune date, aucun identifiant :
    le même dépôt donne les mêmes octets, donc la même empreinte (la dédup
    du dossier tient)."""
    objets: list[bytes] = []
    enfants = []
    for index, (largeur, hauteur, l_px, h_px, jpeg) in enumerate(pages):
        numero_page = 3 + 3 * index
        enfants.append(f"{numero_page} 0 R")
        dessin = f"q {largeur:.2f} 0 0 {hauteur:.2f} 0 0 cm /Im0 Do Q".encode()
        objets.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {largeur:.2f} {hauteur:.2f}] "
                f"/Resources << /XObject << /Im0 {numero_page + 1} 0 R >> >> "
                f"/Contents {numero_page + 2} 0 R >>"
            ).encode()
        )
        objets.append(
            (
                f"<< /Type /XObject /Subtype /Image /Width {l_px} /Height {h_px} "
                f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                f"/Length {len(jpeg)} >>\nstream\n"
            ).encode()
            + jpeg
            + b"\nendstream"
        )
        objets.append(
            f"<< /Length {len(dessin)} >>\nstream\n".encode() + dessin + b"\nendstream"
        )
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(enfants)}] /Count {len(pages)} >>".encode(),
        *objets,
    ]
    sortie = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    positions = []
    for numero, objet in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    for position in positions:
        sortie += f"{position:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\n"
        f"startxref\n{debut_xref}\n%%EOF\n"
    ).encode()
    return bytes(sortie)


def aplatir_pdf(contenu: bytes, *, max_pages: int = MAX_PAGES_APLATIES) -> bytes | None:
    """Un PDF fait des seules images de ses pages, ou None (mot de passe,
    rendu impossible, trop de pages, aucune page rendue, rendu au-delà de
    `TAILLE_MAX_APLATI_OCTETS`). Ce qu'on produit
    passe la même inspection qu'un dépôt : rien que des images.

    À n'appeler QUE dans le sous-processus borné (`aplatir_pdf_borne`) :
    pdfium décompresse tout pour dessiner, une bombe de contenu y exploserait
    sans plafond (le plafond mémoire et le délai du fils en tiennent lieu)."""
    import io
    import math

    import pypdfium2
    from PIL import Image

    document = pypdfium2.PdfDocument(contenu)
    try:
        nombre = len(document)
        if nombre == 0 or nombre > max_pages:
            return None
        pages = []
        cumul = 0
        for index in range(nombre):
            page = document[index]
            largeur, hauteur = page.get_size()
            if largeur < 1 or hauteur < 1:
                continue
            echelle = min(
                ECHELLE_APLATI,
                math.floor(math.sqrt(MAX_PIXELS_PAR_PAGE / (largeur * hauteur)) * 1000) / 1000,
            )
            if math.ceil(largeur * echelle) * math.ceil(hauteur * echelle) > MAX_PIXELS_PAR_PAGE:
                continue
            image: Image.Image = page.render(scale=echelle).to_pil().convert("RGB")
            jpeg = io.BytesIO()
            image.save(jpeg, format="JPEG", quality=QUALITE_JPEG)
            pages.append((largeur, hauteur, image.width, image.height, jpeg.getvalue()))
            del image
            cumul += len(pages[-1][4])
            if cumul > TAILLE_MAX_APLATI_OCTETS:
                return None
    finally:
        document.close()
    if not pages:
        return None
    octets = _pdf_d_images(pages)
    return octets if verdict_pdf(octets) == VERDICT_SAIN else None


def _cible_aplatir_pdf(contenu: bytes, limite_octets: int, resultat) -> None:
    """Cible du sous-processus de `aplatir_pdf_borne` (fonction de MODULE,
    picklable par spawn). Une exception sort le fils en erreur : None."""
    _plafonner_memoire(limite_octets)
    resultat.put(aplatir_pdf(contenu))


def aplatir_pdf_borne(
    contenu: bytes,
    *,
    limite_octets: int = LIMITE_MEMOIRE_OCTETS,
    delai_secondes: float = DELAI_APLATI_SECONDES,
) -> bytes | None:
    """`aplatir_pdf` dans un sous-processus plafonné (mémoire et temps,
    comme `verdict_pdf_borne`). None : l'aplatissement a échoué (bombe de
    contenu, mot de passe, rendu impossible, trop de pages) et l'appelant
    refuse le PDF actif comme avant.

    Limite connue : rendu synchrone dans la requête, 60 pages, 25 Mo et 20 s au
    plus ; passer par une file si les PDF actifs deviennent fréquents. Au
    portail, une requête peut ainsi tenir un créneau d'admission jusqu'à
    10 s de verdict, 20 s de rendu et 10 s de lecture."""
    return _executer_borne(
        _cible_aplatir_pdf, (contenu, limite_octets), delai_secondes=delai_secondes
    )


@dataclass(frozen=True)
class PdfRecu:
    """Ce qu'on garde d'un PDF déposé : le verdict de l'original et le
    contenu à stocker (l'original, ou ses pages aplaties s'il était actif).
    `contenu` None : rien n'est gardable (actif non aplati, ou verdict
    impossible dans la borne)."""

    verdict: str | None
    contenu: bytes | None


def recevoir_pdf_borne(contenu: bytes) -> PdfRecu:
    """Le verdict borné d'un PDF déposé, puis son aplatissement s'il est
    actif : le point commun des portes de dépôt (portail et
    `depot_fichier.controler_et_lire`). Réduit au cas actif : ce que chaque
    porte fait d'un PDF protégé ou illisible reste sa décision."""
    verdict = verdict_pdf_borne(contenu)
    if verdict == VERDICT_ACTIF:
        return PdfRecu(verdict, aplatir_pdf_borne(contenu))
    return PdfRecu(verdict, contenu if verdict is not None else None)


def _nom_seul(nom_fichier: str) -> str:
    """Le NOM du fichier, sans composant de chemin.

    Une pièce déposée sous `../../../etc/passwd.pdf` ressortirait telle quelle
    dans l'en-tête : le nom vient d'un dépôt PUBLIC non authentifié, il ne
    décrit rien de notre côté (le stockage vaut `pieces/{uuid}{ext}`, le nom
    client n'y entre jamais). Ce qu'on sert est donc le dernier segment,
    séparateurs des deux familles coupés - un navigateur qui interpréterait
    la remontée écrirait hors du dossier de téléchargement.

    Un nom qui ne laisse RIEN d'exploitable (« .. », « / », vide) retombe
    sur `piece` : mieux vaut un nom générique qu'un en-tête qui ne nomme
    plus de fichier."""
    dernier = nom_fichier.replace("\\", "/").rsplit("/", 1)[-1]
    return dernier if dernier.strip(". ") else "piece"


# Un caractère bidirectionnel (U+202E) retourne l'affichage du
# nom : « facture‮fdp.exe » se lit « facture exe.pdf » chez le conseiller.
LIMITE_NOM_PIECE_OCTETS = 150
_CONTROLES_ET_BIDI = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]"
)


def _sans_controles(nom: str) -> str:
    return _CONTROLES_ET_BIDI.sub("", unicodedata.normalize("NFC", nom or "")).strip()


def nom_de_piece_sur(nom: str | None, extension: str, *, repli: str = "piece") -> str:
    """Le nom sous lequel une pièce déposée s'enregistre : sans caractère de
    contrôle ni bidirectionnel, sans composant de chemin, avec l'extension
    que les OCTETS ont donnée (`detecter_type`), 150 octets UTF-8 au plus.

    L'extension du client est remplacée : « cni.html » qui est un PDF
    s'enregistre et se sert « cni.pdf » (le nom décrit ce que le fichier
    est, comme le `Content-Type`). Une extension équivalente (`.jpeg` pour
    `.jpg`, en capitales) est gardée telle quelle. `repli` nomme la pièce
    quand rien d'exploitable ne reste."""
    nom = _nom_seul(_sans_controles(nom or ""))
    if nom == "piece":
        nom = repli
    suffixe = PurePosixPath(nom).suffix
    if 1 < len(suffixe) <= 10 and suffixe.isascii() and suffixe[1:].isalnum():
        racine = nom[: -len(suffixe)]
        if suffixe.lower() == extension or (extension == ".jpg" and suffixe.lower() == ".jpeg"):
            extension = suffixe
    else:
        racine = nom
    racine = racine.strip(" .") or repli
    while len((racine + extension).encode("utf-8")) > LIMITE_NOM_PIECE_OCTETS:
        racine = racine[:-1]
    return (racine.rstrip() or repli) + extension


def entete_disposition(nom_fichier: str, *, inline: bool = False) -> str:
    """`Content-Disposition: attachment` sûr, à poser sur TOUTE pièce
    servie - en particulier celles dont
    le nom de fichier vient d'un dépôt PUBLIC non authentifié
    (`routers/depot.py`), où rien ne garantit qu'il ne porte pas de CRLF ou
    d'autre octet de contrôle. `quote()` encode ces octets
    (`\\r` -> `%0D`, `\\n` -> `%0A`) : jamais d'injection d'en-tête HTTP,
    quel que soit le serveur ASGI qui sert la réponse.

    Même procédé que `starlette.responses.FileResponse` : un nom de fichier
    pur ASCII part en `filename="..."`, sinon en `filename*` encodé
    (RFC 6266) - un nom accentué ne doit pas casser l'en-tête. `attachment`,
    jamais `inline` : la doctrine de ce module (voir le docstring en tête).

    Les caractères de contrôle et bidirectionnels sont retirés ici aussi :
    un nom stocké avant `nom_de_piece_sur` peut en porter, et
    `filename*` les rendrait au navigateur une fois décodés.

    UNE SEULE ÉCRITURE POUR TOUTES LES ROUTES QUI SERVENT UN FICHIER.
    Un `filename="{nom}"` posé à la main avec un nom de client hors
    latin-1 (« Łukasz ») ferait lever Starlette, 500 au téléchargement.
    Un nom non ASCII part donc sous ses deux formes, un
    repli `filename="..."` en ASCII (translittéré, `formats.en_ascii`) pour les
    vieux clients et `filename*` UTF-8 que lisent les navigateurs et le front
    (`lib/pose-fichier.ts`). La garde `test_portage_documents` refuse un
    `filename=` écrit à la main dans un routeur.

    `inline` : réservé aux APERÇUS d'un document que le serveur compose
    lui-même (DER, bilan, rapport, annexe), jamais à une pièce déposée - la
    doctrine `attachment` de ce module tient pour tout ce qui vient d'un
    client."""
    from app.services.rapports.formats import en_ascii

    disposition = "inline" if inline else "attachment"
    nom_fichier = _nom_seul(_sans_controles(nom_fichier))
    echappe = quote(nom_fichier)
    if echappe != nom_fichier:
        repli = en_ascii(nom_fichier).replace('"', "").replace("\\", "").strip() or "document"
        return f"{disposition}; filename=\"{repli}\"; filename*=utf-8''{echappe}"
    return f'{disposition}; filename="{nom_fichier}"'


def _cible_texte_pdf(contenu: bytes, limite_octets: int, resultat) -> None:
    """Cible de `texte_pdf_borne` (fonction de MODULE, picklable par spawn)."""
    _plafonner_memoire(limite_octets)
    from app.services.texte.trous import texte_du_pdf

    resultat.put(texte_du_pdf(contenu))


def texte_pdf_borne(
    contenu: bytes,
    *,
    limite_octets: int = LIMITE_MEMOIRE_OCTETS,
    delai_secondes: float = DELAI_BORNE_SECONDES,
) -> str:
    """La couche texte d'un PDF, lue dans le sous-processus borné (512 Mo,
    10 s) : pdfium décompresse les flux pour lire, et un exemplaire signé
    déposé à la main ou rendu par le prestataire n'est pas un PDF que le
    serveur a écrit. "" sur timeout, plafond ou PDF illisible."""
    lu = _executer_borne(
        _cible_texte_pdf, (contenu, limite_octets), delai_secondes=delai_secondes
    )
    return lu if isinstance(lu, str) else ""


def detecter_type_image_signature(entete: bytes) -> tuple[str, str] | None:
    """(mime sûr, extension) d'une image de signature de mail, ou
    None si ce n'est pas une image de l'allowlist -> 415.

    Même doctrine que `detecter_type` : le content-type déclaré à l'upload
    vient du client et ne vaut rien. Ici la conséquence est plus lourde
    encore, l'objet étant servi par une route PUBLIQUE : un fichier accepté
    sur sa seule déclaration et rendu inline s'exécuterait dans le
    navigateur de qui ouvre le lien."""
    trouve = _detecter(entete, _SIGNATURES_IMAGE)
    if trouve is not None:
        return trouve
    if entete.startswith(_RIFF) and entete[8:12] == _WEBP:
        return "image/webp", ".webp"
    return None
