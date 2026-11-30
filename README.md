# CRM Prospection

Un CRM de prospection pour conseillers en gestion de patrimoine (CGP) : des
leads jusqu'à la signature, avec le bilan patrimonial, la conformité client et
la conformité du cabinet.

## Ce que fait l'application

- **Leads** : import CSV, appels et leur issue, statuts (nouveau, injoignable,
  à rappeler, RDV pris, pas intéressé, hors cible, opposition), pot commun.
- **Prospects et pipe commercial** : cinq étapes, R-1 (présentation du
  cabinet), R0 (entrée en relation), R1 (découverte et bilan), R2 (stratégie
  et mise en place) et Rsign (souscription), en liste ou en kanban (glisser
  vers l'étape voisine), avec rendez-vous, report, rendez-vous manqué,
  relance, pause et perte. Le business potentiel (PU, PP, PS) se saisit à la
  main à chaque étape ; il est exigé pour passer en R2. Après Rsign, le
  dossier est marqué signé : il sort du pipe et se retrouve par le filtre
  « Signés » de la liste Prospects.
- **Fiche prospect** : foyer, bilan patrimonial complet (état civil et famille,
  patrimoine personnel et professionnel, revenus, fiscalité, charges, objectifs,
  crédits, retraite, prévoyance), rendez-vous, journal, documents.
- **Fiche société** : la société et les personnes qui y sont liées.
- **Conformité client** : document d'entrée en relation (DER), lettre de
  mission, bilan signé, contrôle LCB-FT, criblage contre le registre national
  des gels d'avoirs, signature électronique Yousign, lien de dépôt des pièces
  pour le client.
- **Suivi des signatures** : les documents de conformité client partis en
  signature, en cours ou signés ces 30 derniers jours, avec « Relancer »
  proposé après cinq jours sans réponse.
- **Statuts du cabinet** (écran Mon cabinet) : trois statuts se déclarent
  librement, seuls ou combinés : CIF (association professionnelle, numéro
  d'adhérent, conseil indépendant ou non, conditions de la mission), COA et
  carte T. Au moins un statut principal (CIF ou COA) est requis, et un CIF sans
  COA ne reçoit jamais de fonds. Le DER et la lettre de mission s'adaptent aux
  statuts ; la convention de réception-transmission d'ordres (RTO), avec son
  barème d'honoraires, n'est générée que pour un cabinet CIF.
- **Conformité du cabinet** (écran Mon cabinet) : déclaration des agréments
  (CIF, COA, carte T), checklist annuelle des pièces exigées selon les statuts, dépôt d'une pièce ou
  d'un lot (rangé automatiquement), validation par le conseiller, archives,
  échéances et relances, contrôle du numéro au registre ORIAS, liste des
  assureurs du cabinet (reprise dans le DER). La lecture des pièces par IA
  (Mistral) est facultative.
- **Google** : agenda et envoi de mails depuis la boîte du conseiller.
- **IA (Mistral, facultative)** : analyse des rendez-vous (transcript texte,
  PDF ou audio) qui remplit la fiche, le bilan et le KYC, et lecture des
  pièces client déposées ; chaque valeur incertaine attend la validation du
  conseiller. La clé se saisit dans Réglages (voir plus bas).

## Prérequis

- Docker (pour Postgres)
- Python 3.12 et [uv](https://docs.astral.sh/uv/)
- Node.js 20 ou plus récent et npm

## Installer et lancer

```sh
# 1. La base de données (Postgres 16 sur le port 5440)
docker compose up -d

# 2. L'API (port 8021)
cd backend
uv sync
cp .env.example .env
#    puis remplir JWT_SECRET et CLE_CHIFFREMENT_SECRETS dans .env
#    (les commandes pour les générer sont écrites dans le fichier)
uv run playwright install chromium   # sert au rendu des PDF
uv run alembic upgrade head
uv run python -m app.seed_demo       # données fictives de démonstration
uv run uvicorn app.main:app --reload --port 8021

# 3. Le front (port 5183), dans un autre terminal
cd frontend
npm ci
npm run dev
```

Ouvrir http://localhost:5183 : l'application s'ouvre directement sur le
compte de démonstration, sans écran de connexion (réglage
`CONNEXION_AUTOMATIQUE` de `backend/.env`).

Pour remettre l'écran de connexion, vider `CONNEXION_AUTOMATIQUE` puis
relancer l'API. **À faire impérativement si l'application est installée sur un
serveur avec de vraies données clients.** La connexion automatique ne marche de
toute façon que depuis la machine elle-même. Compte de démonstration :

- email : `demo@exemple.fr`
- mot de passe : `Demo-CRM-2026`

Toutes les données de démonstration sont inventées.

## Comptes

Créer un compte, ou réinitialiser le mot de passe d'un compte existant :

```sh
cd backend
uv run python -m app.creer_utilisateur --email jeanne@exemple.fr \
    --mot-de-passe 'Un-mot-de-passe-long' --prenom Jeanne --nom Martin \
    --cabinet "Cabinet Martin"
```

Avec `--provisoire`, l'utilisateur devra changer son mot de passe à la
première connexion.

## Intégrations facultatives

L'application fonctionne sans elles ; les gestes concernés se disent
simplement désactivés.

- **Google (Agenda, Gmail)** : créer un client OAuth « Application Web » dans
  un projet Google Cloud, avec l'URI de redirection
  `http://localhost:8021/api/v1/oauth/google/callback`, puis remplir
  `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` et `GOOGLE_REDIRECT_URI` dans
  `backend/.env`. Chaque conseiller connecte ensuite sa boîte depuis Réglages.
- **Yousign** : chaque cabinet pose sa clé d'API Yousign dans Réglages.
- **Mistral (IA du CRM et du KYC)** : la clé de la console Mistral
  (https://console.mistral.ai) se saisit dans **Réglages > Clé Mistral**, par
  l'administrateur groupe ou le titulaire du cabinet. Elle est vérifiée avant
  d'être enregistrée, puis chiffrée en base. Repli : tant qu'aucune clé n'a été
  saisie dans Réglages, `MISTRAL_API_KEY` de `backend/.env` sert ; une clé
  supprimée dans Réglages coupe l'IA sans retomber sur `.env`. Ce que l'IA
  fait :
  - **analyse des rendez-vous** (fiche prospect, section Rendez-vous) : un
    transcript collé, un transcript PDF (export de visio) ou l'audio du
    rendez-vous (transcrit par Voxtral, non conservé) remplit la fiche, le
    bilan et le KYC ; ce qui est incertain ou contredit la fiche attend la
    confirmation du conseiller, et les bénéficiaires effectifs entendus ne
    sont créés qu'après confirmation ;
  - **lecture des pièces client** déposées par le conseiller ou par le client
    via le lien de dépôt (pièce d'identité, justificatif de domicile, avis
    d'imposition, bulletin de salaire, taxe foncière, livret de famille, Kbis,
    statuts, liasse, relevé de placement, tableau d'amortissement) : les
    valeurs lues deviennent des propositions à valider ou refuser. Une partie
    se lit sans IA, par des règles locales (bande MRZ, couche texte des PDF) ;
  - **contrôle de conformité des pièces client**, sans IA et donc sans clé :
    chaque pièce déposée est lue par des règles locales (bande MRZ, titre du
    document, bloc d'adresse, couche texte des PDF), rangée dans sa case si
    personne ne l'a typée, puis contrôlée : pièce d'identité expirée ou qui
    expire, face manquante, justificatif de domicile de plus de 3 mois (un
    an pour une pièce annuelle), pièce au nom d'un tiers, état civil ou
    adresse qui divergent de la fiche, case qui ne correspond pas. Les
    verdicts s'affichent sur la fiche (Conformité client, pièces du
    dossier) ; « Analyser » les recalcule. Au portail du client, une pièce
    expirée, trop ancienne ou au nom d'un tiers est refusée au dépôt
    (422 `piece_refusee`) avec la raison et ce qu'il faut envoyer à la
    place, et seulement quand la lecture est sûre : une photo ou un scan
    sans texte entre toujours, marqué « contrôle sans conclusion ». Une
    pièce d'identité à 30 jours de son expiration redevient attendue, et
    l'avis d'impôt de l'année à l'adresse de la fiche tient lieu de
    justificatif de domicile ;
  - **lecture des pièces du cabinet** (conformité, « Vérifier par IA »).

  Sans clé, rien ne bloque : les gestes IA se disent désactivés et renvoient
  vers Réglages, les routes répondent 409 `mistral_non_configure`, tout se
  saisit à la main. Le coût est plafonné par cabinet et par jour
  (`IA_PLAFOND_JOURNALIER_EUR_HT`, 10 EUR HT par défaut), chaque appel est
  journalisé (table `appel_ia`) et la consommation estimée se lit dans
  Réglages. Le casier judiciaire n'est jamais envoyé à l'IA. Les tests
  n'appellent jamais Mistral.
- **Registre ORIAS** : à la validation d'une attestation ORIAS, le numéro est
  vérifié sur le site public orias.fr. Sans réseau, rien n'est bloqué.

Les échéances des pièces du cabinet (RC pro, ORIAS, Kbis...) se relancent
par une tâche quotidienne, `uv run python -m app.alerter_conformite_cabinet`
depuis `backend/` ; les autres tâches périodiques sont listées dans
`backend/README.md`.

## Tests

```sh
cd backend && unset NODE_OPTIONS && uv run pytest && uv run ruff check .
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
```

Les tests du backend utilisent la base `crm_prospection_tests`, créée par
Docker au premier démarrage.

## Organisation du code

```
backend/    API FastAPI, SQLAlchemy 2, Alembic (migrations 0001 à 0005)
  app/routers/    les routes HTTP
  app/services/   la logique métier (bilan, LCB-FT, signature, mails...)
  app/models/     les tables
  ROUTES.txt      la liste des routes servies
frontend/   React, Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query
  src/pages/        les écrans
  src/components/   les composants (crm/, societe/, commun/, ui/...)
```

Plus de détails dans `backend/README.md` et `frontend/README.md`.
