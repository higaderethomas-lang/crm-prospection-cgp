/**
 * Le commentaire du passage d'étape.
 *
 * Le compte rendu SORT de l'avancée : avancer l'étape, prendre le prochain
 * rendez-vous, envoyer un mail et faire en plus son compte rendu, c'était
 * trop pour un seul geste. Le conseiller fait ce geste devant son client : la modale ne
 * garde que planifier le prochain
 * rendez-vous, envoyer le mail et demander les pièces. Le compte rendu se
 * saisit après coup, sur la ligne du rendez-vous concerné
 * (`RendezVousSection`, « Ajouter un compte rendu »).
 *
 * Le recul garde son champ : « Motif du recul » n'est pas un compte rendu de
 * rendez-vous, c'est la raison d'une décision, et le rendez-vous quitté n'a
 * pas eu lieu.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { MoveStepModal } from "@/components/crm/MoveStepModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiReglages from "@/lib/api-reglages";
import type { Prospect } from "@/lib/api-types";

beforeEach(() => {
  vi.restoreAllMocks();
  // Ouvrir le sélecteur de date monte la grille de l'agenda, qui interroge
  // les créneaux Google semaine par semaine. Rien ici ne juge cette grille :
  // boîte déclarée non connectée, la grille reste repliée.
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false, motif: "boite_non_connectee", jours: [],
  });
  // Le bloc mail de l'avancée lit l'identité du CGP et sa signature, et la
  // checklist de conformité charge les assureurs. Le commentaire est ce qui
  // se juge ici : ces trois-là sont doublés au minimum.
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u1", email: "dev@crm.local", nom: "Dev", prenom: "Compte",
    role_global: null,
  });
  // Les rappels de conformité viennent du serveur :
  // doublés vides, le repli local sert et les assertions existantes tiennent.
  // La modale d'avancement lit les business potentiels de la fiche : une
  // ligne, pour que ni la saisie ouverte d'office (vers R1 ou R2) ni la garde
  // du R2 ne recouvrent ce que ce test juge.
  vi.spyOn(api, "listerPotentiels").mockResolvedValue({
    elements: [{ id: "bp1", domaine: "epargne", montant_pu: 50000, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 }],
  } as never);
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
});

// Le bloc mail des avancées (PreparerMailRdv) tire
// React Query : chaque rendu de la modale exige un QueryClientProvider.
function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function prospect(): Prospect {
  return {
    id: "p1",
    civilite: "M.",
    nom: "Petit",
    prenom: "Vincent",
    telephone: "06 11 22 33 44",
    email: null,
    conseiller_id: null,
    conseiller_nom: null,
    etape: "r1",
    date_prochain_rdv: null,
    heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1",
    statut_opportunite: "en_cours",
    date_relance: null,
    profil: { objectifs: [] },
    photo_url: null,
    rdv_manque: false,
    issue_perte: null,
    commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z",
    updated_at: "2026-08-05T09:00:00Z",
  };
}

function choisirDemain() {
  // Le calendrier rend un bouton par jour du mois courant : le premier jour
  // activé fait l'affaire, la date exacte n'est pas ce qui est testé ici.
  fireEvent.click(screen.getByText("Choisir une date"));
  const jours = screen.getAllByRole("gridcell").filter((c) => !c.hasAttribute("aria-disabled"));
  fireEvent.click(jours[jours.length - 1]);
}

describe("MoveStepModal, commentaire", () => {
  it("en avancée, plus aucun champ de compte rendu", () => {
    renderAvecQuery(
      <MoveStepModal
        prospect={{ ...prospect(), etape: "r0" }}
        direction="forward"
        onClose={() => {}}
        onConfirm={vi.fn()}
      />,
    );
    expect(
      screen.queryByLabelText("Compte rendu du rendez-vous"),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /compte rendu/i })).toBeNull();
  });

  it("en avancée, le commentaire part à null : il se saisit au débrief", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <MoveStepModal
        prospect={{ ...prospect(), etape: "r0" }}
        direction="forward"
        onClose={() => {}}
        onConfirm={onConfirm}
      />,
    );
    choisirDemain();
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    // Commentaire absent = le commentaire déjà posé sur la ligne
    // honorée survit. Un débrief écrit avant l'avancée n'est pas effacé.
    expect(onConfirm.mock.calls[0][4]).toBeNull();
  });

  it("laisse confirmer sans commentaire, et le transmet à null", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <MoveStepModal
        prospect={{ ...prospect(), etape: "r0" }}
        direction="forward"
        onClose={() => {}}
        onConfirm={onConfirm}
      />,
    );
    choisirDemain();
    const bouton = screen.getByRole("button", { name: /Confirmer/ });
    expect(bouton).toBeEnabled();
    fireEvent.click(bouton);

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    expect(onConfirm.mock.calls[0][4]).toBeNull();
    // Sans saisie d'heure, elle part à null.
    expect(onConfirm.mock.calls[0][3]).toBeNull();
  });

  it("en recul, une saisie blanche (espaces seuls) est transmise à null", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <MoveStepModal
        prospect={prospect()}
        direction="backward"
        onClose={() => {}}
        onConfirm={onConfirm}
      />,
    );
    fireEvent.change(screen.getByLabelText("Motif du recul"), {
      target: { value: "   " },
    });
    choisirDemain();
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    expect(onConfirm.mock.calls[0][4]).toBeNull();
  });

  it("en recul, le motif saisi est transmis", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <MoveStepModal
        prospect={prospect()}
        direction="backward"
        onClose={() => {}}
        onConfirm={onConfirm}
      />,
    );
    fireEvent.change(screen.getByLabelText("Motif du recul"), {
      target: { value: "Le client repousse son projet." },
    });
    choisirDemain();
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    expect(onConfirm.mock.calls[0][4]).toBe("Le client repousse son projet.");
  });

  // L'heure se choisit avec la date, en option.
  it("transmet l'heure choisie", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <MoveStepModal
        prospect={{ ...prospect(), etape: "r0" }}
        direction="forward"
        onClose={() => {}}
        onConfirm={onConfirm}
      />,
    );
    choisirDemain();
    // Sélecteur à deux listes (heure, minute), pas un input natif : même
    // composant Radix Select que le reste du repo.
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Heure" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "14 h" }));
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Minute" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "30" }));
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    expect(onConfirm.mock.calls[0][3]).toBe("14:30");
  });

  /* L'infobulle « Pensez à confirmer le business potentiel » est partie avec
     le bloc qu'elle expliquait : plus de case à oublier, plus
     de bouton grisé à justifier. La date seule ouvre le passage, couvert par
     move-step-modal-conformite.test.tsx. */

  it("en recul, demande le motif au lieu du compte rendu", () => {
    renderAvecQuery(
      <MoveStepModal
        prospect={prospect()}
        direction="backward"
        onClose={() => {}}
        onConfirm={vi.fn()}
      />,
    );
    expect(screen.getByLabelText("Motif du recul")).toBeInTheDocument();
    expect(screen.queryByLabelText("Compte rendu du rendez-vous")).not.toBeInTheDocument();
  });
});
