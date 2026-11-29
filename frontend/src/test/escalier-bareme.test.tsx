/**
 * Le visuel en escalier remplace les barres des tranches et la phrase
 * « … € pour le foyer, X parts, quotient familial plafonné à Y ».
 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EscalierBareme } from "@/components/crm/EscalierBareme";

const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 },
  { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 },
  { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];
const sansEspaces = (t: string | null) => (t ?? "").replace(/[\xa0\u202f]/g, " ");
/* Le libellé qui explique l'écart avec l'impôt de l'avis. */
const LIBELLE_FI35 = "Impôt estimé au barème, avant réductions et crédits d'impôt · indicatif";
/* 3 parts sur 2 de base : deux demi-parts, 2 × 1 807. */
const plafonnement3 = { partsDeBase: 2, plafond: 3614 };

describe("EscalierBareme", () => {
  it("une marche par tranche, le montant au-dessus, la TMI mise en avant", () => {
    render(<EscalierBareme revenuImposable={60000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    const visuel = screen.getByTestId("escalier-bareme");
    // La tranche à 0 % remplie se lit à son seuil doré (11 600 €), pas deux fois.
    expect(within(visuel).getByTestId("seuil-0")).toHaveTextContent(/11\s600\s€/);
    expect(within(visuel).getByTestId("marche-11")).toHaveTextContent(/17\s979\s€/);
    expect(within(visuel).getByTestId("marche-30")).toHaveTextContent(/30\s421\s€/);
    expect(within(visuel).getByTestId("marche-30")).toHaveAttribute("data-tmi", "true");
    expect(within(visuel).getByTestId("marche-11")).toHaveAttribute("data-tmi", "false");
  });

  it("une tranche non atteinte apparaît en pointillé, sans montant", () => {
    render(<EscalierBareme revenuImposable={60000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    const marche = screen.getByTestId("marche-41");
    expect(marche).toHaveAttribute("data-atteinte", "false");
    expect(marche.querySelector(".border-dashed")).not.toBeNull();
    expect(marche).not.toHaveTextContent(/€/);
    expect(screen.getByTestId("marche-30").querySelector(".border-dashed")).toBeNull();
  });

  it("la hauteur suit le taux", () => {
    render(<EscalierBareme revenuImposable={250000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    const hauteur = (taux: number) => parseFloat(
      (screen.getByTestId(`marche-${taux}`).querySelector("[data-marche]") as HTMLElement).style.height,
    );
    expect(hauteur(0)).toBeLessThan(hauteur(11));
    expect(hauteur(11)).toBeLessThan(hauteur(30));
    expect(hauteur(30)).toBeLessThan(hauteur(41));
    expect(hauteur(41)).toBeLessThan(hauteur(45));
  });

  /* Plus de largeur proportionnelle : les tranches à 0 et 11 % occupaient les trois quarts de la largeur. */
  it("toutes les tranches ont la même largeur, atteintes ou non", () => {
    render(<EscalierBareme revenuImposable={60000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    const style = (taux: number) => {
      const marche = screen.getByTestId(`marche-${taux}`);
      return [marche.style.flexGrow, marche.style.flexShrink, marche.style.flexBasis].join(" ");
    };
    for (const taux of [0, 11, 30, 41, 45]) expect(style(taux)).toBe("1 1 0px");
  });

  it("sous l'escalier, l'impôt estimé au barème, avant réductions et crédits", () => {
    render(<EscalierBareme revenuImposable={40000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(sansEspaces(screen.getByTestId("impot-estime").textContent)).toBe(LIBELLE_FI35 + " 5 104 €/an");
  });

  it("quotient familial plafonné, la TMI et les seuils suivent les parts de base", () => {
    render(
      <EscalierBareme
        revenuImposable={150000} parts={3} tranches={BAREME} tmiSaisie="" annee={2026}
        plafonnement={{ partsDeBase: 2, plafond: 3614 }}
      />,
    );
    expect(sansEspaces(screen.getByTestId("impot-estime").textContent)).toBe(LIBELLE_FI35 + " 27 594 €/an");
    // Seuils × 2 parts : 23 200 à 0 %.
    expect(screen.getByTestId("seuil-0")).toHaveTextContent(/23\s200\s€/);
    expect(screen.getByTestId("marche-30")).toHaveAttribute("data-tmi", "true");
  });

  it("mention « Estimation indicative · barème 2026 », plus de phrase sur le foyer", () => {
    render(<EscalierBareme revenuImposable={60000} parts={2.5} tranches={BAREME} tmiSaisie="" annee={2026} />);
    const visuel = screen.getByTestId("escalier-bareme");
    expect(visuel).toHaveTextContent("Estimation indicative · barème 2026");
    expect(sansEspaces(visuel.textContent)).not.toMatch(/pour le foyer|plafonné à/);
  });

  it("TMI saisie différente de l'estimation : alerte discrète", () => {
    render(<EscalierBareme revenuImposable={100000} parts={1} tranches={BAREME} tmiSaisie="30%" annee={2026} />);
    expect(sansEspaces(screen.getByTestId("alerte-tmi").textContent)).toBe("TMI saisie 30 %, estimation 41 % : à vérifier");
  });

  it("revenu imposable estimé : la TMI de l'avis ne se confronte pas à l'estimation", () => {
    render(<EscalierBareme revenuImposable={100000} parts={1} tranches={BAREME} tmiSaisie="30%" annee={2026} revenuSaisi={false} />);
    expect(screen.queryByTestId("alerte-tmi")).not.toBeInTheDocument();
  });

  it("TMI saisie égale, ou pas de TMI saisie : pas d'alerte", () => {
    const { rerender } = render(<EscalierBareme revenuImposable={100000} parts={1} tranches={BAREME} tmiSaisie="41%" annee={2026} />);
    expect(screen.queryByTestId("alerte-tmi")).not.toBeInTheDocument();
    rerender(<EscalierBareme revenuImposable={100000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(screen.queryByTestId("alerte-tmi")).not.toBeInTheDocument();
  });

  it("sans revenu imposable saisi : état vide discret, ni marche ni alerte", () => {
    render(<EscalierBareme revenuImposable={null} parts={1} tranches={BAREME} tmiSaisie="30%" annee={2026} />);
    expect(screen.getByTestId("escalier-bareme")).toHaveTextContent("Saisissez le revenu imposable de l'avis");
    expect(screen.queryByTestId("marche-0")).not.toBeInTheDocument();
    expect(screen.queryByTestId("alerte-tmi")).not.toBeInTheDocument();
    expect(screen.queryByTestId("impot-estime")).not.toBeInTheDocument();
  });

  it("l'impôt estimé sous l'escalier, décote comprise, les marches inchangées", () => {
    const decote = { seuil: 3277, montant: 1483, tauxPct: 45.25 };
    render(<EscalierBareme revenuImposable={40000} parts={2} tranches={BAREME} tmiSaisie="" annee={2026} decote={decote} />);
    // 1 848 - (1 483 - 45,25 % x 1 848) = 1 201 (1 848 avant).
    expect(sansEspaces(screen.getByTestId("impot-estime").textContent)).toBe(LIBELLE_FI35 + " 1 201 €/an");
    expect(screen.getByTestId("marche-11")).toHaveAttribute("data-tmi", "true");
  });

  it("sans barème (paramètres pas encore lus) : rien", () => {
    const { container } = render(<EscalierBareme revenuImposable={60000} parts={1} tranches={[]} tmiSaisie="" annee={2026} />);
    expect(container).toBeEmptyDOMElement();
  });
});

/* Entre chaque marche, le seuil de passage à la
   tranche suivante, seuils du barème × parts du quotient. Cas du foyer de démo
   (couple marié, un enfant à
   charge, 2,5 parts ; revenu imposable 74 220 €) : le plafonnement joue
   (avantage 8 473,98 - 5 025,98 = 3 448 > 1 807), seuils et TMI suivent les 2
   parts de base ; impôt 8 473,98 - 1 807 = 6 667 €, celui de l'avis.
   Le seuil entre 0 et 11 % s'affiche comme les autres ; plus de mention « barème × N parts » sous l'escalier. */
describe("les seuils de passage, ajustés aux parts", () => {
  const plafonnement = { partsDeBase: 2, plafond: 1807 };
  const seuils = () => ["seuil-0", "seuil-11", "seuil-30", "seuil-41"]
    .map((id) => sansEspaces(screen.getByTestId(id).textContent));

  it("foyer de démo : 23 200 / 59 158 / 169 154 / 363 834 €, la dernière tranche sans seuil", () => {
    render(<EscalierBareme revenuImposable={74220} parts={2.5} plafonnement={plafonnement} tranches={BAREME} tmiSaisie="" annee={2026} />);
    // 11 600 × 2, 29 579 × 2, 84 577 × 2, 181 917 × 2 : les parts de base, le quotient est plafonné.
    expect(seuils()).toEqual(["23 200 €", "59 158 €", "169 154 €", "363 834 €"]);
    expect(screen.getByTestId("marche-0").getAttribute("aria-label")).toMatch(/tranche suivante à partir de 23\s200\s€/);
    expect(screen.queryByTestId("seuil-45")).not.toBeInTheDocument();
    // Les fractions de la maquette : 23 200 (lu au seuil doré) · 35 958 · 15 062.
    expect(screen.getByTestId("marche-11")).toHaveTextContent(/35\s958\s€/);
    expect(screen.getByTestId("marche-30")).toHaveTextContent(/15\s062\s€/);
    expect(screen.getByTestId("marche-30")).toHaveAttribute("data-tmi", "true");
    expect(sansEspaces(screen.getByTestId("impot-estime").textContent)).toBe(LIBELLE_FI35 + " 6 667 €/an");
  });

  it("sans plafonnement, les seuils suivent les parts du foyer (2,5 parts)", () => {
    render(<EscalierBareme revenuImposable={70000} parts={2.5} tranches={BAREME} tmiSaisie="" annee={2026} />);
    // 11 600 × 2,5 = 29 000 ; 29 579 × 2,5 = 73 947,5 ; 84 577 × 2,5 = 211 442,5 ; 181 917 × 2,5 = 454 792,5.
    expect(seuils()).toEqual(["29 000 €", "73 948 €", "211 443 €", "454 793 €"]);
    expect(screen.getByTestId("marche-11")).toHaveTextContent(/41\s000\s€/);
    expect(screen.getByTestId("marche-11")).toHaveAttribute("data-tmi", "true");
  });

  it("une part : les seuils du barème tels quels", () => {
    render(<EscalierBareme revenuImposable={60000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(seuils()).toEqual(["11 600 €", "29 579 €", "84 577 €", "181 917 €"]);
  });

  it("deux parts sans plafonnement : barème × 2", () => {
    render(<EscalierBareme revenuImposable={79300} parts={2} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(seuils()).toEqual(["23 200 €", "59 158 €", "169 154 €", "363 834 €"]);
  });

  it("3,5 parts : barème × 3,5, la TMI lue au quotient", () => {
    render(<EscalierBareme revenuImposable={100000} parts={3.5} tranches={BAREME} tmiSaisie="" annee={2026} />);
    // 11 600 × 3,5 = 40 600 ; 29 579 × 3,5 = 103 526,5 ; 84 577 × 3,5 = 296 019,5 ; 181 917 × 3,5 = 636 709,5.
    expect(seuils()).toEqual(["40 600 €", "103 527 €", "296 020 €", "636 710 €"]);
    // 100 000 / 3,5 = 28 571 par part : tranche à 11 %, fraction 100 000 - 40 600 = 59 400.
    expect(screen.getByTestId("marche-11")).toHaveAttribute("data-tmi", "true");
    expect(screen.getByTestId("marche-11")).toHaveTextContent(/59\s400\s€/);
  });

  it("revenu au-delà de la dernière tranche : tous les seuils, la dernière marche sans seuil", () => {
    render(<EscalierBareme revenuImposable={250000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(seuils()).toEqual(["11 600 €", "29 579 €", "84 577 €", "181 917 €"]);
    expect(screen.queryByTestId("seuil-45")).not.toBeInTheDocument();
    // 250 000 - 181 917 = 68 083 à 45 %.
    expect(screen.getByTestId("marche-45")).toHaveTextContent(/68\s083\s€/);
    expect(screen.getByTestId("marche-45")).toHaveAttribute("data-tmi", "true");
  });

  it("revenu nul : la tranche à 0 % atteinte à 0 €, tous les seuils affichés", () => {
    render(<EscalierBareme revenuImposable={0} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(seuils()).toEqual(["11 600 €", "29 579 €", "84 577 €", "181 917 €"]);
    expect(screen.getByTestId("marche-0")).toHaveTextContent(/^0\s€/);
    expect(screen.getByTestId("marche-0")).toHaveAttribute("data-tmi", "true");
  });

  it("une tranche non atteinte garde son seuil, la marche reste sans montant", () => {
    render(<EscalierBareme revenuImposable={60000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(sansEspaces(screen.getByTestId("seuil-41").textContent)).toBe("181 917 €");
    expect(screen.getByTestId("marche-41")).not.toHaveTextContent(/€/);
  });

  it("chaque marche dit son seuil aux lecteurs d'écran", () => {
    render(<EscalierBareme revenuImposable={60000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(sansEspaces(screen.getByTestId("marche-11").getAttribute("aria-label")))
      .toBe("Tranche à 11 % : 17 979 €, tranche suivante à partir de 29 579 €");
    expect(sansEspaces(screen.getByTestId("marche-0").getAttribute("aria-label")))
      .toBe("Tranche à 0 % : remplie, tranche suivante à partir de 11 600 €");
  });

  it("plafonnement qui change la TMI : 180 000 €, 4 parts, 2 de base, plafond 7 228 €", () => {
    render(<EscalierBareme revenuImposable={180000} parts={4} plafonnement={{ partsDeBase: 2, plafond: 7228 }} tranches={BAREME} tmiSaisie="" annee={2026} />);
    // Impôt à 2 parts 41 401,04, à 4 parts 26 415,96 : avantage 14 985,08 > 7 228, les 2 parts de base.
    expect(seuils()).toEqual(["23 200 €", "59 158 €", "169 154 €", "363 834 €"]);
    // 41 % (30 % sans plafonnement, quotient 45 000) ; fractions 35 958 · 109 996 · 10 846.
    expect(screen.getByTestId("marche-41")).toHaveAttribute("data-tmi", "true");
    expect(screen.getByTestId("marche-11")).toHaveTextContent(/35\s958\s€/);
    expect(screen.getByTestId("marche-30")).toHaveTextContent(/109\s996\s€/);
    expect(screen.getByTestId("marche-41")).toHaveTextContent(/10\s846\s€/);
    // 41 401,04 - 7 228 = 34 173,04.
    expect(sansEspaces(screen.getByTestId("impot-estime").textContent)).toBe(LIBELLE_FI35 + " 34 173 €/an");
  });

  it("plus de mention « Seuils de passage … barème × N parts » sous l'escalier", () => {
    render(<EscalierBareme revenuImposable={74220} parts={2.5} plafonnement={plafonnement} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(screen.queryByTestId("legende-seuils")).not.toBeInTheDocument();
    expect(screen.getByTestId("escalier-bareme")).not.toHaveTextContent(/Seuils de passage|quotient familial plafonné|barème ×/);
  });
});

/* « 23 200 € » s'écrivait deux fois, fraction de la tranche à 0 % et seuil
   de la suivante. Le seuil doré entre 0 et 11 % revient, comme les autres ; la
   tranche à 0 % remplie ne redit plus sa fraction au-dessus de la marche (elle
   part de zéro, sa fraction EST ce seuil). */
describe("un montant du barème écrit une fois, le premier seuil affiché", () => {
  const texteVisible = () => sansEspaces(screen.getByTestId("escalier-bareme").textContent);
  const occurrences = (texte: string, motif: string) => texte.split(motif).length - 1;

  it("foyer de l'audit (2 parts, 79 300 €) : 23 200 € une fois, au seuil doré entre 0 et 11 %", () => {
    render(<EscalierBareme revenuImposable={79300} parts={2} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(occurrences(texteVisible(), "23 200 €")).toBe(1);
    expect(sansEspaces(screen.getByTestId("seuil-0").textContent)).toBe("23 200 €");
    expect(screen.getByTestId("marche-0")).not.toHaveTextContent(/€/);
    // Les fractions et l'impôt ne bougent pas : 35 958 × 11 % + 20 142 × 30 % = 9 997,98.
    expect(screen.getByTestId("marche-11")).toHaveTextContent(/35\s958\s€/);
    expect(screen.getByTestId("marche-30")).toHaveTextContent(/20\s142\s€/);
    expect(sansEspaces(screen.getByTestId("impot-estime").textContent)).toBe(LIBELLE_FI35 + " 9 998 €/an");
  });

  it("revenu égal au premier seuil (11 600 €, une part) : écrit une fois, TMI à 0 %", () => {
    render(<EscalierBareme revenuImposable={11600} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(occurrences(texteVisible(), "11 600 €")).toBe(1);
    expect(sansEspaces(screen.getByTestId("seuil-0").textContent)).toBe("11 600 €");
    expect(screen.getByTestId("marche-0")).toHaveAttribute("data-tmi", "true");
  });

  it("revenu dans la tranche à 0 % : fraction et seuil diffèrent, les deux se lisent", () => {
    render(<EscalierBareme revenuImposable={9000} parts={1} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(screen.getByTestId("marche-0")).toHaveTextContent(/9\s000\s€/);
    expect(sansEspaces(screen.getByTestId("seuil-0").textContent)).toBe("11 600 €");
    expect(screen.getByTestId("marche-0")).toHaveAttribute("data-tmi", "true");
  });

  it("3 parts, revenu sans impôt : le plafonnement ne joue pas, seuils × 3", () => {
    // Avantage nul (aucun impôt à 2 comme à 3 parts) : les seuils suivent les 3 parts.
    render(<EscalierBareme revenuImposable={20000} parts={3} plafonnement={plafonnement3} tranches={BAREME} tmiSaisie="" annee={2026} />);
    expect(sansEspaces(screen.getByTestId("seuil-0").textContent)).toBe("34 800 €");
    expect(screen.getByTestId("marche-0")).toHaveTextContent(/20\s000\s€/);
  });
});
