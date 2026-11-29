/**
 * La synthèse en tête du patrimoine : la valeur
 * nette, les actifs, le capital restant dû, et la part de chaque classe d'actifs.
 */
import { render, screen, within } from "@testing-library/react";
import { cloneElement, type ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";

/* jsdom ne mesure rien : l'anneau se dessine à taille fixe pour être lu. */
vi.mock("recharts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("recharts")>()),
  ResponsiveContainer: ({ children }: { children: ReactElement }) => cloneElement(children, { width: 160, height: 160 }),
}));

import { SynthesePatrimoine } from "@/components/crm/SynthesePatrimoine";
import type { PartPatrimoine } from "@/lib/bilan-patrimoine";
import { repartitionParPersonne } from "@/lib/repartition-par-personne";

const PARTS: PartPatrimoine[] = [
  { code: "immobilier", nom: "Immobilier", valeur: 600000 },
  { code: "investie", nom: "Supports financiers", valeur: 300000 },
  { code: "precaution", nom: "Épargne de précaution", valeur: 100000 },
];

describe("la synthèse du patrimoine", () => {
  it("donne la valeur nette, puis « X € d'actifs · Y € de crédits »", () => {
    render(<SynthesePatrimoine parts={PARTS} valeurNette={750000} passif={250000} />);
    expect(screen.getByText("Patrimoine net")).toBeInTheDocument();
    expect(screen.getByText(/750\s?000/)).toBeInTheDocument();
    const ligne = screen.getByTestId("actifs-et-credits").textContent!.replace(/[\u202f\xa0]/g, " ");
    expect(ligne).toBe("1 000 000 € d'actifs · 250 000 € de crédits");
    expect(screen.queryByText(/capital restant dû/)).toBeNull();
  });

  it("la ligne ne se coupe pas dans la colonne étroite, seulement après le point médian", () => {
    const { container } = render(<SynthesePatrimoine parts={PARTS} valeurNette={750000} passif={250000} />);
    const moities = [...screen.getByTestId("actifs-et-credits").querySelectorAll("span")];
    expect(moities.map((m) => m.className)).toEqual(["whitespace-nowrap", "whitespace-nowrap"]);
    // Le point médian finit la première moitié : jamais en tête de ligne.
    expect(moities[0].textContent).toMatch(/\u00a0·$/);
    // La première colonne, sur grand écran, prend la largeur de sa ligne (dans la moitié gauche).
    expect(container.querySelector(".marque-card > div > div")?.className).toContain("min-[1400px]:grid-cols-[max-content_10rem_minmax(0,1fr)]");
  });

  /* Foyer type : 250 000 € d'actifs,
     Disponibilités 22 950 €, Épargne retraite et Immobilier. */
  it("la légende se trie du plus gros au plus petit, l'immobilier en tête", () => {
    render(
      <SynthesePatrimoine
        parts={[
          { code: "comptes", nom: "Disponibilités bancaires", valeur: 22950 },
          { code: "retraite", nom: "Épargne retraite", valeur: 15000 },
          { code: "immobilier", nom: "Immobilier", valeur: 200000 },
          { code: "investie", nom: "Supports financiers", valeur: 12050 },
        ]}
        valeurNette={110126} passif={139874}
      />,
    );
    const noms = within(screen.getByTestId("legende-patrimoine")).getAllByRole("listitem")
      .map((li) => li.children[1].textContent);
    expect(noms).toEqual(["Immobilier", "Disponibilités bancaires", "Épargne retraite", "Supports financiers"]);
  });

  it("chaque classe a sa couleur, distincte des autres et la même d'une fiche à l'autre", () => {
    const toutes = [
      { code: "immobilier", nom: "Immobilier", valeur: 6 },
      { code: "comptes", nom: "Disponibilités bancaires", valeur: 5 },
      { code: "investie", nom: "Supports financiers", valeur: 4 },
      { code: "retraite", nom: "Épargne retraite", valeur: 3 },
      { code: "alternatifs", nom: "Placements alternatifs", valeur: 2 },
      { code: "societes", nom: "Titres de sociétés", valeur: 1 },
    ];
    const couleurs = (parts: typeof toutes) => {
      const { unmount } = render(<SynthesePatrimoine parts={parts} valeurNette={21} passif={0} />);
      const lues = Object.fromEntries(within(screen.getByTestId("legende-patrimoine")).getAllByRole("listitem")
        .map((li) => [li.children[1].textContent, (li.children[0] as HTMLElement).style.backgroundColor]));
      unmount();
      return lues;
    };
    const avecTout = couleurs(toutes);
    expect(new Set(Object.values(avecTout)).size).toBe(6);
    expect(avecTout["Disponibilités bancaires"]).toBe("hsl(var(--classe-disponibilites))");
    expect(avecTout["Épargne retraite"]).toBe("hsl(var(--classe-retraite))");
    // Sans immobilier ni supports, l'épargne retraite garde sa couleur (plus de couleur au rang).
    expect(couleurs([toutes[1], toutes[3]])["Épargne retraite"]).toBe(avecTout["Épargne retraite"]);
  });

  it("une seule classe (100 %) : l'anneau est plein, sans écart ni trait blanc", () => {
    const { container } = render(
      <SynthesePatrimoine parts={[{ code: "immobilier", nom: "Immobilier", valeur: 250000 }]} valeurNette={250000} passif={0} />,
    );
    const secteurs = container.querySelectorAll("path.recharts-sector");
    expect(secteurs).toHaveLength(1);
    expect(secteurs[0].getAttribute("stroke-width")).toBe("0");
    expect(screen.getByText(/100\s?%/)).toBeInTheDocument();
  });

  it("chaque classe d'actifs se lit avec sa part du total", () => {
    render(<SynthesePatrimoine parts={PARTS} valeurNette={750000} passif={250000} />);
    expect(screen.getByText("Immobilier")).toBeInTheDocument();
    expect(screen.getByText("Supports financiers")).toBeInTheDocument();
    expect(screen.getByText(/60\s?%/)).toBeInTheDocument();
    expect(screen.getByText(/30\s?%/)).toBeInTheDocument();
    expect(screen.getByText(/10\s?%/)).toBeInTheDocument();
  });

  it("sans actif, la synthèse ne s'affiche pas : pas de 0 € trompeur", () => {
    const { container } = render(<SynthesePatrimoine parts={[]} valeurNette={0} passif={0} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("une dette supérieure aux actifs donne une valeur nette négative, lue telle quelle", () => {
    render(<SynthesePatrimoine parts={[PARTS[2]]} valeurNette={-50000} passif={150000} />);
    expect(screen.getByText(/-\s?50\s?000|−\s?50\s?000/)).toBeInTheDocument();
  });
});

describe("les parts de la légende somment 100 %", () => {
  it("trois parts égales : 34 + 33 + 33, comme le bilan imprimé (plus fort reste)", () => {
    const parts: PartPatrimoine[] = [
      { code: "immobilier", nom: "Immobilier", valeur: 100 },
      { code: "investie", nom: "Supports financiers", valeur: 100 },
      { code: "retraite", nom: "Épargne retraite", valeur: 100 },
    ];
    render(<SynthesePatrimoine parts={parts} valeurNette={300} passif={0} />);
    const pourcents = Array.from(screen.getByTestId("legende-patrimoine").querySelectorAll("li"))
      .map((li) => Number((li.children[2].textContent ?? "").replace(/[^\d]/g, "")));
    expect(pourcents).toEqual([34, 33, 33]);
  });
});

describe("la moitié droite, par détenteur", () => {
  it("les barres à droite, derrière un fin trait vertical ; la gauche inchangée", () => {
    const parDetenteur = repartitionParPersonne(
      [{ cle: "a", libelle: "Romy", toujours: true }, { cle: "b", libelle: "Jean", toujours: true }],
      [{ cle: "a", montant: 450_000 }, { cle: "b", montant: 300_000 }],
    );
    const { container } = render(<SynthesePatrimoine parts={PARTS} valeurNette={750000} passif={250000} parDetenteur={parDetenteur} />);
    const bloc = screen.getByTestId("repartition-par-detenteur");
    // Le trait suit la largeur de la carte (requête de conteneur).
    expect(bloc.parentElement?.className).toContain("[@container(min-width:40rem)]:border-l");
    expect(within(bloc).getAllByTestId("ligne-barre").map((l) => l.textContent?.replace(/[\u202f\xa0]/g, " "))).toEqual([
      "Romy60 %450 000 €", "Jean40 %300 000 €",
    ]);
    // Le bandeau de gauche : valeur nette, anneau, légende (empilés).
    const gauche = screen.getByTestId("synthese-gauche");
    expect(container.querySelector(".marque-card")?.contains(gauche)).toBe(true);
    expect(within(gauche).getByText("Patrimoine net")).toBeInTheDocument();
    expect(within(gauche).getByTestId("legende-patrimoine")).toBeInTheDocument();
  });

  it("une seule ligne (personne seule) : pas de moitié droite", () => {
    const seule = repartitionParPersonne([{ cle: "a", libelle: "Romy", toujours: true }], [{ cle: "a", montant: 750_000 }]);
    const { container } = render(<SynthesePatrimoine parts={PARTS} valeurNette={750000} passif={250000} parDetenteur={seule} />);
    expect(screen.queryByTestId("repartition-par-detenteur")).toBeNull();
    // La gauche garde toute la largeur : pas de grille en deux moitiés.
    expect(container.querySelector(".marque-card > div")?.className).not.toContain("lg:grid-cols-2");
  });
});
