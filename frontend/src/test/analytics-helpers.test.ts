import { describe, expect, it } from "vitest";
import {
  agregerFenetres,
  comblerBuckets,
  comblerPlage,
  construirePeriode,
  deltaFenetres,
  deltaSerie,
  fenetresComparatives,
  fenetresSegment,
  granulariteDerivee,
  granulariteMiniSerie,
  libelleBucket,
  periodePrecedenteEgale,
  plafonnerAujourdhui,
  plageSegment,
  variationPct,
} from "@/lib/analytics";

/** Le bucket des tests : une période et un compte. */
type Compte = { periode: string; n: number };

describe("construirePeriode", () => {
  it("mois sélectionné : bornes du mois", () => {
    expect(construirePeriode("2026", "7", undefined)).toEqual({
      date_debut: "2026-08-01",
      date_fin: "2026-08-31",
    });
  });

  it("année seule : bornes de l'année", () => {
    expect(construirePeriode("2026", "all", undefined)).toEqual({
      date_debut: "2026-01-01",
      date_fin: "2026-12-31",
    });
  });

  it("toutes années : aucune borne", () => {
    expect(construirePeriode("all", "all", undefined)).toEqual({});
  });

  it("plage personnalisée : prioritaire, fin = début si à un seul jour", () => {
    expect(
      construirePeriode("2026", "3", { from: new Date(2026, 7, 3), to: undefined }),
    ).toEqual({ date_debut: "2026-08-03", date_fin: "2026-08-03" });
  });
});

describe("granulariteDerivee", () => {
  it("suit la priorité plage > mois > année", () => {
    expect(granulariteDerivee("2026", "7", { from: new Date(2026, 7, 3) })).toBe("jour");
    expect(granulariteDerivee("all", "all", undefined)).toBe("annee");
    expect(granulariteDerivee("2026", "all", undefined)).toBe("mois");
    expect(granulariteDerivee("2026", "7", undefined)).toBe("jour");
  });
});

describe("fenetresComparatives", () => {
  it("mois sélectionné : mois précédent, sélectionné, suivant", () => {
    const fenetres = fenetresComparatives("2026", "7", undefined, new Date(2026, 7, 10));
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2026-07-01", "2026-07-31"],
      ["2026-08-01", "2026-08-31"],
      ["2026-09-01", "2026-09-30"],
    ]);
    expect(fenetres[1].label).toBe("Août 26");
  });

  // Le cas "Toutes années" (fenêtres à la maille année, le graphe ne
  // retombe plus sur le mois courant) est couvert par
  // "fenetresComparatives : mode année" plus bas.

  it("plage : décalée de sa propre durée avant et après", () => {
    const fenetres = fenetresComparatives(
      "all", "all",
      { from: new Date(2026, 7, 3), to: new Date(2026, 7, 4) },
      new Date(2026, 7, 10),
    );
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2026-08-01", "2026-08-02"],
      ["2026-08-03", "2026-08-04"],
      ["2026-08-05", "2026-08-06"],
    ]);
  });
});

describe("agregerFenetres", () => {
  it("somme les buckets jour de chaque fenêtre, bornes incluses", () => {
    const buckets = [
      { periode: "2026-07-31", leads: 1, appeles: 1, decroches: 0, rdv_pris: 0 },
      { periode: "2026-08-01", leads: 2, appeles: 1, decroches: 1, rdv_pris: 1 },
      { periode: "2026-08-31", leads: 3, appeles: 2, decroches: 2, rdv_pris: 0 },
      { periode: "2026-09-01", leads: 5, appeles: 0, decroches: 0, rdv_pris: 0 },
    ];
    const fenetres = fenetresComparatives("2026", "7", undefined, new Date(2026, 7, 10));
    const lignes = agregerFenetres(buckets, fenetres);
    expect(lignes[0]).toMatchObject({ leads: 1 });
    expect(lignes[1]).toMatchObject({
      label: "Août 26", leads: 5, appeles: 3, decroches: 3, rdv_pris: 1,
    });
    expect(lignes[2]).toMatchObject({ leads: 5 });
  });
});

describe("libelleBucket", () => {
  it("formate selon la granularité", () => {
    expect(libelleBucket("2026-08-05", "jour")).toMatch(/05/);
    expect(libelleBucket("2026-08-03", "semaine")).toMatch(/^S\. /);
    expect(libelleBucket("2026-08-01", "mois")).toBe("Août 26");
    expect(libelleBucket("2026-01-01", "annee")).toBe("2026");
  });
});

