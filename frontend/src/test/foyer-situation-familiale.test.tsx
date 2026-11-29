/**
 * Le foyer dans la carte « Situation familiale ».
 *
 * Associer une personne déjà dans la base pour former un foyer, ou créer le
 * conjoint quand il n'y est pas ; ne pas en avoir est un état permis.
 *
 * Ce que ces tests tiennent : on ne peut pas s'associer à soi-même ni à
 * quelqu'un déjà au foyer, les deux chemins (contact existant, nouveau
 * contact) appellent bien le serveur, l'écran dit à QUI on est associé et
 * y mène par un lien qui existe.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { FoyerSituationFamiliale, type ConjointSaisi } from "@/components/crm/FoyerSituationFamiliale";
import * as apiBase from "@/lib/api-base-client";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api-core";
import { confirmerSuppression } from "./aide-confirmation";

const MOI = "p1";

/** Le conjoint tel que la cellule de l'union le saisit. */
const UNION: ConjointSaisi = {
  civilite: "", nom: "MERCIER", prenom: "Julien", dateNaissance: "", email: "", telephone: "",
};

function rendre(conjoint: ConjointSaisi | null = null) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <FoyerSituationFamiliale personneId={MOI} conjoint={conjoint} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

async function ouvrirRecherche(terme: string) {
  fireEvent.click(await screen.findByRole("button", { name: /Rattacher un contact/ }));
  fireEvent.change(
    screen.getByLabelText("Rechercher une personne à associer"),
    { target: { value: terme } },
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({ foyer_id: null, membres: [] });
});

