import { configDefaults, defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react-swc";
import path from "path";

// DEUX PERIMETRES, DEUX ENVIRONNEMENTS.
//
// Tout en `jsdom`, un faux navigateur remonterait une fois PAR FICHIER, et
// les fichiers vivent a plat dans `src/test/`. Les modules purs (formats,
// telephone, import de leads, clients d'API) paieraient ce decor sans jamais
// s'en servir, et `vitest` serait le premier poste de la CI. D'ou le partage
// ci-dessous, par liste explicite puisque l'arborescence est plate.
//
// CE QU'UN TEST JSDOM PROUVE, ET CE QU'IL NE PROUVERA JAMAIS. jsdom n'a AUCUN
// moteur de mise en page : pas de flexbox, pas de largeur calculee,
// `offsetWidth` vaut 0 partout. Un test de rendu prouve la STRUCTURE (qui est
// empile avec qui) et le CONTENU CONDITIONNEL (ce qui s'affiche, dans quel cas,
// avec quel texte). La geometrie, elle, se verifie au navigateur, a la main. Ne
// pas ecrire ici un test qui mesure des pixels : il serait vert par
// construction.

// Les `.test.ts` qui touchent quand meme au DOM, directement ou via le module
// qu'ils exercent. Liste etablie a l'EXECUTION et pas au grep : c'est en
// general le module sous test, pas le fichier de test, qui appelle `window`.
// Un fichier qui rougit en `node` s'ajoute ici avec son motif.
//
// Trois motifs a ce jour :
//
// `localStorage` - un test qui s'en sert POUR LUI-MEME, comme memoire locale au
// poste. Ce motif ne couvre pas la chaine d'import vers `@/lib/auth` : un
// module qui lirait `localStorage` a son CHARGEMENT tuerait a la collecte tout
// test qui l'atteint, meme de loin, et renverrait des fichiers en jsdom.
//
// `window.open` - `ouvrirPiece` (`api-base-client.ts`) et `ouvrirPdfDocument`
// (`api-reglementaire.ts`) ouvrent l'onglet AVANT le `await`, sinon Safari le
// bloque. Leurs tests verifient precisement cet ordre, ils ont besoin d'un vrai
// `window`.
//
// `window.location` - `api-core.test.ts` met `window.location` de cote, le
// remplace par un objet a lui puis ecrit dans son `pathname` : il lui faut un
// vrai `location` a redefinir.
const FICHIERS_DOM = [
  // window.open
  "src/test/api-base-client-pieces.test.ts",
  "src/test/api-rapport-proposition.test.ts",
  "src/test/api-reglementaire-pdf.test.ts",
  // ancre `download` posée par `pose-fichier` (repli PowerPoint des supports)
  "src/test/supports-repli-pptx.test.ts",
  // window.location
  "src/test/api-core.test.ts",
  "src/test/api-core-sans-jeton.test.ts",
  // `urlPubliqueDepot` compose le lien depuis `window.location.origin`
  "src/test/api-lien-depot.test.ts",
  // localStorage, jeton de session (`crm.jeton`)
  "src/test/auth-jeton.test.ts",
  // localStorage, memoire de visite du portail de depot, locale au poste
  "src/test/lien-depot-visite.test.ts",
  // localStorage, via la chaine d'import vers @/lib/auth
  "src/test/erreurs.test.ts",
  "src/test/fiche-client.test.ts",
  // importe @/pages/FicheClient, dont la chaine d'import touche le DOM
  "src/test/titulaire-depuis-attribution.test.ts",
  "src/test/mot-de-passe.test.ts",
  "src/test/plage-frais-entree.test.ts",
  "src/test/plage-frais-gestion.test.ts",
];

export default defineConfig({
  plugins: [react()],
  test: {
    globals: true,
    // La suite ne lit JAMAIS le `.env.local` du poste pour l'URL de l'API :
    // dix tests d'API assertent l'URL par defaut en dur, et un poste qui vise
    // un back sur un autre port (VITE_API_URL=...:8001 dans .env.local) les
    // rougirait sans qu'aucun code ait change. La valeur
    // figee ici est celle du defaut de api-core.ts et api-depot-public.ts.
    env: {
      VITE_API_URL: "http://localhost:8000/api/v1",
    },
    // Au-dessus du délai de `findBy` (5 s, `src/test/setup.ts`), sinon les deux
    // tombaient ensemble : le test mourait en « Test timed out » avant que
    // `findBy` ait pu dire ce qu'il n'a pas trouvé, ou qu'il en a trouvé
    // plusieurs.
    testTimeout: 10000,
    // ISOLATION PAR FICHIER : ON, et c'est mesure, pas un defaut subi.
    // L'overhead par fichier coute ~360 s en CI pour ~196 s de tests reels
    // et couper l'isolation les rendrait. Mais mesure : `isolate: false`
    // POSE PAR PROJECT est inerte en vitest
    // 3.2.4 (profil CI strictement identique a l'isolation complete), et le
    // vrai bouton (racine, ou poolOptions.forks.isolate) rend 1950 rouges
    // sur 294 fichiers - la suite depend massivement du contexte neuf par
    // fichier (jsdom partage, etat de module, mocks non restaures).
    // Rallumer ce levier = un travail d'hygiene de tests fichier par
    // fichier, pas une ligne de config. Ne pas remettre `isolate: false`
    // sans ce travail.
    projects: [
      {
        extends: true,
        test: {
          name: "modules",
          environment: "node",
          // Meme portee que l'`include` unique d'avant le partage
          // (`src/**/*.{test,spec}.{ts,tsx}`), coupee en deux par l'extension :
          // un futur fichier de test pose ailleurs que dans `src/test/` reste
          // ramasse, et un `.spec.` aussi.
          include: ["src/**/*.{test,spec}.ts"],
          exclude: [...configDefaults.exclude, ...FICHIERS_DOM],
          // Aucun autre décor ici : `setup.ts` touche `window`, qui n'existe
          // pas en `node`. Seule la garde de réseau est commune aux deux
          // projets, parce que les deux fuyaient.
          setupFiles: ["./src/test/garde-fetch.ts"],
        },
      },
      {
        extends: true,
        test: {
          name: "rendu",
          environment: "jsdom",
          // Tout `.tsx` rend un composant React, plus les `.ts` renvoyes ici
          // par FICHIERS_DOM. Reunis, les deux `include` recouvrent exactement
          // l'ancien `src/**/*.{test,spec}.{ts,tsx}` : aucun fichier ne peut
          // tomber entre les deux perimetres et disparaitre en silence.
          include: ["src/**/*.{test,spec}.tsx", ...FICHIERS_DOM],
          setupFiles: ["./src/test/garde-fetch.ts", "./src/test/setup.ts"],
        },
      },
    ],
  },
  resolve: {
    alias: { "@": path.resolve(__dirname, "./src") },
  },
});
