/**
 * Un document qui ne se rédige pas dans sa carte (le bilan patrimonial) :
 * pas de flèche pour le déplier, mais, en brouillon, le bouton Générer qui
 * ouvre le champ en entier.
 *
 * La ligne perd son chevron et son badge, et porte le geste qui mène là où
 * le document se fabrique. Les autres documents ne changent pas.
 */
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentReglementaireCard } from "@/components/crm/DocumentReglementaireCard";

const lister = vi.fn();

vi.mock("@/lib/api-reglementaire", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api-reglementaire")>();
  return { ...original, listerDocumentsGeneres: () => lister() };
});

function afficher(props: { ouvrirAilleurs?: () => void } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DocumentReglementaireCard
        personneId="p1"
        type="bilan_patrimonial"
        titre="Bilan patrimonial"
        {...props}
      />
    </QueryClientProvider>,
  );
}

const unDocument = (statut: string) => ({
  id: "d1", type: "bilan_patrimonial", statut, contenu_html: "<p>x</p>",
  genere_le: "2026-08-26T10:00:00Z", affaire_id: null, proposition_id: null,
  evenement_id: null, template_version_id: null, date_limite_signature: null,
});

beforeEach(() => {
  lister.mockReset();
  lister.mockResolvedValue({ elements: [] });
});

describe("Une carte de document qui s'ouvre ailleurs", () => {
  it("porte Générer, et ce bouton mène à l'atelier", async () => {
    const ouvrir = vi.fn();
    afficher({ ouvrirAilleurs: ouvrir });

    fireEvent.click(await screen.findByRole("button", { name: /générer/i }));

    expect(ouvrir).toHaveBeenCalled();
  });

  it("dit Générer tant que le document est encore un brouillon", async () => {
    lister.mockResolvedValue({ elements: [unDocument("brouillon")] });
    afficher({ ouvrirAilleurs: vi.fn() });

    expect(await screen.findByRole("button", { name: /générer/i })).toBeInTheDocument();
    // Le badge de statut ne double pas le bouton : la ligne porte un geste,
    // l'état se lit dans l'atelier.
    expect(screen.queryByText("Brouillon")).toBeNull();
  });

  it("un document prêt porte ses deux gestes, plus de bouton « Validé »", async () => {
    /** Une fois figé, pas de mot « Validé » : on veut le bouton ouvrir dans
     *  un autre onglet et le bouton télécharger directement depuis la
     *  conformité. Le mot doublait le badge d'état posé juste à côté ; les deux gestes,
     *  eux, évitent d'entrer dans l'atelier pour ressortir le PDF. */
    lister.mockResolvedValue({ elements: [unDocument("envoye_signature")] });
    afficher({ ouvrirAilleurs: vi.fn() });

    expect(
      await screen.findByRole("button", {
        name: "Ouvrir Bilan patrimonial dans un nouvel onglet",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Télécharger Bilan patrimonial" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^validé$/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /générer/i })).toBeNull();
  });

  it("la LIGNE entière mène à l'atelier, pas seulement le bouton", async () => {
    /** Un clic sur la ligne DER ou bilan patrimonial redirige directement,
     *  sans devoir cliquer sur le bouton lui-même. */
    const ouvrir = vi.fn();
    lister.mockResolvedValue({ elements: [unDocument("finalise")] });
    afficher({ ouvrirAilleurs: ouvrir });

    fireEvent.click(
      await screen.findByRole("button", { name: "Bilan patrimonial" }),
    );
    expect(ouvrir).toHaveBeenCalledTimes(1);
  });

  it("n'a plus de chevron : il n'y a rien à déplier", async () => {
    afficher({ ouvrirAilleurs: vi.fn() });

    await screen.findByRole("button", { name: /générer/i });
    expect(screen.queryByRole("button", { expanded: false })).toBeNull();
    expect(screen.queryByRole("button", { expanded: true })).toBeNull();
  });

  it("sans la prop, la carte garde son chevron dès que le document existe", async () => {
    /* Le chevron suit l'EXISTENCE du document : une carte vide ne se déplie plus, elle n'aurait montré que
       « Pas encore généré ». Ce test tient donc ce qu'il a toujours voulu
       tenir - la carte ordinaire reste dépliable - sur un document qui a
       quelque chose à montrer. */
    lister.mockResolvedValue({ elements: [unDocument("brouillon")] });
    afficher();

    await waitFor(() => expect(lister).toHaveBeenCalled());
    expect(
      await screen.findByRole("button", { expanded: true }),
    ).toBeInTheDocument();
  });

  it("une carte VIDE ne se déplie pas : son seul geste est Générer", async () => {
    /* L'autre moitié de la même règle. Le corps ne portait qu'une phrase
       qui répétait l'absence ; le geste utile est sur la ligne. */
    afficher();

    await waitFor(() => expect(lister).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: /Générer/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { expanded: true })).not.toBeInTheDocument();
    expect(screen.queryByText(/Pas encore généré/)).not.toBeInTheDocument();
  });
});