describe("FoyerSituationFamiliale", () => {
  it("nomme les membres du foyer, avec leur statut", async () => {
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "prospect" }],
    });
    rendre();
    expect(await screen.findByText("Julien MERCIER")).toBeInTheDocument();
    // Le conjoint d'un client peut n'être que prospect : le taire ferait
    // croire à une erreur de rattachement.
    expect(screen.getByText("Prospect")).toBeInTheDocument();
  });

  it("mène à la fiche du membre par une route qui existe", async () => {
    /** Le lien ne pointe pas vers `/prospects/{id}`, route absente
     *  d'App.tsx, donc page « introuvable ». */
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "prospect" }],
    });
    rendre();
    const lien = await screen.findByRole("link", { name: "Julien MERCIER" });
    expect(lien).toHaveAttribute("href", "/prospect/p2/fiche");
  });

  it("associe la personne choisie", async () => {
    const rattacher = vi
      .spyOn(apiBase, "rattacherFoyer")
      .mockResolvedValue({ foyer_id: "f1" });
    vi.spyOn(api, "rechercherCrm").mockResolvedValue({
      elements: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" }],
    });
    rendre();
    await ouvrirRecherche("mercier");
    fireEvent.click(await screen.findByText("Julien MERCIER"));
    await waitFor(() => expect(rattacher).toHaveBeenCalledWith(MOI, "p2"));
  });

  it("ne se propose jamais elle-même", async () => {
    /** Le serveur refuserait en 422 : autant ne pas l'offrir. */
    vi.spyOn(api, "rechercherCrm").mockResolvedValue({
      elements: [
        { id: MOI, prenom: "Camille", nom: "ROUX", statut: "client" },
        { id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" },
      ],
    });
    rendre();
    await ouvrirRecherche("mercier");
    expect(await screen.findByText("Julien MERCIER")).toBeInTheDocument();
    expect(screen.queryByText("Camille ROUX")).toBeNull();
  });

  it("ne propose pas quelqu'un déjà au foyer", async () => {
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" }],
    });
    vi.spyOn(api, "rechercherCrm").mockResolvedValue({
      elements: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" }],
    });
    rendre();
    await screen.findByText("Julien MERCIER");
    // Les deux boutons ne sont proposés que sans membre : ici, rien à
    // ouvrir, donc rien à proposer en double.
    expect(screen.queryByRole("button", { name: /Rattacher un contact/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Créer la fiche du conjoint/ })).toBeNull();
  });

  it("pendant le chargement, la place des deux boutons est réservée (la page ne saute pas)", () => {
    vi.spyOn(apiBase, "etatFoyer").mockReturnValue(new Promise(() => {}));
    rendre(UNION);
    const reserve = screen.getByRole("status");
    expect(reserve).toHaveTextContent("Chargement du foyer");
    // Une case de la hauteur des boutons (h-7) par bouton à venir.
    expect(reserve.querySelectorAll(".h-7")).toHaveLength(2);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("sans union en cours, une seule place réservée pendant le chargement", () => {
    vi.spyOn(apiBase, "etatFoyer").mockReturnValue(new Promise(() => {}));
    rendre();
    expect(screen.getByRole("status").querySelectorAll(".h-7")).toHaveLength(1);
  });

  it("ne cherche pas sur une seule lettre", async () => {
    const chercher = vi.spyOn(api, "rechercherCrm");
    rendre();
    await ouvrirRecherche("a");
    expect(chercher).not.toHaveBeenCalled();
  });

  it("la corbeille d'une ligne retire LA PERSONNE DE CETTE LIGNE", async () => {
    /** Elle ne détache pas la personne dont on lit la fiche, ce qui
     *  laisserait un foyer d'une seule personne. Retirer le dernier autre membre
     *  dissout le foyer : à une personne, ce n'en est plus un. */
    const detacher = vi.spyOn(apiBase, "detacherFoyer").mockResolvedValue(undefined);
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" }],
    });
    rendre();
    fireEvent.click(
      await screen.findByRole("button", { name: "Retirer Julien MERCIER du foyer" }),
    );
    confirmerSuppression("Retirer");
    await waitFor(() => expect(detacher.mock.calls).toEqual([["p2"], [MOI]]));
  });

  it("ne commente plus ses propres boutons", async () => {
    /** Pas de phrase « Associez un contact existant ou créez-en un [...]
     *  chacune garde sa fiche » : elle décrirait les deux boutons posés
     *  juste au-dessus d'elle. Ce que le
     *  foyer fait vraiment se lit dans la Base client, où deux personnes
     *  n'occupent qu'une ligne. */
    rendre();
    await screen.findByRole("button", { name: /Rattacher un contact/ });
    expect(screen.queryByText(/Chacune garde sa fiche/)).toBeNull();
    expect(screen.queryByText(/Associez un contact existant/)).toBeNull();
  });

  it("crée la fiche du conjoint depuis la saisie de l'union", async () => {
    /** Un nouveau contact, ou un contact déjà existant. Le nouveau contact
     *  naît de ce que l'union a saisi, date de naissance
     *  comprise ; vides = absents. */
    const creer = vi
      .spyOn(apiBase, "creerConjointFoyer")
      .mockResolvedValue({ personne_id: "p2", foyer_id: "f1" });
    rendre({ ...UNION, civilite: "Mme", dateNaissance: "12/05/1986" });
    fireEvent.click(await screen.findByRole("button", { name: "Créer la fiche du conjoint" }));
    await waitFor(() =>
      expect(creer).toHaveBeenCalledWith(MOI, {
        civilite: "Mme",
        nom: "MERCIER",
        prenom: "Julien",
        email: null,
        telephone: null,
        date_naissance: "12/05/1986",
      }),
    );
  });

  it("emporte l'e-mail et le téléphone saisis pour le conjoint", async () => {
    /** Un conjoint né sans adresse ne recevrait ni mail de rendez-vous, ni
     *  lien de dépôt, ni document à signer. */
    const creer = vi
      .spyOn(apiBase, "creerConjointFoyer")
      .mockResolvedValue({ personne_id: "p2", foyer_id: "f1" });
    rendre({ ...UNION, email: "  julien.mercier@exemple.fr  ", telephone: "06 11 22 33 44" });
    fireEvent.click(await screen.findByRole("button", { name: "Créer la fiche du conjoint" }));
    await waitFor(() =>
      expect(creer).toHaveBeenCalledWith(
        MOI,
        expect.objectContaining({ email: "julien.mercier@exemple.fr", telephone: "06 11 22 33 44" }),
      ),
    );
  });

  it("un double clic ne crée qu'un conjoint", async () => {
    /** Deux clics rapprochés partaient tous
     *  les deux, `isPending` n'arrivant qu'au rendu suivant. */
    let resoudre: (v: { personne_id: string; foyer_id: string }) => void = () => {};
    const creer = vi
      .spyOn(apiBase, "creerConjointFoyer")
      .mockImplementation(() => new Promise((r) => { resoudre = r; }));
    rendre({ ...UNION, nom: "WOOD", prenom: "Carole" });
    const bouton = await screen.findByRole("button", { name: "Créer la fiche du conjoint" });
    fireEvent.click(bouton);
    fireEvent.click(bouton);
    await waitFor(() => expect(creer).toHaveBeenCalledTimes(1));
    resoudre({ personne_id: "p2", foyer_id: "f1" });
    await waitFor(() => expect(creer).toHaveBeenCalledTimes(1));
  });

  it("un refus du serveur s'écrit à l'endroit du geste", async () => {
    vi.spyOn(apiBase, "creerConjointFoyer").mockRejectedValue(
      new ApiError(409, "foyer_complet", "Ce foyer a déjà ses deux membres."),
    );
    rendre({ ...UNION, nom: "WOOD", prenom: "Carole" });
    fireEvent.click(await screen.findByRole("button", { name: "Créer la fiche du conjoint" }));
    expect(await screen.findByText(/Ce foyer a déjà ses deux membres/)).toBeInTheDocument();
  });

  it("refuse de créer un conjoint sans nom", async () => {
    const creer = vi.spyOn(apiBase, "creerConjointFoyer");
    rendre({ ...UNION, nom: "  " });
    const bouton = await screen.findByRole("button", { name: "Créer la fiche du conjoint" });
    expect(bouton).toBeDisabled();
    fireEvent.click(bouton);
    expect(creer).not.toHaveBeenCalled();
  });

  it("sans union en cours, seul le rattachement se propose, et plus de « Conjoint non enregistré »", async () => {
    /** Le bloc « Foyer, Conjoint non enregistré » doublait la cellule
     *  de l'union ; plus de second formulaire « Créer un contact ». */
    rendre();
    await screen.findByRole("button", { name: "Rattacher un contact existant" });
    expect(screen.queryByRole("button", { name: /Créer/ })).toBeNull();
    expect(screen.queryByText(/Conjoint non enregistré/)).toBeNull();
    expect(screen.queryByText("Foyer")).toBeNull();
  });
});
