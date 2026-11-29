# CRM Prospection : API

FastAPI, SQLAlchemy 2, Alembic, Postgres 16. Python 3.12 géré par
[uv](https://docs.astral.sh/uv/).

Périmètre : leads (import, appels, statuts), prospects (pipe R-1, R0, R1,
rendez-vous), fiche prospect et bilan patrimonial, fiches société, conformité
client (DER, lettre de mission, bilan signé, LCB-FT, criblage gel des avoirs,
signature Yousign, portail de dépôt des pièces), Google Agenda et Gmail.

## Installer

```sh
# À la racine du projet : Postgres sur le port 5440 (bases crm_prospection et
# crm_prospection_tests).
docker compose up -d

cd backend
uv sync
cp .env.example .env   # puis remplir JWT_SECRET et CLE_CHIFFREMENT_SECRETS
uv run playwright install chromium   # rendu PDF des documents
```

## Migrer et semer

```sh
uv run alembic upgrade head
uv run python -m app.seed_demo        # données fictives, compte demo@exemple.fr / Demo-CRM-2026
```

Créer un compte (ou réinitialiser son mot de passe, seule voie de « mot de
passe oublié ») :

```sh
uv run python -m app.creer_utilisateur --email jeanne@exemple.fr \
    --mot-de-passe 'Un-mot-de-passe-long' --prenom Jeanne --nom Martin \
    --cabinet "Cabinet Martin" [--provisoire]
```

## Lancer

```sh
uv run uvicorn app.main:app --reload --port 8021
```

Connexion : `POST /api/v1/auth/connexion` avec `{"email", "mot_de_passe"}`
rend `{"jeton", "expire_le"}`. Toutes les autres routes `/api/v1` attendent
`Authorization: Bearer <jeton>`. La liste des routes est dans `ROUTES.txt`.

Yousign et Google sont facultatifs : sans compte Yousign posé dans les
Réglages du cabinet, ou sans `GOOGLE_CLIENT_ID`, ces gestes se disent
désactivés et le reste fonctionne.

Tâches périodiques (à poser en cron si besoin) : `python -m app.envoyer_emails`
(mails programmés), `python -m app.relire_agendas`, `python -m
app.relire_signatures`, `python -m app.rafraichir_google`, `python -m
app.rafraichir_gels_avoirs` (registre des gels), `python -m
app.regles_leads_quotidiennes`.

## Tester

```sh
unset NODE_OPTIONS
uv run pytest            # base crm_prospection_tests, schéma posé automatiquement
uv run ruff check .
```

Chaque test tourne dans une transaction annulée : la base de tests reste vide.
