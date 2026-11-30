/**
 * Le statut CIF à l'écran.
 *
 * - « Modifier mes statuts » : le titulaire et l'admin groupe, jamais
 *   l'assistante (le serveur la refuse, 403).
 * - Documents du client : un cabinet COA seul ne voit ni conditions de
 *   mission, ni lettre CIF, ni convention RTO ; un cabinet CIF règle les
 *   conditions de la mission (pré-remplies du cabinet) avant la lettre, et
 *   se voit proposer la convention RTO.
 * - « À mettre à jour » : un badge, jamais un blocage, sur le document et
 *   dans le suivi des signatures.
 * - « Informations du cabinet » : sections Mission CIF et Convention RTO pour
 *   un cabinet CIF seulement.
 * Dates de fixtures en 2000 et 2099 seulement.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ModalInfosCabinet from "@/components/administration/ModalInfosCabinet";
import { DocumentsCifClient } from "@/components/crm/DocumentsCifClient";
import { DossierReglementaireSection } from "@/components/crm/DossierReglementaireSection";
import * as apiEnveloppes from "@/lib/api-enveloppes";
import * as apiLcbft from "@/lib/api-lcbft";
import MonCabinet from "@/pages/MonCabinet";
import SuiviSignatures from "@/pages/SuiviSignatures";
import type { CabinetDetail, MonCabinet as MonCabinetDetail } from "@/lib/api-administration";
import type { EvaluationCabinet } from "@/lib/api-conformite-cabinet";
import * as apiReglementaire from "@/lib/api-reglementaire";
import type { DocumentGenere, MissionCifClient } from "@/lib/api-reglementaire";
import type { LigneSuiviSignature } from "@/lib/api-suivi-signatures";
import { SANS_SIGNATURE } from "./fixtures";

/* --- Mocks ------------------------------------------------------------- */

let roleGlobal: "admin_groupe" | null = null;
vi.mock("@/hooks/useMoi", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/hooks/useMoi")>();
  return {
    ...reel,
    useMoi: () => ({ data: { id: "u1", role_global: roleGlobal }, isPending: false }),
    useEstAdminGroupe: () => ({ estAdmin: roleGlobal === "admin_groupe", chargement: false }),
  };
});

let cabinetPage: MonCabinetDetail;
const modifier = vi.fn((_id: string, _corps: unknown) => Promise.resolve(cabinetPage));
vi.mock("@/lib/api-administration", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-administration")>();
  return {
    ...reel,
    mesCabinets: () => Promise.resolve({ elements: [cabinetPage] }),
    modifierCabinetAdmin: (id: string, corps: unknown) => modifier(id, corps),
  };
});

let evaluation: EvaluationCabinet;
vi.mock("@/lib/api-conformite-cabinet", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-conformite-cabinet")>();
  return { ...reel, lireConformite: () => Promise.resolve(evaluation) };
});
vi.mock("@/components/administration/MesAssureurs", () => ({ default: () => <p>Contenu assureurs</p> }));
vi.mock("@/components/crm/ControleLcbft", () => ({ ControleLcbft: () => null }));
vi.mock("@/components/crm/MarqueConformiteClient", () => ({ MarqueConformiteClient: () => null }));

const lireSuivi = vi.fn();
vi.mock("@/lib/api-suivi-signatures", () => ({
  lireSuiviSignatures: (v: unknown) => lireSuivi(v),
  relancerSignature: vi.fn(),
}));

/* --- Fixtures ---------------------------------------------------------- */

const CONDITIONS_CABINET = {
  mode_remuneration: "honoraires", honoraires_montant: "900 € HT", duree_mois: 12, suivi_periodique: true,
} as const;

const CABINET = {
  id: "c1", nom: "Moreau Patrimoine", statut: "actif", reseau_id: "r1",
  agrement_cif: false, agrement_coa: true, agrement_carte_t: false,
  categorie_courtier: "b", niveau_conseil: 1, code_orias: "12065123", numero_cncef: null,
  rcp_date_expiration: "2099-12-31", modes_remuneration: ["commission"],
  mention_sur_commissions: "Mention.", percoit_sur_commissions: false, encaisse_des_fonds: false,
  fiche_der: { complete: true, manquants: [] }, forme_juridique: null, siren: null,
  capital_social: null, rcp_montant_sinistre: null, rcp_montant_annee: null,
  modifiable: true, mon_role: "titulaire",
  conditions_mission_cif: null, rto_remuneration: null, rto_bareme: [],
} as unknown as MonCabinetDetail;

