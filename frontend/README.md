# CRM Prospection, front

React + Vite + TypeScript + Tailwind + shadcn/ui + TanStack Query, tests vitest.

Périmètre : leads (liste, import CSV, appels, statuts), prospects (étapes R-1,
R0, R1, rendez-vous, report, no-show, pause, perte), fiche prospect (foyer,
bilan patrimonial complet, rendez-vous, journal, conformité client, lien de
dépôt), fiche société, portail public de dépôt des pièces (`/depot/:jeton`),
réglages personnels (mot de passe, signature de mail, Google, Yousign) et
identité du cabinet utile au DER.

## Lancer

Le front a besoin de l'API (dossier `backend/`, port 8021 par défaut).

```sh
npm ci
npm run dev       # http://localhost:5183
npm run build     # build de production dans dist/
npm test          # vitest
npm run lint      # eslint
npm run typecheck # tsc
```

## Configuration

`VITE_API_URL` (voir `.env.example`) : URL de l'API, `/api/v1` compris.
Défaut : `http://localhost:8021/api/v1`.

## Connexion

`POST /api/v1/auth/connexion` rend un jeton JWT, gardé dans le `localStorage`
(clé `crm.jeton`) et envoyé en `Authorization: Bearer`. Un 401 oublie le jeton
et renvoie au login. Un compte au mot de passe provisoire (`doit_changer_mdp`
dans le jeton) passe d'abord par `/changer-mot-de-passe`. Les comptes se
créent et se réinitialisent côté API (`python -m app.creer_utilisateur`).
