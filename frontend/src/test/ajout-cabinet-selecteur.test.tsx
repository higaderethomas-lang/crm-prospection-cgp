/**
 * Sélecteur de cabinet aux modales d'ajout et d'import : sans lui, un
 * compte multi-cabinets prenait un 409 cabinet_ambigu sans aucun moyen de
 * choisir. Le sélecteur n'apparaît que quand le périmètre compte plusieurs
 * cabinets ; à défaut de choix, le serveur déduit du conseiller désigné.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AddProspectModal } from "@/components/crm/AddProspectModal";
import { AjouterLeadModal } from "@/components/crm/AjouterLeadModal";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";
import * as api from "@/lib/api";
import type { ReferentielCabinet } from "@/lib/api-types";

/* Entités du roster fictif : jamais de nom
   réel dans une fixture. */
const CABINETS: ReferentielCabinet[] = [
  { id: "cab-a", nom: "Cabinet Exemple", reseau_id: "r1" },
  { id: "cab-b", nom: "Bellerive Gestion", reseau_id: "r1" },
];

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

/* Les Label des modales ne portent pas de htmlFor : on passe par le bloc
   qui porte le libellé. */
function champ(libelle: string): HTMLElement {
  return within(screen.getByText(libelle).closest("div")!).getByRole("textbox");
}

function comboboxDe(libelle: string): HTMLElement {
  return within(screen.getByText(libelle).closest("div")!).getByRole("combobox");
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "verifierDoublons").mockResolvedValue({ doublons: [] });
  vi.spyOn(api, "referentielConseillers").mockResolvedValue({ elements: [] });
  // Le conseiller connecté se présélectionne depuis /moi :
  // Doublé pour la garde fetch, sans effet ici (référentiel vide).
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u-moi", email: "hector@exemple.fr", nom: "MASSON", prenom: "Hector",
    role_global: null,
  } as never);
});

describe("AddProspectModal, cabinet de rattachement", () => {
  it("plusieurs cabinets visibles : le sélecteur apparaît et son choix part au serveur", async () => {
    const creer = vi.spyOn(api, "creerProspect").mockResolvedValue({ id: "p1" } as never);

    renderAvecQuery(<AddProspectModal open onClose={() => {}} cabinets={CABINETS} />);
    expect(await screen.findByText("Cabinet de rattachement")).toBeInTheDocument();

    fireEvent.change(champ("Prénom *"), { target: { value: "Luc" } });
    fireEvent.change(champ("Nom *"), { target: { value: "Roy" } });
    fireEvent.keyDown(comboboxDe("Cabinet de rattachement"), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Bellerive Gestion" }));
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));

    await waitFor(() =>
      expect(creer).toHaveBeenCalledWith(
        expect.objectContaining({ cabinet_id: "cab-b" }),
      ),
    );
  });

  it("sans y toucher, le premier cabinet part : le défaut n'est plus un cul-de-sac", async () => {
    /** Le défaut était « Automatique
     *  (selon le conseiller) », qui n'envoyait aucun `cabinet_id` : sur un
     *  conseiller rattaché à plusieurs cabinets - et sur un formulaire sans
     *  conseiller désigné - le serveur rendait 409 `cabinet_ambigu` APRÈS la
     *  saisie complète, sans que rien ne l'ait annoncé. Un défaut qui échoue
     *  n'est pas un défaut. Le cabinet retenu est écrit dans le champ, en
     *  toutes lettres : il se change d'un clic. */
    const creer = vi.spyOn(api, "creerProspect").mockResolvedValue({ id: "p1" } as never);

    renderAvecQuery(<AddProspectModal open onClose={() => {}} cabinets={CABINETS} />);
    expect(await screen.findByText("Cabinet de rattachement")).toBeInTheDocument();
    expect(screen.queryByText("Automatique (selon le conseiller)")).toBeNull();

    fireEvent.change(champ("Prénom *"), { target: { value: "Luc" } });
    fireEvent.change(champ("Nom *"), { target: { value: "Roy" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));

    await waitFor(() =>
      expect(creer).toHaveBeenCalledWith(
        expect.objectContaining({ cabinet_id: "cab-a" }),
      ),
    );
  });

  it("un seul cabinet visible : pas de sélecteur, rien d'envoyé", async () => {
    const creer = vi.spyOn(api, "creerProspect").mockResolvedValue({ id: "p1" } as never);

    renderAvecQuery(
      <AddProspectModal open onClose={() => {}} cabinets={[CABINETS[0]]} />,
    );
    fireEvent.change(champ("Prénom *"), { target: { value: "Luc" } });
    fireEvent.change(champ("Nom *"), { target: { value: "Roy" } });
    expect(screen.queryByText("Cabinet de rattachement")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));

    await waitFor(() => expect(creer).toHaveBeenCalled());
    expect(creer.mock.calls[0][0]).not.toHaveProperty("cabinet_id", expect.anything());
  });
});