describe("comblerBuckets", () => {
  it("insère les mois manquants à zéro entre le premier et le dernier", () => {
    const buckets = [
      { periode: "2026-01-01", montant_pu: 10, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
      { periode: "2026-03-01", montant_pu: 30, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    ];
    const combles = comblerBuckets(buckets, "mois", { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 });
    expect(combles.map(b => b.periode)).toEqual(["2026-01-01", "2026-02-01", "2026-03-01"]);
    expect(combles[1].montant_pu).toBe(0);
    expect(combles[2].montant_pu).toBe(30);
  });

  it("gère jour et année, et le passage d'année", () => {
    const jours = comblerBuckets(
      [{ periode: "2026-12-31", n: 1 }, { periode: "2027-01-02", n: 2 }],
      "jour", { n: 0 },
    );
    expect(jours.map(b => b.periode)).toEqual(["2026-12-31", "2027-01-01", "2027-01-02"]);

    const annees = comblerBuckets(
      [{ periode: "2024-01-01", n: 1 }, { periode: "2026-01-01", n: 2 }],
      "annee", { n: 0 },
    );
    expect(annees.map(b => b.periode)).toEqual(["2024-01-01", "2025-01-01", "2026-01-01"]);
  });

  it("vide ou un seul bucket : inchangé", () => {
    expect(comblerBuckets<Compte>([], "mois", { n: 0 })).toEqual([]);
    const seul = [{ periode: "2026-05-01", n: 4 }];
    expect(comblerBuckets(seul, "mois", { n: 0 })).toEqual(seul);
  });
});

/* Sélecteur segmenté (une fenêtre glissante était illisible) : période
   calendaire réelle, toujours
   ancrée sur aujourd'hui - naviguer une semaine/mois/année passée se fait
   par la plage personnalisée, pas ce sélecteur.
   jour = aujourd'hui seul, semaine = lundi courant -> aujourd'hui,
   mois = 1er du mois courant -> aujourd'hui, annee = 1er janvier -> aujourd'hui. */
describe("plageSegment", () => {
  const maintenant = new Date(2026, 7, 14); // vendredi 14 août 2026

  it("jour : aujourd'hui, un seul jour", () => {
    expect(plageSegment("jour", maintenant)).toEqual({
      date_debut: "2026-08-14",
      date_fin: "2026-08-14",
    });
  });

  it("semaine : du lundi de la semaine courante à aujourd'hui", () => {
    expect(plageSegment("semaine", maintenant)).toEqual({
      date_debut: "2026-08-10",
      date_fin: "2026-08-14",
    });
  });

  it("semaine : un dimanche appartient à la semaine commencée le lundi d'avant", () => {
    expect(plageSegment("semaine", new Date(2026, 7, 16))).toEqual({
      date_debut: "2026-08-10",
      date_fin: "2026-08-16",
    });
  });

  it("mois : du 1er du mois courant à aujourd'hui", () => {
    expect(plageSegment("mois", maintenant)).toEqual({
      date_debut: "2026-08-01",
      date_fin: "2026-08-14",
    });
  });

  it("annee : du 1er janvier à aujourd'hui", () => {
    expect(plageSegment("annee", maintenant)).toEqual({
      date_debut: "2026-01-01",
      date_fin: "2026-08-14",
    });
  });
});

describe("fenetresSegment", () => {
  const maintenant = new Date(2026, 7, 14);

  /* Jamais de fenêtre future, l'axe
     s'arrête à la période courante. */
  it("jour : avant-veille, veille, aujourd'hui", () => {
    const fenetres = fenetresSegment("jour", maintenant);
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2026-08-12", "2026-08-12"],
      ["2026-08-13", "2026-08-13"],
      ["2026-08-14", "2026-08-14"],
    ]);
  });

  it("semaine : les deux semaines lundi-dimanche d'avant et la courante", () => {
    const fenetres = fenetresSegment("semaine", maintenant);
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2026-07-27", "2026-08-02"],
      ["2026-08-03", "2026-08-09"],
      ["2026-08-10", "2026-08-16"],
    ]);
  });

  it("mois : les deux mois précédents et le courant, mêmes libellés que le filtre mois", () => {
    const fenetres = fenetresSegment("mois", maintenant);
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2026-06-01", "2026-06-30"],
      ["2026-07-01", "2026-07-31"],
      ["2026-08-01", "2026-08-31"],
    ]);
    expect(fenetres[2].label).toBe("Août 26");
  });

  it("annee : les deux années civiles d'avant et la courante", () => {
    const fenetres = fenetresSegment("annee", maintenant);
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2024-01-01", "2024-12-31"],
      ["2025-01-01", "2025-12-31"],
      ["2026-01-01", "2026-12-31"],
    ]);
    expect(fenetres.map(f => f.label)).toEqual(["2024", "2025", "2026"]);
  });
});

