/**
 * La retraite côté écran (bloc 9.2).
 *
 * Le corpus `tools/cas_reference_bilan.json` est lu ici ET par
 * `backend/tests/test_bilan_retraite.py` : le capital à constituer affiché
 * pendant le rendez-vous doit être celui du document.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  capitalFutur, capitalPourUneRente, effortMensuelPourUnCapital, syntheseRetraite,
} from "@/lib/bilan-retraite";
import type { ParametresBilan } from "@/lib/bilan-revenus";

const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {
    rendement_annuel_pct: 3.0, rendement_restitution_pct: 2.0,
    duree_restitution_annees: 25,
    taux_remplacement_cible_pct: 70, age_depart_par_defaut: 64,
  },
  revenus: {},
} as unknown as ParametresBilan;

const CORPUS = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
).retraite as {
  capital_pour_une_rente: { nom: string; rente: number; annees: number; rendement_pct: number; capital: number }[];
  effort_mensuel: { nom: string; capital: number; annees: number; rendement_pct: number; effort: number }[];
};

describe("Les formules de projection, mêmes cas qu'au serveur", () => {
  it.each(CORPUS.capital_pour_une_rente.map((c) => [c.nom, c] as const))(
    "capital : %s", (_n, cas) => {
      expect(Math.round(capitalPourUneRente(cas.rente, cas.annees, cas.rendement_pct) * 100) / 100)
        .toBe(cas.capital);
    },
  );

  it.each(CORPUS.effort_mensuel.map((c) => [c.nom, c] as const))(
    "effort : %s", (_n, cas) => {
      expect(Math.round(effortMensuelPourUnCapital(cas.capital, cas.annees, cas.rendement_pct) * 100) / 100)
        .toBe(cas.effort);
    },
  );

  it("le capital futur compte l'acquis et les versements", () => {
    expect(Math.round(capitalFutur(100000, 500, 20, 3.0) * 100) / 100).toBe(346226.5);
  });
});

const FICHE = {
  retraiteDroits: [{
    titulaire: "personne1" as const, age_actuel: "45", age_depart_souhaite: "65",
    trimestres_acquis: "100", trimestres_requis: "172",
  }],
  retraitePensions: [{
    id: "p1", titulaire: "personne1" as const, regime: "regime_general",
    montant_brut_annuel: "24 000", montant_net_annuel: "21 000",
    source: "releve_officiel",
  }],
};

describe("Les trois chiffres du graphique", () => {
  it("ce qu'il gagne, ce qu'il touchera, l'écart", () => {
    const r = syntheseRetraite(FICHE, P, 60000);
    expect(r.pensionsEstimees).toBe(21000);
    expect(r.revenuCible).toBe(42000);
    expect(Math.round(r.tauxRemplacementPct! * 100) / 100).toBe(35);
    expect(r.ecartAnnuel).toBe(21000);
    expect(r.anneesAvantDepart).toBe(20);
  });

  it("les revenus qui CONTINUENT réduisent l'écart", () => {
    /** Les oublier ferait vendre un besoin qui n'existe pas. */
    const r = syntheseRetraite({ ...FICHE, retraiteRevenusComplementaires: "12 000" }, P, 60000);
    expect(r.ressourcesRetraite).toBe(33000);
    expect(r.ecartAnnuel).toBe(9000);
  });

  it("une cible en montant prime sur le taux", () => {
    const r = syntheseRetraite(
      { ...FICHE, retraiteCibleMode: "montant", retraiteCibleMontant: "50 000" }, P, 60000,
    );
    expect(r.revenuCible).toBe(50000);
  });
});

describe("Ce qui est déjà là ne se redemande pas", () => {
  it("l'encours et les versements réduisent l'effort", () => {
    const sans = syntheseRetraite(FICHE, P, 60000);
    const avec = syntheseRetraite({
      ...FICHE,
      placementsFinanciers: [{
        bloc: "retraite", type: "PER individuel", attribution: "personne1",
        encours: "150 000", versementMensuel: "300",
      }],
    }, P, 60000);
    expect(avec.capitalNecessaire).toBe(sans.capitalNecessaire);
    expect(avec.effortEpargneMensuel!).toBeLessThan(sans.effortEpargneMensuel!);
  });

  it("un besoin déjà couvert ne demande plus d'effort", () => {
    const r = syntheseRetraite({
      ...FICHE,
      placementsFinanciers: [{ bloc: "retraite", type: "PER individuel", attribution: "personne1", encours: "900 000" }],
    }, P, 60000);
    expect(r.capitalAConstituer).toBe(0);
    expect(r.effortEpargneMensuel).toBe(0);
  });
});

