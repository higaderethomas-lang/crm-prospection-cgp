/**
 * Un crédit se saisit dans une fenêtre
 * simplifiée, la même pour le bloc Charges d'emprunt et pour la section
 * Crédit de la fenêtre du bien.
 *
 * - Immobilier : bien rattaché · établissement prêteur · répartition ·
 *   capital emprunté · date de début · durée · mensualité · taux · capital
 *   restant dû · date de fin (calculée). Libellé généré, plus saisi.
 * - Autre : libellé libre · établissement prêteur · titulaire · capital
 *   emprunté · date de début · durée · date de fin (calculée) · taux ·
 *   mensualité · capital restant dû.
 * - Partout retirés : type, « À la date du », assurance, calculs.
 *   Rien n'est détruit en base.
 * - « Type de prêt », répartition reprise du
 *   bien en lecture, plus de sous-titre ni d'alerte
 *   « Manque », aucun champ proposé en grisé, et un prêt créé
 *   depuis le bien n'a ni bien rattaché ni répartition.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { FenetreCredit } from "@/components/crm/FenetreCredit";
import { mensualiteEtCrdCalculables, type Credit } from "@/lib/bilan-credits";
import { jourDeParis } from "@/lib/formats";

const PERSONNES = [
  { cle: "personne1" as const, libelle: "Bernard" },
  { cle: "personne2" as const, libelle: "Wilfrid" },
];
const BIENS = [
  { id: "bien:0", libelle: "Maison", type: "Résidence principale", description: "Maison", titulaire: "foyer" as const },
  { id: "bien:1", libelle: "T2 Lyon", type: "Investissement locatif", description: "T2 Lyon", titulaire: "personne2" as const },
];

const creditImmo: Credit = {
  id: "c1", type: "immo_rp", libelle: "Saisi d'avant", preteur: "Banque Exemple", titulaire: "foyer",
  bien_id: "bien:0", nature: "in_fine", periodicite: "mensuelle", capital_initial: "200000",
  taux_nominal_pct: "3", duree_mois: "240", date_deblocage: "2021-01-01",
  capital_restant_du: "150000", date_valorisation: "2026-01-15", mensualite: "860",
  assurance: { presente: true, prime_mensuelle: "40", taux_pct: "0.2" }, garantie: "hypotheque",
};
const creditAutre: Credit = {
  id: "c2", type: "consommation", libelle: "Voiture", preteur: "", titulaire: "personne1",
  bien_id: null, nature: "amortissable", periodicite: "mensuelle", capital_initial: "15000",
};

function ouvrir(credit: Credit, onValider = vi.fn(), onFermer = vi.fn()) {
  render(
    <FenetreCredit credit={credit} biens={BIENS} personnes={PERSONNES} onValider={onValider} onFermer={onFermer} />,
  );
  return { onValider, onFermer, fenetre: screen.getByRole("dialog") };
}

const libelles = (fenetre: HTMLElement) =>
  [...fenetre.querySelectorAll("label")].map((l) => l.textContent?.trim() ?? "");

describe("le bien choisi donne le type du crédit", () => {
  it("un crédit immobilier neuf rattaché à « T2 Lyon » devient un prêt locatif", () => {
    const { onValider } = ouvrir({ ...creditAutre, type: "immo_rp", bien_id: null, titulaire: "foyer" });
    const menu = screen.getByRole("combobox", { name: "Bien rattaché" });
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.click(screen.getByRole("option", { name: "T2 Lyon" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ type: "immo_locatif", bien_id: "bien:1", titulaire: "personne2" });
  });

  it("neuf, la fenêtre s'appelle « Ajouter : Crédit immobilier », bien choisi compris", () => {
    render(
      <FenetreCredit
        credit={{ ...creditAutre, type: "immo_rp", libelle: "", bien_id: null, titulaire: "foyer" }} neuf
        biens={BIENS} personnes={PERSONNES} onValider={vi.fn()} onFermer={vi.fn()}
      />,
    );
    const fenetre = screen.getByRole("dialog");
    expect(within(fenetre).getByRole("heading")).toHaveTextContent(/^Ajouter : Crédit immobilier$/);
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Bien rattaché" }), { key: "ArrowDown" });
    fireEvent.click(screen.getByRole("option", { name: "T2 Lyon" }));
    // Un ajout ne prend pas le nom d'un crédit existant avant d'être enregistré.
    expect(within(fenetre).getByRole("heading")).toHaveTextContent(/^Ajouter : Crédit immobilier$/);
  });

  it("un prêt relais garde son type quand il change de bien", () => {
    const { onValider } = ouvrir({ ...creditAutre, type: "relais", bien_id: "bien:0", titulaire: "foyer" });
    const menu = screen.getByRole("combobox", { name: "Bien rattaché" });
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.click(screen.getByRole("option", { name: "T2 Lyon" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ type: "relais", bien_id: "bien:1" });
  });
});

describe("la fenêtre d'un crédit immobilier", () => {
  it("les champs, dans l'ordre demandé", () => {
    const { fenetre } = ouvrir(creditImmo);
    expect(libelles(fenetre)).toEqual([
      "Bien rattaché", "Type de prêt", "Établissement prêteur", "Détenteur", "Capital emprunté", "Date de début",
      "Durée (mois)", "Taux (%)", "Mensualité", "Capital restant dû", "Date de fin (calculée)",
    ]);
  });

  it("la tabulation va de la durée au taux, puis à la mensualité", () => {
    const { fenetre } = ouvrir(creditImmo);
    const saisissables = [...fenetre.querySelectorAll<HTMLElement>(".grid input, .grid button[role=combobox]")]
      .map((c) => c.getAttribute("aria-label"));
    const duree = saisissables.indexOf("Durée (mois)");
    expect(saisissables.slice(duree, duree + 4)).toEqual(["Durée (mois)", "Taux (%)", "Mensualité", "Capital restant dû"]);
  });

  it("le libellé se génère depuis le bien, il ne se saisit pas", () => {
    const { fenetre } = ouvrir(creditImmo);
    expect(within(fenetre).getByRole("heading")).toHaveTextContent("Prêt résidence principale · Maison");
    expect(screen.queryByLabelText("Libellé du crédit")).toBeNull();
  });

  it("ni nature, ni « À la date du », ni assurance, ni calculs, ni sous-titre", () => {
    const { fenetre } = ouvrir(creditImmo);
    for (const retire of [/Nature/, /À la date du/, /assurance/i, /Durée restante/, /Intérêts totaux/,
      /Coût total/, /Montant total remboursé/, /obligatoire/, /Le libellé se génère/, /Manque/]) {
      expect(within(fenetre).queryByText(retire)).toBeNull();
    }
  });

  it(" : rattaché à un bien, la répartition est celle du bien, en lecture", () => {
    const { fenetre, onValider } = ouvrir({ ...creditImmo, titulaire: "personne1" });
    expect(within(fenetre).queryByRole("combobox", { name: "Détenteur du crédit" })).toBeNull();
    expect(within(fenetre).getByLabelText("Détenteur du crédit")).toHaveTextContent("Commun");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].titulaire).toBe("foyer");
  });

  it("sans bien rattaché, la répartition propose les prénoms et « Commun » (« Les deux » avant), modifiable", async () => {
    const { fenetre, onValider } = ouvrir({ ...creditImmo, bien_id: null });
    const repartition = within(fenetre).getByRole("combobox", { name: "Détenteur du crédit" });
    expect(repartition).toHaveTextContent("Commun");
    expect(repartition).not.toHaveTextContent("Les deux");
    fireEvent.click(repartition);
    expect(await screen.findByRole("option", { name: "Bernard" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Wilfrid" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: "Wilfrid" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].titulaire).toBe("personne2");
  });

  it("choisir un bien reprend sa répartition, et le libellé suit", async () => {
    const { fenetre, onValider } = ouvrir(creditImmo);
    fireEvent.click(within(fenetre).getByRole("combobox", { name: "Bien rattaché" }));
    fireEvent.click(await screen.findByRole("option", { name: "T2 Lyon" }));
    expect(within(fenetre).getByLabelText("Détenteur du crédit")).toHaveTextContent("Wilfrid");
    expect(within(fenetre).getByRole("heading")).toHaveTextContent("Prêt investissement locatif · T2 Lyon");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ bien_id: "bien:1", titulaire: "personne2" });
  });

  it("enregistrer ne détruit rien : nature, assurance, garantie, libellé et date restent stockés", () => {
    const { onValider } = ouvrir(creditImmo);
    fireEvent.change(screen.getByLabelText("Établissement prêteur"), { target: { value: "CIC" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider).toHaveBeenCalledWith({ ...creditImmo, preteur: "CIC" });
  });

  it("la mensualité d'un crédit d'avant avec prime se lit et se saisit assurance comprise : les totaux ne bougent pas", () => {
    const { onValider } = ouvrir(creditImmo);
    const mensualite = screen.getByLabelText("Mensualité") as HTMLInputElement;
    expect(mensualite.value).toMatch(/^900$/);
    fireEvent.change(mensualite, { target: { value: "1000" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ mensualite: "960", assurance: creditImmo.assurance });
  });

  it("un capital restant dû saisi date le crédit du jour de Paris, sans champ", () => {
    const { onValider } = ouvrir(creditImmo);
    fireEvent.change(screen.getByLabelText("Capital restant dû"), { target: { value: "140000" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ capital_restant_du: "140000", date_valorisation: jourDeParis() });
  });

  it("un capital restant dû d'avant sans date prend le jour à l'enregistrement", () => {
    const { onValider } = ouvrir({ ...creditImmo, date_valorisation: "" });
    expect(screen.queryByText(/date du capital restant dû/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].date_valorisation).toBe(jourDeParis());
  });

  it("Annuler n'écrit rien", () => {
    const { onValider, onFermer } = ouvrir(creditImmo);
    fireEvent.change(screen.getByLabelText("Établissement prêteur"), { target: { value: "CIC" } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(onValider).not.toHaveBeenCalled();
    expect(onFermer).toHaveBeenCalled();
  });

  it("champs à la même hauteur (h-9)", () => {
    const { fenetre } = ouvrir(creditImmo);
    const controles = [...fenetre.querySelectorAll(".grid input, .grid button[role=combobox]")];
    expect(controles.length).toBe(9);
    controles.forEach((c) => expect(c.className).toMatch(/(^|\s)h-9(\s|$)/));
  });
});

describe("la fenêtre d'un autre crédit", () => {
  it("les champs, dans l'ordre demandé", () => {
    const { fenetre } = ouvrir(creditAutre);
    expect(libelles(fenetre)).toEqual([
      "Libellé", "Établissement prêteur", "Détenteur", "Capital emprunté", "Date de début",
      "Durée (mois)", "Taux (%)", "Mensualité", "Capital restant dû", "Date de fin (calculée)",
    ]);
  });

  it("libellé libre, titulaire parmi Monsieur, Madame, Commun", async () => {
    const { fenetre, onValider } = ouvrir(creditAutre);
    fireEvent.change(screen.getByLabelText("Libellé du crédit"), { target: { value: "Travaux" } });
    fireEvent.click(within(fenetre).getByRole("combobox", { name: "Détenteur du crédit" }));
    expect(await screen.findByRole("option", { name: "Wilfrid" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: "Commun" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ libelle: "Travaux", titulaire: "foyer" });
  });

  it("un nouveau crédit stocke la mensualité saisie telle quelle", () => {
    const { onValider } = ouvrir({ ...creditAutre, assurance: { presente: false, garanties: [] } });
    fireEvent.change(screen.getByLabelText("Mensualité"), { target: { value: "315" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].mensualite).toBe("315");
  });

  it("la date de fin se calcule du début et de la durée", () => {
    ouvrir({ ...creditAutre, date_deblocage: "2024-03-10", duree_mois: "48" });
    // Le jour du déblocage se garde.
    expect(screen.getByLabelText("Date de fin (calculée)")).toHaveTextContent("10/03/2028");
  });

  it("un titulaire d'avant hors du choix (indivision) reste lisible", () => {
    const { fenetre } = ouvrir({ ...creditAutre, titulaire: "indivision" });
    expect(within(fenetre).getByRole("combobox", { name: "Détenteur du crédit" })).toHaveTextContent("Indivision");
  });
});

describe("un prêt trimestriel", () => {
  it("un prêt trimestriel dit « Échéance trimestrielle », assurance du trimestre comprise", () => {
    const { onValider } = ouvrir({ ...creditImmo, periodicite: "trimestrielle", mensualite: "2580" });
    expect(screen.queryByLabelText("Mensualité")).toBeNull();
    const echeance = screen.getByLabelText("Échéance trimestrielle") as HTMLInputElement;
    // 2 580 € d'échéance + 3 mois de prime à 40 €.
    expect(echeance.value.replace(/\s/g, "")).toBe("2700");
    fireEvent.change(echeance, { target: { value: "2820" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].mensualite).toBe("2700");
  });

  it("un prêt annuel dit « Échéance annuelle » ; un mensuel garde « Mensualité »", () => {
    ouvrir({ ...creditAutre, periodicite: "annuelle" });
    expect(screen.getByLabelText("Échéance annuelle")).toBeInTheDocument();
    cleanup();
    ouvrir(creditAutre);
    expect(screen.getByLabelText("Mensualité")).toBeInTheDocument();
  });

  it("un titulaire vide ou absent se replie sur « Commun » (pas de valeur vide au menu)", () => {
    const { fenetre, onValider } = ouvrir({ ...creditAutre, titulaire: "" as Credit["titulaire"] });
    expect(within(fenetre).getByRole("combobox", { name: "Détenteur du crédit" })).toHaveTextContent("Commun");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].titulaire).toBe("foyer");
  });

  it("un crédit travaux rattaché à un bien garde son libellé libre, modifiable", () => {
    const { fenetre, onValider } = ouvrir({ ...creditAutre, type: "travaux", libelle: "Toiture", bien_id: "bien:0" });
    expect(within(fenetre).getByRole("heading")).toHaveTextContent("Toiture");
    fireEvent.change(screen.getByLabelText("Libellé du crédit"), { target: { value: "Toiture et façade" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ libelle: "Toiture et façade", bien_id: "bien:0" });
  });
});

describe("aucun champ proposé en grisé", () => {
  it("le taux ne se déduit plus d'une mensualité saisie : le champ reste vide, sans proposition", () => {
    ouvrir({ ...creditImmo, nature: "amortissable", taux_nominal_pct: "", mensualite: "1109.20", assurance: undefined, capital_restant_du: "" });
    const taux = screen.getByLabelText("Taux (%)") as HTMLInputElement;
    expect(taux.value).toBe("");
    expect(taux.placeholder).toBe("");
    expect((screen.getByLabelText("Capital restant dû") as HTMLInputElement).placeholder).toBe("");
  });

  it("ni capital emprunté, ni durée, ni date de début proposés", () => {
    ouvrir({ ...creditImmo, nature: "amortissable", capital_initial: "", duree_mois: "", date_deblocage: "", mensualite: "1109.20", assurance: undefined, capital_restant_du: "709962" });
    expect((screen.getByLabelText("Capital emprunté") as HTMLInputElement).placeholder).toBe("");
    expect((screen.getByLabelText("Durée (mois)") as HTMLInputElement).placeholder).toBe("");
    expect(screen.queryByTestId("debut-calcule")).toBeNull();
  });
});

describe("le type de prêt", () => {
  it("Amortissable, PTZ, In fine, Autre ; PTZ pose le taux à 0 % et nomme « PTZ · Maison »", async () => {
    const { fenetre, onValider } = ouvrir({ ...creditImmo, nature: "", taux_nominal_pct: "" });
    fireEvent.click(within(fenetre).getByRole("combobox", { name: "Type de prêt" }));
    expect((await screen.findAllByRole("option")).map((o) => o.textContent)).toEqual(["Amortissable", "PTZ", "In fine", "Autre"]);
    fireEvent.click(screen.getByRole("option", { name: "PTZ" }));
    expect((screen.getByLabelText("Taux (%)") as HTMLInputElement).value).toBe("0");
    expect(within(fenetre).getByRole("heading")).toHaveTextContent("PTZ · Maison");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0]).toMatchObject({ nature: "ptz", taux_nominal_pct: "0" });
  });

  it("un PTZ d'avant sans taux saisi garde un taux saisissable", () => {
    ouvrir({ ...creditImmo, nature: "ptz", taux_nominal_pct: "" });
    const taux = screen.getByLabelText("Taux (%)") as HTMLInputElement;
    expect(taux.readOnly).toBe(false);
    fireEvent.change(taux, { target: { value: "0" } });
    expect((screen.getByLabelText("Taux (%)") as HTMLInputElement).readOnly).toBe(true);
  });

  it("une nature d'avant (différé) se lit « Autre » et reste stockée", () => {
    const { fenetre, onValider } = ouvrir({ ...creditImmo, nature: "differe_partiel" });
    expect(within(fenetre).getByRole("combobox", { name: "Type de prêt" })).toHaveTextContent("Autre");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(onValider.mock.calls[0][0].nature).toBe("differe_partiel");
  });
});

describe("un prêt créé depuis la fenêtre du bien", () => {
  it("n'a ni « Bien rattaché » ni « Répartition », même rouvert depuis Charges", () => {
    const { fenetre } = ouvrir({ ...creditImmo, origine: "bien" });
    expect(libelles(fenetre)).not.toContain("Bien rattaché");
    expect(libelles(fenetre)).not.toContain("Répartition");
    expect(libelles(fenetre)).not.toContain("Détenteur");
    expect(within(fenetre).getByRole("heading")).toHaveTextContent("Prêt résidence principale · Maison");
  });

  it("créé depuis Charges, « Bien rattaché » se montre", () => {
    const { fenetre } = ouvrir(creditImmo);
    expect(libelles(fenetre)).toContain("Bien rattaché");
  });
});

/* Dans cet ordre. 1. La date de fin dès que
   le début et la durée sont saisis. 2. La mensualité et le capital restant dû
   seulement quand capital emprunté, date de début, durée et taux le sont.
   Avant : aucune mensualité ni aucun capital restant dû, même provisoires. */