describe("variationPct", () => {
  it("hausse et baisse en pourcentage du précédent", () => {
    expect(variationPct(110, 100)).toBe(10);
    expect(variationPct(90, 100)).toBe(-10);
  });

  it("précédent à zéro : null, jamais une division par zéro", () => {
    expect(variationPct(5, 0)).toBeNull();
    expect(variationPct(0, 0)).toBeNull();
  });
});

describe("deltaSerie", () => {
  it("dernier bucket vs précédent", () => {
    const delta = deltaSerie([1, 3, 5]);
    expect(delta).not.toBeNull();
    expect(delta!.actuel).toBe(5);
    expect(delta!.precedent).toBe(3);
    expect(delta!.pct).toBeCloseTo(66.67, 1);
  });

  it("moins de deux points : null (pas de comparaison possible)", () => {
    expect(deltaSerie([])).toBeNull();
    expect(deltaSerie([4])).toBeNull();
  });
});

describe("comblerPlage", () => {
  const vide = { n: 0 };

  it("série vide : autant de buckets à zéro que la plage en contient", () => {
    const serie = comblerPlage<Compte>([], "mois", vide, {
      date_debut: "2026-06-01", date_fin: "2026-08-14",
    });
    expect(serie.map(b => b.periode)).toEqual([
      "2026-06-01", "2026-07-01", "2026-08-01",
    ]);
    expect(serie.every(b => b.n === 0)).toBe(true);
  });

  it("comble les deux bouts et les trous, contrairement à comblerBuckets", () => {
    const serie = comblerPlage(
      [{ periode: "2026-07-01", n: 7 }], "mois", vide,
      { date_debut: "2026-05-01", date_fin: "2026-08-14" },
    );
    expect(serie.map(b => [b.periode, b.n])).toEqual([
      ["2026-05-01", 0], ["2026-06-01", 0], ["2026-07-01", 7], ["2026-08-01", 0],
    ]);
  });

  it("granularité jour, passage de mois", () => {
    const serie = comblerPlage([{ periode: "2026-08-01", n: 2 }], "jour", vide, {
      date_debut: "2026-07-30", date_fin: "2026-08-02",
    });
    expect(serie.map(b => b.periode)).toEqual([
      "2026-07-30", "2026-07-31", "2026-08-01", "2026-08-02",
    ]);
  });

  it("plage sans bornes : comble quand même les trous entre buckets observés", () => {
    const buckets = [
      { periode: "2024-01-01", n: 1 },
      { periode: "2026-01-01", n: 2 },
    ];
    expect(comblerPlage(buckets, "annee", vide, {}).map(b => [b.periode, b.n]))
      .toEqual([["2024-01-01", 1], ["2025-01-01", 0], ["2026-01-01", 2]]);
  });
});

describe("plafonnerAujourdhui", () => {
  const maintenant = new Date(2026, 7, 14);

  it("une fin future est ramenée à aujourd'hui (jamais de buckets futurs)", () => {
    expect(plafonnerAujourdhui(
      { date_debut: "2026-01-01", date_fin: "2026-12-31" }, maintenant,
    )).toEqual({ date_debut: "2026-01-01", date_fin: "2026-08-14" });
  });

  it("une fin passée ou une plage sans bornes ne bougent pas", () => {
    expect(plafonnerAujourdhui(
      { date_debut: "2025-01-01", date_fin: "2025-12-31" }, maintenant,
    )).toEqual({ date_debut: "2025-01-01", date_fin: "2025-12-31" });
    expect(plafonnerAujourdhui({}, maintenant)).toEqual({});
  });
});

describe("fenetresComparatives : mode année", () => {
  it("année sélectionnée, mois sur Toute l'année : années précédente, sélectionnée, suivante", () => {
    const fenetres = fenetresComparatives("2025", "all", undefined, new Date(2026, 7, 10));
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2024-01-01", "2024-12-31"],
      ["2025-01-01", "2025-12-31"],
      ["2026-01-01", "2026-12-31"],
    ]);
    expect(fenetres.map(f => f.label)).toEqual(["2024", "2025", "2026"]);
  });

  it("toutes années : année courante plus ou moins une", () => {
    const fenetres = fenetresComparatives("all", "all", undefined, new Date(2026, 0, 15));
    expect(fenetres.map(f => [f.debut, f.fin])).toEqual([
      ["2025-01-01", "2025-12-31"],
      ["2026-01-01", "2026-12-31"],
      ["2027-01-01", "2027-12-31"],
    ]);
  });
});

