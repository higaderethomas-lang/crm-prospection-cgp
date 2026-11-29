/**
 * Les fiches anciennes s'ouvrent dans la forme d'aujourd'hui : ce qui avait
 * une saisie à part est rangé à sa place actuelle, sans rien perdre ni
 * compter deux fois. Rejouée sur une fiche déjà
 * rangée, elle ne change rien.
 */
import { describe, expect, it } from "vitest";

import { moderniserFiche } from "@/lib/fiche-ancienne";

type Fiche = Parameters<typeof moderniserFiche>[0];
const fiche = (champs: Record<string, unknown>): Fiche => champs as Fiche;

describe("les enfants reçoivent un identifiant stable", () => {
  it("donne un identifiant à qui n'en a pas, sans toucher aux autres", () => {
    const rangee = moderniserFiche(fiche({
      enfants: [{ prenom: "Léa" }, { id: "existant", prenom: "Marc" }, { prenom: "" }],
    }));
    const ids = (rangee.enfants as { id: string }[]).map((e) => e.id);
    expect(ids[1]).toBe("existant");
    expect(ids[0]).toMatch(/^enfant-0-lea$/);
    expect(ids[2]).toMatch(/^enfant-2/);
    expect(new Set(ids).size).toBe(3);
  });
});

describe("la ligne « Taxes foncières » du foyer reprend les biens", () => {
  it("vide, elle reçoit la somme des taxes saisies sur les biens, qui restent en place", () => {
    const rangee = moderniserFiche(fiche({
      biensImmobiliers: [
        { type: "Résidence principale", taxeFonciere: "1 500" },
        { type: "Investissement locatif", taxeFonciere: "900" },
      ],
      taxeFonciere: "", taxeFoncierePersonne1: "", taxeFoncierePersonne2: "",
    }));
    expect(rangee.taxeFonciere).toBe("2400");
    // Les clés d'avant restent stockées, non lues.
    expect((rangee.biensImmobiliers as { taxeFonciere: string }[]).map((b) => b.taxeFonciere)).toEqual(["1 500", "900"]);
  });

  it("saisie au foyer (une case suffit), elle fait foi : les biens ne s'y ajoutent pas", () => {
    const rangee = moderniserFiche(fiche({
      biensImmobiliers: [{ taxeFonciere: "900" }], taxeFonciere: "", taxeFoncierePersonne1: "300",
    }));
    expect(rangee.taxeFonciere).toBe("");
    expect(rangee.taxeFoncierePersonne1).toBe("300");
  });

  it("ne déplace plus la taxe du foyer sur le bien", () => {
    const rangee = moderniserFiche(fiche({
      biensImmobiliers: [{ type: "Résidence principale", taxeFonciere: "" }], taxeFonciere: "1 200",
    }));
    expect(rangee.taxeFonciere).toBe("1 200");
    expect((rangee.biensImmobiliers as { taxeFonciere: string }[])[0].taxeFonciere).toBe("");
  });

  it("ne fait rien sans taxe nulle part", () => {
    const rangee = moderniserFiche(fiche({ biensImmobiliers: [{ taxeFonciere: "" }], taxeFonciere: "" }));
    expect(rangee.taxeFonciere).toBe("");
  });
});

describe("les charges déductibles reprennent le détail d'avant", () => {
  it("vides, elles reçoivent copropriété + gestion + assurance, jamais la taxe foncière (partie au foyer)", () => {
    const rangee = moderniserFiche(fiche({
      biensImmobiliers: [{
        type: "Investissement locatif", regimeFiscalLoyers: "reel", taxeFonciere: "1 200",
        chargesCopropriete: "900", fraisGestion: "700", autresChargesBien: "100", chargesDeductibles: "",
      }],
    }));
    const [bien] = rangee.biensImmobiliers as Record<string, string>[];
    expect(bien.chargesDeductibles).toBe("1700");
    expect(bien.chargesCopropriete).toBe("900");
  });

  it("jamais sur la résidence principale", () => {
    const rangee = moderniserFiche(fiche({
      biensImmobiliers: [{ type: "Résidence principale", chargesCopropriete: "1 200", autresChargesBien: "300" }],
    }));
    expect((rangee.biensImmobiliers as Record<string, string>[])[0].chargesDeductibles).toBeUndefined();
  });

  it("une saisie, même à zéro, fait foi", () => {
    const rangee = moderniserFiche(fiche({
      biensImmobiliers: [{ regimeFiscalLoyers: "reel", chargesCopropriete: "900", chargesDeductibles: "0" }],
    }));
    expect((rangee.biensImmobiliers as Record<string, string>[])[0].chargesDeductibles).toBe("0");
  });

  it("sans détail d'avant, rien n'est écrit", () => {
    const rangee = moderniserFiche(fiche({ biensImmobiliers: [{ regimeFiscalLoyers: "reel", taxeFonciere: "800" }] }));
    expect((rangee.biensImmobiliers as Record<string, string>[])[0].chargesDeductibles).toBeUndefined();
  });
});