function evaluer(cabinet: Partial<EvaluationCabinet["cabinet"]> = {}): EvaluationCabinet {
  return {
    agrements: ["coa"], blocs: [], conformes: 0, total: 0, verdict: "conforme",
    cabinet: {
      agrement_cif: false, association_cif: null, numero_adherent_cif: null, conseil_cif_independant: null,
      agrement_coa: true, agrement_carte_t: false, categorie_orias_assurance: "coa", association: null,
      encaisse_des_fonds: false, categorie_courtier: "b", niveau_conseil: 1,
      evaluation_periodique_souscrite: false, assureurs_plus_33_pct: [],
      agrements_declares_le: "2000-01-02T00:00:00Z", ...cabinet,
    },
    cadre_par_defaut: { categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1, evaluation_periodique_souscrite: false },
    mandant: null, hors_cadre: [], ia_disponible: true,
  };
}

function mission(surcharge: Partial<MissionCifClient> = {}): MissionCifClient {
  return {
    cabinet_cif: true, conseil_cif_independant: false,
    conditions_cabinet: { ...CONDITIONS_CABINET }, conditions_client: null, ...surcharge,
  };
}

function document(surcharge: Partial<DocumentGenere> = {}): DocumentGenere {
  return {
    id: "d1", personne_id: "p1", type: "lettre_mission", contenu_html: null, statut: "signe",
    genere_le: "2000-03-01T09:00:00Z", finalise_le: "2000-03-01T10:00:00Z", signe_le: "2000-03-02",
    ...SANS_SIGNATURE, ...surcharge,
  };
}

function avecClient(enfant: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}><MemoryRouter>{enfant}</MemoryRouter></QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  roleGlobal = null;
  cabinetPage = CABINET;
  evaluation = evaluer();
  modifier.mockClear();
  lireSuivi.mockReset();
});

/* --- Mon cabinet ------------------------------------------------------- */

