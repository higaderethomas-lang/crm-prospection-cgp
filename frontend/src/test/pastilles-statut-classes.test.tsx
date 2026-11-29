import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PastilleStatutLead } from "@/components/crm/StatutLeadMenu";
import { CLASSE_PASTILLE, STATUTS_LEAD } from "@/lib/statuts-lead";

describe("pastilles de statut", () => {
  it("porte la classe complete de chaque ton", () => {
    expect(CLASSE_PASTILLE).toEqual({
      gray: "statut-pastille-gray",
      amber: "statut-pastille-amber",
      blue: "statut-pastille-blue",
      green: "statut-pastille-green",
      red: "statut-pastille-red",
    });
  });

  it("rend la classe litterale pour chaque statut", () => {
    for (const def of STATUTS_LEAD) {
      const { container, unmount } = render(<PastilleStatutLead statut={def.code} />);
      expect(container.firstElementChild?.className).toContain(
        CLASSE_PASTILLE[def.ton],
      );
      unmount();
    }
  });
});
