# CRM Prospection, front

React + Vite + TypeScript + Tailwind + shadcn/ui + TanStack Query, tests vitest.

Périmètre : leads (liste, import CSV, appels, statuts), prospects (étapes R-1,
R0, R1, R2, Rsign, rendez-vous, report, no-show, pause, perte, signature),
pipe commercial (kanban des cinq étapes, glisser-déposer vers l'étape
adjacente, business potentiel PU / PP / PS saisi à la main, pastilles de
taille, totaux), fiche prospect (foyer, bilan patrimonial complet,
rendez-vous et business potentiel, journal, conformité client, lien de
dépôt), fiche société, portail public de dépôt des pièces (`/depot/:jeton`),
réglages personnels (mot de passe, signature de mail, Google, Yousign),
écran Mon cabinet (identité utile au DER, conformité du cabinet par
agrément avec dépôt et validation des pièces, assureurs partenaires,
archives) et cloche des alertes d'échéance.

Un dossier signé en Rsign sort du pipe sans devenir client : il reste un
prospect, retrouvable sous le filtre « Signés » de la liste Prospects.

L'IA (Mistral) est facultative. Elle analyse le compte rendu ou l'audio d'un
rendez-vous (bilan prérempli, propositions à arbitrer en tête de chaque
section de la fiche), lit les pièces déposées d'un client (propositions à
valider ou refuser) et les pièces du cabinet. La clé se pose dans Réglages,
onglet Compte, rubrique « Clés API » (administrateur ou titulaire d'un
cabinet), avec la consommation estimée ; à défaut, `MISTRAL_API_KEY` du
fichier `.env` de l'API sert de repli. Sans clé, ces gestes se disent
désactivés et renvoient vers Réglages : tout se saisit à la main.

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
