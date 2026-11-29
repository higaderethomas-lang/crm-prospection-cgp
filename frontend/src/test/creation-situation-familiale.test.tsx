/**
 * La situation familiale se
 * renseigne dès la création du prospect ou du client. En cas d'union, le
 * CGP saisit la date de l'union et rattache le conjoint : sa fiche naît
 * alors (route de création du foyer), et son onglet avec elle.
 *
 * Roster fictif fermé : Pascal Fournier, sa conjointe Gisèle Weber.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

const creerProspectMock = vi.fn();
const lireFicheMock = vi.fn();
const enregistrerFicheMock = vi.fn();
const creerConjointMock = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    referentielConseillers: async () => ({ elements: [] }),
    moi: async () => ({
      id: "u-moi", email: "pascal@exemple.fr", nom: "FOURNIER", prenom: "Pascal",
      role_global: null,
    }),
    creerProspect: (corps: unknown) => creerProspectMock(corps),
    verifierDoublons: async () => ({ doublons: [] }),
    lireFichePatrimoniale: (id: string) => lireFicheMock(id),
    enregistrerFichePatrimoniale: (...args: unknown[]) => enregistrerFicheMock(...args),
  };
});
vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  creerConjointFoyer: (...args: unknown[]) => creerConjointMock(...args),
}));

import { AddProspectModal } from "@/components/crm/AddProspectModal";

const onClose = vi.fn();
const onCree = vi.fn();

function renderModale() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AddProspectModal open onClose={onClose} onCree={onCree} cabinets={[]} />
    </QueryClientProvider>,
  );
}

function saisirPhilip() {
  fireEvent.change(screen.getByLabelText("Prénom *"), { target: { value: "Pascal" } });
  fireEvent.change(screen.getByLabelText("Nom *"), { target: { value: "Fournier" } });
}

async function choisirSituation(situation: string) {
  fireEvent.keyDown(screen.getByRole("combobox", { name: "Situation matrimoniale" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: situation }));
}

beforeEach(() => {
  vi.clearAllMocks();
  creerProspectMock.mockResolvedValue({ id: "p1" });
  lireFicheMock.mockResolvedValue({ donnees: {}, updated_at: null, bilan_personne_id: null });
  enregistrerFicheMock.mockResolvedValue({ donnees: {}, updated_at: "2026-11-25T10:00:00Z", bilan_personne_id: "p1" });
  creerConjointMock.mockResolvedValue({ personne_id: "p2", foyer_id: "f1" });
});

describe("la situation familiale dès la création", () => {
  it("le champ est vide au départ ; l'union ouvre sa date et le conjoint", async () => {
    renderModale();
    const champ = screen.getByRole("combobox", { name: "Situation matrimoniale" });
    expect(champ.textContent).toBe("");
    expect(screen.queryByLabelText("Date du mariage")).toBeNull();
    expect(screen.queryByLabelText("Nom du conjoint")).toBeNull();

    await choisirSituation("Marié(e)");
    expect(screen.getByLabelText("Date du mariage")).toBeInTheDocument();
    expect(screen.getByLabelText("Prénom du conjoint")).toBeInTheDocument();
    expect(screen.getByLabelText("Nom du conjoint")).toBeInTheDocument();

    await choisirSituation("Célibataire");
    expect(screen.queryByLabelText("Date du mariage")).toBeNull();
    expect(screen.queryByLabelText("Nom du conjoint")).toBeNull();
  });

  it("marié : la situation et la date s'écrivent sur sa fiche, le conjoint est créé et rattaché", async () => {
    renderModale();
    saisirPhilip();
    await choisirSituation("Marié(e)");
    fireEvent.change(screen.getByLabelText("Date du mariage"), { target: { value: "14/06/2008" } });
    fireEvent.change(screen.getByLabelText("Prénom du conjoint"), { target: { value: "gisèle" } });
    fireEvent.change(screen.getByLabelText("Nom du conjoint"), { target: { value: "weber" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    });

    await waitFor(() => expect(creerConjointMock).toHaveBeenCalled());
    expect(creerProspectMock).toHaveBeenCalledTimes(1);
    expect(lireFicheMock).toHaveBeenCalledWith("p1");
    const [id, donnees, options] = enregistrerFicheMock.mock.calls[0];
    expect(id).toBe("p1");
    expect(donnees).toEqual({ situationMatrimoniale: "Marié(e)", dateUnion: "14/06/2008" });
    expect(options).toMatchObject({ version: { updated_at: null, bilan_personne_id: null }, miroirsIdentite: false });
    // La fiche du porteur est écrite AVANT que le foyer ne se forme.
    expect(enregistrerFicheMock.mock.invocationCallOrder[0]).toBeLessThan(creerConjointMock.mock.invocationCallOrder[0]);
    expect(creerConjointMock).toHaveBeenCalledWith("p1", expect.objectContaining({ nom: "WEBER", prenom: "Gisèle" }));
    expect(onCree).toHaveBeenCalledWith("p1");
  });

  it("marié sans nom de conjoint : rien à créer, la situation s'écrit quand même", async () => {
    renderModale();
    saisirPhilip();
    await choisirSituation("Pacsé(e)");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    });
    await waitFor(() => expect(onCree).toHaveBeenCalledWith("p1"));
    expect(enregistrerFicheMock.mock.calls[0][1]).toEqual({ situationMatrimoniale: "Pacsé(e)" });
    expect(creerConjointMock).not.toHaveBeenCalled();
  });

  it("sans situation choisie : la fiche n'est pas écrite", async () => {
    renderModale();
    saisirPhilip();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    });
    await waitFor(() => expect(onCree).toHaveBeenCalledWith("p1"));
    expect(lireFicheMock).not.toHaveBeenCalled();
    expect(enregistrerFicheMock).not.toHaveBeenCalled();
    expect(creerConjointMock).not.toHaveBeenCalled();
  });

  it("une suite en échec : la fenêtre le dit, « Réessayer » ne recrée pas le prospect", async () => {
    creerConjointMock.mockRejectedValueOnce(new Error("panne"));
    renderModale();
    saisirPhilip();
    await choisirSituation("Marié(e)");
    fireEvent.change(screen.getByLabelText("Nom du conjoint"), { target: { value: "Weber" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    });
    expect(await screen.findByText(/Le prospect est créé/)).toBeInTheDocument();
    expect(onCree).not.toHaveBeenCalled();
    // La saisie est figée : le réessai rejoue ce qui a été saisi.
    expect(screen.getByLabelText("Nom du conjoint")).toBeDisabled();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    });
    await waitFor(() => expect(onCree).toHaveBeenCalledWith("p1"));
    expect(creerProspectMock).toHaveBeenCalledTimes(1);
    // La fiche déjà écrite ne se réécrit pas ; seul le conjoint repart.
    expect(enregistrerFicheMock).toHaveBeenCalledTimes(1);
    expect(creerConjointMock).toHaveBeenCalledTimes(2);
  });

  it("un prénom de conjoint sans nom : la fenêtre le dit, rien n'est créé", async () => {
    renderModale();
    saisirPhilip();
    await choisirSituation("Marié(e)");
    fireEvent.change(screen.getByLabelText("Prénom du conjoint"), { target: { value: "Gisèle" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    });
    expect(await screen.findByText("Nom du conjoint requis pour créer sa fiche.")).toBeInTheDocument();
    expect(creerProspectMock).not.toHaveBeenCalled();
  });
});
