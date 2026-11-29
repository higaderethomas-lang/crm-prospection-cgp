/**
 * Le bloc « Préparer le mail » de la modale d'avancée d'étape : un mail
 * personnalisable à chaque passage d'étape, avec le lien de dépôt de pièces
 * dedans.
 * Avancées seulement : un recul n'a rien à confirmer au client.
 *
 * L'ANTI-DOUBLE : envoyer ce mail-ci EMPÊCHE la confirmation automatique
 * de changement d'étape, et la modale doit le dire au serveur, sans quoi le
 * client recevrait deux mails.
 */
import { describe, expect, it, vi, beforeEach, type Mock } from "vitest";
import type { ComponentProps } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { MoveStepModal } from "@/components/crm/MoveStepModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiReglages from "@/lib/api-reglages";
import * as apiAgenda from "@/lib/api-agenda";
import type { Prospect } from "@/lib/api-types";

// Le bloc mail lit désormais le CGP connecté (/moi) pour l'objet et la
// signature : mocké pour ne pas dépendre
// du réseau.
vi.mock("@/hooks/useMoi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useMoi")>()),
  useMoi: () => ({
    data: {
      id: "cgp-1",
      email: "w.bouvier@exemple.fr",
      nom: "Bouvier",
      prenom: "Wilfrid",
      role_global: null,
      telephone: "06 12 34 56 78",
    },
  }),
}));

beforeEach(() => {
  vi.restoreAllMocks();
  // Deux lectures que ces tests ne jugent pas : les modèles de mails, dont le
  // bloc tire objet et corps, et le référentiel des assureurs monté par la
  // saisie rapide du business potentiel. Ce qui est vérifié ici est la
  // PRÉSENCE du bloc et son rappel de conformité, tous deux locaux.
  // La modale d'avancement lit les business potentiels de la fiche :
  // une ligne ouverte, pour que la saisie ouverte d'office ne recouvre pas
  // ce que ce test juge.
  vi.spyOn(api, "listerPotentiels").mockResolvedValue({
    elements: [{ id: "bp1", domaine: "epargne", montant_pu: 50000, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 }],
  } as never);
  // Les rappels de conformité viennent du serveur :
  // doublés vides, le repli local sert et les assertions existantes tiennent.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
  // Le sélecteur de date monte l'agenda dès son ouverture : déclaré non
  // connecté, ces tests n'ont aucun avis dessus.
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false,
    motif: "boite_non_connectee",
    jours: [],
  });
});

function prospect(surcharges: Record<string, unknown> = {}): Prospect {
  return {
    id: "p1",
    civilite: "M.",
    nom: "Martin",
    prenom: "Luc",
    telephone: "06 10 20 30 40",
    email: "l.martin@exemple.fr",
    conseiller_id: null,
    conseiller_nom: null,
    etape: "r0",
    date_prochain_rdv: null,
    heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1",
    profil: { objectifs: [] },
    photo_url: null,
    rdv_manque: false,
    derogation_conformite: false,
    statut_opportunite: "en_cours",
    issue_perte: null,
    commentaire_perte: null,
    date_relance: null,
    created_at: "2026-08-05T09:00:00Z",
    updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  } as Prospect;
}

function rendreModale(p: Prospect, direction: "forward" | "backward") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MoveStepModal
        prospect={p}
        direction={direction}
        onClose={() => {}}
        onConfirm={vi.fn().mockResolvedValue(undefined)}
      />
    </QueryClientProvider>,
  );
}

describe("MoveStepModal, bloc mail personnalisable", () => {
  it("en avancée, le bloc mail est là", () => {
    rendreModale(prospect(), "forward");
    expect(
      screen.getByRole("button", { name: /Préparer le mail/ }),
    ).toBeInTheDocument();
  });

  it("en recul, aucun bloc mail : rien à confirmer au client", () => {
    rendreModale(prospect(), "backward");
    expect(
      screen.queryByRole("button", { name: /Préparer le mail/ }),
    ).not.toBeInTheDocument();
  });

  // Rappel de conformité à l'avancée : porté par le bloc PreparerMailRdv (une seule fois), sur
  // l'étape CIBLE, purement informatif.
  it("en avancée, la modale porte le rappel de conformité de l'étape cible", () => {
    rendreModale(prospect({ etape: "r0" }), "forward");
    expect(
      screen.getByText(
        "À faire signer suite au RDV : bilan patrimonial",
      ),
    ).toBeInTheDocument();
  });

  it("en recul, aucun rappel de conformité", () => {
    rendreModale(prospect({ etape: "r1" }), "backward");
    expect(
      screen.queryByText(/faire signer|Signature client/),
    ).not.toBeInTheDocument();
  });
});

/**
 * Anti-double de la confirmation automatique. Le mail du conseiller part AVANT
 * le changement d'étape : le serveur ne peut pas le deviner, la modale doit
 * le lui dire. Ces deux tests figent le câblage, qui est le seul endroit où
 * l'information existe.
 */
describe("MoveStepModal, anti-double de la confirmation", () => {
  function rendreAvec(onConfirm: Mock<ComponentProps<typeof MoveStepModal>["onConfirm"]>) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <MoveStepModal
          prospect={prospect()}
          direction="forward"
          onClose={() => {}}
          onConfirm={onConfirm}
        />
      </QueryClientProvider>,
    );
  }

  it("sans mail composé, la modale n'annonce aucune confirmation manuelle", async () => {
    /* La contre-épreuve : une avancée ordinaire doit laisser partir
       l'automatique, sinon le client ne reçoit plus rien du tout. */
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    rendreAvec(onConfirm);

    fireEvent.click(screen.getByText("Choisir une date"));
    const jours = screen
      .getAllByRole("gridcell")
      .filter((c) => !c.hasAttribute("aria-disabled"));
    fireEvent.click(jours[jours.length - 1]);
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    // Le dernier argument porte la décision : faux tant qu'aucun mail n'est
    // parti depuis cette modale.
    expect(onConfirm.mock.calls[0].at(-1)).toBe(false);
  });
});
