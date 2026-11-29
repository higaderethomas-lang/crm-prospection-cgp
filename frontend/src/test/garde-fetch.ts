/**
 * GARDE : UN TEST NE SORT JAMAIS SUR LE RÉSEAU.
 *
 * Mesuré sur une passe complète de `vitest run` : 1 414 appels
 * partaient vraiment vers `http://localhost:8000`, dont 1 391 revenus en 401
 * (identifiants de fixture : `/personnes/p1/questionnaires`,
 * `/referentiel/conseillers`, `/moi`...). La suite restait VERTE, parce que
 * l'erreur était avalée par react-query ou par un `catch` d'écran, et que
 * jsdom se contentait de tenter une navigation vers `/login` (`api-core.ts`,
 * branche 401). Rien ne le signalait.
 *
 * Ce que ça coûte, dans les deux décors :
 * - en CI il n'y a aucune API à joindre : les mêmes appels partent en erreur
 *   réseau, chacun avec son temps d'attente, pour un test qui reste vert ;
 * - sur un poste où l'API tourne, une passe de tests noie son journal, et un
 *   test « vert » l'est peut-être grâce à une vraie réponse du back, pas grâce
 *   à ce qu'il affirme.
 *
 * D'où cette garde : `fetch` global refuse tout appel, et le test qui a laissé
 * fuir se termine ROUGE, en nommant l'URL. Une fuite silencieuse devient un
 * échec de test.
 *
 * LE REFUS NE SUFFIT PAS À FAIRE ROUGIR. Une promesse rejetée est avalée
 * exactement comme l'était le 401 : c'est le `afterEach` ci-dessous qui fait
 * tomber le test, sur la liste des appels retenus. Ne pas retirer l'un en
 * gardant l'autre.
 *
 * L'IMPUTATION PEUT GLISSER D'UN TEST. Un test qui n'attend rien se termine
 * avant que le `fetch` lancé par son propre rendu ne parte : la fuite est alors
 * retenue pendant le test SUIVANT, et c'est lui qui rougit. L'URL, elle, reste
 * juste : c'est elle qu'il faut lire, pas le nom du test.
 *
 * COMMENT CONTOURNER, QUAND C'EST LÉGITIME. Un test qui exerce `fetch`
 * lui-même (les clients d'API : `api-core.test.ts`, `api-depot-public.test.ts`
 * et consorts) pose son propre double, et la garde s'efface derrière :
 *
 *     vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reponse));
 *
 * `vi.spyOn(globalThis, "fetch")` convient aussi. Pour un test d'écran, le
 * bon niveau n'est presque jamais `fetch` mais le module client
 * (`vi.mock("@/lib/api-crm")`) ou la fonction appelée (`vi.spyOn`) : c'est ce
 * que fait le reste de la suite.
 *
 * Chargée comme `setupFiles` des DEUX projets de `vitest.config.ts` (`modules`
 * et `rendu`) : les clients d'API sont testés en `node`, les écrans en `jsdom`,
 * et les deux fuyaient.
 */
import { afterEach, vi } from "vitest";

/* UN JETON FACTICE POUR TOUS. `requete` ne part pas sans jeton
 * (`lib/api-core.ts`) : sans lui, un test sans session (c'est-à-dire tous)
 * échouerait AVANT `fetch` : la garde ci-dessous ne verrait
 * plus les écrans qui oublient de doubler leur client d'API, et ces fuites
 * redeviendraient des erreurs avalées sous un test vert. Partiel : le reste du
 * module garde son code, et un test qui double `@/lib/auth` lui-même garde
 * la main. */
vi.mock("@/lib/auth", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth")>()),
  jetonAcces: async () => "jeton-de-test",
}));

/* Le badge de parcours de la fiche charge son étape à l'ouverture : double
 * partout, sauf dans le test qui l'exerce et pose son propre double. */
vi.mock("@/lib/api-parcours", () => ({
  parcoursDeVente: async () => ({ etape: null, statut: null, date_prochain_rdv: null }),
}));

/** Les appels refusés depuis la fin du test précédent. */
const fuites: string[] = [];

function decrire(entree: RequestInfo | URL, init?: RequestInit): string {
  if (typeof entree === "string") return `${init?.method ?? "GET"} ${entree}`;
  if (entree instanceof URL) return `${init?.method ?? "GET"} ${entree.href}`;
  // Une `Request` porte sa propre méthode, que `init` peut encore écraser.
  const requete = entree as Request;
  return `${init?.method ?? requete.method ?? "GET"} ${requete.url}`;
}

class AppelReseauNonDouble extends Error {
  constructor(appel: string) {
    super(
      `Appel réseau non doublé pendant un test : ${appel}. ` +
        "Double le module client (vi.mock / vi.spyOn), ou vi.stubGlobal(\"fetch\", ...) " +
        "si le test vise fetch lui-même.",
    );
    this.name = "AppelReseauNonDouble";
  }
}

globalThis.fetch = ((entree: RequestInfo | URL, init?: RequestInit) => {
  const appel = decrire(entree, init);
  fuites.push(appel);
  // Rejet, et pas une réponse d'erreur fabriquée : c'est exactement ce que le
  // code sous test rencontrera en CI, où aucune API n'écoute.
  return Promise.reject(new AppelReseauNonDouble(appel));
}) as typeof fetch;

afterEach(() => {
  if (fuites.length === 0) return;
  // Dédoublonné : un écran qui monte trois fois le même hook rendrait trois
  // fois la même ligne, et l'appel suivant serait illisible.
  const distincts = [...new Set(fuites)];
  const total = fuites.length;
  fuites.length = 0;
  throw new Error(
    [
      `Ce test a laissé partir ${total} appel(s) réseau non doublé(s) :`,
      ...distincts.map((appel) => `  - ${appel}`),
      "",
      "Un test ne joint jamais l'API : en CI elle n'existe pas, et sur un poste",
      "où elle tourne la réponse est un 401 avalé en silence.",
      "Double le module client (vi.mock / vi.spyOn) ou, si le test vise fetch",
      'lui-même, pose vi.stubGlobal("fetch", ...). Détail dans src/test/garde-fetch.ts.',
    ].join("\n"),
  );
});
