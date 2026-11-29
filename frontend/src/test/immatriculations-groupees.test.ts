/**
 * SIREN et ORIAS rangés en chiffres seuls s'afficheraient « 812345676 » et
 * « 99000123 », à côté de cabinets saisis groupés (« 990 000 010 »,
 * « 99 000 456 »). Le groupement se fait à l'affichage ; ce qui n'a pas le
 * compte de chiffres sort tel quel.
 */
import { describe, expect, it } from "vitest";

import { sectionsFiche } from "@/components/administration/FicheCabinet";
import type { CabinetDetail } from "@/lib/api-administration";
import { orias, siren } from "@/lib/formats";

describe("SIREN et ORIAS groupés", () => {
  it("le SIREN en trois fois trois", () => {
    expect(siren("812345676")).toBe("812 345 676");
    expect(siren("990 000 010")).toBe("990 000 010");
    expect(siren("ABC")).toBe("ABC");
  });

  it("l'ORIAS en deux, trois, trois", () => {
    expect(orias("99000123")).toBe("99 000 123");
    expect(orias("99 000 456")).toBe("99 000 456");
    expect(orias("x")).toBe("x");
  });

  it("la fiche cabinet affiche les deux groupés", () => {
    const lignes = sectionsFiche({
      nom: "Sauvage Patrimoine Conseil", siren: "812345676", code_orias: "99000123",
      nb_assureurs: 0, categorie_courtier: null, niveau_conseil: null,
      capital_social: null, date_adhesion: null, modes_remuneration: ["commission"],
    } as unknown as CabinetDetail).flatMap((s) => s.lignes);
    expect(lignes.find((l) => l.label === "SIREN")?.value).toBe("812 345 676");
    expect(lignes.find((l) => l.label === "Code ORIAS")?.value).toBe("99 000 123");
  });
});
