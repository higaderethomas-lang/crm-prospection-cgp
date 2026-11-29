/**
 * L'assistant d'envoi d'un foyer (chantier 2) : le KYC de chaque membre part
 * pour son titulaire seul, une case suffit à faire signer l'autre, et
 * l'enveloppe produit nomme le souscripteur.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { EnveloppeSignatureWizard } from "@/components/crm/EnveloppeSignatureWizard";
import * as apiEnveloppes from "@/lib/api-enveloppes";
import * as apiYousign from "@/lib/api-yousign";
import { isoDepuisDate } from "@/lib/date-locale";

const ECHEANCE = isoDepuisDate(new Date(Date.now() + 30 * 86_400_000));

const JORIS: apiEnveloppes.SignatairePossible = { personne_id: "p-joris", nom: "Joris GUILLOT", email: "joris@foyer.test", role: "client" };
const MIREILLE: apiEnveloppes.SignatairePossible = { personne_id: "p-mireille", nom: "Mireille SAUVAGE", email: "mireille@foyer.test", role: "conjoint" };

function candidats(sur: Partial<apiEnveloppes.Candidats> = {}): apiEnveloppes.Candidats {
  return {
    nom_propose: "Conformité client - Joris GUILLOT - 23/11/2026",
    expire_le_propose: ECHEANCE,
    attendus: [
      { type: "kyc", personne_id: "p-joris", libelle: "Questionnaire de connaissance client (QCT) · Joris GUILLOT",
        document_id: "doc-kyc-joris", etat: "pret", motif: null },
      { type: "kyc", personne_id: "p-mireille", libelle: "Questionnaire de connaissance client (QCT) · Mireille SAUVAGE",
        document_id: "doc-kyc-mireille", etat: "pret", motif: null },
    ],
    autres: [],
    signataires_possibles: [JORIS, MIREILLE],
    conseiller: { nom: "Paul LEFORT", email: "paul@cabinet.test" },
    ...sur,
  };
}

function rendre(props: Partial<React.ComponentProps<typeof EnveloppeSignatureWizard>> = {}) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <EnveloppeSignatureWizard
        personneId="p-joris"
        onOpenChange={() => {}}
        {...props}
      />
    </QueryClientProvider>,
    { wrapper: MemoryRouter },
  );
}

const suivant = () => fireEvent.click(screen.getByRole("button", { name: "Suivant" }));

beforeEach(() => {
  vi.spyOn(apiEnveloppes, "urlBlobPdfDocument").mockResolvedValue("blob:apercu");
  vi.spyOn(apiYousign, "lireCompteYousign").mockResolvedValue({
    configure: true, modifiable: false, email_masque: "c***@cabinet.test",
    espace: null, etat: "connecte", message: null, dernier_controle_le: null,
    consentement_le: null, consentement_par: null, cabinet_nom: "Cabinet Garnier",
  });
});

async function jusqueAuxSignataires() {
  await screen.findByLabelText("Nom");
  suivant();
  await screen.findByRole("checkbox", { name: /connaissance client.*Joris/ });
  suivant();
  await screen.findByLabelText("Ordre d'envoi");
  suivant();
  await screen.findByText(/^Conseiller( \(|, sans adresse)/);
}

describe("l'assistant d'envoi d'un foyer", () => {
  it("le KYC de Mireille est coché pour Mireille seule par défaut", async () => {
    const creer = vi.spyOn(apiEnveloppes, "creerEnveloppe").mockResolvedValue({
      id: "env-1", documents: [{}, {}],
    } as apiEnveloppes.Enveloppe);
    vi.spyOn(apiEnveloppes, "lireCandidats").mockResolvedValue(candidats());
    rendre();
    await jusqueAuxSignataires();
    expect(screen.getByRole("checkbox", {
      name: "Mireille SAUVAGE signe Questionnaire de connaissance client (QCT) · Mireille SAUVAGE",
    })).toBeChecked();
    expect(screen.getByRole("checkbox", {
      name: "Joris GUILLOT signe Questionnaire de connaissance client (QCT) · Mireille SAUVAGE",
    })).not.toBeChecked();
    suivant();
    await screen.findByText("Ordre de signature");
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    await waitFor(() => expect(creer).toHaveBeenCalled());
    const [, corps] = creer.mock.calls[0];
    expect(corps.documents).toEqual([
      { document_id: "doc-kyc-joris", signataires: ["p-joris"] },
      { document_id: "doc-kyc-mireille", signataires: ["p-mireille"] },
    ]);
  });

  it("cocher Mireille sur le KYC de Joris envoie signataires [joris, mireille]", async () => {
    const creer = vi.spyOn(apiEnveloppes, "creerEnveloppe").mockResolvedValue({
      id: "env-1", documents: [{}, {}],
    } as apiEnveloppes.Enveloppe);
    vi.spyOn(apiEnveloppes, "lireCandidats").mockResolvedValue(candidats());
    rendre();
    await jusqueAuxSignataires();
    const caseMuriel = screen.getByRole("checkbox", {
      name: "Mireille SAUVAGE signe Questionnaire de connaissance client (QCT) · Joris GUILLOT",
    });
    expect(caseMuriel).toBeEnabled();
    fireEvent.click(caseMuriel);
    suivant();
    await screen.findByText("Ordre de signature");
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    await waitFor(() => expect(creer).toHaveBeenCalled());
    const [, corps] = creer.mock.calls[0];
    const kycJoel = corps.documents.find((d) => d.document_id === "doc-kyc-joris");
    expect(kycJoel?.signataires).toEqual(["p-joris", "p-mireille"]);
  });

});
