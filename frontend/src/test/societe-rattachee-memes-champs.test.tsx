/**
 * Une société rattachée montre les mêmes champs qu'une société saisie sur la
 * fiche, et ses champs de société s'écrivent à la source.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { AuditSociete } from "@/components/crm/AuditSociete";
import type { SocietePro } from "@/pages/FicheClient";

const BELLERIVE = {
  id: "l1", nom: "Bellerive Gestion", forme: "SAS", valorisation: "1000000",
  parts: "33", attribution: "Commun", role: "associe", societeFicheId: "morale-1",
  activite: "Conseil",
} as unknown as SocietePro;

function Fiche({ societe }: { societe: SocietePro }) {
  const [courante, setCourante] = useState(societe);
  return <AuditSociete societe={courante} onChange={setCourante} />;
}

function afficher(societe: SocietePro) {
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}><Fiche societe={societe} /></QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(api, "ecrireAuditSociete").mockResolvedValue({ dirigeant_id: "d1", champs: {} });
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("société rattachée", () => {
  it("montre les mêmes champs qu'une société non rattachée", () => {
    afficher(BELLERIVE);
    expect(screen.queryByText(/ses chiffres se relisent/)).toBeNull();
    expect((screen.getByLabelText("Activité de Bellerive Gestion") as HTMLInputElement).value).toBe("Conseil");
    expect(screen.getByLabelText("Valorisation de Bellerive Gestion")).toBeTruthy();
    expect(screen.getByLabelText("Chiffre d'affaires de Bellerive Gestion")).toBeTruthy();
  });

  it("une saisie part à la source après la pause, champ de société seulement", async () => {
    afficher(BELLERIVE);
    const activite = screen.getByLabelText("Activité de Bellerive Gestion");
    fireEvent.change(activite, { target: { value: "Holdin" } });
    fireEvent.change(activite, { target: { value: "Holding" } });
    fireEvent.click(screen.getByRole("button", { name: /Détails/ }));
    fireEvent.change(screen.getByLabelText("Mandat exercé (facultatif)"), { target: { value: "Gérant" } });
    expect(api.ecrireAuditSociete).not.toHaveBeenCalled();

    await act(async () => { vi.advanceTimersByTime(1000); });

    // Une écriture pour la frappe entière, et le mandat reste sur la fiche.
    expect(api.ecrireAuditSociete).toHaveBeenCalledTimes(1);
    expect(api.ecrireAuditSociete).toHaveBeenCalledWith("morale-1", { activite: "Holding" }, { keepalive: false });
  });

  it("une écriture à la source périme aussi la fiche que montre l'écran du foyer", async () => {
    // Le dirigeant (d1) n'est pas le porteur du bilan montré (p2).
    const client = new QueryClient();
    client.setQueryData(["fiche-patrimoniale", "p2"], { donnees: {} });
    render(<QueryClientProvider client={client}><Fiche societe={BELLERIVE} /></QueryClientProvider>);
    fireEvent.change(screen.getByLabelText("Activité de Bellerive Gestion"), { target: { value: "Holding" } });
    await act(async () => { vi.advanceTimersByTime(1000); });
    expect(client.getQueryState(["fiche-patrimoniale", "p2"])?.isInvalidated).toBe(true);
  });

  it("une société saisie sur la fiche n'écrit rien ailleurs", async () => {
    afficher({ ...BELLERIVE, societeFicheId: undefined } as SocietePro);
    fireEvent.change(screen.getByLabelText("Activité de Bellerive Gestion"), { target: { value: "Holding" } });
    await act(async () => { vi.advanceTimersByTime(1000); });
    expect(api.ecrireAuditSociete).not.toHaveBeenCalled();
  });

  it("une case d'exercice part seule, par son rang", async () => {
    afficher(BELLERIVE);
    fireEvent.change(screen.getByLabelText("Chiffre d'affaires de Bellerive Gestion"), { target: { value: "200000" } });
    await act(async () => { vi.advanceTimersByTime(1000); });
    const [, champs] = vi.mocked(api.ecrireAuditSociete).mock.calls[0];
    expect(Object.keys(champs)).toEqual(["exercices"]);
    const cases = Object.values(champs.exercices as Record<string, Record<string, string>>);
    expect(cases).toHaveLength(1);
    expect(Object.keys(cases[0])).toEqual(["chiffreAffaires"]);
  });

  it("un échec garde la saisie en attente et le dit, sans boucler", async () => {
    vi.mocked(api.ecrireAuditSociete)
      .mockRejectedValueOnce(new Error("refus"))
      .mockResolvedValue({ dirigeant_id: "d1", champs: {} });
    afficher(BELLERIVE);
    fireEvent.change(screen.getByLabelText("Activité de Bellerive Gestion"), { target: { value: "Holding" } });
    await act(async () => { vi.advanceTimersByTime(1000); });
    expect(screen.getByRole("alert")).toBeTruthy();
    await act(async () => { vi.advanceTimersByTime(5000); });
    expect(api.ecrireAuditSociete).toHaveBeenCalledTimes(1);

    // La saisie suivante renvoie aussi ce qui avait échoué.
    // La forme se choisit au menu (Radix ouvre au clavier).
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Forme juridique de Bellerive Gestion" }), { key: "Enter" });
    fireEvent.click(screen.getByRole("option", { name: "SARL" }));
    await act(async () => { vi.advanceTimersByTime(1000); });
    expect(vi.mocked(api.ecrireAuditSociete).mock.calls[1][1]).toEqual({ activite: "Holding", forme: "SARL" });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("ce qui attend part quand on quitte la fiche", async () => {
    const { unmount } = afficher(BELLERIVE);
    fireEvent.change(screen.getByLabelText("Activité de Bellerive Gestion"), { target: { value: "Holding" } });
    unmount();
    expect(api.ecrireAuditSociete).toHaveBeenCalledWith("morale-1", { activite: "Holding" }, { keepalive: false });
  });

  it("sans droit d'écriture, rien ne part", async () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <AuditSociete societe={BELLERIVE} onChange={() => {}} toujoursOuvert />
      </QueryClientProvider>,
    );
    await act(async () => { vi.advanceTimersByTime(1000); });
    expect(api.ecrireAuditSociete).not.toHaveBeenCalled();
  });
});
