/**
 * Ce qui part au serveur pendant qu'une fenêtre
 * d'ajout est ouverte (`sansBrouillons`), et le rebase d'une fiche relue à ce
 * moment-là (`remettreBrouillons`).
 */
import { describe, expect, it } from "vitest";

import { remettreBrouillons, sansBrouillons } from "@/lib/brouillons-fiche";
import type { LigneVersementsPer } from "@/lib/versements-per";

const per = (remplace: string) => ({ id: "d1", dispositif: "per", montant: "1000", anneeFin: "", remplace }) as LigneVersementsPer;

const fiche = (autres: object = {}) => ({
  biensImmobiliers: [{ description: "T2", creditRestant: "" }],
  credits: [{ id: "c1", bien_id: "bien:0" }],
  placementsFinanciers: [{ type: "PER" }, { type: "Livret A" }],
  titresAttribues: [] as { id: string }[],
  dispositifsDeductions: [per("per:0:personne:j1")],
  ...autres,
});

describe("sansBrouillons", () => {
  it("sans ajout en cours : la même fiche", () => {
    const f = fiche();
    expect(sansBrouillons(f, {})).toBe(f);
  });

  it("un bien neuf part avec ses prêts", () => {
    const f = fiche({
      biensImmobiliers: [{ description: "T2", creditRestant: "" }, { description: "", creditRestant: "" }],
      credits: [{ id: "c1", bien_id: "bien:0" }, { id: "c2", bien_id: "bien:1" }],
    });
    const envoi = sansBrouillons(f, { bien: 1 });
    expect(envoi.biensImmobiliers).toHaveLength(1);
    expect(envoi.credits.map((c) => c.id)).toEqual(["c1"]);
  });

  it("une copie de placement au milieu : les « Versements PER » d'après reprennent leur rang", () => {
    const f = fiche({
      placementsFinanciers: [{ type: "Livret A" }, { type: "Livret A" }, { type: "PER" }],
      dispositifsDeductions: [per("per:2:personne:j1")],
    });
    const envoi = sansBrouillons(f, { placement: 1 });
    expect(envoi.placementsFinanciers).toHaveLength(2);
    expect(envoi.dispositifsDeductions[0].remplace).toBe("per:1:personne:j1");
    // Et le rebase repose la copie au même rang, la ligne PER aussi.
    const reposee = remettreBrouillons(envoi, f, { placement: 1 });
    expect(reposee.placementsFinanciers).toEqual(f.placementsFinanciers);
    expect(reposee.dispositifsDeductions[0].remplace).toBe("per:2:personne:j1");
  });

  it("la dette d'avant reprise par un prêt ajouté reste écrite, ce prêt fût-il retiré", () => {
    // Le prêt « c2 » avait repris 120 000 € et vidé le champ du bien, puis a été retiré.
    const f = fiche();
    const envoi = sansBrouillons(f, { prets: { ids: ["c2"], rang: 0, creditRestant: "120000" } });
    expect(envoi.biensImmobiliers[0].creditRestant).toBe("120000");
  });

  it("un prêt ajouté au bien ne part pas ; le rebase le repose", () => {
    const f = fiche({ credits: [{ id: "c1", bien_id: "bien:0" }, { id: "c2", bien_id: "bien:0" }] });
    const brouillons = { prets: { ids: ["c2"], rang: 0 } };
    const envoi = sansBrouillons(f, brouillons);
    expect(envoi.credits.map((c) => c.id)).toEqual(["c1"]);
    // Relue à distance avec un crédit de plus : la relecture garde le sien, le prêt ajouté revient.
    const relue = { ...envoi, credits: [...envoi.credits, { id: "c9", bien_id: null }] };
    expect(remettreBrouillons(relue, f, brouillons).credits.map((c) => c.id)).toEqual(["c1", "c9", "c2"]);
  });

  it("un titre neuf ne part pas ; le rebase le repose", () => {
    const f = fiche({ titresAttribues: [{ id: "t1" }, { id: "t2" }] });
    const envoi = sansBrouillons(f, { titre: "t2" });
    expect(envoi.titresAttribues).toEqual([{ id: "t1" }]);
    expect(remettreBrouillons(envoi, f, { titre: "t2" }).titresAttribues).toEqual([{ id: "t1" }, { id: "t2" }]);
  });
});
