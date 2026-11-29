/**
 * Les repères du kanban : initiales du
 * conseiller et taille du dossier par palier.
 */
import { describe, expect, it } from "vitest";

import { decouperNomAffiche, initialesConseillers } from "@/lib/noms";
import { reperesConseillers, tailleDossier } from "@/lib/pipe";

const pot = (pu: number, pp: number, ps: number) => ({
  montant_pu: pu, montant_pp_annualise: pp, montant_ps: ps, prime_annuelle_ht: 0,
});

describe("initialesConseillers", () => {
  it("initiale du prénom et du nom", () => {
    const m = initialesConseillers([
      { id: "a", prenom: "Wilfrid", nom: "BOUVIER" },
      { id: "b", prenom: "Gilles", nom: "SOREL" },
    ]);
    expect(m.get("a")).toBe("WB");
    expect(m.get("b")).toBe("GS");
  });

  it("mêmes initiales : la deuxième lettre du nom en minuscule, pour les deux", () => {
    const m = initialesConseillers([
      { id: "a", prenom: "Mickael", nom: "BUISSON" },
      { id: "b", prenom: "Max", nom: "BERTIN" },
      { id: "c", prenom: "Wilfrid", nom: "Bouvier" },
    ]);
    expect(m.get("a")).toBe("MBu");
    expect(m.get("b")).toBe("MBe");
    expect(m.get("c")).toBe("WB");
  });

  it("un même conseiller listé deux fois n'entre pas en collision avec lui-même", () => {
    const m = initialesConseillers([
      { id: "a", prenom: "Wilfrid", nom: "BOUVIER" },
      { id: "a", prenom: "Wilfrid", nom: "BOUVIER" },
    ]);
    expect(m.get("a")).toBe("WB");
  });

  it("prénom composé et nom à tiret : lettres seulement", () => {
    const m = initialesConseillers([
      { id: "a", prenom: "jean-paul", nom: "durand" },
      { id: "b", prenom: "João", nom: "FERREIRA-LOPES" },
    ]);
    expect(m.get("a")).toBe("JD");
    expect(m.get("b")).toBe("JF");
  });

  it("sans prénom : les deux premières lettres du nom", () => {
    expect(initialesConseillers([{ id: "a", prenom: null, nom: "SOREL" }]).get("a")).toBe("SO");
  });

  it("Jean MARTIN et Julien MERCIER : JMa et JMe", () => {
    const m = initialesConseillers([
      { id: "a", prenom: "Jean", nom: "MARTIN" },
      { id: "b", prenom: "Julien", nom: "MERCIER" },
      { id: "c", prenom: null, nom: "SHARPE" },
      { id: "d", prenom: null, nom: "SHILLER" },
    ]);
    expect(m.get("a")).toBe("JMa");
    expect(m.get("b")).toBe("JMe");
    expect(m.get("c")).toBe("SHa");
    expect(m.get("d")).toBe("SHi");
  });
});

describe("decouperNomAffiche", () => {
  it("« Prénom NOM » : la frontière est le premier mot en majuscules de la fin", () => {
    expect(decouperNomAffiche("Jean-Paul DURAND")).toEqual({ prenom: "Jean-Paul", nom: "DURAND" });
    expect(decouperNomAffiche("João FERREIRA-LOPES")).toEqual({ prenom: "João", nom: "FERREIRA-LOPES" });
    expect(decouperNomAffiche("Wilfrid BOUVIER")).toEqual({ prenom: "Wilfrid", nom: "BOUVIER" });
    // La particule de tête, en minuscules, reste au nom.
    expect(decouperNomAffiche("Wilfrid de BOUVIER")).toEqual({ prenom: "Wilfrid", nom: "de BOUVIER" });
    expect(decouperNomAffiche("Zoé d'ARNAUD")).toEqual({ prenom: "Zoé", nom: "d'ARNAUD" });
    expect(decouperNomAffiche("Claire de LA FONTAINE")).toEqual({ prenom: "Claire", nom: "de LA FONTAINE" });
    expect(decouperNomAffiche("de BOUVIER")).toEqual({ prenom: "", nom: "de BOUVIER" });
  });

  it("tout en majuscules : le premier mot reste le prénom", () => {
    expect(decouperNomAffiche("WILFRID BOUVIER")).toEqual({ prenom: "WILFRID", nom: "BOUVIER" });
  });
});

describe("reperesConseillers", () => {
  it("référentiel puis cartes absentes du référentiel, collisions tranchées sur l'ensemble", () => {
    const m = reperesConseillers(
      [{ id: "a", prenom: "Mickael", nom: "BUISSON" }, { id: "b", prenom: "Gilles", nom: "SOREL" }],
      [
        { conseiller_id: "a", conseiller_nom: "Mickael BUISSON" },
        { conseiller_id: "c", conseiller_nom: "Max BERTIN" },
        { conseiller_id: null, conseiller_nom: null },
      ],
    );
    expect(m.get("a")).toEqual({ initiales: "MBu", nom: "Mickael BUISSON", teinte: "statut-pastille-green" });
    expect(m.get("b")).toEqual({ initiales: "GS", nom: "Gilles SOREL", teinte: "statut-pastille-amber" });
    expect(m.get("c")).toEqual({ initiales: "MBe", nom: "Max BERTIN", teinte: "statut-pastille-blue" });
    expect(m.size).toBe(3);
  });
});

describe("tailleDossier", () => {
  it("la PU seule, rangée en quatre paliers", () => {
    expect(tailleDossier(pot(7_000_000, 0, 0))).toEqual({ montant: "7\u00A0M€", palier: "tres_gros" });
    expect(tailleDossier(pot(2_500_000, 12_000, 0))).toEqual({ montant: "2,5\u00A0M€", palier: "gros" });
    expect(tailleDossier(pot(800_000, 12_000, 0))).toEqual({ montant: "800\u00A0k€", palier: "moyen" });
    // La PS ne compte plus : 250K€ de PU + 250K€ de PS restent 250K€.
    expect(tailleDossier(pot(250_000, 0, 250_000))).toEqual({ montant: "250\u00A0k€", palier: "moyen" });
    expect(tailleDossier(pot(120_000, 6_000, 0))).toEqual({ montant: "120\u00A0k€", palier: "moyen" });
    expect(tailleDossier(pot(40_000, 4_800, 0))).toEqual({ montant: "40\u00A0k€", palier: "petit" });
  });

  it("le palier suit le montant affiché, arrondi compris", () => {
    expect(tailleDossier(pot(999_600, 0, 0))).toEqual({ montant: "1\u00A0M€", palier: "gros" });
    expect(tailleDossier(pot(4_960_000, 0, 0))).toEqual({ montant: "5\u00A0M€", palier: "tres_gros" });
    expect(tailleDossier(pot(99_600, 0, 0))).toEqual({ montant: "100\u00A0k€", palier: "moyen" });
    expect(tailleDossier(pot(99_400, 0, 0))).toEqual({ montant: "99\u00A0k€", palier: "petit" });
  });

  it("PP seule : montant annuel, petit palier", () => {
    expect(tailleDossier(pot(0, 9_000, 0))).toEqual({ montant: "9\u00A0k€/an", palier: "petit" });
  });

  it("rien de saisi, ou de la PS seule : pas de pastille", () => {
    expect(tailleDossier(pot(0, 0, 0))).toBeNull();
    expect(tailleDossier(pot(0, 0, 300_000))).toBeNull();
  });
});
