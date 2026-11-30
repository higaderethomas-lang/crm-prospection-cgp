"""Réglages lus dans l'environnement, ou dans `backend/.env` en local.

Seuls `DATABASE_URL` et `JWT_SECRET` sont obligatoires. Yousign et Google sont
facultatifs : vides, l'application démarre et ces gestes se disent désactivés.
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Reglages(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Chaîne de connexion Postgres, pilote psycopg 3.
    database_url: str

    # Secret de signature des jetons de session (HS256, app/auth.py). Au
    # moins 32 caractères : `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
    jwt_secret: str
    # Durée de vie d'un jeton de session, en heures.
    jwt_duree_heures: int = 12

    # Connexion automatique : l'email d'un compte existant. Posé, le front
    # s'ouvre directement sur ce compte, sans écran de connexion
    # (app/routers/auth.py). Réservé à un poste local : la route refuse toute
    # requête qui ne vient pas de la machine elle-même. Vide : désactivée.
    connexion_automatique: str | None = None

    # Racine du stockage des fichiers (photos, PDF, pièces déposées) : un
    # sous-dossier par « bucket » (app/services/stockage_fichiers.py).
    stockage_dossier: str = "./donnees/fichiers"

    # Répertoire de logs JSON persistants. Absent : stdout seul.
    logs_dir: str | None = None

    # Lève la garde des seeds, qui refusent par défaut toute base non locale.
    seed_cible_distante: bool = False

    # Clé Fernet de chiffrement au repos des secrets (jeton clair des liens de
    # dépôt, jetons Google, identifiants Yousign). Absente : ces gestes lèvent
    # une erreur explicite. Générer :
    # python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    cle_chiffrement_secrets: str | None = None

    # Adresse à laquelle le client final joint l'application : compose les
    # liens du portail de dépôt envoyés par mail.
    app_url_publique: str = "http://localhost:5183"

    # Origines autorisées par le CORS (front Vite de développement).
    cors_origines: list[str] = ["http://localhost:5183"]

    # Connexion Google (Gmail en envoi, Agenda) par conseiller, OAuth délégué.
    # Les trois vides : la connexion Google est désactivée.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None

    # Clé API Mistral (secret), FACULTATIVE, en REPLI : la clé saisie dans
    # Réglages (chiffrée en base, `app/services/cle_mistral.py`) fait foi ;
    # celle-ci ne sert que tant qu'aucune ligne n'existe en base. Elle sert
    # l'analyse des rendez-vous, la lecture des pièces client et des pièces du
    # cabinet (`app/services/mistral_ocr.py`). Sans clé : les gestes IA se
    # disent désactivés, le reste se saisit à la main. Jamais dans le dépôt,
    # jamais côté front. Point d'accès européen seul, endpoints sans état.
    # Avant toute donnée client réelle : un contrat avec le fournisseur qui
    # couvre le traitement (DPA, Zero Data Retention).
    mistral_api_key: str | None = None
    mistral_timeout_s: float = 120.0
    mistral_max_tentatives: int = 8
    # Espace minimal entre deux requêtes Mistral (anti-429 proactif, tous
    # threads du process). 0 = désactivé.
    mistral_intervalle_min_requetes_s: float = 0.34
    # Plafond du jour de l'IA, en EUR HT estimés depuis minuit (Paris), par
    # cabinet (`app/services/ia/plafond.py`) : au-delà, un appel automatique
    # ne part plus ; le geste d'un utilisateur passe et le journal le dit.
    # 0 l'éteint.
    ia_plafond_journalier_eur_ht: float = 10.0

    @field_validator(
        "google_client_id", "google_client_secret", "google_redirect_uri",
        "cle_chiffrement_secrets", "logs_dir", "connexion_automatique",
        "mistral_api_key", mode="before",
    )
    @classmethod
    def _vide_vaut_absent(cls, valeur: object) -> object:
        """Une variable posée mais vide (copiée telle quelle de `.env.example`)
        vaut « non renseignée »."""
        return None if isinstance(valeur, str) and not valeur.strip() else valeur

    @field_validator("app_url_publique", mode="before")
    @classmethod
    def _url_vide_vaut_defaut(cls, valeur: object) -> object:
        if isinstance(valeur, str) and not valeur.strip():
            return "http://localhost:5183"
        return valeur


reglages = Reglages()
