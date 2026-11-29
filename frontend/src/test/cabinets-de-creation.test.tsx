/**
 * Le menu de cabinets des créations ne propose que ce que la garde accepte.
 *
 * Le cas : Bruno AUBERT, responsable conformité du cabinet A et titulaire
 * du cabinet B, ne doit pas se voir proposer A en premier dans les trois
 * modales (il prendrait 403 en validant). `/referentiel/cabinets` sert
 * `ecriture` cabinet par cabinet ; un seul cabinet possible est
 * présélectionné.
 *
 * Roster fictif : Bruno AUBERT, Claude IMBERT.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AddProspectModal } from "@/components/crm/AddProspectModal";
import { AjouterLeadModal } from "@/components/crm/AjouterLeadModal";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";
import * as api from "@/lib/api";
import type { ReferentielCabinet, ReferentielConseiller } from "@/lib/api-types";

const CONTROLE_ICI: ReferentielCabinet[] = [
  { id: "cab-a", nom: "Cabinet Exemple", reseau_id: "r1", ecriture: null },
  { id: "cab-b", nom: "Bellerive Gestion", reseau_id: "r1", ecriture: "cabinet" },
];
const CONSEILLER_ICI: ReferentielCabinet[] = [
  { id: "cab-a", nom: "Cabinet Exemple", reseau_id: "r1", ecriture: "portefeuille" },
  { id: "cab-b", nom: "Bellerive Gestion", reseau_id: "r1", ecriture: "cabinet" },
];
const MOI: ReferentielConseiller = { id: "u-aubert", nom: "AUBERT", prenom: "Bruno", cabinet_ids: ["cab-a", "cab-b"] };
const CONFRERE: ReferentielConseiller = { id: "u-imbert", nom: "IMBERT", prenom: "Claude", cabinet_ids: ["cab-a", "cab-b"] };

function rendre(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function champ(libelle: string): HTMLElement {
  return within(screen.getByText(libelle).closest("div")!).getByRole("textbox");
}

function comboboxDe(libelle: string): HTMLElement {
  return within(screen.getByText(libelle).closest("div")!).getByRole("combobox");
}

async function optionsDe(libelle: string): Promise<string[]> {
  fireEvent.keyDown(comboboxDe(libelle), { key: "ArrowDown" });
  const options = await screen.findAllByRole("option");
  const noms = options.map((o) => o.textContent ?? "");
  fireEvent.keyDown(options[0], { key: "Escape" });
  return noms;
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "verifierDoublons").mockResolvedValue({ doublons: [] });
  vi.spyOn(api, "referentielConseillers").mockResolvedValue({ elements: [MOI, CONFRERE] });
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u-aubert", email: "bruno@exemple.fr", nom: "AUBERT", prenom: "Bruno", role_global: null,
  } as never);
});

describe("ajout de lead", () => {
  it("le cabinet qu'on contrôle sans y écrire n'est pas proposé, l'autre est présélectionné", async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined);
    rendre(
      <AjouterLeadModal open onClose={() => {}} onCreate={onCreate} conseillers={[MOI, CONFRERE]} cabinets={CONTROLE_ICI} />,
    );
    expect(await optionsDe("Cabinet de rattachement")).toEqual(["Bellerive Gestion"]);
    fireEvent.change(champ("Nom *"), { target: { value: "GARNIER" } });
    fireEvent.change(champ("Téléphone"), { target: { value: "06 11 22 33 44" } });
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ cabinet_id: "cab-b" })),
    );
  });
});

describe("ajout de prospect", () => {
  it("pour un confrère, le cabinet où l'on n'écrit que son portefeuille sort du menu", async () => {
    const creer = vi.spyOn(api, "creerProspect").mockResolvedValue({ id: "p1" } as never);
    rendre(<AddProspectModal open onClose={() => {}} cabinets={CONSEILLER_ICI} />);
    // Pour soi : les deux cabinets.
    await waitFor(async () =>
      expect(await optionsDe("Cabinet de rattachement")).toEqual(["Cabinet Exemple", "Bellerive Gestion"]),
    );
    fireEvent.keyDown(comboboxDe("Conseiller"), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Claude IMBERT" }));
    expect(await optionsDe("Cabinet de rattachement")).toEqual(["Bellerive Gestion"]);
    fireEvent.change(champ("Prénom *"), { target: { value: "Bastien" } });
    fireEvent.change(champ("Nom *"), { target: { value: "GARNIER" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(creer).toHaveBeenCalledWith(
        expect.objectContaining({ cabinet_id: "cab-b", conseiller_id: "u-imbert" }),
      ),
    );
  });
});

describe("import de leads", () => {
  it("le lot part dans le seul cabinet où l'on peut créer", async () => {
    const onImport = vi.fn().mockResolvedValue({ import_lot_id: "l1", nb_importes: 1 });
    rendre(
      <ImportLeadsModal
        open onClose={() => {}} onImport={onImport} conseillers={[CONFRERE]}
        cabinets={CONTROLE_ICI}
      />,
    );
    expect(await optionsDe("Cabinet de rattachement")).toEqual(["Bellerive Gestion"]);
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Nom;Prénom;Téléphone;Email\nGarnier;Bastien;06 10 20 30 40;b.garnier@exemple.fr" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
    const importer = await screen.findByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(importer).toBeEnabled());
    fireEvent.click(importer);
    await waitFor(() =>
      expect(onImport).toHaveBeenCalledWith("autre", expect.any(Array), "u-imbert", "cab-b"),
    );
  });
});

/* Le conseiller qui cumule la conformité LIT tout son cabinet, il n'y
   CRÉE que pour lui. La liste des conseillers ne suit pas la lecture :
   Claude IMBERT ne lui est pas proposé (le serveur refuserait en 403). */
const PORTEFEUILLE_SEUL: ReferentielCabinet[] = [
  { id: "cab-a", nom: "Cabinet Exemple", reseau_id: "r1", ecriture: "portefeuille" },
];

describe("conseiller cumulant la conformité : il ne crée que pour lui", () => {
  it("ajout de lead : lui-même et « Non assigné », jamais un confrère", async () => {
    rendre(
      <AjouterLeadModal open onClose={() => {}} onCreate={vi.fn()} conseillers={[MOI, CONFRERE]} cabinets={PORTEFEUILLE_SEUL} />,
    );
    await waitFor(async () =>
      expect(await optionsDe("Conseiller")).toEqual(["- Non assigné -", "Bruno AUBERT"]),
    );
  });

  it("ajout de prospect : même menu", async () => {
    rendre(<AddProspectModal open onClose={() => {}} cabinets={PORTEFEUILLE_SEUL} />);
    await waitFor(async () =>
      expect(await optionsDe("Conseiller")).toEqual(["- Non assigné -", "Bruno AUBERT"]),
    );
  });

  it("import : lui seul, présélectionné", async () => {
    rendre(
      <ImportLeadsModal
        open onClose={() => {}} onImport={vi.fn()} conseillers={[MOI, CONFRERE]}
        cabinets={PORTEFEUILLE_SEUL} moiId="u-aubert"
      />,
    );
    expect(await optionsDe("Conseiller (tout le lot)")).toEqual(["Bruno AUBERT"]);
  });
});
