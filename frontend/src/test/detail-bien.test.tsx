/**
 * Le détail d'un bien : la détention se choisit parmi les personnes et
 * sociétés du foyer, les parts se contrôlent. Une seule ligne de calcul,
 * la rentabilité brute d'un bien loué.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DetailBien, type DetailDuBien } from "@/components/crm/DetailBien";
import { Champ } from "@/components/societe/champs";

const CHOIX = [
  { cle: "personne1", libelle: "Pierre" },
  { cle: "personne2", libelle: "Marie" },
  { cle: "societe:s1", libelle: "Les Pins Immo" },
];
function afficher(bien: DetailDuBien) {
  const surMaj = vi.fn();
  const surDetenteurs = vi.fn();
  render(
    <DetailBien bien={bien} choixDetenteurs={CHOIX} surMaj={surMaj} surDetenteurs={surDetenteurs} />,
  );
  return { surMaj, surDetenteurs };
}

function choisir(menu: HTMLElement, option: string) {
  fireEvent.keyDown(menu, { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: option }));
}

describe("ni durée de détention, ni plus-value latente", () => {
  it("rien ne se dit depuis la date d'achat, le prix et la valeur", () => {
    afficher({ type: "Investissement locatif", dateAcquisition: "05/08/2018", prixAchat: "200 000", valeur: "320000" });
    expect(screen.queryByText(/Durée de détention/i)).toBeNull();
    expect(screen.queryByText(/Plus-value|Moins-value/i)).toBeNull();
    expect(screen.queryByText(/8 ans et 3 mois/)).toBeNull();
  });
});

describe("l'adresse plus large", () => {
  it("le champ Adresse prend deux colonnes dès que la fenêtre en loge deux", () => {
    afficher({ type: "Résidence principale", adresse: "12 rue Nationale, 37000 Tours" });
    const champ = screen.getByLabelText("Adresse du bien").closest("label") as HTMLElement;
    expect(champ.className).toMatch(/(^|\s)sm:col-span-2(\s|$)/);
  });
});

describe("les détenteurs du foyer", () => {
  it("se choisissent parmi les personnes et les sociétés du foyer", () => {
    const { surDetenteurs } = afficher({
      modeDetention: "indivision", detenteurs: [{ nom: "", part: "50", ref: "" }],
    });
    choisir(screen.getByLabelText("Détenteur 1"), "Marie");
    expect(surDetenteurs).toHaveBeenCalledWith([{ nom: "Marie", part: "50", ref: "personne2" }]);
  });

  it("propose aussi les sociétés rattachées", () => {
    const { surDetenteurs } = afficher({
      modeDetention: "indivision", detenteurs: [{ nom: "", part: "100", ref: "" }],
    });
    choisir(screen.getByLabelText("Détenteur 1"), "Les Pins Immo");
    expect(surDetenteurs).toHaveBeenCalledWith([{ nom: "Les Pins Immo", part: "100", ref: "societe:s1" }]);
  });

  it("garde en saisie libre un détenteur d'une fiche d'avant, sans le perdre", () => {
    afficher({ modeDetention: "indivision", detenteurs: [{ nom: "Cousin Léon", part: "100" }] });
    expect(screen.getByDisplayValue("Cousin Léon")).toBeInTheDocument();
  });

  it("un détenteur ajouté naît vide, rattaché à rien", () => {
    const { surDetenteurs } = afficher({
      modeDetention: "indivision", detenteurs: [{ nom: "Pierre", part: "100", ref: "personne1" }],
    });
    fireEvent.click(screen.getByText("Ajouter un détenteur"));
    expect(surDetenteurs).toHaveBeenCalledWith([
      { nom: "Pierre", part: "100", ref: "personne1" }, { nom: "", part: "", ref: "" },
    ]);
  });
});

describe("le contrôle des parts", () => {
  it("avertit quand les parts ne font pas 100 %", () => {
    afficher({
      modeDetention: "indivision",
      detenteurs: [{ nom: "Pierre", part: "60", ref: "personne1" }, { nom: "Marie", part: "30", ref: "personne2" }],
    });
    expect(screen.getByRole("alert")).toHaveTextContent(/90\s?%/);
  });

  it("ne dit rien quand elles font 100 %", () => {
    afficher({
      modeDetention: "indivision",
      detenteurs: [{ nom: "Pierre", part: "60", ref: "personne1" }, { nom: "Marie", part: "40", ref: "personne2" }],
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("via une SCI et démembrement", () => {
  it("« Via une SCI » nomme la SCI parmi les sociétés du foyer", () => {
    const { surMaj } = afficher({ modeDetention: "sci" });
    choisir(screen.getByLabelText("SCI détentrice"), "Les Pins Immo");
    expect(surMaj).toHaveBeenCalledWith("sciDetentrice", "societe:s1");
  });

  it("en nue-propriété, chaque détenteur dit son droit", () => {
    const { surDetenteurs } = afficher({
      modeDetention: "nue_propriete", detenteurs: [{ nom: "Pierre", part: "100", ref: "personne1" }],
    });
    choisir(screen.getByLabelText("Droit du détenteur 1"), "Usufruit");
    expect(surDetenteurs).toHaveBeenCalledWith([
      { nom: "Pierre", part: "100", ref: "personne1", droit: "usufruit" },
    ]);
  });

  it("hors démembrement, aucun droit n'est demandé", () => {
    afficher({ modeDetention: "indivision", detenteurs: [{ nom: "Pierre", part: "100", ref: "personne1" }] });
    expect(screen.queryByLabelText("Droit du détenteur 1")).not.toBeInTheDocument();
  });
});

describe("mode de location, puis dispositif", () => {
  const locatif = (champs: Partial<DetailDuBien> = {}) =>
    afficher({ type: "Investissement locatif", loyerAnnuel: "9000", ...champs });

  it("le mode de location propose la location nue et la location meublée", () => {
    const { surMaj } = locatif();
    choisir(screen.getByLabelText("Mode de location"), "Location meublée");
    expect(surMaj).toHaveBeenCalledWith("regimeLocatif", "bic");
    // Pas de dispositif à choisir tant que le mode ne l'est pas : la place est gardée, éteinte.
    expect(screen.getByLabelText("Dispositif")).toBeDisabled();
  });

  it("choisir le mode ne décale pas « Imposition des loyers »", () => {
    const rang = (bien: DetailDuBien) => {
      const { unmount } = render(<DetailBien bien={bien} surMaj={vi.fn()} surDetenteurs={vi.fn()} />);
      const cellules = [...(screen.getByLabelText("Imposition des loyers").closest("div.grid") as HTMLElement).children];
      const position = cellules.findIndex((c) => c.textContent?.includes("Imposition des loyers"));
      unmount();
      return position;
    };
    expect(rang({ type: "Investissement locatif", loyerAnnuel: "9000" }))
      .toBe(rang({ type: "Investissement locatif", loyerAnnuel: "9000", regimeLocatif: "fonciers" }));
  });

  it("location nue : droit commun et les dispositifs de la location nue", () => {
    const { surMaj } = locatif({ regimeLocatif: "fonciers" });
    fireEvent.keyDown(screen.getByLabelText("Dispositif"), { key: "ArrowDown" });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Aucun (droit commun)", "Robien", "Scellier", "Pinel", "Denormandie", "Malraux",
      "Monuments historiques", "Déficit foncier",
    ]);
    fireEvent.click(screen.getByRole("option", { name: "Pinel" }));
    expect(surMaj).toHaveBeenCalledWith("dispositifLocatif", "pinel");
  });

  it("le champ Dispositif n'affiche aucun texte avant le choix", () => {
    locatif({ regimeLocatif: "fonciers" });
    expect(screen.getByLabelText("Dispositif").textContent?.trim()).toBe("");
  });

  it("location meublée : LMNP, LMP, Censi-Bouvard", () => {
    locatif({ regimeLocatif: "bic" });
    fireEvent.keyDown(screen.getByLabelText("Dispositif"), { key: "ArrowDown" });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      "LMNP (réel ou micro-BIC)", "LMP", "Censi-Bouvard",
    ]);
  });

  it("changer de mode retire le dispositif de l'autre mode", () => {
    const { surMaj } = locatif({ regimeLocatif: "fonciers", dispositifLocatif: "pinel" });
    choisir(screen.getByLabelText("Mode de location"), "Location meublée");
    expect(surMaj).toHaveBeenCalledWith("regimeLocatif", "bic");
    expect(surMaj).toHaveBeenCalledWith("dispositifLocatif", "");
  });
});

describe("l'ordre des champs d'un bien", () => {
  it("dénomination, adresse, prix d'achat, date d'achat, valorisation à date, mode de détention", () => {
    render(
      <DetailBien
        bien={{ type: "Résidence principale" }} surMaj={vi.fn()} surDetenteurs={vi.fn()}
        champsDuBien={<label><span>Désignation</span><input /></label>}
      />,
    );
    const libelles = screen.getAllByText(/^(Désignation|Adresse|Prix d'achat|Date d'achat|Valorisation à date|Mode de détention)$/)
      .map((e) => e.textContent);
    expect(libelles).toEqual([
      "Désignation", "Adresse", "Prix d'achat", "Date d'achat", "Valorisation à date", "Mode de détention",
    ]);
  });
});

describe("tous les libellés du bien sur la même grille", () => {
  it("les champs de la ligne (type, dénomination) ont la même structure que ceux du détail", () => {
    const { container } = render(
      <DetailBien
        bien={{ type: "Résidence principale" }} surMaj={vi.fn()} surDetenteurs={vi.fn()}
        champsDuBien={<><Champ label="Type"><input /></Champ><Champ label="Désignation"><input /></Champ></>}
      />,
    );
    const grille = container.querySelector("div.grid") as HTMLElement;
    const cellules = Array.from(grille.children);
    expect(cellules.length).toBeGreaterThanOrEqual(7);
    /* Le champ « Détenteur » (un groupe, pas un `label`) se pose dans la
       grille avec son bouton ; son libellé a la même forme que les autres. */
    const formes = new Set(cellules.map((c) => `${c.firstElementChild?.tagName}.${c.firstElementChild?.className}`));
    expect(formes.size).toBe(1);
  });

  it("la fiche pose le type et la dénomination avec `Champ`, jamais `Field` (hauteur de libellé différente)", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
    const debut = fiche.indexOf("champsDuBien={(detenteur) => (<>");
    expect(debut).toBeGreaterThan(0);
    const bloc = fiche.slice(debut, fiche.indexOf("</>)}", debut));
    expect(bloc).toContain('<Champ label="Type">');
    expect(bloc).toContain('<Champ label="Désignation">');
    expect(bloc).not.toContain("<Field");
  });
});

