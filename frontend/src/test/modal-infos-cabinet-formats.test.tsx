/**
 * La fenêtre « Informations du cabinet » contrôle les formats avant l'envoi.
 *
 * - SIREN `ABC`, ORIAS `x`, email `pasunemail`, site `pas une url`,
 *   RCP qui expire avant de commencer, adhésion en 2099, plafond nul : rien
 *   ne part, et la fiche ne passe pas « complète ». Le refus s'écrit SOUS le
 *   champ. Une valeur fausse déjà en base ne bloque pas un autre champ.
 * - Les grilles à trois colonnes ne tronquent pas chaque champ à 390 px.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ModalInfosCabinet from "@/components/administration/ModalInfosCabinet";
import type { CabinetDetail } from "@/lib/api-administration";

const BASE = {
  id: "c1",
  nom: "Boucher Patrimoine",
  statut: "actif",
  agrement_coa: true,
  agrement_carte_t: false,
  peut_creer_assureurs: false,
  reseau_id: "r1",
  reseau_nom: "Réseau Garnier",
  responsable: null,
  titulaire: null,
  nb_assureurs: 4,
  nom_commercial: null,
  forme_juridique: null,
  siren: null,
  adresse: null,
  telephone: null,
  email: null,
  code_orias: null,
  numero_cncef: null,
  rcp_assureur: null,
  rcp_numero_police: null,
  rcp_date_expiration: null,
  rcp_montant_sinistre: null,
  rcp_montant_annee: null,
  rcp_date_debut: null,
  date_adhesion: null,
  rcs: null,
  capital_social: null,
  code_naf: null,
  site_internet: null,
  categorie_courtier: null,
  niveau_conseil: null,
  liens_financiers: null,
  encaisse_des_fonds: false,
  garantie_financiere_assureur: null,
  garantie_financiere_numero: null,
  modes_remuneration: ["commission"],
  attestation_rcp: null,
  percoit_sur_commissions: false,
  mention_sur_commissions: "Mention.",
  remuneration_precision: null,
  reclamation_adresse: null,
  reclamation_email: null,
  reclamation_responsable: null,
  reclamation_procedure_url: null,
  mediateur_nom: null,
  mediateur_adresse: null,
  mediateur_email: null,
  mediateur_site: null,
  rgpd_responsable: null,
  rgpd_dpo: null,
  fiche_der: { complete: true, manquants: [] },
  equipe: [],
  modifiable: true,
  created_at: "2026-08-01T00:00:00Z",
  updated_at: "2026-08-01T00:00:00Z",
} as CabinetDetail;

const modifier = vi.fn((_id: string, _corps: unknown) => Promise.resolve(BASE));

vi.mock("@/lib/api-administration", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-administration")>();
  return {
    ...reel,
    modifierCabinetAdmin: (id: string, corps: unknown) => modifier(id, corps),
  };
});

function ouvrir(cabinet: CabinetDetail = BASE) {
  render(
    <ModalInfosCabinet cabinet={cabinet} ouvert onFerme={() => {}} onEnregistre={() => {}} />,
  );
  return within(screen.getByRole("dialog"));
}

beforeEach(() => {
  modifier.mockClear();
});

const REFUS: [string, string, RegExp][] = [
  ["SIREN", "ABC", /9 chiffres/],
  ["Code ORIAS", "x", /8 chiffres/],
  ["Email du cabinet", "pasunemail", /Adresse e-mail invalide/],
  ["Téléphone", "abc", /Numéro invalide/],
  ["Site internet", "pas une url", /Adresse web invalide/],
  ["Email du service réclamation", "@@", /Adresse e-mail invalide/],
  ["Date d'adhésion", "2099-12-31", /dans le futur/],
  ["Plafond par sinistre (€)", "0", /supérieur à 0/],
  // « ZZZ » ne passe pas jusqu'au DER.
  ["Code NAF", "ZZZ", /4 chiffres et une lettre/],
  // Le seul champ que la fiche laisserait sinon
  // partir au serveur.
  ["Capital social (€)", "-5", /au moins 0/],
];

describe("un format faux se dit sous son champ, rien ne part", () => {
  it.each(REFUS)("%s = %s", async (libelle, valeur, motif) => {
    const fenetre = ouvrir();
    const champ = fenetre.getByLabelText(libelle);
    fireEvent.change(champ, { target: { value: valeur } });
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    const message = await fenetre.findByText(motif);
    // Sous le champ : dans le même bloc que lui.
    expect(champ.closest("div")).toContainElement(message);
    expect(modifier).not.toHaveBeenCalled();
  });

  it("une RCP qui expire avant de commencer est refusée", async () => {
    const fenetre = ouvrir();
    fireEvent.change(fenetre.getByLabelText("Début de garantie RCP"), { target: { value: "2026-06-01" } });
    fireEvent.change(fenetre.getByLabelText("Expiration RCP"), { target: { value: "2026-01-01" } });
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    expect(await fenetre.findByText(/précéder la date d'expiration/)).toBeInTheDocument();
    expect(modifier).not.toHaveBeenCalled();
  });

  it("les formats justes partent", async () => {
    const fenetre = ouvrir();
    fireEvent.change(fenetre.getByLabelText("SIREN"), { target: { value: "990 000 002" } });
    fireEvent.change(fenetre.getByLabelText("Site internet"), { target: { value: "www.cabinet.fr" } });
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(modifier).toHaveBeenCalledWith("c1", { siren: "990 000 002", site_internet: "www.cabinet.fr" }),
    );
  });

  it("une valeur fausse déjà en base s'affiche et ne bloque pas un autre champ", async () => {
    const fenetre = ouvrir({ ...BASE, siren: "ABC", email: "pasunemail", date_adhesion: "2099-12-31" });
    expect(fenetre.getByLabelText("SIREN")).toHaveValue("ABC");
    fireEvent.change(fenetre.getByLabelText("Nom commercial"), { target: { value: "Boucher Patrimoine" } });
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(modifier).toHaveBeenCalledWith("c1", { nom_commercial: "Boucher Patrimoine" }),
    );
  });
});

describe("le niveau 3 est réservé à la catégorie c", () => {
  const choisir = (fenetre: ReturnType<typeof ouvrir>, champ: string, option: string) => {
    fireEvent.click(fenetre.getByLabelText(champ));
    fireEvent.click(screen.getByRole("option", { name: option }));
  };

  it("catégorie b et niveau 3 : refus sous le niveau, rien ne part", async () => {
    const fenetre = ouvrir({ ...BASE, categorie_courtier: "b", niveau_conseil: 2 });
    choisir(fenetre, "Niveau de conseil", "3 : conseil impartial");
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    const message = await fenetre.findByText(/réservé à la catégorie c/);
    expect(fenetre.getByLabelText("Niveau de conseil").closest("div")).toContainElement(message);
    expect(modifier).not.toHaveBeenCalled();
  });

  it("catégorie c et niveau 1 : refus sous le niveau, rien ne part", async () => {
    const fenetre = ouvrir({ ...BASE, categorie_courtier: "b", niveau_conseil: 2 });
    choisir(fenetre, "Catégorie de courtier", "c : analyse impartiale du marché");
    fireEvent.click(fenetre.getByLabelText("Niveau de conseil"));
    fireEvent.click(screen.getByRole("option", { name: /^1 :/ }));
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    expect(await fenetre.findByText(/catégorie c suppose le niveau de conseil 2 ou 3/)).toBeInTheDocument();
    expect(modifier).not.toHaveBeenCalled();
  });

  it("catégorie c et niveau 3 partent", async () => {
    const fenetre = ouvrir({ ...BASE, categorie_courtier: "b", niveau_conseil: 2 });
    choisir(fenetre, "Catégorie de courtier", "c : analyse impartiale du marché");
    choisir(fenetre, "Niveau de conseil", "3 : conseil impartial");
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(modifier).toHaveBeenCalledWith("c1", { categorie_courtier: "c", niveau_conseil: 3 }),
    );
  });

  it("une contradiction déjà en base ne bloque pas un autre champ", async () => {
    const fenetre = ouvrir({ ...BASE, categorie_courtier: "b", niveau_conseil: 3 });
    fireEvent.change(fenetre.getByLabelText("Nom commercial"), { target: { value: "Boucher Patrimoine" } });
    fireEvent.click(fenetre.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(modifier).toHaveBeenCalledWith("c1", { nom_commercial: "Boucher Patrimoine" }),
    );
  });

  it("la forme juridique a un nom accessible", () => {
    const fenetre = ouvrir();
    expect(fenetre.getByLabelText("Forme juridique")).toBeInTheDocument();
  });
});

describe("une colonne sous 640 px", () => {
  it("aucune grille à plusieurs colonnes sans variante responsive", () => {
    ouvrir();
    const grilles = Array.from(document.querySelectorAll("[role=dialog] .grid"));
    expect(grilles.length).toBeGreaterThan(0);
    for (const grille of grilles) {
      const classes = grille.getAttribute("class") ?? "";
      expect(classes, classes).not.toMatch(/(^|\s)grid-cols-[23](\s|$)/);
    }
  });
});

describe("les champs longs se lisent sans y entrer", () => {
  it("la précision sur la rémunération est une zone de plusieurs lignes", () => {
    const fenetre = ouvrir();
    const champ = fenetre.getByLabelText("Précision sur la rémunération");
    expect(champ.tagName).toBe("TEXTAREA");
  });

  it("l'email et le site du cabinet tiennent sur deux colonnes, pas trois", () => {
    const fenetre = ouvrir();
    const grille = fenetre.getByLabelText("Email du cabinet").closest(".grid");
    expect(grille?.className).toMatch(/\bsm:grid-cols-2\b/);
  });
});
