"""Images de la signature de mail.

Deux surfaces, volontairement séparées :

- le DÉPÔT (`router`), authentifié comme tout le reste : un CGP téléverse la
  photo ou le logo de sa signature ;
- la LECTURE (`router_public`), SANS authentification, montée à part dans
  `app/main.py` comme le portail de dépôt. Ce n'est pas un oubli :
  cette URL part dans des mails, et un client mail ne s'authentifie pas.
  Elle est gardée par l'identifiant non devinable de l'image (UUID v4,
  122 bits d'aléa) et ne rend qu'un objet dont NOUS avons déduit le type
  des octets d'en-tête.

Trois gardes au dépôt, dans cet ordre : taille (deux fois, cf. plus bas),
fichier vide, puis type par magic bytes. Le content-type déclaré par le
navigateur n'est jamais cru : c'est le client qui l'écrit.
"""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, File, Response, UploadFile

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.emails import ImageSignature
from app.schemas.reglages import ImageSignatureDeposee
from app.services import securite_fichiers, stockage_signatures

router = APIRouter()
router_public = APIRouter()

# 2 Mo : une signature de mail se charge à chaque ouverture, dans des boîtes
# qui plafonnent la taille du message. Un logo au-delà est un logo mal
# exporté, pas un besoin.
TAILLE_MAX_OCTETS = 2 * 1024 * 1024

# De quoi reconnaître un type sans charger le fichier : le plus long préfixe
# de l'allowlist est celui du WEBP (« RIFF » + taille + « WEBP »).
OCTETS_ENTETE = 16


def _trop_lourd(detail: str) -> ErreurApi:
    return ErreurApi(
        "fichier_trop_lourd",
        "Image trop volumineuse (2 Mo maximum).",
        413,
        {"taille_octets": detail},
    )


@router.post(
    "/reglages/mails-rdv/signature/images",
    response_model=ImageSignatureDeposee,
    status_code=201,
)
def deposer_image_signature(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    fichier: UploadFile = File(...),
) -> dict:
    """Dépose une image de signature et rend son URL publique stable, celle
    qui entrera dans le `<img src>` du HTML assemblé."""
    # Deux gardes de taille plutôt qu'une, comme au dépôt de pièces :
    # `fichier.size` refuse le cas courant sans lire un octet, et la lecture
    # bornée protège la RAM du process même si `size` est absent ou ment.
    if fichier.size is not None and fichier.size > TAILLE_MAX_OCTETS:
        raise _trop_lourd(str(fichier.size))
    contenu = fichier.file.read(TAILLE_MAX_OCTETS + 1)
    if len(contenu) > TAILLE_MAX_OCTETS:
        raise _trop_lourd(f"> {TAILLE_MAX_OCTETS}")
    if not contenu:
        raise ErreurApi("champs_invalides", "Fichier vide.", 422, {"fichier": "vide"})

    trouve = securite_fichiers.detecter_type_image_signature(contenu[:OCTETS_ENTETE])
    if trouve is None:
        raise ErreurApi(
            "type_fichier_refuse",
            "Format d'image non accepté : PNG, JPEG, GIF ou WEBP.",
            415,
        )
    mime, extension = trouve

    # Storage AVANT la ligne, même ordre que les pièces : une ligne sans
    # objet donnerait une image cassée dans un mail déjà parti, un objet sans
    # ligne n'est qu'un déchet silencieux.
    image_id = uuid.uuid4()
    stockage_signatures.enregistrer(image_id, contenu, mime, extension)
    session.add(
        ImageSignature(
            id=image_id,
            utilisateur_id=utilisateur.id,
            mime=mime,
            extension=extension,
            taille_octets=len(contenu),
        )
    )
    session.commit()
    return {
        "id": image_id,
        "url": stockage_signatures.url_publique(image_id),
        "mime": mime,
        "taille_octets": len(contenu),
    }


@router_public.get("/images-signature/{image_id}")
def lire_image_signature(image_id: uuid.UUID, session: SessionDep) -> Response:
    """Sert l'image d'une signature, SANS authentification : c'est un client
    mail qui la charge.

    `inline` est obligatoire (c'est un `<img>`), donc `nosniff` l'est aussi :
    le navigateur doit s'en tenir au type que nous avons déduit des octets et
    ne jamais renifler autre chose dans le contenu. Le cache est long : une
    image de signature ne change pas, un nouveau dépôt crée un nouvel id."""
    image = session.execute(
        sa.select(ImageSignature).where(ImageSignature.id == image_id)
    ).scalar_one_or_none()
    if image is None:
        raise introuvable("Image introuvable.")
    contenu = stockage_signatures.lire(image.id, image.extension)
    if contenu is None:
        raise introuvable("Image introuvable.")
    return Response(
        content=contenu,
        media_type=image.mime,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
