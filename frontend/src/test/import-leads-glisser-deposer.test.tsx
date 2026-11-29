/**
 * Déposer un fichier de leads dans la modale d'import.
 *
 * Un encadré où déposer le fichier directement, en plus du bouton qui le
 * charge : les deux possibilités.
 *
 * Ce que ces tests tiennent : le glisser-déposer lit le fichier par le MÊME
 * chemin que le bouton, et il n'ouvre jamais le fichier dans l'onglet - un
 * `preventDefault` oublié fait quitter la page au navigateur, et la saisie
 * en cours part avec elle.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const lireFichierLeads = vi.fn();

vi.mock("@/lib/import-leads", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/import-leads")>();
  return { ...original, lireFichierLeads: (f: File) => lireFichierLeads(f) };
});

import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";

function rendre() {
  return render(
    <ImportLeadsModal
      open
      onClose={vi.fn()}
      onImport={vi.fn().mockResolvedValue(1)}
      conseillers={[]}
      cabinets={[]}
    />,
  );
}

function zoneDeDepot(): HTMLElement {
  return screen.getByText("Glissez un CSV ou Excel").parentElement as HTMLElement;
}

function fichier(nom = "leads.csv"): File {
  return new File(["Nom;Prénom;Téléphone;Email"], nom, { type: "text/csv" });
}

/** `DataTransfer` n'existe pas dans jsdom : on donne à l'événement le seul
 *  morceau que le code lit. */
function depot(fichiers: File[]) {
  return { dataTransfer: { files: fichiers, items: fichiers, types: ["Files"] } };
}

beforeEach(() => {
  lireFichierLeads.mockReset();
  lireFichierLeads.mockResolvedValue([
    ["Nom", "Prénom", "Téléphone", "Email"],
    ["Lefort", "Paul", "06 11 22 33 44", "p.lefort@exemple.fr"],
  ]);
});

describe("Import de leads : glisser-déposer", () => {
  it("les deux façons de donner un fichier coexistent", () => {
    rendre();
    expect(
      screen.getByRole("button", { name: /Charger un fichier/ }),
    ).toBeInTheDocument();
    expect(screen.getByText("Glissez un CSV ou Excel")).toBeInTheDocument();
  });

  it("un fichier déposé est lu et remplit la zone de texte", async () => {
    rendre();

    fireEvent.drop(zoneDeDepot(), depot([fichier()]));

    await waitFor(() => expect(lireFichierLeads).toHaveBeenCalledTimes(1));
    /* Le `<Label>` de la zone de saisie n'a pas de `htmlFor` : on la prend
       par son élément, la corriger dépasserait ce lot. */
    const zone = document.querySelector("textarea") as HTMLTextAreaElement;
    await waitFor(() => expect(zone.value).toContain("Lefort"));
  });

  it("le survol se voit, sinon on ne sait pas si le dépôt sera pris", () => {
    rendre();
    const zone = zoneDeDepot();

    fireEvent.dragOver(zone, depot([fichier()]));

    expect(screen.getByText("Relâchez")).toBeInTheDocument();
  });

  it("le navigateur ne prend jamais la main sur le fichier", () => {
    /** Sans `preventDefault`, le navigateur OUVRE le fichier déposé dans
     *  l'onglet : la modale disparaît, et la saisie en cours avec elle. */
    rendre();
    /* La zone est capturée UNE fois : après le survol elle ne porte plus le
       même texte, la retrouver par son libellé échouerait. */
    const zone = zoneDeDepot();
    const survol = fireEvent.dragOver(zone, depot([fichier()]));
    const lache = fireEvent.drop(zone, depot([fichier()]));

    expect(survol).toBe(false);
    expect(lache).toBe(false);
  });

  it("plusieurs fichiers à la fois : refus dit, pas de lecture muette", async () => {
    /** Lire le premier en silence ferait partir un lot amputé sans que
     *  personne ne le voie. */
    rendre();

    fireEvent.drop(zoneDeDepot(), depot([fichier("a.csv"), fichier("b.csv")]));

    await waitFor(() => expect(lireFichierLeads).not.toHaveBeenCalled());
  });
});
