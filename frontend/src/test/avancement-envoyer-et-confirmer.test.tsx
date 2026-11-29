/**
 * Envoyer le mail d'un rendez-vous AVANCE l'étape, sans second clic.
 *
 * Envoyer le mail et l'invitation fait passer directement à l'étape
 * suivante du pipe, sans recliquer sur « Confirmer » : un second clic, les
 * CGP ne le feraient pas.
 *
 * L'enjeu n'est pas le clic économisé : c'est que le client a reçu une date
 * que le CRM ne connaît pas encore. Deux boutons pour une seule décision,
 * c'est un des deux qu'on oublie.
 */
import { describe, expect, it, vi, beforeEach, type Mock } from "vitest";
import type { ComponentProps } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { MoveStepModal } from "@/components/crm/MoveStepModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import type { Prospect } from "@/lib/api-types";

const envoyerMailMock = vi.fn();

vi.mock("@/lib/api-mails", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api-mails")>();
  return {
    ...original,
    envoyerMail: (...args: unknown[]) => envoyerMailMock(...args),
  };
});

vi.mock("@/hooks/useReglages", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/hooks/useReglages")>();
  return {
    ...original,
    useReglagesMailsRdv: () => ({
      data: {
        signature: { texte: "Tristan MARTIN" },
        modeles: [
          {
            cle: "r0", libelle: "Confirmation du R0",
            objet: "Notre rendez-vous", corps: "Bonjour {prenom},",
            personnalise: false,
          },
        ],
      },
    }),
  };
});

vi.mock("@/hooks/useMoi", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/hooks/useMoi")>();
  return {
    ...original,
    useMoi: () => ({ data: { prenom: "Tristan", nom: "MARTIN" } }),
  };
});

vi.mock("@/hooks/useAgenda", () => ({
  useCreneauxAgenda: () => ({ data: null }),
}));

function prospect(): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "LEFORT", prenom: "Paul",
    telephone: null, email: "paul@exemple.fr", conseiller_id: null,
    conseiller_nom: null, etape: "r_moins_1", date_prochain_rdv: null,
    heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null,
    profil: { objectifs: [] }, photo_url: null,
    rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  };
}

function rendre(onConfirm: Mock<ComponentProps<typeof MoveStepModal>["onConfirm"]>) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <MoveStepModal
          prospect={prospect()}
          direction="forward"
          onClose={vi.fn()}
          onConfirm={onConfirm}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Choisir une date et une heure, puis ouvrir l'aperçu du mail. */
async function preparerLeMail(): Promise<void> {
  fireEvent.click(screen.getByRole("button", { name: /Choisir une date/ }));
  const jours = await screen.findAllByRole("gridcell");
  /* Le dernier jour cliquable du mois affiché : les premiers sont dans le
     passé, donc désactivés (seul le passé est refusé). */
  const ouverts = jours
    .map((c) => (c.querySelector("button") ?? c) as HTMLButtonElement)
    .filter((b) => !b.disabled && b.getAttribute("aria-disabled") !== "true"
      && b.textContent?.trim());
  fireEvent.click(ouverts[ouverts.length - 1]);
  /* L'heure est un couple de listes Radix : elles s'ouvrent au clavier,
     jamais sur un `click` synthétique (jsdom n'a pas de PointerEvent). */
  fireEvent.keyDown(screen.getByLabelText("Heure"), { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: "14 h" }));
  fireEvent.keyDown(screen.getByLabelText("Minute"), { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: "30" }));
  fireEvent.click(await screen.findByRole("button", { name: /Préparer le mail/ }));
}

beforeEach(() => {
  // Les rappels de conformité viennent du serveur : doublés
  // vides pour la garde fetch, le repli local sert.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  // La modale d'avancement lit les business potentiels de la fiche : une
  // fiche sans ligne.
  vi.spyOn(api, "listerPotentiels").mockResolvedValue({ elements: [] } as never);
  envoyerMailMock.mockReset();
  envoyerMailMock.mockResolvedValue({ agenda: null });
});

describe("Modale d'avancement : envoyer vaut confirmer", () => {
  it("le bouton dit qu'il fait les deux", async () => {
    rendre(vi.fn().mockResolvedValue(undefined));
    await preparerLeMail();

    expect(
      await screen.findByRole("button", { name: /Envoyer et confirmer le RDV/ }),
    ).toBeTruthy();
  });

  it("l'envoi avance l'étape sans second clic", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    rendre(onConfirm);
    await preparerLeMail();

    fireEvent.click(
      await screen.findByRole("button", { name: /Envoyer et confirmer le RDV/ }),
    );

    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1));
    // L'étape visée, et l'heure saisie : le CRM enregistre EXACTEMENT le
    // rendez-vous que le client vient de recevoir.
    expect(onConfirm.mock.calls[0][1]).toBe("r0");
    expect(onConfirm.mock.calls[0][3]).toBe("14:30");
  });

  it("le mail part AVANT que l'étape ne bouge", async () => {
    /** L'ordre compte : si l'envoi échoue, l'étape ne doit pas avoir
     *  avancé. L'inverse laisserait un prospect au R suivant sans que le
     *  client ait rien reçu. */
    const ordre: string[] = [];
    envoyerMailMock.mockImplementation(async () => {
      ordre.push("mail");
      return { agenda: null };
    });
    const onConfirm = vi.fn().mockImplementation(async () => {
      ordre.push("etape");
    });
    rendre(onConfirm);
    await preparerLeMail();

    fireEvent.click(
      await screen.findByRole("button", { name: /Envoyer et confirmer le RDV/ }),
    );

    await waitFor(() => expect(ordre).toEqual(["mail", "etape"]));
  });

  it("un envoi qui échoue ne fait pas avancer l'étape", async () => {
    envoyerMailMock.mockRejectedValue(new Error("panne"));
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    rendre(onConfirm);
    await preparerLeMail();

    fireEvent.click(
      await screen.findByRole("button", { name: /Envoyer et confirmer le RDV/ }),
    );

    await waitFor(() => expect(envoyerMailMock).toHaveBeenCalled());
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
