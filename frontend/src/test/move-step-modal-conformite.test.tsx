/**
 * La conformité n'est pas dans la modale d'avancement d'étape.
 *
 * Dans le pipe, passer d'un rendez-vous à l'autre ne sert qu'à prendre des
 * rendez-vous et afficher les créneaux disponibles du conseiller. Tout le
 * réglementaire vit dans la fiche client.
 *
 * Le business potentiel sort par la même porte : le conseiller tient cette
 * modale devant son client, on ne lui demande que de planifier, d'envoyer
 * le mail et de réclamer les pièces. La checklist et l'alerte de conformité
 * ne sont pas non plus dans la fiche ; leur API reste servie, aucun écran ne
 * la lit.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));
import { MoveStepModal } from "@/components/crm/MoveStepModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiReglages from "@/lib/api-reglages";
import type { Prospect } from "@/lib/api-types";

const QCP = "QCP (Questionnaire connaissance client)";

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
  fireEvent.click(screen.getByText("Choisir une date"));
  const jours = screen.getAllByRole("gridcell").filter((c) => !c.hasAttribute("aria-disabled"));
  fireEvent.click(jours[jours.length - 1]);
}

beforeEach(() => {
  vi.restoreAllMocks();
  // Ces tests jugent ce que la modale N'AFFICHE PLUS : ils n'ont d'avis sur
  // aucune des quatre lectures qu'elle monte quand même (l'identité du CGP et
  // ses modèles de mails pour le bloc mail, le référentiel des assureurs pour
  // la saisie rapide du business potentiel, l'agenda dès que le sélecteur de
  // date s'ouvre). Réponses minimales, agenda déclaré non connecté.
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u1",
    email: "wilfrid@cabinet.test",
    nom: "BOUVIER",
    prenom: "Wilfrid",
    role_global: null,
  });
  // La modale d'avancement lit les business potentiels de la fiche :
  // une ligne ouverte, pour que ni la saisie ouverte d'office (vers R1) ni
  // une garde d'étape ne recouvrent ce que ce test juge.
  vi.spyOn(api, "listerPotentiels").mockResolvedValue({
    elements: [{ id: "bp1", domaine: "epargne", montant_pu: 50000, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 }],
  } as never);
  // Les rappels de conformité viennent de l'API de conformité :
  // doublés vides, le repli local sert et les assertions existantes tiennent.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false,
    motif: "boite_non_connectee",
    jours: [],
  });
});

describe("MoveStepModal, la modale nue", () => {
  it("plus aucun bloc conformité dans la modale", async () => {
    renderAvecQuery(
      <MoveStepModal prospect={{ ...prospect(), etape: "r0" }} direction="forward" onClose={() => {}} onConfirm={vi.fn()} />,
    );

    expect(await screen.findByText("Date du prochain rendez-vous")).toBeInTheDocument();
    // Plus une seule case, plus un seul avertissement, plus de forçage.
    expect(screen.queryByLabelText(QCP)).not.toBeInTheDocument();
    expect(screen.queryByText(/Parcours réglementaire incomplet/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Je force le passage et j'assume")).not.toBeInTheDocument();
    // Aucune requête annexe : la modale ne fait plus que le rendez-vous.
    // Reste la ligne informative du bloc mail (PreparerMailRdv, table locale
    // sans lien avec le module) : elle dit au conseiller quoi faire signer
    // après le rendez-vous qu'il planifie. C'est du mail, pas du back office.
    expect(screen.getByText(/À faire signer suite au RDV/)).toBeInTheDocument();
  });

  it("la date suffit à confirmer : plus une seule case à cocher avant d'avancer", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <MoveStepModal prospect={{ ...prospect(), etape: "r0" }} direction="forward" onClose={() => {}} onConfirm={onConfirm} />,
    );

    expect(screen.getByRole("button", { name: /Confirmer/ })).toBeDisabled();
    choisirDemain();
    const bouton = screen.getByRole("button", { name: /Confirmer/ });
    expect(bouton).toBeEnabled();
    fireEvent.click(bouton);

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    // (prospectId, étape cible, date, heure, commentaire, anti-double) : les
    // deux drapeaux de garde restent morts avec leurs gardes serveur ; le
    // sixième argument n'en est pas un - il dit au
    // serveur qu'un mail du conseiller est déjà parti, pour qu'il ne
    // programme pas la confirmation automatique.
    expect(onConfirm.mock.calls[0]).toHaveLength(6);
    expect(onConfirm.mock.calls[0][1]).toBe("r1");
    // Aucun mail composé dans ce test : faux, donc l'automatique part.
    expect(onConfirm.mock.calls[0][5]).toBe(false);
  });
});
