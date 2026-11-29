/**
 * La fiche cabinet n'affiche pas « Honoraires et Commission et Autre »,
 * ni « Perception de sur-commissions » au-dessus d'une mention qui écrit
 * « surcommissions ».
 */
import { describe, expect, it } from "vitest";

import { libelleModesRemuneration } from "@/components/administration/FicheCabinet";

describe("modes de rémunération en phrase", () => {
  it.each([
    [["commission"], "Commission"],
    [["honoraires", "commission"], "Honoraires et commission"],
    [["honoraires", "commission", "autre"], "Honoraires, commission et autre"],
  ] as const)("%j", (modes, attendu) => {
    expect(libelleModesRemuneration([...modes])).toBe(attendu);
  });
});