/* En mode segmenté, la série de la plage courante ne
   compte qu'un bucket par construction (plage = période courante à la
   granularité du segment) : deltas et sparklines des cartes Prospection
   étaient morts. Le delta vient désormais des fenêtres comparatives déjà
   chargées, la mini-série d'une granularité plus fine. */
describe("deltaFenetres", () => {
  const fenetres = fenetresSegment("mois", new Date(2026, 7, 15));

  it("compare la fenêtre courante à la précédente : delta non nul", () => {
    const lignes = agregerFenetres(
      [
        { periode: "2026-07-03", leads: 0, appeles: 5, decroches: 2, rdv_pris: 1 },
        { periode: "2026-08-10", leads: 0, appeles: 10, decroches: 6, rdv_pris: 2 },
      ],
      fenetres,
    );
    expect(deltaFenetres(lignes, "appeles")).toEqual({
      actuel: 10, precedent: 5, pct: 100,
    });
  });

  it("fenêtre précédente vide : pas de base de comparaison, pct null", () => {
    const lignes = agregerFenetres(
      [{ periode: "2026-08-10", leads: 0, appeles: 10, decroches: 0, rdv_pris: 0 }],
      fenetres,
    );
    expect(deltaFenetres(lignes, "appeles")).toEqual({
      actuel: 10, precedent: 0, pct: null,
    });
  });

  it("moins de deux fenêtres : null", () => {
    expect(deltaFenetres([], "appeles")).toBeNull();
  });
});

describe("granulariteMiniSerie", () => {
  it("descend d'un cran : annee vers mois, le reste au jour", () => {
    expect(granulariteMiniSerie("annee")).toBe("mois");
    expect(granulariteMiniSerie("mois")).toBe("jour");
    expect(granulariteMiniSerie("semaine")).toBe("jour");
    expect(granulariteMiniSerie("jour")).toBe("jour");
  });
});

/* À DURÉE ÉGALE : comparer le mois en cours partiel au mois précédent
   entier ferait afficher « -77 % » à une activité régulière le 7 du mois. */
describe("periodePrecedenteEgale", () => {
  it("le 2026-11-07, la précédente va du 2026-10-01 au 2026-10-07", () => {
    expect(periodePrecedenteEgale("mois", new Date(2026, 10, 7))).toEqual({
      date_debut: "2026-10-01", date_fin: "2026-10-07",
    });
  });

  it("le 2026-03-31 se compare à février entier, sans déborder sur mars", () => {
    expect(periodePrecedenteEgale("mois", new Date(2026, 2, 31))).toEqual({
      date_debut: "2026-02-01", date_fin: "2026-02-28",
    });
  });

  it("semaine : du lundi précédent, autant de jours que la semaine en cours", () => {
    // Samedi 2026-11-07 : la semaine en cours compte six jours.
    expect(periodePrecedenteEgale("semaine", new Date(2026, 10, 7))).toEqual({
      date_debut: "2026-10-26", date_fin: "2026-10-31",
    });
  });

  it("année : du 1er janvier précédent, même nombre de jours", () => {
    expect(periodePrecedenteEgale("annee", new Date(2026, 10, 7))).toEqual({
      date_debut: "2025-01-01", date_fin: "2025-11-07",
    });
  });

  it("jour : la veille", () => {
    expect(periodePrecedenteEgale("jour", new Date(2026, 10, 7))).toEqual({
      date_debut: "2026-11-06", date_fin: "2026-11-06",
    });
  });
});

describe("deltaFenetres à durée égale", () => {
  it("le 7 du mois, une activité régulière ne s'affiche plus en baisse", () => {
    const fenetres = fenetresSegment("mois", new Date(2026, 10, 7));
    const lignes = agregerFenetres(
      [
        { periode: "2026-10-03", leads: 0, appeles: 5, decroches: 0, rdv_pris: 0 },
        // Après le 7 octobre : hors de la comparaison, toujours dans le graphe.
        { periode: "2026-10-20", leads: 0, appeles: 17, decroches: 0, rdv_pris: 0 },
        { periode: "2026-11-05", leads: 0, appeles: 5, decroches: 0, rdv_pris: 0 },
      ],
      fenetres,
    );
    expect(deltaFenetres(lignes, "appeles")).toEqual({ actuel: 5, precedent: 5, pct: 0 });
    expect(lignes[1].appeles).toBe(22);
  });
});