describe("les calculs de la fenêtre, dans l'ordre", () => {
  const vide: Credit = { ...creditAutre, assurance: { presente: false, garanties: [] } };
  /* Le calcul se lit sous le champ, jamais en placeholder. */
  const placeholder = (libelle: string) =>
    screen.queryByTestId(libelle === "Mensualité" ? "mensualite-calculee" : "crd-calcule")?.textContent ?? "";

  it("mensualiteEtCrdCalculables : les quatre données saisies, pas une de moins", () => {
    const quatre = { capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240", taux_nominal_pct: "3" };
    expect(mensualiteEtCrdCalculables(quatre)).toBe(true);
    for (const cle of Object.keys(quatre) as (keyof typeof quatre)[]) {
      expect(mensualiteEtCrdCalculables({ ...quatre, [cle]: "" })).toBe(false);
    }
  });

  it("le capital seul : ni mensualité ni capital restant dû", () => {
    ouvrir({ ...vide, capital_initial: "200000" });
    expect(placeholder("Mensualité")).toBe("");
    expect(placeholder("Capital restant dû")).toBe("");
  });

  it("début et durée saisis : la date de fin, toujours ni mensualité ni capital restant dû", () => {
    ouvrir({ ...vide, capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240" });
    expect(screen.getByLabelText("Date de fin (calculée)")).toHaveTextContent("15/01/2044");
    expect(placeholder("Mensualité")).toBe("");
    expect(placeholder("Capital restant dû")).toBe("");
  });

  it("capital, durée et taux sans date de début : pas de mensualité", () => {
    ouvrir({ ...vide, capital_initial: "200000", duree_mois: "240", taux_nominal_pct: "3" });
    expect(placeholder("Mensualité")).toBe("");
    expect(placeholder("Capital restant dû")).toBe("");
  });

  it("les quatre saisies : la mensualité (1 109 € pour 200 000 € à 3 % sur 20 ans) et le capital restant dû", () => {
    ouvrir({ ...vide, capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240", taux_nominal_pct: "3" });
    expect(placeholder("Mensualité").replace(/\s/g, "")).toMatch(/^Calculée:1109/);
    expect(placeholder("Capital restant dû")).not.toBe("");
  });

  it("taper le taux en dernier fait apparaître la mensualité", () => {
    ouvrir({ ...vide, capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240" });
    expect(placeholder("Mensualité")).toBe("");
    fireEvent.change(screen.getByLabelText("Taux (%)"), { target: { value: "3" } });
    expect(placeholder("Mensualité")).not.toBe("");
  });
});

/* Mensualité et capital restant dû. */
describe("mensualité saisie, taux négatif, différé", () => {
  const vide: Credit = { ...creditAutre, assurance: { presente: false, garanties: [] } };
  /* Le calcul se lit sous le champ, jamais en placeholder. */
  const placeholder = (libelle: string) =>
    screen.queryByTestId(libelle === "Mensualité" ? "mensualite-calculee" : "crd-calcule")?.textContent ?? "";

  it("capital, début, durée et mensualité saisis sans taux : rien ne se calcule (le taux ne se déduit plus)", () => {
    ouvrir({ ...vide, capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240", mensualite: "1109.20" });
    expect(placeholder("Capital restant dû")).toBe("");
    expect(mensualiteEtCrdCalculables({ capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240" })).toBe(false);
  });

  /* Le capital restant dû d'un in
     fine est le capital emprunté jusqu'au terme, lu en grisé (rien d'écrit) ;
     sans taux, la mensualité reste vide. */
  it("un in fine sans taux : le capital emprunté en grisé, mensualité vide, aucune alerte « Manque »", () => {
    ouvrir({ ...vide, nature: "in_fine", capital_initial: "300000", date_deblocage: "2020-01-01", duree_mois: "180" });
    expect(placeholder("Capital restant dû").replace(/[\u202f\xa0]/g, " ")).toBe("Calculé : 300 000 €");
    expect((screen.getByLabelText("Capital restant dû") as HTMLInputElement).value).toBe("");
    expect(placeholder("Mensualité")).toBe("");
    expect(screen.queryByText(/Manque/)).toBeNull();
  });

  it("un taux négatif se dit sous le champ et ne s'enregistre pas", () => {
    const { onValider } = ouvrir({ ...vide, capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240" });
    fireEvent.change(screen.getByLabelText("Taux (%)"), { target: { value: "-1" } });
    expect(screen.getByTestId("taux-negatif")).toHaveTextContent("Un taux ne peut pas être négatif.");
    const bouton = screen.getByRole("button", { name: "Enregistrer" });
    expect(bouton).toBeDisabled();
    fireEvent.click(bouton);
    expect(onValider).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Taux (%)"), { target: { value: "1" } });
    expect(screen.queryByTestId("taux-negatif")).toBeNull();
  });

  it("pendant un différé : « puis X €/mois à partir du » la fin du différé", () => {
    ouvrir({
      ...vide, capital_initial: "200000", date_deblocage: "2026-01-01", duree_mois: "360", taux_nominal_pct: "3",
      nature: "differe_partiel", differe_mois: "120",
    });
    expect(screen.getByTestId("apres-differe").textContent?.replace(/\s/g, "")).toMatch(/^puis\d+€\/moisàpartirdu01\/01\/2036$/);
  });
});

/* Mise en page de la fenêtre. */
describe("la fenêtre d'un crédit", () => {
  const vide: Credit = {
    id: "c3", type: "consommation", libelle: "", preteur: "", titulaire: "personne1", bien_id: null,
    nature: "amortissable", periodicite: "mensuelle", assurance: { presente: false, garanties: [] },
  };

  it("la mensualité et le capital restant dû calculés se lisent sous leur champ, jamais en placeholder", () => {
    ouvrir({ ...vide, capital_initial: "200000", date_deblocage: "2024-01-15", duree_mois: "240", taux_nominal_pct: "3" });
    const mensualite = screen.getByLabelText("Mensualité") as HTMLInputElement;
    const crd = screen.getByLabelText("Capital restant dû") as HTMLInputElement;
    // Les champs restent vides et saisissables.
    expect(mensualite.placeholder).toBe("");
    expect(crd.placeholder).toBe("");
    expect(mensualite.value).toBe("");
    expect(mensualite.readOnly).toBe(false);
    // Le calcul, en lecture, relié au champ et hors de son libellé.
    expect(screen.getByTestId("mensualite-calculee").textContent?.replace(/\s/g, "")).toBe("Calculée:1109€");
    expect(mensualite).toHaveAccessibleDescription(/^Calculée : 1/);
    expect(crd).toHaveAccessibleDescription(/^Calculé : /);
    // Saisie à la main : le calcul se tait.
    fireEvent.change(mensualite, { target: { value: "1200" } });
    expect(screen.queryByTestId("mensualite-calculee")).toBeNull();
  });

  it("un autre crédit sans sous-titre qui redit le placeholder", () => {
    const { fenetre } = ouvrir(vide);
    expect(within(fenetre).queryByText(/le libellé est libre/)).toBeNull();
    expect(fenetre).not.toHaveAttribute("aria-describedby");
  });

  it("« Date de fin (calculée) » en dernier, après ce qui se calcule", () => {
    const { fenetre } = ouvrir(vide);
    expect(libelles(fenetre).slice(-4)).toEqual(["Taux (%)", "Mensualité", "Capital restant dû", "Date de fin (calculée)"]);
  });

  it("« Enregistrer » éteint sur un formulaire sans montant, et l'aide le dit", () => {
    const { onValider } = ouvrir(vide);
    fireEvent.change(screen.getByLabelText("Libellé du crédit"), { target: { value: "Travaux" } });
    const bouton = screen.getByRole("button", { name: "Enregistrer" });
    expect(bouton).toBeDisabled();
    expect(bouton).toHaveAccessibleDescription("Capital, mensualité ou restant dû à saisir");
    fireEvent.change(screen.getByLabelText("Mensualité"), { target: { value: "250" } });
    expect(bouton).toBeEnabled();
    expect(screen.queryByText("Capital, mensualité ou restant dû à saisir")).toBeNull();
    fireEvent.click(bouton);
    expect(onValider).toHaveBeenCalledTimes(1);
  });

  it("« Détenteur », jamais « Titulaire » ni « Répartition »", () => {
    const { fenetre } = ouvrir(vide);
    expect(libelles(fenetre)).toContain("Détenteur");
    expect(within(fenetre).queryByText(/^(Titulaire|Répartition)$/)).toBeNull();
    cleanup();
    const autre = ouvrir(creditImmo);
    expect(libelles(autre.fenetre)).toContain("Détenteur");
    expect(within(autre.fenetre).queryByText(/^(Titulaire|Répartition)$/)).toBeNull();
  });

  it("le pied (Annuler, Enregistrer) reste hors du corps qui défile", () => {
    const { fenetre } = ouvrir(creditImmo);
    const corps = within(fenetre).getByTestId("corps-fenetre");
    const pied = within(fenetre).getByTestId("pied-fenetre");
    expect(corps.className).toMatch(/(^|\s)overflow-y-auto(\s|$)/);
    expect(fenetre.className).toMatch(/(^|\s)overflow-hidden(\s|$)/);
    expect(fenetre.className).toMatch(/max-h-\[90vh\]/);
    expect(corps.contains(within(pied).getByRole("button", { name: "Enregistrer" }))).toBe(false);
    expect(within(pied).getByRole("button", { name: "Annuler" })).toBeInTheDocument();
  });
});

/* Un prêt incomplet n'a pas de date de fin ; le libellé seul, sans valeur,
   se lirait comme un oubli : le tiret le dit. */
describe("« Date de fin (calculée) » d'un prêt incomplet", () => {
  it("affiche « - »", () => {
    ouvrir({ ...creditAutre, type: "immo_rp", bien_id: "bien:0", capital_initial: "", duree_mois: "", date_deblocage: "" });
    expect(screen.getByLabelText("Date de fin (calculée)").textContent).toBe("-");
  });
});