describe("AjouterLeadModal, cabinet de rattachement", () => {
  it("plusieurs cabinets : le choix part dans le corps de création", async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined);

    renderAvecQuery(
      <AjouterLeadModal
        open
        onClose={() => {}}
        onCreate={onCreate}
        conseillers={[]}
        cabinets={CABINETS}
      />,
    );
    fireEvent.change(champ("Nom *"), { target: { value: "Roy" } });
    // Un moyen de contact est exigé.
    fireEvent.change(champ("Téléphone"), { target: { value: "06 11 22 33 44" } });
    fireEvent.keyDown(comboboxDe("Cabinet de rattachement"), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Cabinet Exemple" }));
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));

    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(
        expect.objectContaining({ cabinet_id: "cab-a" }),
      ),
    );
  });

  it("sans y toucher, le premier cabinet part", async () => {
    /** Même cul-de-sac que sur le prospect :
     *  « Automatique » n'envoyait rien et prenait 409 cabinet_ambigu. */
    const onCreate = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <AjouterLeadModal
        open
        onClose={() => {}}
        onCreate={onCreate}
        conseillers={[]}
        cabinets={CABINETS}
      />,
    );
    expect(screen.queryByText("Automatique (selon le conseiller)")).toBeNull();
    fireEvent.change(champ("Nom *"), { target: { value: "Roy" } });
    // Un moyen de contact est exigé.
    fireEvent.change(champ("Téléphone"), { target: { value: "06 11 22 33 44" } });
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(
        expect.objectContaining({ cabinet_id: "cab-a" }),
      ),
    );
  });

  it("un seul cabinet : pas de sélecteur", () => {
    renderAvecQuery(
      <AjouterLeadModal
        open
        onClose={() => {}}
        onCreate={vi.fn()}
        conseillers={[]}
        cabinets={[CABINETS[0]]}
      />,
    );
    expect(screen.queryByText("Cabinet de rattachement")).not.toBeInTheDocument();
  });
});

describe("ImportLeadsModal, cabinet de rattachement", () => {
  it("plusieurs cabinets : le choix du lot part à l'import", async () => {
    const onImport = vi.fn().mockResolvedValue({ import_lot_id: "l1", nb_importes: 1 });

    renderAvecQuery(
      <ImportLeadsModal
        open
        onClose={() => {}}
        onImport={onImport}
        conseillers={[{ id: "c1", nom: "Martin", prenom: "Tristan", cabinet_ids: [] }]}
        cabinets={CABINETS}
      />,
    );
    // Conseiller obligatoire, choisi avant le cabinet.
    // Un seul conseiller offert : il est pris.
    fireEvent.keyDown(comboboxDe("Cabinet de rattachement"), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Bellerive Gestion" }));
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Nom;Prénom;Téléphone;Email\nRoy;Luc;06 10 20 30 40;l.roy@exemple.fr" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
    const importer = await screen.findByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(importer).toBeEnabled());
    fireEvent.click(importer);

    await waitFor(() =>
      expect(onImport).toHaveBeenCalledWith(
        "autre",
        expect.any(Array),
        "c1",
        "cab-b",
      ),
    );
  });

  it("sans y toucher, le lot part au premier cabinet", async () => {
    const onImport = vi.fn().mockResolvedValue({ import_lot_id: "l1", nb_importes: 1 });

    renderAvecQuery(
      <ImportLeadsModal
        open
        onClose={() => {}}
        onImport={onImport}
        conseillers={[{ id: "c1", nom: "Martin", prenom: "Tristan", cabinet_ids: [] }]}
        cabinets={CABINETS}
      />,
    );
    expect(screen.queryByText("Automatique (selon le conseiller)")).toBeNull();
    // Un seul conseiller offert : il est pris.
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Nom;Prénom;Téléphone;Email\nRoy;Luc;06 10 20 30 40;l.roy@exemple.fr" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
    const importer = await screen.findByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(importer).toBeEnabled());
    fireEvent.click(importer);

    await waitFor(() =>
      expect(onImport).toHaveBeenCalledWith(
        "autre", expect.any(Array), "c1", "cab-a",
      ),
    );
  });

  it("sans y toucher, le lot part au premier cabinet DU conseiller", async () => {
    /** Le conseiller pris d'office n'est que du second cabinet : le premier
     *  de la liste rendait 409 `conseiller_hors_cabinet` à l'import. */
    const onImport = vi.fn().mockResolvedValue({ import_lot_id: "l1", nb_importes: 1 });
    renderAvecQuery(
      <ImportLeadsModal
        open
        onClose={() => {}}
        onImport={onImport}
        conseillers={[{ id: "c1", nom: "Martin", prenom: "Tristan", cabinet_ids: ["cab-b"] }]}
        cabinets={CABINETS}
      />,
    );
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Nom;Prénom;Téléphone;Email\nRoy;Luc;06 10 20 30 40;l.roy@exemple.fr" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
    const importer = await screen.findByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(importer).toBeEnabled());
    fireEvent.click(importer);
    await waitFor(() =>
      expect(onImport).toHaveBeenCalledWith(
        "autre", expect.any(Array), "c1", "cab-b",
      ),
    );
  });
});
