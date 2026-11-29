/**
 * La carte de qualification de la fiche société dit la même détention et la
 * même rémunération que le tableau du dirigeant et le bilan imprimé.
 *
 * Roster fictif : Paul Lefort.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CarteQualification } from "@/components/societe/CarteQualification";
import type { SocieteAudit } from "@/components/societe/donnees";

const monter = (audit: SocieteAudit) => render(
  <CarteQualification societeAudit={{ nom: "Lefort Immobilier", ...audit }} nomDetenteur="" poser={() => {}} />,
);
/* Les espaces insécables du format français deviennent des espaces simples. */
const ligne = (libelle: string) => screen.getByText(`${libelle} :`).parentElement?.textContent
  ?.replace(/[\u00a0\u202f]/g, " ");

describe("carte de qualification de la fiche société", () => {
  it("« Détention » : le total des liens, 95 % par la holding et 5 % en direct font 100 %", () => {
    monter({ parts: "95", detenuPar: "h", autresDetenteurs: [{ detenuPar: "", parts: "5" }] });
    expect(ligne("Détention")).toBe("Détention : 100 %");
  });
  it("« Détention » : 33,333 % s'affiche à deux décimales, comme le bilan", () => {
    monter({ parts: "33,333" });
    expect(ligne("Détention")).toBe("Détention : 33,33 %");
  });
  it("statut « Aucun » : la rémunération restée dans la case ne s'affiche pas", () => {
    monter({ statutSocialDirigeant: "Aucun", remunerationDirigeant: "45000", dividendesPercus: "8000" });
    expect(screen.queryByText("Rémunération :")).toBeNull();
    expect(ligne("Dividendes perçus")).toBe("Dividendes perçus : 8 000 €");
  });
  it("statut « TNS » : la rémunération s'affiche", () => {
    monter({ statutSocialDirigeant: "TNS", remunerationDirigeant: "45000" });
    expect(ligne("Rémunération")).toBe("Rémunération : 45 000 €");
  });
});