describe("Mon cabinet : « Modifier mes statuts »", () => {
  it("absent pour l'assistante", async () => {
    cabinetPage = { ...CABINET, mon_role: "assistante" } as MonCabinetDetail;
    avecClient(<MonCabinet />);
    expect(await screen.findByText("Conforme")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Modifier mes statuts" })).toBeNull();
  });

  it("présent pour le titulaire", async () => {
    avecClient(<MonCabinet />);
    expect(await screen.findByRole("button", { name: "Modifier mes statuts" })).toBeInTheDocument();
  });

  it("présent pour l'admin groupe sans rattachement", async () => {
    roleGlobal = "admin_groupe";
    cabinetPage = { ...CABINET, mon_role: null } as unknown as MonCabinetDetail;
    avecClient(<MonCabinet />);
    expect(await screen.findByRole("button", { name: "Modifier mes statuts" })).toBeInTheDocument();
  });
});

/* --- Documents du client ----------------------------------------------- */

describe("Documents CIF du client", () => {
  it("cabinet COA seul : ni conditions de mission, ni lettre CIF, ni convention RTO", async () => {
    const lire = vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission());
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [], cabinet_cif: false });
    avecClient(<DocumentsCifClient personneId="p1" cabinetCif={false} />);
    await new Promise((r) => setTimeout(r, 50));
    // Rien de lu de plus : un cabinet COA seul garde ses requêtes d'avant.
    expect(lire).not.toHaveBeenCalled();
    expect(screen.queryByTestId("documents-cif")).toBeNull();
    expect(screen.queryByText("Convention de réception-transmission d'ordres")).toBeNull();
    expect(screen.queryByText("Conditions de la mission")).toBeNull();
  });

  it("cabinet CIF : la convention RTO et la lettre de mission se proposent", async () => {
    vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission());
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    avecClient(<DocumentsCifClient personneId="p1" cabinetCif />);
    // Les deux cartes chargées (la liste lue), chacune propose de générer.
    await waitFor(() => expect(screen.getAllByRole("button", { name: /Générer/ })).toHaveLength(2));
    expect(screen.getByText("Convention de réception-transmission d'ordres")).toBeInTheDocument();
    expect(screen.getByText("Lettre de mission")).toBeInTheDocument();
  });

  it("les conditions partent de celles du cabinet et s'enregistrent pour le client", async () => {
    vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission());
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    const enregistrer = vi.spyOn(apiReglementaire, "enregistrerMissionCif").mockImplementation(
      (_p, conditions) => Promise.resolve(mission({ conditions_client: conditions })),
    );
    avecClient(<DocumentsCifClient personneId="p1" cabinetCif />);
    const section = await screen.findByRole("region", { name: "Conditions de la mission" });
    expect(within(section).getByText(/Reprises de la fiche du cabinet/)).toBeInTheDocument();
    expect(within(section).getByLabelText("Mode de rémunération")).toHaveValue("honoraires");
    expect(within(section).getByLabelText("Montant des honoraires")).toHaveValue("900 € HT");
    expect(within(section).getByLabelText("Durée (mois)")).toHaveValue("12");
    expect(within(section).getByRole("checkbox", { name: "Suivi périodique" })).toBeChecked();

    fireEvent.change(within(section).getByLabelText("Montant des honoraires"), { target: { value: "1 500 € HT" } });
    fireEvent.change(within(section).getByLabelText("Durée (mois)"), { target: { value: "24" } });
    fireEvent.click(within(section).getByRole("checkbox", { name: "Suivi périodique" }));
    fireEvent.click(within(section).getByRole("button", { name: "Enregistrer les conditions" }));
    await waitFor(() => expect(enregistrer).toHaveBeenCalledWith("p1", {
      mode_remuneration: "honoraires", honoraires_montant: "1 500 € HT", duree_mois: 24, suivi_periodique: false,
    }));
    expect(await within(section).findByText(/la lettre de mission les reprendra/)).toBeInTheDocument();
  });

  it("conseil indépendant : hors honoraires, l'enregistrement est refusé avant l'envoi", async () => {
    vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission({ conseil_cif_independant: true }));
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    avecClient(<DocumentsCifClient personneId="p1" cabinetCif />);
    const section = await screen.findByRole("region", { name: "Conditions de la mission" });
    fireEvent.change(within(section).getByLabelText("Mode de rémunération"), { target: { value: "mixte" } });
    expect(within(section).getByText("Un conseil indépendant n'est rémunéré que par honoraires.")).toBeInTheDocument();
    expect(within(section).getByRole("button", { name: "Enregistrer les conditions" })).toBeDisabled();
  });

  it("avec des honoraires, le montant est requis ; des commissions s'en passent", async () => {
    vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission());
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    const enregistrer = vi.spyOn(apiReglementaire, "enregistrerMissionCif").mockImplementation(
      (_p, conditions) => Promise.resolve(mission({ conditions_client: conditions })),
    );
    avecClient(<DocumentsCifClient personneId="p1" cabinetCif />);
    const section = await screen.findByRole("region", { name: "Conditions de la mission" });
    const bouton = within(section).getByRole("button", { name: "Enregistrer les conditions" });
    fireEvent.change(within(section).getByLabelText("Montant des honoraires"), { target: { value: "  " } });
    expect(within(section).getByText("Le montant des honoraires est requis avec des honoraires.")).toBeInTheDocument();
    expect(bouton).toBeDisabled();
    fireEvent.change(within(section).getByLabelText("Mode de rémunération"), { target: { value: "mixte" } });
    expect(bouton).toBeDisabled();
    fireEvent.change(within(section).getByLabelText("Mode de rémunération"), { target: { value: "commissions" } });
    expect(within(section).queryByText("Le montant des honoraires est requis avec des honoraires.")).toBeNull();
    expect(bouton).not.toBeDisabled();
    fireEvent.click(bouton);
    await waitFor(() => expect(enregistrer).toHaveBeenCalledWith("p1", {
      mode_remuneration: "commissions", honoraires_montant: "", duree_mois: 12, suivi_periodique: true,
    }));
  });

  it("une lettre de mission signée avant un changement de statut porte le badge « À mettre à jour »", async () => {
    vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission());
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [document({ a_mettre_a_jour: true })],
    });
    avecClient(<DocumentsCifClient personneId="p1" cabinetCif />);
    expect(await screen.findByText("À mettre à jour")).toBeInTheDocument();
  });
});

