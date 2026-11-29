"""La clé de l'API Mistral, FACULTATIVE.

Elle se lit dans la configuration (`MISTRAL_API_KEY`, `backend/.env`), comme
les autres intégrations facultatives (Google, Yousign). Sans elle, la lecture
des pièces du cabinet passe en saisie manuelle et le geste « Vérifier par IA »
se dit désactivé : rien d'autre ne change. Aucun écran ne la saisit et elle ne
sort jamais vers le front (seul le booléen `ia_disponible` le fait).
"""

import logging

from app.config import reglages

journal = logging.getLogger(__name__)


def cle_active() -> str | None:
    """La clé posée, ou None (clé absente ou vide)."""
    cle = (reglages.mistral_api_key or "").strip()
    return cle or None


def signaler_cle_refusee(cle: str) -> None:
    """Mistral a répondu 401 : la clé est refusée. Elle se dit au journal,
    jamais en clair (ses quatre derniers caractères seulement), pour qu'un
    exploitant la remplace dans `backend/.env`."""
    journal.error("clé Mistral refusée (401) : ...%s, à remplacer dans MISTRAL_API_KEY", cle[-4:])
