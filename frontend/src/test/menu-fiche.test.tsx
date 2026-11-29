/**
 * Le menu latéral d'une fiche, extrait de `FicheClient`.
 *
 * Il vivait en dur dans un fichier de 3 643 lignes, en DEUX rendus qui
 * doivent dire la même chose : la colonne `lg:` et le sélecteur qui la
 * remplace en dessous. La fiche société a besoin du même (construite comme
 * une fiche personne physique, onglets à gauche) : les laisser diverger,
 * c'est deux fiches qui ne se naviguent
 * pas pareil.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { Building2, History } from "lucide-react";

import { MenuFiche } from "@/components/crm/MenuFiche";

const SECTIONS = [
  { id: "journal", label: "Journal", icon: History, group: "Activité" },
  { id: "identite", label: "Identité & fiscalité", icon: Building2, group: "Société" },
];

describe("MenuFiche", () => {
  it("rend l'en-tête de groupe de l'appelant, sur le seul groupe visé", () => {
    render(
      <MenuFiche
        sections={SECTIONS} active="journal" onChange={() => {}}
        enteteDeGroupe={(g) => (g === "Société" ? <span data-testid="completude">42</span> : null)}
      />,
    );
    expect(screen.getAllByTestId("completude")).toHaveLength(1);
    expect(screen.getByTestId("completude").closest("div")?.textContent).toContain("Société");
  });

  /* La garde de hauteur (« Drive visible sans dérouler ») vit dans
     `hauteur-navigation.test.tsx` : elle additionne les
     hauteurs déclarées sur les vraies listes des deux fiches, au lieu de
     figer deux classes de rembourrage. */

  it("rend un groupe par valeur distincte", () => {
    render(<MenuFiche sections={SECTIONS} active="journal" onChange={() => {}} />);
    expect(screen.getByText("Activité")).toBeTruthy();
    expect(screen.getByText("Société")).toBeTruthy();
  });

  it("signale le clic avec l'identifiant de la section", () => {
    const onChange = vi.fn();
    render(<MenuFiche sections={SECTIONS} active="journal" onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: /Identité & fiscalité/ }));
    expect(onChange).toHaveBeenCalledWith("identite");
  });

  it("porte le badge que l'appelant rend, sur la seule section visée", () => {
    /** Les deux pastilles de la fiche client (pièces reçues, dossier
     *  incomplet) tiennent à des requêtes qui n'ont rien à faire ici : le
     *  badge est un RENDU de l'appelant, pas une donnée du menu. */
    render(
      <MenuFiche
        sections={SECTIONS} active="journal" onChange={() => {}}
        badge={(id) => (id === "journal" ? <span>3</span> : null)}
      />,
    );
    expect(screen.getByText("3")).toBeTruthy();
  });

  it("marque la section active, et la garde lisible", () => {
    /* Pas de `text-accent` : le doré sur son propre fond teinté rendrait
       1,89:1 quand les autres entrées tiennent 5,42 - l'entrée SÉLECTIONNÉE
       serait la moins lisible du menu. Le repère est le fond seul
       (`bg-accent/15`), le texte passant au
       primaire. Le test vérifie donc les deux choses que la correction devait
       tenir ensemble : l'actif reste distinguable de l'inactif, et il ne
       reprend pas la couleur qui posait le contraste. */
    render(<MenuFiche sections={SECTIONS} active="identite" onChange={() => {}} />);
    const actif = screen.getByRole("button", { name: /Identité & fiscalité/ });
    const inactif = screen.getByRole("button", { name: /Journal/ });
    expect(actif.className).toContain("bg-accent/15");
    expect(actif.className).not.toContain("text-accent");
    expect(inactif.className).not.toContain("bg-accent");
    expect(actif.className).not.toEqual(inactif.className);
  });
});
