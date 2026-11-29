/**
 * Email et téléphone deviennent éditables dans le
 * drawer, avec le même geste d'enregistrement (bouton unique) que les
 * champs déjà éditables (nom, prénom, titre, entreprise, LinkedIn).
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LeadDetailDrawer } from "@/components/crm/LeadDetailDrawer";
import type { Lead } from "@/lib/api-types";

const modifier = vi.fn();
const listerInteractions = vi.fn();
const referentielConseillers = vi.fn();

/* Le tiroir monte `useMoi` pour décider de l'état du bouton « Enrichir »
   (clé d'enrichissement configurée ou non). Aucun test d'ici ne juge ce bouton :
   l'identité est celle d'un conseiller sans clé, le bouton reste désactivé
   et rien ne sort sur le réseau. */
const MOI = {
  id: "u1", email: "dev@crm.local", nom: "Dev", prenom: "Compte",
  role_global: null,
} as const;

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    modifierLead: (id: string, corps: unknown) => modifier(id, corps),
    listerInteractions: () => listerInteractions(),
    listerAppelsLead: () => Promise.resolve([]),
    referentielConseillers: () => referentielConseillers(),
    moi: () => Promise.resolve(MOI),
  };
});

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Petit", prenom: "Julien",
    date_naissance: null,
    telephone: "06 10 20 30 40", email: "j.petit@exemple.fr",
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

function afficher(l: Lead) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <LeadDetailDrawer lead={l} open={true} onOpenChange={() => {}} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  modifier.mockReset().mockResolvedValue(lead());
  listerInteractions.mockReset().mockResolvedValue({ elements: [] });
  referentielConseillers.mockReset().mockResolvedValue({ elements: [] });
});

/* Téléphone seul sur la fiche : l'email n'est plus
   affiché, mais « Enregistrer » ne l'efface pas pour autant. */
describe("LeadDetailDrawer, téléphone", () => {
  it("pré-remplit le téléphone, sans champ email", () => {
    afficher(lead());
    expect(screen.getByLabelText("Téléphone")).toHaveValue("06 10 20 30 40");
    expect(screen.queryByLabelText("Email")).toBeNull();
  });

  it("enregistre le téléphone modifié et garde l'email en base tel quel", async () => {
    afficher(lead());
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "06 99 88 77 66" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));

    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).toMatchObject({ telephone: "06 99 88 77 66" });
    expect(modifier.mock.calls[0][1]).not.toHaveProperty("email");
  });

  it("efface un champ vide (null, pas chaîne vide)", async () => {
    afficher(lead());
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));

    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).toMatchObject({ telephone: null });
  });
});

describe("LeadDetailDrawer, date de naissance", () => {
  it("pré-remplit et enregistre la date de naissance", async () => {
    afficher(lead({ date_naissance: "1986-05-12" }));
    expect(screen.getByLabelText("Date de naissance")).toHaveValue("12/05/1986");

    fireEvent.change(screen.getByLabelText("Date de naissance"), {
      target: { value: "1990-01-02" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));

    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).toMatchObject({ date_naissance: "1990-01-02" });
  });

  it("efface par null explicite", async () => {
    afficher(lead({ date_naissance: "1986-05-12" }));
    fireEvent.change(screen.getByLabelText("Date de naissance"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));

    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(
      (modifier.mock.calls[0][1] as { date_naissance: string | null }).date_naissance,
    ).toBeNull();
  });
});

describe("LeadDetailDrawer, nom effacé", () => {
  it("le dit en une phrase, sans aller au serveur", async () => {
    afficher(lead());
    fireEvent.change(screen.getByPlaceholderText("Nom"), { target: { value: "  " } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));
    expect(await screen.findByText("Le nom est obligatoire.")).toBeInTheDocument();
    expect(modifier).not.toHaveBeenCalled();
  });
});

/** Le tiroir est une instance persistante : ses champs se recopient du lead
 *  quand on CHANGE de lead, pas quand le même lead est relu (polling
 *  d'enrichissement, invalidation de la liste). Sans quoi la saisie en
 *  cours serait écrasée sous les doigts. */
describe("LeadDetailDrawer, synchronisation des champs", () => {
  function tiroir(client: QueryClient, l: Lead) {
    return (
      <QueryClientProvider client={client}>
        <LeadDetailDrawer lead={l} open={true} onOpenChange={() => {}} />
      </QueryClientProvider>
    );
  }

  it("garde la saisie quand le même lead est relu, la remplace pour un autre", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { rerender } = render(tiroir(client, lead()));
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "06 00 00 00 01" } });

    rerender(tiroir(client, lead({ telephone: "06 00 00 00 02", updated_at: "2026-08-05T10:00:00Z" })));
    expect(screen.getByLabelText("Téléphone")).toHaveValue("06 00 00 00 01");

    rerender(tiroir(client, lead({ id: "l2", telephone: "06 00 00 00 03" })));
    expect(screen.getByLabelText("Téléphone")).toHaveValue("06 00 00 00 03");
  });
});

/* LA GARDE DE FERMETURE : le tiroir reçoit la copie du lead prise au clic de la ligne, jamais
   relue. Comparer le formulaire à cette copie faisait demander « Quitter sans
   enregistrer ? » juste après un enregistrement réussi. */
describe("LeadDetailDrawer, garde de fermeture", () => {
  function afficherAvecFermeture(l: Lead) {
    const onOpenChange = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <LeadDetailDrawer lead={l} open={true} onOpenChange={onOpenChange} />
      </QueryClientProvider>,
    );
    return onOpenChange;
  }

  it("modifier, enregistrer, fermer : aucune confirmation", async () => {
    const onOpenChange = afficherAvecFermeture(lead());
    // Des espaces autour du nom : le serveur reçoit le nom nettoyé, et le
    // Formulaire ne doit pas se croire encore modifié pour autant.
    fireEvent.change(screen.getByPlaceholderText("Nom"), { target: { value: "  Petit-Martin  " } });
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "06 99 88 77 66" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer/ }));

    expect(await screen.findByText("Enregistré.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Enregistrer/ })).toBeDisabled();
    fireEvent.click(screen.getByText("Fermer", { selector: "button" }));

    expect(onOpenChange).toHaveBeenCalledWith(false);
    expect(screen.queryByText("Quitter sans enregistrer ?")).toBeNull();
  });

  it("modifier sans enregistrer, fermer : la confirmation retient le tiroir", async () => {
    const onOpenChange = afficherAvecFermeture(lead());
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "06 99 88 77 66" } });
    fireEvent.click(screen.getByText("Fermer", { selector: "button" }));

    expect(await screen.findByText("Quitter sans enregistrer ?")).toBeInTheDocument();
    expect(onOpenChange).not.toHaveBeenCalled();
  });
});
