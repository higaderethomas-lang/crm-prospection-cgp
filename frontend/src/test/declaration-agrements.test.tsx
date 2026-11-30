/**
 * Déclaration des agréments : cases (CIF, COA, carte T), volet CIF
 * (association, numéro d'adhérent, nature du conseil, pas de fonds reçus),
 * catégories ORIAS, cadre de conseil du guide, refus local de la matrice
 * catégorie x niveau. Dates de fixtures en 2000 et 2099 seulement.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DeclarationAgrements from "@/components/conformite-cabinet/DeclarationAgrements";
import type { EvaluationCabinet } from "@/lib/api-conformite-cabinet";

const declarerMock = vi.fn();
vi.mock("@/lib/api-conformite-cabinet", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-conformite-cabinet")>();
  return { ...reel, declarerAgrements: (...a: unknown[]) => declarerMock(...a) };
});

const VIERGE = {
  agrement_cif: false, association_cif: null, numero_adherent_cif: null,
  conseil_cif_independant: null,
  agrement_coa: false, agrement_carte_t: false,
  categorie_orias_assurance: null, association: null,
  encaisse_des_fonds: false, agrements_declares_le: null,
  categorie_courtier: null, niveau_conseil: null,
  evaluation_periodique_souscrite: false, assureurs_plus_33_pct: [],
} as const;

function valeurs(cabinet: Partial<EvaluationCabinet["cabinet"]> = {}) {
  return {
    cabinet: { ...VIERGE, ...cabinet },
    cadre_par_defaut: {
      categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1,
      evaluation_periodique_souscrite: false,
    },
    mandant: { nom: "Courtage Exemple", orias: "99000001", association: "CNCEF Assurance" },
  } as Pick<EvaluationCabinet, "cabinet" | "cadre_par_defaut" | "mandant">;
}

const onFermer = vi.fn();
let client: QueryClient;

function rendre(cabinet: Partial<EvaluationCabinet["cabinet"]> = {}) {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DeclarationAgrements cabinetId="c1" valeurs={valeurs(cabinet)} ouvert onFermer={onFermer} />
    </QueryClientProvider>,
  );
}

const bouton = () => screen.getByRole("button", { name: "Enregistrer" });
const coa = () => screen.getByRole("checkbox", { name: "COA" });

beforeEach(() => {
  declarerMock.mockReset();
  onFermer.mockReset();
});

describe("DeclarationAgrements", () => {
  it("trois cases d'agrément, CIF en tête, pas d'IOBSP", () => {
    rendre();
    const cases = screen.getAllByRole("checkbox", { name: /^(COA|Carte T|CIF|IOBSP)$/ });
    expect(cases.map((c) => c.closest("label")?.textContent)).toEqual(["CIF", "COA", "Carte T"]);
    for (const nom of ["CIF", "COA", "Carte T"]) {
      expect(screen.getByRole("checkbox", { name: nom })).not.toBeChecked();
    }
    expect(screen.queryByRole("checkbox", { name: "IOBSP" })).toBeNull();
    expect(screen.queryByText("Catégorie ORIAS (crédit)")).toBeNull();
  });

  it("ni CIF ni COA : Enregistrer est désactivé et le dit", () => {
    rendre();
    expect(bouton()).toBeDisabled();
    expect(screen.getByText("Cochez au moins CIF ou COA pour enregistrer.")).toBeInTheDocument();
  });

  it("CIF coché : association CIF, numéro d'adhérent et nature du conseil", () => {
    rendre();
    expect(screen.queryByLabelText("Association CIF")).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "CIF" }));
    const association = screen.getByLabelText("Association CIF") as HTMLSelectElement;
    expect(Array.from(association.options).map((o) => o.text)).toEqual([
      "Non renseignée", "CNCEF", "CNCGP", "ANACOFI", "La Compagnie des CGP-CIF", "Autre",
    ]);
    expect(screen.getByLabelText("Numéro d'adhérent CIF")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Conseil indépendant" })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "Conseil non indépendant" })).not.toBeChecked();
    // Association et nature du conseil sont requises.
    expect(bouton()).toBeDisabled();
    fireEvent.change(association, { target: { value: "anacofi" } });
    expect(bouton()).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: "Conseil indépendant" }));
    expect(bouton()).not.toBeDisabled();
  });

  it("CIF sans COA : « encaisse des fonds » se décoche et se grise", () => {
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1, encaisse_des_fonds: true });
    const encaisse = screen.getByRole("checkbox", { name: "Le cabinet encaisse des fonds" });
    expect(encaisse).toBeChecked();
    expect(encaisse).not.toBeDisabled();
    fireEvent.click(coa());
    fireEvent.click(screen.getByRole("checkbox", { name: "CIF" }));
    expect(encaisse).not.toBeChecked();
    expect(encaisse).toBeDisabled();
    expect(screen.getByText("Un CIF sans agrément COA ne reçoit pas de fonds de ses clients.")).toBeInTheDocument();
  });

  it("CIF et COA : « encaisse des fonds » reste coché, actif, et part au serveur", async () => {
    declarerMock.mockResolvedValue({});
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1, encaisse_des_fonds: true });
    const encaisse = screen.getByRole("checkbox", { name: "Le cabinet encaisse des fonds" });
    fireEvent.click(screen.getByRole("checkbox", { name: "CIF" }));
    expect(encaisse).toBeChecked();
    expect(encaisse).not.toBeDisabled();
    expect(screen.queryByText(/ne reçoit pas de fonds/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Association CIF"), { target: { value: "cncef" } });
    fireEvent.click(screen.getByRole("radio", { name: "Conseil non indépendant" }));
    fireEvent.click(bouton());
    await waitFor(() => expect(declarerMock).toHaveBeenCalledTimes(1));
    expect(declarerMock.mock.calls[0][1]).toMatchObject({
      agrement_cif: true, agrement_coa: true, encaisse_des_fonds: true,
    });
  });

  it("CIF seul : envoie le volet CIF, sans fonds reçus", async () => {
    declarerMock.mockResolvedValue({});
    rendre();
    fireEvent.click(screen.getByRole("checkbox", { name: "CIF" }));
    fireEvent.change(screen.getByLabelText("Association CIF"), { target: { value: "cncef" } });
    fireEvent.change(screen.getByLabelText("Numéro d'adhérent CIF"), { target: { value: " CIF-4521 " } });
    fireEvent.click(screen.getByRole("radio", { name: "Conseil non indépendant" }));
    fireEvent.click(bouton());
    await waitFor(() => expect(declarerMock).toHaveBeenCalledTimes(1));
    expect(declarerMock).toHaveBeenCalledWith("c1", {
      agrement_cif: true, association_cif: "cncef", numero_adherent_cif: "CIF-4521",
      conseil_cif_independant: false,
      agrement_coa: false, agrement_carte_t: false,
      categorie_orias_assurance: null,
      association: null, encaisse_des_fonds: false,
      categorie_courtier: null, niveau_conseil: null,
      evaluation_periodique_souscrite: false, assureurs_plus_33_pct: [],
    });
  });

  it("un CIF déjà déclaré se relit, et le rappel des documents à mettre à jour s'affiche", () => {
    rendre({
      agrement_cif: true, association_cif: "anacofi", numero_adherent_cif: "A-12",
      conseil_cif_independant: true, agrements_declares_le: "2000-01-02T00:00:00Z",
    });
    expect(screen.getByRole("checkbox", { name: "CIF" })).toBeChecked();
    expect(screen.getByLabelText("Association CIF")).toHaveValue("anacofi");
    expect(screen.getByLabelText("Numéro d'adhérent CIF")).toHaveValue("A-12");
    expect(screen.getByRole("radio", { name: "Conseil indépendant" })).toBeChecked();
    expect(screen.getByText(/fait passer les DER et lettres de mission déjà signés « à mettre à jour »/)).toBeInTheDocument();
  });

  it("première déclaration : pas de rappel des documents à mettre à jour", () => {
    rendre();
    expect(screen.queryByText(/à mettre à jour/)).toBeNull();
  });

  it("un refus du serveur sur le volet CIF s'affiche sous le champ", async () => {
    const { ApiError } = await import("@/lib/api-core");
    declarerMock.mockRejectedValue(
      new ApiError(422, "champs_invalides", "Déclaration d'agréments incohérente.", { association_cif: "requise avec l'agrément CIF" }),
    );
    rendre({ agrement_cif: true, association_cif: "cncef", conseil_cif_independant: false });
    fireEvent.click(bouton());
    expect(await screen.findByText("requise avec l'agrément CIF")).toBeInTheDocument();
  });

  it("403 : la phrase du serveur s'affiche", async () => {
    const { ApiError } = await import("@/lib/api-core");
    declarerMock.mockRejectedValue(
      new ApiError(403, "acces_interdit", "Statuts réservés au titulaire du cabinet."),
    );
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1 });
    fireEvent.click(bouton());
    expect(await screen.findByText("Statuts réservés au titulaire du cabinet.")).toBeInTheDocument();
    expect(onFermer).not.toHaveBeenCalled();
  });

  it("carte T : l'aide dit que la carte est détenue par son titulaire", () => {
    rendre();
    expect(
      screen.queryByText("Carte T détenue par son titulaire : vous fournissez l'attestation d'habilitation et la formation immobilière."),
    ).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Carte T" }));
    expect(
      screen.getByText("Carte T détenue par son titulaire : vous fournissez l'attestation d'habilitation et la formation immobilière."),
    ).toBeInTheDocument();
  });

  it("COA coché sans catégorie : Enregistrer est désactivé", () => {
    rendre();
    fireEvent.click(coa());
    // Le cadre par défaut propose « Courtier COA » ; le CGP peut l'effacer.
    expect(screen.getByRole("radio", { name: "Courtier COA" })).toBeChecked();
    expect(bouton()).not.toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Effacer la catégorie" }));
    expect(screen.getByRole("radio", { name: "Courtier COA" })).not.toBeChecked();
    expect(bouton()).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: "Courtier COA" }));
    expect(bouton()).not.toBeDisabled();
  });

  it("cabinet vierge : catégorie b et niveau de conseil 1 pré-cochés, avec la mention du cadre par défaut", () => {
    rendre();
    fireEvent.click(coa());
    expect(screen.getByRole("radio", { name: /^Catégorie b/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /^Niveau de conseil 1/ })).toBeChecked();
    expect(screen.getAllByText("Proposé par défaut, modifiable").length).toBeGreaterThan(0);
  });

  it("une phrase d'aide par catégorie et par niveau de conseil", () => {
    rendre();
    fireEvent.click(coa());
    expect(screen.getByText("Vous travaillez exclusivement avec un ou plusieurs assureurs (contrat d'exclusivité).")).toBeInTheDocument();
    expect(screen.getByText("Pas d'exclusivité ; votre analyse ne porte pas sur un nombre suffisant de contrats du marché.")).toBeInTheDocument();
    expect(screen.getByText("Pas d'exclusivité ; vous fondez votre recommandation sur une analyse impartiale d'un nombre suffisant de contrats.")).toBeInTheDocument();
    expect(screen.getByText("Conseil de base : le contrat proposé est cohérent avec les exigences et besoins.")).toBeInTheDocument();
    expect(screen.getByText("Recommandation personnalisée : parmi plusieurs solutions cohérentes, celle retenue est la plus adaptée.")).toBeInTheDocument();
    expect(screen.getByText("Niveau 2 + analyse d'un nombre suffisant de contrats de producteurs différents (catégorie c seulement).")).toBeInTheDocument();
  });

  it("envoie le corps exact", async () => {
    declarerMock.mockResolvedValue({});
    rendre();
    fireEvent.click(coa());
    fireEvent.click(screen.getByRole("radio", { name: "Courtier COA" }));
    fireEvent.click(screen.getByRole("radio", { name: /^Niveau de conseil 2/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Service d'évaluation périodique souscrit" }));
    fireEvent.change(screen.getByLabelText("Association professionnelle"), { target: { value: "cncef" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Le cabinet encaisse des fonds" }));
    fireEvent.click(bouton());
    await waitFor(() => expect(declarerMock).toHaveBeenCalledTimes(1));
    expect(declarerMock).toHaveBeenCalledWith("c1", {
      agrement_cif: false, association_cif: null, numero_adherent_cif: null,
      conseil_cif_independant: null,
      agrement_coa: true, agrement_carte_t: false,
      categorie_orias_assurance: "coa",
      association: "cncef", encaisse_des_fonds: true,
      categorie_courtier: "b", niveau_conseil: 2,
      evaluation_periodique_souscrite: true, assureurs_plus_33_pct: [],
    });
    await waitFor(() => expect(onFermer).toHaveBeenCalled());
  });

  it("catégorie c au niveau de conseil 1 : message sous le champ et Enregistrer désactivé", () => {
    rendre();
    fireEvent.click(coa());
    fireEvent.click(screen.getByRole("radio", { name: "Courtier COA" }));
    fireEvent.click(screen.getByRole("radio", { name: /^Catégorie c/ }));
    expect(screen.getByText(/La catégorie c \(analyse impartiale\) suppose une recommandation personnalisée/)).toBeInTheDocument();
    expect(bouton()).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /^Niveau de conseil 2/ }));
    expect(bouton()).not.toBeDisabled();
  });

  it("catégorie b au niveau de conseil 3 : exclu, Enregistrer désactivé", () => {
    rendre();
    fireEvent.click(coa());
    fireEvent.click(screen.getByRole("radio", { name: "Courtier COA" }));
    fireEvent.click(screen.getByRole("radio", { name: /^Niveau de conseil 3/ }));
    expect(screen.getByText("Le niveau de conseil 3 est réservé à la catégorie c.")).toBeInTheDocument();
    expect(bouton()).toBeDisabled();
  });

  it("niveau de conseil 1 : la case d'évaluation périodique est désactivée", () => {
    rendre();
    fireEvent.click(coa());
    const evaluation = screen.getByRole("checkbox", { name: "Service d'évaluation périodique souscrit" });
    expect(evaluation).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /^Niveau de conseil 2/ }));
    expect(evaluation).not.toBeDisabled();
  });

  it("catégorie c : liste des assureurs à plus de 33 %", async () => {
    declarerMock.mockResolvedValue({});
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "c", niveau_conseil: 2 });
    fireEvent.change(screen.getByLabelText("Assureur à plus de 33 %"), { target: { value: "Assureur Exemple" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByText("Assureur Exemple")).toBeInTheDocument();
    fireEvent.click(bouton());
    await waitFor(() => expect(declarerMock).toHaveBeenCalled());
    expect(declarerMock.mock.calls[0][1].assureurs_plus_33_pct).toEqual(["Assureur Exemple"]);
  });

  it("pas de liste des assureurs à plus de 33 % hors catégorie c", () => {
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1 });
    expect(screen.queryByLabelText("Assureur à plus de 33 %")).not.toBeInTheDocument();
  });

  it("mandataire d'intermédiaire : catégorie et niveau de conseil verrouillés sur le cadre", () => {
    rendre({ agrement_coa: true, categorie_courtier: "c", niveau_conseil: 3 });
    fireEvent.click(screen.getByRole("radio", { name: "Mandataire d'intermédiaire MIA" }));
    expect(screen.getByRole("radio", { name: /^Catégorie b/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /^Catégorie b/ })).toBeDisabled();
    expect(screen.getByRole("radio", { name: /^Catégorie c/ })).toBeDisabled();
    expect(screen.getByRole("radio", { name: /^Niveau de conseil 1/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /^Niveau de conseil 3/ })).toBeDisabled();
    expect(bouton()).not.toBeDisabled();
  });

  it("MIA déjà enregistré avec un autre cadre : les champs verrouillés repartent du cadre", async () => {
    declarerMock.mockResolvedValue({});
    rendre({ agrement_coa: true, categorie_orias_assurance: "mia", categorie_courtier: "c", niveau_conseil: 3 });
    expect(screen.getByRole("radio", { name: /^Catégorie b/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /^Niveau de conseil 1/ })).toBeChecked();
    expect(bouton()).not.toBeDisabled();
    fireEvent.click(bouton());
    await waitFor(() => expect(declarerMock).toHaveBeenCalled());
    expect(declarerMock.mock.calls[0][1]).toMatchObject({ categorie_courtier: "b", niveau_conseil: 1 });
  });

  it("un 422 sans détail reconnu affiche la phrase du serveur", async () => {
    const { ApiError } = await import("@/lib/api-core");
    declarerMock.mockRejectedValue(new ApiError(422, "champs_invalides", "Cadre refusé par le serveur.", {}));
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1 });
    fireEvent.click(bouton());
    expect(await screen.findByText("Cadre refusé par le serveur.")).toBeInTheDocument();
  });

  it("422 Pydantic générique avec détail non rattaché : le détail lisible s'affiche", async () => {
    const { ApiError } = await import("@/lib/api-core");
    declarerMock.mockRejectedValue(
      new ApiError(422, "champs_invalides", "Corps de requête invalide.", { "body.champ_inconnu": "valeur manquante" }),
    );
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1 });
    fireEvent.click(bouton());
    expect(await screen.findByText(/valeur manquante/)).toBeInTheDocument();
    expect(screen.queryByText("Corps de requête invalide.")).not.toBeInTheDocument();
  });

  it("un refus du serveur s'affiche sous le champ", async () => {
    const { ApiError } = await import("@/lib/api-core");
    declarerMock.mockRejectedValue(
      new ApiError(422, "champs_invalides", "Corps invalide.", { categorie_courtier: "Raison du serveur" }),
    );
    rendre({ agrement_coa: true, categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1 });
    fireEvent.click(bouton());
    expect(await screen.findByText("Raison du serveur")).toBeInTheDocument();
    expect(onFermer).not.toHaveBeenCalled();
  });
});
