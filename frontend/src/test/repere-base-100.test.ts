/**
 * Le repère d'un graphe en base 100.
 *
 * Le `String(number)` de JS rendrait « 116.8 » à l'anglaise, sous une
 * infobulle qui dit « 103,4 ». Le formateur est nommé pour être testé.
 */
import { describe, expect, it } from "vitest";

import { repereBase100, reperePourcentage } from "@/lib/graphes";

describe("repère d'un graphe en base 100", () => {
  it("écrit une décimale, à la française", () => {
    expect(repereBase100(116.8)).toBe("116,8");
    expect(repereBase100(100)).toBe("100,0");
    expect(repereBase100(97.04)).toBe("97,0");
  });

  it("ne rend jamais le point anglais", () => {
    for (const v of [0.5, 103.45, 250.25]) expect(repereBase100(v)).not.toContain(".");
  });
});

/**
 * Le repère d'un axe en pourcentage, nommé pour être testé. Entier sans
 * décimale, sinon une ; espace insécable avant le pourcent, sans quoi
 * Recharts poserait le « % » seul à la ligne.
 */
describe("repère d'un axe en pourcentage", () => {
  it("écrit l'entier sans décimale, le reste avec une, à la française", () => {
    expect(reperePourcentage(-16)).toBe("-16\u00a0%");
    expect(reperePourcentage(0)).toBe("0\u00a0%");
    expect(reperePourcentage(2.5)).toBe("2,5\u00a0%");
  });

  it("ne coupe jamais avant le pourcent", () => {
    for (const v of [-16, 4, 12.5]) expect(reperePourcentage(v)).not.toContain(" %");
  });
});