describe("l'épargne retraite est celle du Patrimoine personnel", () => {
  /* Foyer type : PER du second 15 000 €, 200 €/mois ; l'assurance-vie
     du premier (50 €/mois) n'est pas de l'épargne retraite. Jumelle :
     `test_bilan_imprime_comme_ecran.py`. */
  const PLACEMENTS = [
    { bloc: "retraite" as const, type: "PER individuel", encours: "15000", versementMensuel: "200", attribution: "personne:second" },
    { bloc: "investie" as const, type: "Assurance-vie", encours: "32000", versementMensuel: "50", attribution: "personne:premier" },
  ];
  const titulaireDe = (a: string | undefined) => (a === "personne:premier" ? "personne1" : a === "personne:second" ? "personne2" : "foyer") as "personne1" | "personne2" | "foyer";

  it("le PER du bloc retraite compte, rendu à son titulaire", () => {
    const r = syntheseRetraite({ placementsFinanciers: PLACEMENTS }, P, 90000, new Date(), titulaireDe);
    expect(r.parTitulaire.personne2.encours).toBe(15000);
    expect(r.parTitulaire.personne2.versementMensuel).toBe(200);
    expect(r.parTitulaire.personne1.encours).toBe(0);
  });

  it("un PER commun compte une fois au foyer", () => {
    const r = syntheseRetraite({ placementsFinanciers: [
      { bloc: "retraite", type: "PER individuel", encours: "10000", attribution: "Commun" },
    ], retraiteDroits: [
      { titulaire: "personne1", age_actuel: "60", age_depart_souhaite: "64" },
    ] }, P, 60000);
    expect(r.capitalDejaConstitue).toBe(capitalFutur(10000, 0, 4, 3));
    // La vue par personne le montre chez chacun.
    expect(r.parTitulaire.personne1.encours).toBe(10000);
    expect(r.parTitulaire.personne2.encours).toBe(10000);
  });

  it("le PER d'un enfant n'est pas l'épargne retraite des parents", () => {
    const r = syntheseRetraite({ placementsFinanciers: [
      { bloc: "retraite", type: "PER individuel", encours: "8000", versementMensuel: "50", attribution: "enfant:e1" },
    ] }, P, 60000);
    expect(r.parTitulaire.personne1.encours).toBe(0);
    expect(r.parTitulaire.personne2.versementMensuel).toBe(0);
  });

  it("l'ancienne liste `retraiteProduits`, sans écran, ne compte plus", () => {
    const r = syntheseRetraite({ retraiteProduits: [
      { id: "x", titulaire: "personne1", type: "per_individuel", encours: "62 000" },
    ] } as never, P, 60000);
    expect(r.parTitulaire.personne1.encours).toBe(0);
  });
});

describe("Ce que l'écran n'invente pas", () => {
  it("sans âge, aucun effort d'épargne", () => {
    /** Un effort calculé sans savoir combien d'années restent serait un
     *  chiffre inventé, dans un document remis au client. */
    const r = syntheseRetraite(
      { ...FICHE, retraiteDroits: [{ titulaire: "personne1", age_depart_souhaite: "65" }] },
      P, 60000,
    );
    expect(r.anneesAvantDepart).toBeNull();
    expect(r.effortEpargneMensuel).toBeNull();
    // Le capital nécessaire, lui, ne dépend pas de l'âge.
    expect(r.capitalNecessaire).toBeGreaterThan(0);
  });

  it("la source la moins sûre commande le discours", () => {
    const r = syntheseRetraite({
      ...FICHE,
      retraitePensions: [
        { id: "a", titulaire: "personne1", regime: "regime_general",
          montant_brut_annuel: "20 000", source: "releve_officiel" },
        { id: "b", titulaire: "personne1", regime: "agirc_arrco",
          montant_brut_annuel: "4 000", source: "saisie_cgp" },
      ],
    }, P, 60000);
    expect(r.parTitulaire.personne1.source).toBe("saisie_cgp");
    // Une pension sans net compte son brut plutôt que zéro.
    expect(r.pensionsEstimees).toBe(24000);
  });

  it("un bilan vide ne casse pas", () => {
    const r = syntheseRetraite({}, P, 0);
    expect(r.tauxRemplacementPct).toBeNull();
    expect(r.effortEpargneMensuel).toBeNull();
  });
});

describe("L'âge de départ de l'état civil", () => {
  const AUJOURDHUI = new Date(2026, 10, 6);
  const sansDepart = [{ titulaire: "personne1" as const, age_actuel: "45" }];

  it("sert au calcul quand la section retraite n'en porte pas", () => {
    const r = syntheseRetraite(
      { ...FICHE, retraiteDroits: sansDepart, personne1: { ageDepartRetraite: "62" } },
      P, 60000, AUJOURDHUI,
    );
    expect(r.anneesAvantDepart).toBe(17);
    expect(r.parTitulaire.personne1.droits.age_depart_souhaite).toBe("62");
  });

  it("la section retraite prime sur l'état civil", () => {
    const r = syntheseRetraite(
      { ...FICHE, personne1: { ageDepartRetraite: "62" } }, P, 60000, AUJOURDHUI,
    );
    expect(r.anneesAvantDepart).toBe(20);
  });

  it("l'âge actuel se déduit de la date de naissance", () => {
    const r = syntheseRetraite(
      {
        ...FICHE, retraiteDroits: [{ titulaire: "personne1" as const }],
        personne1: { dateNaissance: "15/03/1981", ageDepartRetraite: "62" },
      },
      P, 60000, AUJOURDHUI,
    );
    expect(r.anneesAvantDepart).toBe(17);
    expect(r.effortEpargneMensuel).not.toBeNull();
  });

  it("une date illisible n'invente aucun âge", () => {
    const r = syntheseRetraite(
      {
        ...FICHE, retraiteDroits: [{ titulaire: "personne1" as const }],
        personne1: { dateNaissance: "n'importe quoi", ageDepartRetraite: "62" },
      },
      P, 60000, AUJOURDHUI,
    );
    expect(r.anneesAvantDepart).toBeNull();
    expect(r.effortEpargneMensuel).toBeNull();
  });

  it("le conjoint lit son propre état civil", () => {
    const r = syntheseRetraite(
      {
        retraiteDroits: [{ titulaire: "personne2" as const, age_actuel: "50" }],
        personne1: { ageDepartRetraite: "60" }, personne2: { ageDepartRetraite: "63" },
      },
      P, 60000, AUJOURDHUI,
    );
    expect(r.parTitulaire.personne2.anneesAvantDepart).toBe(13);
  });
});
