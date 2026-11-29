/**
 * « RDV pris » dans le menu de la pastille de statut :
 * le même geste que le kanban, la semaine du conseiller, l'heure et le mail
 * de confirmation, plus un `datetime-local` nu. Le lead passe prospect au
 * R-1 par la promotion, qui écrit elle-même l'appel « RDV » du journal :
 * aucun second appel ne part.
 *
 * Roster fictif fermé : Maxime Perrin.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const promouvoirLead = vi.fn();
const enregistrerAppelLead = vi.fn();
const propsMail: { current: Record<string, unknown> | null } = { current: null };

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    promouvoirLead: (id: string, corps: unknown) => promouvoirLead(id, corps),
    enregistrerAppelLead: (id: string, corps: unknown) => enregistrerAppelLead(id, corps),
  };
});
/* La grille de la semaine et le bloc mail ont leurs propres tests : ici, une
   date remonte et l'étape passée au mail se lit. */
vi.mock("@/components/crm/ChoixDateRdv", () => ({
  ChoixDateRdv: ({ valeur, onChangerDate }: { valeur: string; onChangerDate: (j: string) => void }) => (
    <input aria-label="Date du rendez-vous" value={valeur} onChange={(e) => onChangerDate(e.target.value)} />
  ),
}));
vi.mock("@/components/crm/PreparerMailRdv", () => ({
  PreparerMailRdv: (props: Record<string, unknown>) => {
    propsMail.current = props;
    return <p>Mail de confirmation</p>;
  },
}));

import { StatutLeadMenu } from "@/components/crm/StatutLeadMenu";
import type { Lead } from "@/lib/api-types";

const LEAD = {
  id: "l1", prenom: "Maxime", nom: "Perrin", telephone: "06 10 20 30 40",
  email: "m.perrin@exemple.fr", statut_lead: "nouveau", dernier_appel: null,
  conseiller_id: null, conseiller_nom: null, bloque_jusqu_au: null, opposition: false,
} as unknown as Lead;

function afficher(onFait = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <StatutLeadMenu lead={LEAD} nom="Maxime PERRIN" onFait={onFait} />
    </QueryClientProvider>,
  );
  return onFait;
}

function choisirRdvPris() {
  fireEvent.click(screen.getByRole("button", { name: /^Statut de Maxime PERRIN/ }));
  fireEvent.click(screen.getByRole("button", { name: "RDV pris" }));
}

beforeEach(() => {
  promouvoirLead.mockReset().mockResolvedValue({ id: "l1", etape: "r_moins_1" });
  enregistrerAppelLead.mockReset();
  propsMail.current = null;
});

describe("« RDV pris » depuis la pastille de statut", () => {
  it("ouvre la planification avec l'agenda et le mail, plus le formulaire d'appel", () => {
    afficher();
    choisirRdvPris();
    const dialogue = screen.getByRole("dialog", { name: /Planifier le RDV/ });
    expect(within(dialogue).getByLabelText("Date du rendez-vous")).toBeInTheDocument();
    expect(within(dialogue).getByText("Mail de confirmation")).toBeInTheDocument();
    expect(screen.queryByTestId("formulaire-appel")).toBeNull();
    expect(document.querySelector('input[type="datetime-local"]')).toBeNull();
  });

  it("le RDV pris est un R-1 : pas de choix d'étape, le mail l'annonce", () => {
    afficher();
    choisirRdvPris();
    const dialogue = screen.getByRole("dialog", { name: /Planifier le RDV/ });
    expect(within(dialogue).queryByLabelText("Étape initiale")).toBeNull();
    expect(within(dialogue).getByText(/R-1 · Présentation du cabinet/)).toBeInTheDocument();
    expect(propsMail.current?.etape).toBe("r_moins_1");
  });

  it("confirme par la promotion au R-1, sans second appel au journal", async () => {
    const onFait = afficher();
    choisirRdvPris();
    fireEvent.change(screen.getByLabelText("Date du rendez-vous"), { target: { value: "2026-11-25" } });
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));
    await waitFor(() => expect(promouvoirLead).toHaveBeenCalledWith("l1", {
      date_rdv: "2026-11-25", heure_rdv: null, etape: "r_moins_1",
    }));
    expect(enregistrerAppelLead).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(onFait).toHaveBeenCalledWith("RDV pris : Maxime PERRIN passe en prospect au R-1.");
  });

  it("un refus du serveur se lit dans la modale, qui reste ouverte", async () => {
    promouvoirLead.mockRejectedValue(new Error("réseau"));
    const onFait = afficher();
    choisirRdvPris();
    fireEvent.change(screen.getByLabelText("Date du rendez-vous"), { target: { value: "2026-11-25" } });
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));
    expect(await screen.findByText("Erreur lors de la promotion du lead.")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(onFait).not.toHaveBeenCalled();
  });

  it("les autres résultats gardent leur formulaire d'appel", () => {
    afficher();
    fireEvent.click(screen.getByRole("button", { name: /^Statut de Maxime PERRIN/ }));
    fireEvent.click(screen.getByRole("button", { name: "À relancer" }));
    expect(screen.getByTestId("formulaire-appel")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: /Planifier le RDV/ })).toBeNull();
  });
});
