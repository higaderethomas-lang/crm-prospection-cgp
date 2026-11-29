"""Réglages personnels d'un utilisateur."""

from app.models.organisation import Utilisateur


def photo_du_cgp(utilisateur: Utilisateur) -> str | None:
    """L'URL de la photo du conseiller connecté, ou None.

    Elle vient de sa signature de mail (`signature_structuree`) :
    c'est la seule photo de lui qu'il dépose, et lui en demander une
    seconde pour l'en-tête serait lui faire déposer deux fois le même
    fichier. L'URL est déjà absolue et servie
    par la route publique des images de signature, donc utilisable
    telle quelle dans un `<img src>`.

    Chaîne vide traitée comme absente : le formulaire de signature écrit
    "" quand le champ n'est pas rempli, et un `src=""` recharge la page
    courante dans certains navigateurs.
    """
    champs = utilisateur.signature_structuree or {}
    return (champs.get("photo_url") or "").strip() or None
