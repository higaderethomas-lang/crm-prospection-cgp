/**
 * Le refus d'un import NOMME la ligne fautive.
 *
 * Le serveur la nomme (ses détails ont pour clé `lignes.7.nom`), et
 * `nomDuChamp` (lib/erreurs.ts) supprime les segments
 * numériques du chemin avant d'en tirer un libellé : « Nom : ... » sortirait
 * à l'écran, sans le numéro. Sur un fichier de 200 contacts, le conseiller
 * saurait QUEL champ est fautif, jamais QUELLE ligne ; et deux lignes
 * fautives sur le même champ rendraient deux fois la même phrase.
 *
 * Le remède est celui que `nomDuChamp` prévoit déjà : le chemin EXACT
 * l'emporte sur le repli, donc un `libelles` passé en troisième argument de
 * `refus` nomme la position. Rien n'est ajouté à la table transverse.
 *
 * Ce test compte parce que l'import est la porte par laquelle un nom sur
 * deux lignes ARRIVE vraiment : un `<input>` refuse le saut de ligne à la
 * frappe comme au collage (sanitisation HTML, mesuré au navigateur),
 * une cellule fusionnée de classeur, elle, le porte.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { ImporterLeadsReponse } from "@/lib/api-types";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";

function rendre(onImport: () => Promise<ImporterLeadsReponse>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ImportLeadsModal
        open
        onClose={vi.fn()}
        onImport={onImport}
        conseillers={[{ id: "c1", nom: "Martin", prenom: "Tristan", cabinet_ids: [] }]}
        cabinets={[]}
      />
    </QueryClientProvider>,
  );
}

/** Trois lignes collées, un conseiller choisi, l'aperçu ouvert : l'état d'où
 *  part le geste. Idiome de `import-conseiller-obligatoire.test.tsx`. */
async function allerAApercu() {
  // Un seul conseiller offert : il est pris (RF-CGP-8).
  fireEvent.change(screen.getByRole("textbox"), {
    target: {
      value: [
        "Nom;Prénom;Téléphone",
        "Klein;Serge;06 11 22 33 44",
        "Masson;Hector;06 22 33 44 55",
        "Noel;Jacky;06 33 44 55 66",
      ].join("\n"),
    },
  });
  fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
}

// L'aperçu vérifie les doublons de l'import.
beforeEach(() => {
  vi.spyOn(api, "verifierDoublons").mockResolvedValue({ doublons: [] });
});

const confirmer = async () => {
  // L'aperçu vérifie les doublons : « Importer » s'ouvre ensuite.
  const importer = screen.getByRole("button", { name: /^Importer$/ });
  await waitFor(() => expect(importer).toBeEnabled());
  fireEvent.click(importer);
};

const refusDe = (details: Record<string, string>) =>
  vi.fn().mockRejectedValue(
    new ApiError(422, "champs_invalides", "Corps de requête invalide.", details),
  );

describe("Import de leads : la ligne fautive se nomme", () => {
  it("un nom sur deux lignes dit LAQUELLE, pas seulement « Nom »", async () => {
    const refuse = refusDe({
      "lignes.1.nom": "Value error, ne peut pas contenir de saut de ligne",
    });
    rendre(refuse);
    await allerAApercu();

    await confirmer();

    // Numérotation humaine : la deuxième ligne du fichier est « Ligne 2 »,
    // pas l'index 1 que pydantic donne. (Sans capitale d'emphase : la garde
    // du roster lit un mot français en capitales comme un patronyme.)
    const dit = await screen.findByRole("status");
    expect(dit).toHaveTextContent("Ligne 2");
    expect(dit).toHaveTextContent("ne peut pas contenir de saut de ligne");
    expect(refuse).toHaveBeenCalled();
  });

  it("deux lignes fautives sur le même champ ne rendent plus la même phrase", async () => {
    rendre(
      refusDe({
        "lignes.0.nom": "String should have at most 120 characters",
        "lignes.2.nom": "Value error, ne peut pas contenir de saut de ligne",
      }),
    );
    await allerAApercu();

    await confirmer();

    const dit = await screen.findByRole("status");
    expect(dit).toHaveTextContent("Ligne 1");
    expect(dit).toHaveTextContent("Ligne 3");
  });

  it("une ligne refusée sans champ (ni téléphone ni email) se nomme aussi", async () => {
    rendre(
      refusDe({
        "lignes.2":
          "Value error, Un lead sans téléphone ni email ne peut être contacté.",
      }),
    );
    await allerAApercu();

    await confirmer();

    const dit = await screen.findByRole("status");
    expect(dit).toHaveTextContent("Ligne 3");
  });

  it("la modale reste sur l'aperçu : la saisie n'est pas perdue", async () => {
    rendre(
      refusDe({
        "lignes.1.nom": "Value error, ne peut pas contenir de saut de ligne",
      }),
    );
    await allerAApercu();

    await confirmer();

    expect(await screen.findByRole("status")).toHaveTextContent("Ligne 2");
    expect(
      screen.getByRole("button", { name: /^Importer$/ }),
    ).toBeInTheDocument();
  });
});
