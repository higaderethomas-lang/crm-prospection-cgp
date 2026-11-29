/**
 * « Ajouter un prospect » suit le gabarit des fenêtres de saisie. Hors
 * gabarit, à 695 px de haut, « Ajouter » tombait sous le bord de la fenêtre
 * et il fallait la faire défiler entière ; libellés 14 px noirs (12 px gris
 * ailleurs), champs de 40 px (36 ailleurs) ; Civilité et Origine
 * affichaient « - Non renseignée - ».
 *
 * Attendu : le gabarit commun (`GabaritFenetre`) : en-tête et pied fixes,
 * seul le corps défile ; libellés et hauteurs des fenêtres de saisie ; une
 * liste vide reste vide, sans texte.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    referentielConseillers: async () => ({ elements: [] }),
    moi: async () => ({
      id: "u-moi", email: "hector@exemple.fr", nom: "MASSON", prenom: "Hector",
      role_global: null,
    }),
    creerProspect: vi.fn(),
    verifierDoublons: async () => ({ doublons: [] }),
  };
});

import { AddProspectModal } from "@/components/crm/AddProspectModal";
import { AjouterLeadModal } from "@/components/crm/AjouterLeadModal";
import { CORPS_FENETRE, FENETRE_SAISIE, PIED_FENETRE } from "@/components/commun/GabaritFenetre";

function monter() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AddProspectModal open onClose={vi.fn()} cabinets={[]} />
    </QueryClientProvider>,
  );
}

const classes = (chaine: string) => chaine.split(/\s+/).filter(Boolean);

describe("« Ajouter un prospect » dans le gabarit des fenêtres de saisie", () => {
  it("la fenêtre ne défile pas entière : seul le corps défile, le pied reste visible", () => {
    monter();
    const fenetre = screen.getByRole("dialog");
    for (const c of classes(FENETRE_SAISIE)) expect(fenetre.className.split(/\s+/)).toContain(c);
    expect(fenetre.className).not.toMatch(/(^|\s)overflow-y-auto(\s|$)/);

    const corps = screen.getByTestId("corps-fenetre");
    for (const c of classes(CORPS_FENETRE)) expect(corps.className.split(/\s+/)).toContain(c);

    // « Annuler » et « Ajouter » vivent dans le pied, hors du corps qui défile.
    const pied = screen.getByTestId("pied-fenetre");
    for (const c of classes(PIED_FENETRE)) expect(pied.className.split(/\s+/)).toContain(c);
    const ajouter = screen.getByRole("button", { name: "Ajouter" });
    expect(pied.contains(ajouter)).toBe(true);
    expect(corps.contains(ajouter)).toBe(false);
    expect(pied.contains(screen.getByRole("button", { name: "Annuler" }))).toBe(true);
  });

  it("libellés 12 px gris et champs de 36 px, comme les autres fenêtres de saisie", () => {
    monter();
    for (const libelle of ["Civilité", "Prénom *", "Nom *", "Téléphone", "Email", "Origine", "Date prochain RDV", "Conseiller", "Situation matrimoniale"]) {
      const label = screen.getByText(libelle);
      expect(label.className).toMatch(/\btext-xs\b/);
      expect(label.className).toMatch(/\btext-muted-foreground\b/);
    }
    const corps = screen.getByTestId("corps-fenetre");
    const champs = corps.querySelectorAll("input, button[role='combobox']");
    expect(champs.length).toBeGreaterThanOrEqual(9);
    for (const champ of Array.from(champs)) {
      expect(champ.className).toMatch(/(^|\s)h-9(\s|$)/);
    }
  });

  it("chaque libellé nomme toujours son champ", () => {
    monter();
    expect(screen.getByLabelText("Prénom *")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Civilité" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Origine" })).toBeInTheDocument();
  });
});

describe("une liste vide n'écrit rien", () => {
  it("Civilité et Origine sont vides, sans « Non renseignée »", () => {
    monter();
    expect(screen.queryByText(/Non renseignée/)).toBeNull();
    expect(screen.getByRole("combobox", { name: "Civilité" }).textContent).toBe("");
    expect(screen.getByRole("combobox", { name: "Origine" }).textContent).toBe("");
  });

  it("de même dans « Ajouter un lead »", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <AjouterLeadModal open onClose={vi.fn()} onCreate={vi.fn()} conseillers={[]} cabinets={[]} />
      </QueryClientProvider>,
    );
    expect(screen.queryByText(/Non renseignée/)).toBeNull();
    const origine = screen.getByText("Origine").closest("div")!.querySelector("button[role='combobox']");
    expect(origine?.textContent).toBe("");
  });
});