describe("les charges d'un bien, sans détail par nature", () => {
  const DETAIL_D_AVANT = ["Taxe foncière", "Charges de copropriété", "Frais de gestion locative", "Assurance habitation", "Assurance et autres"];
  const aucunDetail = () => {
    for (const libelle of DETAIL_D_AVANT) expect(screen.queryByText(libelle)).toBeNull();
  };

  it("résidence principale : aucun champ de charges, même avec des montants d'avant", () => {
    afficher({ type: "Résidence principale", taxeFonciere: "1200", chargesCopropriete: "800", autresChargesBien: "300", fraisGestion: "600" });
    aucunDetail();
    expect(screen.queryByText("Charges annuelles")).toBeNull();
  });

  it("au micro, plus de champ « Charges annuelles » (il ne servait qu'à la semi-nette)", () => {
    afficher({ type: "Investissement locatif", loyerAnnuel: "12000", regimeFiscalLoyers: "micro", chargesDeductibles: "900" });
    aucunDetail();
    expect(screen.queryByText("Charges annuelles")).toBeNull();
    expect(screen.queryByText(/semi-nette/)).toBeNull();
  });

  it("sans régime choisi, au micro de droit : pas de champ de charges", () => {
    render(
      <DetailBien
        bien={{ type: "Investissement locatif", regimeLocatif: "fonciers", loyerAnnuel: "12000", prixAchat: "200000", chargesDeductibles: "1000" }}
        abattements={{ foncier: 30, bic: 50 }} surMaj={vi.fn()} surDetenteurs={vi.fn()}
      />,
    );
    expect(screen.queryByText("Charges annuelles")).toBeNull();
    expect(screen.queryByTestId("revenu-imposable-bien")).toBeNull();
  });

  it("sans régime choisi, au réel de droit (seuil du foyer) : le champ et « Régime par défaut : réel »", () => {
    render(
      <DetailBien
        bien={{ type: "Investissement locatif", regimeLocatif: "fonciers", loyerAnnuel: "12000", chargesDeductibles: "1000" }}
        regimeParDefaut="reel" abattements={{ foncier: 30, bic: 50 }} surMaj={vi.fn()} surDetenteurs={vi.fn()}
      />,
    );
    expect(screen.getAllByText("Charges annuelles")).toHaveLength(1);
    expect(screen.getByTestId("regime-par-defaut")).toHaveTextContent("Régime par défaut : réel");
  });

  it("locatif au réel : un seul champ, « Charges annuelles »", () => {
    afficher({ type: "Investissement locatif", loyerAnnuel: "12000", regimeFiscalLoyers: "reel", chargesDeductibles: "1700", taxeFonciere: "1200" });
    aucunDetail();
    expect(screen.getAllByText("Charges annuelles")).toHaveLength(1);
  });

  it("SCPI au réel : le même champ unique", () => {
    afficher({ type: "SCPI", loyerAnnuel: "6000", regimeFiscalLoyers: "reel" });
    aucunDetail();
    expect(screen.getAllByText("Charges annuelles")).toHaveLength(1);
  });
});