describe("les charges d'emprunt d'avant", () => {
  it("deviennent un crédit à compléter, au mois, avec leur détenteur", () => {
    const rangee = moderniserFiche(fiche({
      chargesEmprunt: "12 000", chargesEmpruntPersonne1: "6 000", chargesEmpruntPersonne2: "",
      credits: [], creditsEnCours: [],
    }));
    const credits = rangee.creditsEnCours as { type: string; mensualite: string; attribution: string; capitalRestant: string }[];
    expect(credits).toHaveLength(2);
    expect(credits.map((c) => c.mensualite).sort()).toEqual(["1000", "500"]);
    expect(credits.find((c) => c.mensualite === "500")!.attribution).toBe("personne1");
    expect(credits.find((c) => c.mensualite === "1000")!.attribution).toBe("Commun");
    expect(credits[0].type).toMatch(/ancienne saisie/);
    expect(credits[0].capitalRestant).toBe("");
    expect(rangee.chargesEmprunt).toBe("");
    expect(rangee.chargesEmpruntPersonne1).toBe("");
  });

  it("ne touchent à rien quand le bloc crédits est déjà rempli : jamais des deux", () => {
    const rangee = moderniserFiche(fiche({
      chargesEmprunt: "12 000", credits: [{ id: "c1" }], creditsEnCours: [],
    }));
    expect(rangee.chargesEmprunt).toBe("12 000");
    expect(rangee.creditsEnCours).toEqual([]);
  });

  it("ne touchent à rien quand un crédit d'avant porte déjà la mensualité", () => {
    const deja = [{ type: "Immobilier", capitalRestant: "100 000", mensualite: "800", echeanceFin: "", attribution: "Commun" }];
    const rangee = moderniserFiche(fiche({ chargesEmprunt: "9 600", creditsEnCours: deja }));
    expect(rangee.creditsEnCours).toEqual(deja);
    expect(rangee.chargesEmprunt).toBe("9 600");
  });
});

describe("les contrats d'assurance détenus d'avant", () => {
  it("vont au commentaire du patrimoine, où la note les range, et quittent l'état civil", () => {
    const rangee = moderniserFiche(fiche({
      commentairePatrimoine: "RAS",
      personne1: { prenom: "Pierre", assurancesDetenues: "Multirisque habitation" },
      personne2: { prenom: "Marie", assurancesDetenues: "" },
    }));
    expect(rangee.commentairePatrimoine).toContain("RAS");
    expect(rangee.commentairePatrimoine).toContain("Multirisque habitation");
    expect((rangee.personne1 as { assurancesDetenues: string }).assurancesDetenues).toBe("");
  });

  it("reprend le texte tel quel quand le commentaire est vide", () => {
    const rangee = moderniserFiche(fiche({
      commentairePatrimoine: "", personne1: { assurancesDetenues: "Prévoyance TNS" },
    }));
    expect(rangee.commentairePatrimoine).toMatch(/Prévoyance TNS/);
  });
});

describe("une fiche déjà rangée ne bouge plus", () => {
  it("est idempotente", () => {
    const base = fiche({
      enfants: [{ prenom: "Léa" }],
      biensImmobiliers: [{ taxeFonciere: "700", regimeFiscalLoyers: "reel", chargesCopropriete: "400" }], taxeFonciere: "",
      chargesEmprunt: "12 000", credits: [], creditsEnCours: [],
      commentairePatrimoine: "",
      personne1: { prenom: "Pierre", assurancesDetenues: "Multirisque" },
    });
    const une = moderniserFiche(base);
    const deux = moderniserFiche(une);
    expect(deux).toEqual(une);
  });

  it("ne mute pas la fiche reçue", () => {
    const base = fiche({ biensImmobiliers: [{ taxeFonciere: "" }], taxeFonciere: "1 200" });
    const avant = JSON.stringify(base);
    moderniserFiche(base);
    expect(JSON.stringify(base)).toBe(avant);
  });
});

describe("la cible de précaution manuelle d'avant devient la précaution souhaitée", () => {
  it("40 000 € souhaités, comme le bilan imprimé les lit", () => {
    const fiche = moderniserFiche<Record<string, unknown>>({ precautionCibleMode: "manuelle", precautionCibleManuelle: "40000" });
    expect(fiche.epargnePrecaution).toBe("40000");
  });
  it("une précaution déjà saisie, même à 0, fait foi ; une cible automatique ne se reprend pas", () => {
    expect(moderniserFiche<Record<string, unknown>>({ precautionCibleMode: "manuelle", precautionCibleManuelle: "40000", epargnePrecaution: "0" }).epargnePrecaution).toBe("0");
    expect(moderniserFiche<Record<string, unknown>>({ precautionCibleMode: "manuelle", precautionCibleManuelle: "40000", epargnePrecautionPersonne1: "5000" }).epargnePrecaution).toBeUndefined();
    expect(moderniserFiche<Record<string, unknown>>({ precautionCibleMode: "auto", precautionCibleManuelle: "40000" }).epargnePrecaution).toBeUndefined();
  });
  it("reprise une fois : vidée ensuite, la précaution ne revient pas (mode vidé) ; une cible stockée en nombre se reprend", () => {
    const reprise = moderniserFiche<Record<string, unknown>>({ precautionCibleMode: "manuelle", precautionCibleManuelle: "40000" });
    expect(reprise.precautionCibleMode).toBe("");
    expect(moderniserFiche({ ...reprise, epargnePrecaution: "" }).epargnePrecaution).toBe("");
    expect(moderniserFiche<Record<string, unknown>>({ precautionCibleMode: "manuelle", precautionCibleManuelle: 40000 }).epargnePrecaution).toBe("40000");
  });
});
