"""Ce qu'un fichier déposé doit être pour qu'on l'accepte, et sa lecture.

Deux portes déposent aujourd'hui : les pièces justificatives du dossier
client (`routers/base_client`) et l'attestation de RC pro du cabinet
(`routers/administration`). Une seule liste blanche, un seul plafond, un
seul contrôle : deux jeux de règles recopiés, c'est une porte qui devient
plus permissive que l'autre sans que personne l'ait décidé.

Ce module CONTRÔLE, il ne stocke pas : `services/stockage_documents` écrit
ce qu'on lui donne et ne revalide rien.

Il tranche sur les OCTETS d'en-tête, comme le portail public
(`services/securite_fichiers`) : le nom du fichier et le content-type de la
part viennent tous deux du client, et ne font jamais foi.
"""

from pathlib import Path

from fastapi import UploadFile

from app.erreurs import ErreurApi
from app.services.securite_fichiers import (
    VERDICT_SAIN,
    detecter_type,
    lecture_pdf_bornee,
    recevoir_pdf_borne,
)

# MIME accepté ET extension attendue : se fier au seul content_type
# déclaré par le navigateur, c'est se fier au client. Les deux doivent
# concorder.
MIME_AUTORISES: dict[str, tuple[str, ...]] = {
    "application/pdf": (".pdf",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/png": (".png",),
}
TAILLE_MAX_OCTETS = 10 * 1024 * 1024


def mime_normalise(brut: str | None) -> str:
    """Le type de média seul, sans ses paramètres et en minuscules.

    `UploadFile.content_type` rend l'en-tête de la part tel quel : un webview
    mobile ou un client non navigateur envoie `application/pdf;
    charset=binary` pour un PDF parfaitement valide, et un type de média est
    insensible à la casse (RFC 9110). Comparer la chaîne brute à
    `MIME_AUTORISES` refuserait ces fichiers en 422. La valeur normalisée
    est celle qu'on stocke et qu'on rend
    à défaut d'octets reconnaissables (voir `controler_et_lire`) : jamais
    une chaîne du client qui ressortirait telle quelle en en-tête
    `Content-Type`.
    """
    return (brut or "").split(";", 1)[0].strip().lower()


def controler_et_lire(
    fichier: UploadFile, *, aplatir_pdf_actif: bool = True, lecture_bornee: bool = True
) -> tuple[bytes, str, str]:
    """Le contenu du fichier, son MIME et son extension, ou 422.

    UN PDF ACTIF S'APLATIT. Le contrôle des PDF vit ici, point commun de
    toutes les portes de dépôt (pièce du conseiller, documents du cabinet,
    portail) : un PDF qui lance un programme, embarque un fichier ou du
    multimédia, ou appelle un partage réseau est remplacé par les images de
    ses pages (le contenu rendu, et donc l'empreinte, sont ceux du PDF
    aplati) ; s'il ne s'aplatit pas, ou si le verdict lui-même n'aboutit pas
    dans la borne (bombe de décompression), 422. Un PDF protégé ou illisible
    entre tel quel, comme avant. Un PDF sain dont les pages ne se lisent pas
    dans la borne de `lecture_pdf_bornee` : 422.
    `aplatir_pdf_actif=False` saute ce contrôle
    pour la porte qui garde son propre refus (l'exemplaire signé : l'aplatir
    détruirait la signature, `routers/reglementaire`).

    Le MIME rendu est celui des OCTETS quand ils se reconnaissent (voir la
    garde en fin de fonction), sinon le MIME déclaré normalisé. C'est celui
    qui est stocké, rendu dans `mime` et servi en `Content-Type` : ce qui
    sort décrit ce que le fichier EST.

    Ceci ne protège PAS contre la réception du fichier : FastAPI parse tout
    le corps multipart (et le spoule) avant de résoudre les dépendances,
    donc avant l'authentification elle-même -
    rien à faire ici contre ça, le plafond qui compte à ce stade est
    `deploy/Caddyfile` (`request_body max_size`), en amont du process. Ce qui
    suit borne seulement ce que le handler charge en mémoire.
    """
    # AUCUN `details` SUR LES REFUS DE TAILLE : la phrase dit tout, et
    # l'écran ajoute le détail derrière elle (`lib/erreurs.messageErreur`) ;
    # le conseiller lirait sinon « Le fichier est vide. (taille_octets : 0) »,
    # une clé technique. Les refus de TYPE gardent `details.mime` : c'est
    # par lui que l'écran du dossier reconnaît le refus et dit la phrase du
    # portail.
    extension = Path(fichier.filename or "").suffix.lower()
    mime = mime_normalise(fichier.content_type)
    extensions_attendues = MIME_AUTORISES.get(mime)
    if extensions_attendues is None or extension not in extensions_attendues:
        raise ErreurApi(
            "champs_invalides",
            "Type de fichier non accepté.",
            422,
            {"mime": mime},
        )

    # Deux gardes plutôt qu'une : `fichier.size`
    # est déjà connu par Starlette à ce stade (coût nul, mis à jour pendant le
    # parsing multipart) et refuse le cas courant sans lire un octet. Le
    # `read()` borné protège la RAM de CE process même si `size` est absent ou
    # ment : un `Content-Length` ou une taille de part annoncés ne sont jamais
    # garantis fiables, mieux vaut ne jamais charger plus que le plafond + 1
    # quel que soit ce qu'affirme le client.
    if fichier.size is not None and fichier.size > TAILLE_MAX_OCTETS:
        raise ErreurApi(
            "champs_invalides",
            "Fichier trop volumineux (10 Mo maximum).",
            422,
        )
    contenu = fichier.file.read(TAILLE_MAX_OCTETS + 1)
    if len(contenu) > TAILLE_MAX_OCTETS:
        raise ErreurApi(
            "champs_invalides",
            "Fichier trop volumineux (10 Mo maximum).",
            422,
        )
    # ET LE BAS AUSSI : sans borne basse, un fichier de 0 octet passerait, et
    # la pièce d'identité compterait comme déposée sur du vide. Le PORTAIL
    # refuse aussi (`fichier_vide`, 400) : le contrôle est celui de TOUTE
    # porte de dépôt, le conseiller ne peut pas déposer ce que le client ne
    # peut pas déposer.
    if not contenu:
        raise ErreurApi(
            "champs_invalides",
            "Le fichier est vide.",
            422,
        )

    # LES OCTETS FONT FOI SUR LE NOM ET SUR LE CONTENT-TYPE DÉCLARÉ. Ce qui
    # précède ne contrôle que la CONCORDANCE de deux valeurs qui viennent
    # toutes les deux du client (le nom du fichier et l'en-tête de la part) :
    # un vrai PDF renommé `pdf_renomme.jpg` par son navigateur passerait, se
    # stockerait `mime: image/jpeg`, et `GET /pieces/{id}/contenu` servirait
    # ensuite `Content-Type: image/jpeg` sur un flux `%PDF-1.4`. Le serveur
    # mentirait sur son propre stockage, et le cas inverse (PNG servi en
    # `application/pdf`) aussi.
    #
    # Le PORTAIL public, lui, tranche sur les octets d'en-tête
    # (`routers/depot.deposer_piece`, `detecter_type`). Le contrôle
    # commun s'aligne donc sur lui, avec la même table de signatures : ce
    # qui est stocké et servi est ce que les octets disent être, jamais ce
    # que le client annonce.
    #
    # ON NE REFUSE PAS, ON CORRIGE. Le portail refuse (415)
    # parce qu'il reçoit d'un inconnu non authentifié ; ici, derrière une
    # session, un conseiller dont le fichier est simplement mal nommé n'a
    # aucune raison d'être bloqué - son fichier est acceptable, c'est le
    # type ANNONCÉ qui est faux, et il se corrige. Les octets ne peuvent
    # d'ailleurs élire qu'un type de `MIME_AUTORISES` (`_SIGNATURES` porte
    # exactement les trois mêmes), donc corriger n'élargit rien.
    #
    # UN CONTENU QU'AUCUNE SIGNATURE NE RECONNAÎT SE REFUSE, COMME AU PORTAIL.
    # Garder le type déclaré, au motif qu'un PDF précédé d'octets parasites
    # resterait légitime, ferait entrer un fichier texte de 22 octets renommé
    # `faux.pdf` au dossier comme « pièce PDF », sans un mot, quand le client
    # voit le même fichier refusé. Le conseiller ne dépose pas ce que le
    # client ne peut pas déposer (même règle que le fichier vide ci-dessus).
    detection = detecter_type(contenu[:16])
    if detection is None:
        raise ErreurApi(
            "champs_invalides",
            "Ce fichier n'est ni un PDF ni une image JPEG ou PNG lisible.",
            422,
            {"mime": mime},
        )
    mime, extension = detection
    verdict = None
    if mime == "application/pdf" and aplatir_pdf_actif:
        recu = recevoir_pdf_borne(contenu)
        verdict = recu.verdict
        if recu.contenu is None:
            raise ErreurApi(
                "champs_invalides",
                "Ce PDF embarque un programme ou un fichier et ses pages ne se "
                "convertissent pas en images : enregistrez-le de nouveau en PDF "
                "(Imprimer, puis Enregistrer au format PDF) et déposez cette copie."
                if recu.verdict is not None
                else "Ce PDF n'a pas pu être vérifié : enregistrez-le de nouveau en "
                "PDF (Imprimer, puis Enregistrer au format PDF) et déposez cette copie.",
                422,
            )
        contenu = recu.contenu
    # LA LECTURE BORNÉE DU PORTAIL, ICI AUSSI :
    # le verdict ne décompresse pas le contenu des pages, pdfplumber si (20 Ko de
    # PDF peuvent y prendre 1,4 Go). Les pièces du cabinet se
    # relisent ensuite en process (`conformite_cabinet.lecture.lire`, rangement du
    # dépôt groupé) : une bombe s'y ouvrait dans l'API. Illisible dans la borne
    # (512 Mo, 10 s), 422. Seul un PDF au verdict sain (ou non jugé ici) s'y
    # soumet : un PDF protégé ou que pdfminer n'ouvre pas ne se décompresse pas
    # en aval et entre tel quel, comme avant ; un PDF aplati est le nôtre.
    # `lecture_bornee=False` : la porte qui garde sa propre borne et accepte la
    # pièce non vérifiable (`routers/base_client.televerser_piece`).
    if (
        mime == "application/pdf"
        and lecture_bornee
        and verdict in (None, VERDICT_SAIN)
        and not lecture_pdf_bornee(contenu)
    ):
        raise ErreurApi(
            "champs_invalides",
            "Ce PDF est trop lourd à lire : enregistrez-le de nouveau en PDF "
            "(Imprimer, puis Enregistrer au format PDF) et déposez cette copie.",
            422,
        )
    return contenu, mime, extension