describe("une seule ligne « Rentabilité brute : X % · indicatif »", () => {
  it("loyers annuels ÷ prix d'achat : 10 080 / 210 000 = 4,8 %, rien d'autre", () => {
    afficher({ type: "Investissement locatif", prixAchat: "210000", loyerAnnuel: "10080", regimeFiscalLoyers: "reel", chargesDeductibles: "2000" });
    expect(screen.getByTestId("rentabilite-du-bien").textContent).toBe("Rentabilité brute : 4,8 % · indicatif");
    expect(screen.getByTestId("rentabilite-brute").textContent).toBe("4,8 %");
    for (const retire of [/semi-nette/i, /Revenu imposable/i, /Durée de détention/i, /Plus-value/i]) {
      expect(screen.queryByText(retire)).toBeNull();
    }
    expect(screen.queryByTestId("calculs-bien")).toBeNull();
  });

  it("au mois d'avant : 500 €/mois sur 100 000 € = 6 %", () => {
    afficher({ type: "Investissement locatif", prixAchat: "100000", loyerMensuel: "500" });
    expect(screen.getByTestId("rentabilite-brute").textContent).toBe("6 %");
  });

  it("sa place est gardée sans prix ni loyers, rien ne se calcule ; aucune sur une résidence principale", () => {
    afficher({ type: "Investissement locatif", loyerAnnuel: "12000" });
    expect(screen.getByTestId("rentabilite-du-bien")).toBeEmptyDOMElement();
    expect(screen.getByTestId("rentabilite-du-bien").className).toContain("min-h-5");
  });

  it("la ligne vient sous les champs, puis la section Crédit", () => {
    const { container } = render(
      <DetailBien
        bien={{ type: "Investissement locatif", prixAchat: "200000", loyerAnnuel: "12000" }}
        surMaj={vi.fn()} surDetenteurs={vi.fn()} sectionCredit={<p>Crédit du bien</p>}
      />,
    );
    const ligne = screen.getByTestId("rentabilite-du-bien");
    expect(ligne.nextElementSibling).toHaveTextContent("Crédit du bien");
    expect(container.firstElementChild?.lastElementChild).toHaveTextContent("Crédit du bien");
  });

  it("une résidence principale n'a pas de ligne de rentabilité", () => {
    afficher({ type: "Résidence principale", prixAchat: "300000" });
    expect(screen.queryByTestId("rentabilite-du-bien")).toBeNull();
  });

  it("l'alerte des parts a sa place dès qu'un détenteur est saisi : elle ne décale rien", () => {
    afficher({ modeDetention: "indivision", detenteurs: [{ nom: "Pierre", part: "100", ref: "personne1" }] });
    const place = screen.getByTestId("alerte-parts");
    expect(place.className).toContain("min-h-4");
    expect(place).toBeEmptyDOMElement();
  });
});

/* Le micro se nomme comme partout ailleurs,
   « Micro-foncier (30 %) », pas « Micro-foncier (abattement 30 %) ». */
describe("le menu « Imposition des loyers »", () => {
  it.each([
    ["fonciers", "Micro-foncier (30 %)"],
    ["bic", "Micro-BIC (50 %)"],
  ] as const)("%s : « %s »", (regimeLocatif, libelle) => {
    render(
      <DetailBien
        bien={{ type: "Investissement locatif", regimeLocatif, loyerAnnuel: "12000" }}
        abattements={{ foncier: 30, bic: 50 }} surMaj={vi.fn()} surDetenteurs={vi.fn()}
      />,
    );
    fireEvent.keyDown(screen.getByLabelText("Imposition des loyers"), { key: "ArrowDown" });
    const option = screen.getByRole("option", { name: /^Micro/ });
    expect(option.textContent?.replace(/[\u202f\xa0]/g, " ")).toBe(libelle);
  });
});
