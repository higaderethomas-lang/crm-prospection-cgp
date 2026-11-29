/** La cloche de l'en-tête : pastille, liste, lecture. */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { Cloche } from "@/components/Cloche";

const lister = vi.fn();
const marquer = vi.fn();
const toutMarquer = vi.fn();

vi.mock("@/lib/api-notifications", () => ({
  listerNotifications: () => lister(),
  marquerLue: (id: string) => marquer(id),
  toutMarquerLu: () => toutMarquer(),
}));

function Lieu() {
  const l = useLocation();
  return <div data-testid="lieu">{l.pathname + l.search}</div>;
}

function notif(id: string, lue = false) {
  return {
    id,
    type: "conformite_cabinet",
    titre: `Alerte ${id}`,
    corps: "RC pro à renouveler",
    lien: "/mon-cabinet?onglet=conformite",
    created_at: new Date().toISOString(),
    lue_le: lue ? new Date().toISOString() : null,
  };
}

function afficher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Routes>
          <Route path="*" element={<><Cloche /><Lieu /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  lister.mockReset();
  marquer.mockReset().mockResolvedValue({ non_lues: 0 });
  toutMarquer.mockReset().mockResolvedValue({ non_lues: 0 });
});

describe("cloche", () => {
  it("affiche la pastille avec deux non lues", async () => {
    lister.mockResolvedValue({ elements: [notif("a"), notif("b")], non_lues: 2 });
    afficher();
    expect(await screen.findByTestId("cloche-pastille")).toHaveTextContent("2");
  });

  it("libellé accessible accordé : « 1 non lue », « 2 non lues »", async () => {
    lister.mockResolvedValue({ elements: [notif("a")], non_lues: 1 });
    const { unmount } = afficher();
    expect(await screen.findByRole("button", { name: "Alertes (1 non lue)" })).toBeInTheDocument();
    unmount();
    lister.mockResolvedValue({ elements: [notif("a"), notif("b")], non_lues: 2 });
    afficher();
    expect(await screen.findByRole("button", { name: "Alertes (2 non lues)" })).toBeInTheDocument();
  });

  it("masque la pastille à zéro", async () => {
    lister.mockResolvedValue({ elements: [notif("a", true)], non_lues: 0 });
    afficher();
    await waitFor(() => expect(lister).toHaveBeenCalled());
    expect(screen.queryByTestId("cloche-pastille")).toBeNull();
  });

  it("affiche 9+ à douze non lues", async () => {
    lister.mockResolvedValue({ elements: [notif("a")], non_lues: 12 });
    afficher();
    expect(await screen.findByTestId("cloche-pastille")).toHaveTextContent("9+");
  });

  it("marque lue puis navigue au clic sur une alerte", async () => {
    lister.mockResolvedValue({ elements: [notif("a")], non_lues: 1 });
    afficher();
    fireEvent.click(await screen.findByRole("button", { name: /Alertes/ }));
    fireEvent.click(await screen.findByText("Alerte a"));
    await waitFor(() => expect(marquer).toHaveBeenCalledWith("a"));
    await waitFor(() =>
      expect(screen.getByTestId("lieu")).toHaveTextContent("/mon-cabinet?onglet=conformite"),
    );
  });

  it("marque tout comme lu", async () => {
    lister.mockResolvedValue({ elements: [notif("a"), notif("b")], non_lues: 2 });
    afficher();
    fireEvent.click(await screen.findByRole("button", { name: /Alertes/ }));
    fireEvent.click(await screen.findByText("Tout marquer comme lu"));
    await waitFor(() => expect(toutMarquer).toHaveBeenCalled());
  });
});