describe("Conformité client : les documents selon le statut du cabinet", () => {
  function afficher(liste: { elements: DocumentGenere[]; cabinet_cif?: boolean }) {
    vi.spyOn(apiEnveloppes, "listerEnveloppes").mockResolvedValue({ elements: [] });
    vi.spyOn(apiLcbft, "lireEtatLcbft").mockResolvedValue({ client: null, historique: [], requis: false } as never);
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue(liste);
    const lire = vi.spyOn(apiReglementaire, "lireMissionCif").mockResolvedValue(mission());
    avecClient(
      <DossierReglementaireSection personneId="p1" nomPersonne="Henri Bertin" allerAuDER={() => {}} allerAuBilan={() => {}} />,
    );
    return lire;
  }

  it("cabinet COA seul : la convention RTO n'est pas proposée, rien de plus n'est lu", async () => {
    const lire = afficher({ elements: [], cabinet_cif: false });
    await screen.findByTestId("ligne-der");
    await waitFor(() => expect(screen.getByTestId("ligne-der")).toHaveTextContent("Pas encore généré"));
    expect(screen.queryByText("Convention de réception-transmission d'ordres")).toBeNull();
    expect(screen.queryByText("Conditions de la mission")).toBeNull();
    expect(lire).not.toHaveBeenCalled();
  });

  it("cabinet CIF : conditions de la mission, lettre et convention RTO sous les documents", async () => {
    afficher({ elements: [], cabinet_cif: true });
    expect(await screen.findByRole("region", { name: "Conditions de la mission" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Convention de réception-transmission d'ordres")).toBeInTheDocument());
  });

  it("un DER signé avant un changement de statut porte le badge, sans perdre son geste", async () => {
    afficher({
      elements: [document({ id: "der1", type: "der", a_mettre_a_jour: true })],
      cabinet_cif: false,
    });
    const ligne = await screen.findByTestId("ligne-der");
    await waitFor(() => expect(within(ligne).getByText("À mettre à jour")).toBeInTheDocument());
    expect(ligne).toHaveTextContent("Signé le");
    expect(within(ligne).getByRole("button", { name: /^Télécharger/ })).not.toBeDisabled();
  });
});

/* --- Suivi des signatures ---------------------------------------------- */

function ligne(s: Partial<LigneSuiviSignature> = {}): LigneSuiviSignature {
  return {
    document_id: "d1", type: "der", libelle: "Document d'entrée en relation (DER)",
    personne: { id: "p1", nom: "Charpentier", prenom: "Hélène", statut: "client", nature: "physique" },
    conseiller_nom: "Claire MARTIN", enveloppe_id: null, envoyee_le: "2000-03-01T09:00:00Z",
    signe_le: "2000-03-02", date_limite: null, en_retard: false, nb_signataires: 1, nb_signes: 1,
    derniere_relance_le: null, jours_sans_reponse: null, a_relancer: false, a_mettre_a_jour: true, ...s,
  };
}

describe("Suivi des signatures : « À mettre à jour »", () => {
  it("un onglet liste les documents à refaire signer, avec leur badge", async () => {
    lireSuivi.mockImplementation((vue: string) => Promise.resolve(vue === "a_mettre_a_jour"
      ? { elements: [ligne()], total: 1, nb_a_relancer: 0 }
      : { elements: [], total: 0, nb_a_relancer: 0 }));
    avecClient(<SuiviSignatures />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "À mettre à jour" }), { button: 0 });
    await waitFor(() => expect(lireSuivi).toHaveBeenCalledWith("a_mettre_a_jour"));
    const [l] = await screen.findAllByTestId("ligne-signature");
    expect(within(l).getByText("À mettre à jour")).toBeInTheDocument();
    expect(within(l).getByText("Document d'entrée en relation (DER)")).toBeInTheDocument();
  });

  it("le badge se lit aussi dans les autres vues, sans retirer la relance", async () => {
    lireSuivi.mockResolvedValue({
      elements: [ligne({ enveloppe_id: "e1", signe_le: null, jours_sans_reponse: 8, a_relancer: true })],
      total: 1, nb_a_relancer: 1,
    });
    avecClient(<SuiviSignatures />);
    const [l] = await screen.findAllByTestId("ligne-signature");
    expect(within(l).getByText("À mettre à jour")).toBeInTheDocument();
    expect(within(l).getByRole("button", { name: /Relancer/ })).not.toBeDisabled();
  });
});

/* --- Informations du cabinet ------------------------------------------- */

/** Tous les champs texte de la fiche, vides : seul ce qui change part. */
const TEXTES_VIDES = Object.fromEntries([
  "nom_commercial", "forme_juridique", "siren", "rcs", "code_naf", "adresse", "telephone", "email",
  "site_internet", "code_orias", "numero_cncef", "date_adhesion", "rcp_assureur", "rcp_numero_police",
  "rcp_date_expiration", "rcp_date_debut", "garantie_financiere_assureur", "garantie_financiere_numero",
  "remuneration_precision", "liens_financiers", "reclamation_adresse", "reclamation_email",
  "reclamation_responsable", "reclamation_procedure_url", "mediateur_nom", "mediateur_adresse",
  "mediateur_email", "mediateur_site", "rgpd_responsable", "rgpd_dpo",
].map((champ) => [champ, null]));

function modale(cabinet: Partial<CabinetDetail>) {
  return render(
    <ModalInfosCabinet
      cabinet={{ ...CABINET, ...TEXTES_VIDES, ...cabinet } as CabinetDetail}
      ouvert onFerme={vi.fn()} onEnregistre={vi.fn()}
    />,
  );
}

describe("Informations du cabinet : Mission CIF et Convention RTO", () => {
  it("cabinet COA seul : ni Mission CIF ni Convention RTO", () => {
    modale({});
    expect(screen.queryByRole("region", { name: "Mission CIF" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Convention RTO" })).toBeNull();
  });

  it("cabinet CIF : les conditions par défaut et le barème partent dans le PATCH", async () => {
    modale({ agrement_cif: true, conseil_cif_independant: false });
    const missionCif = screen.getByRole("region", { name: "Mission CIF" });
    fireEvent.change(within(missionCif).getByLabelText("Mode de rémunération"), { target: { value: "mixte" } });
    fireEvent.change(within(missionCif).getByLabelText("Montant des honoraires"), { target: { value: "900 € HT" } });
    fireEvent.change(within(missionCif).getByLabelText("Durée (mois)"), { target: { value: "12" } });
    fireEvent.click(within(missionCif).getByRole("checkbox", { name: "Suivi périodique" }));

    const rto = screen.getByRole("region", { name: "Convention RTO" });
    fireEvent.change(within(rto).getByLabelText("Rémunération de la RTO"), { target: { value: "honoraires" } });
    fireEvent.click(within(rto).getByRole("button", { name: "Ajouter une ligne" }));
    fireEvent.change(within(rto).getByLabelText("Libellé de la ligne 1"), { target: { value: "Ordre de rachat" } });
    fireEvent.change(within(rto).getByLabelText("Montant de la ligne 1"), { target: { value: "25 € par ordre" } });
    // Une ligne laissée vide ne s'enregistre pas.
    fireEvent.click(within(rto).getByRole("button", { name: "Ajouter une ligne" }));

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(modifier).toHaveBeenCalledTimes(1));
    expect(modifier).toHaveBeenCalledWith("c1", {
      conditions_mission_cif: {
        mode_remuneration: "mixte", honoraires_montant: "900 € HT", duree_mois: 12, suivi_periodique: true,
      },
      rto_remuneration: "honoraires",
      rto_bareme: [{ libelle: "Ordre de rachat", montant: "25 € par ordre" }],
    });
  });

  it("conseil indépendant hors honoraires : rien ne part", async () => {
    modale({ agrement_cif: true, conseil_cif_independant: true });
    const missionCif = screen.getByRole("region", { name: "Mission CIF" });
    fireEvent.change(within(missionCif).getByLabelText("Mode de rémunération"), { target: { value: "commissions" } });
    fireEvent.change(within(missionCif).getByLabelText("Durée (mois)"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText(/un conseil indépendant n'est rémunéré que par honoraires/)).toBeInTheDocument();
    expect(modifier).not.toHaveBeenCalled();
  });

  it("conditions incomplètes : refusées avant l'envoi", async () => {
    modale({ agrement_cif: true, conseil_cif_independant: false });
    const missionCif = screen.getByRole("region", { name: "Mission CIF" });
    fireEvent.change(within(missionCif).getByLabelText("Mode de rémunération"), { target: { value: "honoraires" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText(/Mission CIF : renseignez le mode de rémunération/)).toBeInTheDocument();
    expect(modifier).not.toHaveBeenCalled();
  });
});
