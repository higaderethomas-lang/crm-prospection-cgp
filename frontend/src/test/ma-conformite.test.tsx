/**
 * « Ma conformité » par agrément.
 *
 * Lecture seule : rendu des blocs et du score, des verdicts, des boutons
 * Charger / Remplacer (selon le statut et le droit d'écrire), de l'invite à
 * déclarer les agréments, et de l'onglet adressable par l'URL.
 * Dates de fixtures en 2000 et 2099 seulement : aucun test ne dépend du jour.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MaConformite from "@/components/conformite-cabinet/MaConformite";
import MonCabinet from "@/pages/MonCabinet";
import type { EvaluationCabinet } from "@/lib/api-conformite-cabinet";
import type { MonCabinet as MonCabinetDetail } from "@/lib/api-administration";

const CABINET_EVAL = {
  agrement_coa: true,
  agrement_carte_t: false,
  categorie_orias_assurance: "coa",
  association: "CNCEF Assurance",
  encaisse_des_fonds: false,
  agrements_declares_le: "2000-01-02T00:00:00Z",
  categorie_courtier: "b",
  niveau_conseil: 1,
  evaluation_periodique_souscrite: false,
  assureurs_plus_33_pct: [],
} as const;

function evaluation(surcharge: Partial<EvaluationCabinet> = {}): EvaluationCabinet {
  return {
    agrements: ["coa"],
    blocs: [
      {
        code: "socle",
        libelle: "Socle commun",
        conformes: 1,
        total: 2,
        lignes: [
          {
            code: "kbis", libelle: "Kbis de moins de 3 mois", statut: "manquant",
            raisons: [], piece_id: null, depose_le: null, date_expiration: null, detail: [],
          },
          {
            code: "rc_pro", libelle: "Attestation RC pro", statut: "conforme",
            raisons: [], piece_id: "p1", depose_le: "2000-01-15T10:00:00Z",
            date_expiration: "2099-12-31", detail: [],
          },
        ],
      },
      {
        code: "coa",
        libelle: "COA - Courtier en assurance",
        conformes: 0,
        total: 2,
        lignes: [
          {
            code: "rc_pro_ias", libelle: "RC pro IAS", statut: "non_conforme",
            raisons: ["Plafond par sinistre inférieur à 1 500 000 €"], piece_id: "p2",
            depose_le: "2000-02-01T10:00:00Z", date_expiration: "2099-01-01", detail: [],
          },
          {
            code: "formation_coa", libelle: "Formation continue COA", statut: "incomplet",
            raisons: [], piece_id: null, depose_le: null, date_expiration: null,
            detail: [
              { libelle: "Jean Moreau", statut: "conforme", raisons: [], piece_id: "p3", utilisateur_id: "u-moreau" },
              { libelle: "Hélène Garnier", statut: "manquant", raisons: ["0 h sur 15 h"], piece_id: null, utilisateur_id: "u-garnier" },
            ],
          },
        ],
      },
    ],
    conformes: 1,
    total: 4,
    verdict: "non_conforme",
    cabinet: { ...CABINET_EVAL },
    cadre_par_defaut: { categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1, evaluation_periodique_souscrite: false },
    mandant: { nom: "Courtage Exemple", orias: "99000001", association: "CNCEF Assurance" },
    hors_cadre: [],
    ia_disponible: true,
    ...surcharge,
  } as EvaluationCabinet;
}

let servi: EvaluationCabinet;
const lire = vi.fn((_id: string) => Promise.resolve(servi));

vi.mock("@/lib/api-conformite-cabinet", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-conformite-cabinet")>();
  return { ...reel, lireConformite: (id: string) => lire(id) };
});

function avecClient(enfant: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{enfant}</QueryClientProvider>;
}

function rendre(props: { peutEcrire: boolean; utilisateurId?: string }) {
  return render(avecClient(<MaConformite cabinetId="c1" utilisateurId="u-moreau" {...props} />));
}

beforeEach(() => {
  servi = evaluation();
  cabinetPage = CABINET_PAGE;
  autresCabinets = [];
  lire.mockClear();
});

describe("MaConformite", () => {
  it("rend le titre, le score et un bloc par agrément, sans texte explicatif", async () => {
    rendre({ peutEcrire: true });
    expect(await screen.findByText("Checklist conformité annuelle")).toBeInTheDocument();
    expect(screen.getByText("1/4")).toBeInTheDocument();
    expect(screen.queryByText(/Chargez vos documents réglementaires/)).toBeNull();
    expect(screen.getByText("COA - COURTIER EN ASSURANCE")).toBeInTheDocument();
    expect(screen.getByText("SOCLE COMMUN")).toBeInTheDocument();
    expect(screen.getByText("0/2")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Vérifier par IA/ })).toHaveLength(2);
    expect(lire).toHaveBeenCalledWith("c1");
  });

  it("un badge Non conforme porte sa raison sous le libellé", async () => {
    rendre({ peutEcrire: true });
    const ligne = (await screen.findByText("RC pro IAS")).closest("[data-ligne]") as HTMLElement;
    expect(within(ligne).getByText("Non conforme")).toBeInTheDocument();
    expect(within(ligne).getByText(/Plafond par sinistre inférieur/)).toHaveClass("typo-erreur-champ");
  });

  it("affiche les dates de dépôt et d'expiration", async () => {
    rendre({ peutEcrire: true });
    const ligne = (await screen.findByText("Attestation RC pro")).closest("[data-ligne]") as HTMLElement;
    expect(ligne).toHaveTextContent("Dépôt : 15/01/2000");
    expect(ligne).toHaveTextContent("Exp. : 31/12/2099");
    expect(within(ligne).getByText("Conforme")).toBeInTheDocument();
  });

  it("manquant -> Charger, conforme -> Remplacer", async () => {
    rendre({ peutEcrire: true });
    const manquant = (await screen.findByText("Kbis de moins de 3 mois")).closest("[data-ligne]") as HTMLElement;
    expect(within(manquant).getByText("Manquant")).toBeInTheDocument();
    expect(within(manquant).getByRole("button", { name: /Charger/ })).toBeInTheDocument();
    const conforme = screen.getByText("Attestation RC pro").closest("[data-ligne]") as HTMLElement;
    expect(within(conforme).getByRole("button", { name: /Remplacer/ })).toBeInTheDocument();
  });

  it("peutEcrire=false : aucun bouton de chargement", async () => {
    rendre({ peutEcrire: false, utilisateurId: "u-autre" });
    await screen.findByText("Checklist conformité annuelle");
    expect(screen.queryByRole("button", { name: /Charger|Remplacer/ })).toBeNull();
  });

  it("le détail par personne se déplie, et chaque personne a son geste", async () => {
    const onCharger = vi.fn();
    render(avecClient(
      <MaConformite cabinetId="c1" peutEcrire utilisateurId="u-moreau" onCharger={onCharger} />,
    ));
    const ligne = (await screen.findByText("Formation continue COA")).closest("[data-ligne]") as HTMLElement;
    expect(within(ligne).getByText("Incomplet")).toBeInTheDocument();
    expect(screen.queryByText("Hélène Garnier")).toBeNull();
    fireEvent.click(within(ligne).getByRole("button", { name: /Détail par personne/ }));
    expect(screen.getByText("Hélène Garnier")).toBeInTheDocument();
    expect(screen.getByText("0 h sur 15 h")).toHaveClass("typo-erreur-champ");
    fireEvent.click(screen.getByRole("button", { name: "Charger pour Hélène Garnier" }));
    expect(onCharger).toHaveBeenCalledWith("formation_coa", { utilisateurId: "u-garnier" });
  });

  it("une convention partenaire adresse le geste à l'assureur", async () => {
    const onCharger = vi.fn();
    const base = evaluation();
    servi = evaluation({
      blocs: [{
        code: "coa", libelle: "COA - Courtier en assurance", conformes: 0, total: 1,
        lignes: [{
          code: "conventions_partenaires", libelle: "Conventions partenaires", statut: "manquant",
          raisons: [], piece_id: null, depose_le: null, date_expiration: null,
          detail: [{ libelle: "Assureur Un", statut: "manquant", raisons: [], piece_id: null, assureur_id: "a1" }],
        }],
      }],
      cabinet: base.cabinet,
    });
    render(avecClient(<MaConformite cabinetId="c1" peutEcrire utilisateurId="u-moreau" onCharger={onCharger} />));
    const ligne = (await screen.findByText("Conventions partenaires")).closest("[data-ligne]") as HTMLElement;
    fireEvent.click(within(ligne).getByRole("button", { name: /Détail par personne/ }));
    fireEvent.click(screen.getByRole("button", { name: "Charger pour Assureur Un" }));
    expect(onCharger).toHaveBeenCalledWith("conventions_partenaires", { assureurId: "a1" });
  });

  it("formation sans personne dans le détail : Charger en tête de ligne", async () => {
    servi = evaluation({
      blocs: [{
        code: "coa", libelle: "COA - Courtier en assurance", conformes: 0, total: 1,
        lignes: [{
          code: "formation_coa", libelle: "Formation continue COA", statut: "incomplet",
          raisons: [], piece_id: null, depose_le: null, date_expiration: null, detail: [],
        }],
      }],
    });
    rendre({ peutEcrire: true });
    const ligne = (await screen.findByText("Formation continue COA")).closest("[data-ligne]") as HTMLElement;
    expect(within(ligne).getByRole("button", { name: /Charger/ })).toBeInTheDocument();
  });

  it("les lignes manquant, périmé et non conforme sont teintées en rouge léger", async () => {
    rendre({ peutEcrire: true });
    const rouge = (await screen.findByText("Kbis de moins de 3 mois")).closest(".rubrique-conformite") as HTMLElement;
    expect(rouge.style.background).toContain("--destructive");
    const vert = screen.getByText("Attestation RC pro").closest(".rubrique-conformite") as HTMLElement;
    expect(vert.style.background).toBe("");
  });

  it("un conseiller ne charge que sa propre formation", async () => {
    rendre({ peutEcrire: false, utilisateurId: "u-moreau" });
    const ligne = (await screen.findByText("Formation continue COA")).closest("[data-ligne]") as HTMLElement;
    fireEvent.click(within(ligne).getByRole("button", { name: /Détail par personne/ }));
    expect(screen.getByRole("button", { name: "Remplacer pour Jean Moreau" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Charger pour Hélène Garnier" })).toBeNull();
  });

  it("casier : la ligne par personne offre Charger à qui écrit, rien au conseiller", async () => {
    const casier = evaluation({
      blocs: [{
        code: "socle", libelle: "Socle commun", conformes: 0, total: 1,
        lignes: [{
          code: "casier_judiciaire", libelle: "Casier judiciaire", statut: "manquant",
          raisons: [], piece_id: null, depose_le: null, date_expiration: null,
          detail: [{ libelle: "Jean Moreau", statut: "manquant", raisons: [], piece_id: null, utilisateur_id: "u-moreau" }],
        }],
      }],
    });
    servi = casier;
    const onCharger = vi.fn();
    const { unmount } = render(avecClient(
      <MaConformite cabinetId="c1" peutEcrire utilisateurId="u-autre" onCharger={onCharger} />,
    ));
    const ligne = (await screen.findByText("Casier judiciaire")).closest("[data-ligne]") as HTMLElement;
    fireEvent.click(within(ligne).getByRole("button", { name: /Détail par personne/ }));
    fireEvent.click(screen.getByRole("button", { name: "Charger pour Jean Moreau" }));
    expect(onCharger).toHaveBeenCalledWith("casier_judiciaire", { utilisateurId: "u-moreau" });
    unmount();
    // Le serveur réserve le casier à l'admin et au titulaire : la
    // personne elle-même ne le dépose pas, pas de bouton voué au 403.
    rendre({ peutEcrire: false, utilisateurId: "u-moreau" });
    const ligne2 = (await screen.findByText("Casier judiciaire")).closest("[data-ligne]") as HTMLElement;
    fireEvent.click(within(ligne2).getByRole("button", { name: /Détail par personne/ }));
    expect(screen.queryByRole("button", { name: /Charger pour Jean Moreau/ })).toBeNull();
  });

  it("formation : l'année en cours s'affiche en progression dans le détail", async () => {
    servi = evaluation({
      blocs: [{
        code: "coa", libelle: "COA", conformes: 1, total: 1,
        lignes: [{
          code: "formation_coa", libelle: "Formation COA 2098 : 1 personne sur 1 à 15 h", statut: "a_renouveler",
          raisons: ["Jean Moreau : À compléter avant le 31/12"], piece_id: null, depose_le: null, date_expiration: null,
          detail: [{
            libelle: "Jean Moreau", statut: "a_renouveler", raisons: ["À compléter avant le 31/12"],
            piece_id: null, utilisateur_id: "u-moreau", progression: "2099 : 6 h sur 15 h",
          }],
        }],
      }],
    });
    rendre({ peutEcrire: true });
    const ligne = (await screen.findByText(/Formation COA 2098/)).closest("[data-ligne]") as HTMLElement;
    fireEvent.click(within(ligne).getByRole("button", { name: /Détail par personne/ }));
    expect(within(ligne).getByText("2099 : 6 h sur 15 h")).toHaveClass("text-muted-foreground");
  });

  it("Vérifier par IA relance la lecture, sans autre appel", async () => {
    rendre({ peutEcrire: true });
    const boutons = await screen.findAllByRole("button", { name: /Vérifier par IA/ });
    fireEvent.click(boutons[0]);
    await waitFor(() => expect(lire).toHaveBeenCalledTimes(2));
  });

  it("sans clé Mistral : Vérifier par IA se dit désactivé et ne relance rien", async () => {
    servi = evaluation({ ia_disponible: false });
    rendre({ peutEcrire: true });
    const boutons = await screen.findAllByRole("button", { name: /Vérifier par IA \(désactivé\)/ });
    expect(boutons[0]).toBeDisabled();
    expect(boutons[0]).toHaveAttribute("title", expect.stringMatching(/aucune clé Mistral/));
    expect(screen.getByText(/Lecture des pièces par IA désactivée/)).toBeInTheDocument();
    fireEvent.click(boutons[0]);
    expect(lire).toHaveBeenCalledTimes(1);
  });

  it("verdict a_declarer : invite à déclarer les agréments", async () => {
    servi = evaluation({ verdict: "a_declarer", agrements: [], blocs: [], conformes: 0, total: 0 });
    rendre({ peutEcrire: true });
    expect(await screen.findByText(/Déclarez vos agréments/)).toBeInTheDocument();
  });
});

/* L'onglet vit dans l'URL, la page porte l'en-tête et les tuiles. */
const CABINET_PAGE = {
  id: "c1",
  nom: "Moreau Courtage",
  statut: "actif",
  agrement_coa: true,
  agrement_carte_t: false,
  categorie_courtier: "b",
  niveau_conseil: 1,
  association: "CNCEF Assurance",
  code_orias: "12065123",
  numero_cncef: "E009876",
  rcp_date_expiration: "2099-12-31",
  modes_remuneration: ["commission"],
  mention_sur_commissions: "Mention.",
  percoit_sur_commissions: false,
  equipe: [],
  modifiable: true,
  mon_role: "titulaire",
  fiche_der: { complete: true, manquants: [] },
  forme_juridique: null,
  siren: null,
} as unknown as MonCabinetDetail;

let cabinetPage: MonCabinetDetail = CABINET_PAGE;
let autresCabinets: MonCabinetDetail[] = [];

vi.mock("@/hooks/useMoi", () => ({
  useMoi: () => ({ data: { id: "u-moreau", role_global: null }, isPending: false }),
  useEstAdminGroupe: () => ({ estAdmin: false, chargement: false }),
}));
vi.mock("@/lib/api-administration", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-administration")>();
  return { ...reel, mesCabinets: () => Promise.resolve({ elements: [cabinetPage, ...autresCabinets] }) };
});
vi.mock("@/components/administration/MesAssureurs", () => ({
  default: () => <p>Contenu assureurs</p>,
}));

function Emplacement() {
  const l = useLocation();
  return <p data-testid="emplacement">{l.pathname + l.search}</p>;
}

function page(url: string) {
  return render(avecClient(
    <MemoryRouter initialEntries={[url]}>
      <MonCabinet />
      <Emplacement />
    </MemoryRouter>,
  ));
}

describe("Mon cabinet : onglets, en-tête et tuiles", () => {
  it("?onglet=conformite ouvre l'onglet Ma conformité", async () => {
    page("/mon-cabinet?onglet=conformite");
    expect(await screen.findByText("Checklist conformité annuelle")).toBeInTheDocument();
  });

  it("?cabinet= sélectionne ce cabinet parmi les siens (lien de la cloche)", async () => {
    autresCabinets = [{ ...CABINET_PAGE, id: "c2", nom: "Gestion Exemple" } as MonCabinetDetail];
    page("/mon-cabinet?onglet=conformite&cabinet=c2");
    expect(await screen.findByText("Checklist conformité annuelle")).toBeInTheDocument();
    await waitFor(() => expect(lire).toHaveBeenCalledWith("c2"));
    expect(lire).not.toHaveBeenCalledWith("c1");
  });

  it("?cabinet= inconnu : le premier cabinet, sans erreur", async () => {
    page("/mon-cabinet?onglet=conformite&cabinet=inconnu");
    expect(await screen.findByText("Checklist conformité annuelle")).toBeInTheDocument();
    expect(lire).toHaveBeenCalledWith("c1");
  });

  it("sans paramètre, l'onglet Mon cabinet ; changer d'onglet écrit l'URL", async () => {
    page("/mon-cabinet");
    expect(await screen.findByText("Informations du cabinet")).toBeInTheDocument();
    expect(screen.queryByText("Checklist conformité annuelle")).toBeNull();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Mes assureurs" }), { button: 0 });
    expect(await screen.findByText("Contenu assureurs")).toBeInTheDocument();
    expect(screen.getByTestId("emplacement")).toHaveTextContent("?onglet=assureurs");
  });

  it("un onglet inconnu retombe sur Mon cabinet", async () => {
    page("/mon-cabinet?onglet=nimporte");
    expect(await screen.findByText("Informations du cabinet")).toBeInTheDocument();
  });

  it("en-tête : agréments, catégorie et niveau de conseil, verdict, tuiles", async () => {
    page("/mon-cabinet");
    expect(await screen.findByText("Non conforme")).toBeInTheDocument();
    expect(screen.getByText("Catégorie b · Niveau de conseil 1")).toBeInTheDocument();
    // Détenu : plein ; non détenu : barré.
    expect(screen.getByText("COA")).toHaveClass("marque-badge-info");
    // Trois pastilles, CIF en tête ; pas d'IOBSP.
    expect(screen.getByText("CIF")).toHaveClass("line-through");
    expect(screen.getByText("Carte T")).toHaveClass("line-through");
    expect(screen.queryByText("IOBSP")).toBeNull();
    const pastilles = screen.getAllByText(/^(CIF|COA|Carte T)$/).filter((e) => e.classList.contains("marque-badge"));
    expect(pastilles.map((e) => e.textContent)).toEqual(["CIF", "COA", "Carte T"]);
    expect(screen.getAllByText("Code ORIAS").length).toBeGreaterThan(0);
    expect(screen.getAllByText("12065123").length).toBeGreaterThan(0);
    expect(screen.getByText("N° association")).toBeInTheDocument();
    expect(screen.getAllByText("E009876").length).toBeGreaterThan(0);
    expect(screen.getByText("Conformité")).toBeInTheDocument();
    expect(screen.getByText("1/4")).toBeInTheDocument();
    expect(screen.getByText("Exp. RC pro")).toBeInTheDocument();
    expect(screen.getAllByText("31/12/2099").length).toBeGreaterThan(0);
  });

  it("À traiter : n et les lignes à renouveler, avec leur échéance", async () => {
    servi = evaluation({
      blocs: [{
        code: "socle", libelle: "Socle commun", conformes: 0, total: 2,
        lignes: [
          { code: "kbis", libelle: "Kbis de moins de 3 mois", statut: "a_renouveler", raisons: [], piece_id: "p9", depose_le: null, date_expiration: "2099-02-01", detail: [] },
          { code: "statuts", libelle: "Statuts", statut: "conforme", raisons: [], piece_id: "p8", depose_le: null, date_expiration: null, detail: [] },
          { code: "rc_pro", libelle: "RC pro", statut: "a_renouveler", raisons: [], piece_id: "p7", depose_le: null, date_expiration: "2099-03-01", detail: [] },
        ],
      }],
    });
    page("/mon-cabinet");
    expect(await screen.findByText("À traiter : 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Kbis de moins de 3 mois (01/02/2099)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "RC pro (01/03/2099)" })).toBeInTheDocument();
  });

  it("tout conforme : pas de compteur À traiter", async () => {
    servi = evaluation({ verdict: "conforme", blocs: [{
      code: "socle", libelle: "Socle commun", conformes: 1, total: 1,
      lignes: [{ code: "statuts", libelle: "Statuts", statut: "conforme", raisons: [], piece_id: "p8", depose_le: null, date_expiration: null, detail: [] }],
    }] });
    page("/mon-cabinet");
    await screen.findByText("Conforme");
    expect(screen.queryByText(/À traiter/)).toBeNull();
  });

  it("date RC pro absente : tiret, pas de rouge", async () => {
    cabinetPage = { ...CABINET_PAGE, rcp_date_expiration: null } as MonCabinetDetail;
    // Ni sur la fiche ni sur la ligne RC pro (manquante) de l'évaluation.
    servi = evaluation({ blocs: [] });
    page("/mon-cabinet");
    const tuile = (await screen.findByText("Exp. RC pro")).closest("div") as HTMLElement;
    const valeur = within(tuile).getByText("-");
    expect(valeur).not.toHaveClass("text-destructive");
  });

  it("date RC pro absente sur la fiche : l'échéance calculée de la ligne RC pro", async () => {
    cabinetPage = { ...CABINET_PAGE, rcp_date_expiration: null } as MonCabinetDetail;
    servi = evaluation({
      blocs: [{
        code: "socle", libelle: "Socle commun", conformes: 1, total: 1,
        lignes: [{
          code: "rc_pro", libelle: "Attestation RC pro", statut: "conforme", raisons: [],
          piece_id: "p1", depose_le: null, date_expiration: "2098-07-14", detail: [],
        }],
      }],
    });
    page("/mon-cabinet");
    const tuile = (await screen.findByText("Exp. RC pro")).closest("div") as HTMLElement;
    expect(await within(tuile).findByText("14/07/2098")).toBeInTheDocument();
  });

  it("cabinet CIF : la pastille CIF est pleine", async () => {
    servi = evaluation({ cabinet: { ...CABINET_EVAL, agrement_cif: true, association_cif: "cncef", conseil_cif_independant: false } as unknown as EvaluationCabinet["cabinet"] });
    page("/mon-cabinet");
    await screen.findByText("Non conforme");
    expect(screen.getByText("CIF")).toHaveClass("marque-badge-info");
  });

  it("titulaire : « Modifier mes statuts » rouvre la déclaration et son rappel", async () => {
    page("/mon-cabinet");
    fireEvent.click(await screen.findByRole("button", { name: "Modifier mes statuts" }));
    expect(await screen.findByRole("dialog", { name: "Déclarer vos agréments" })).toBeInTheDocument();
    expect(screen.getByText(/fait passer les DER et lettres de mission déjà signés « à mettre à jour »/)).toBeInTheDocument();
  });

  it("verdict a_declarer : badge À déclarer", async () => {
    servi = evaluation({ verdict: "a_declarer", agrements: [], blocs: [], conformes: 0, total: 0 });
    page("/mon-cabinet");
    expect(await screen.findByText("À déclarer")).toBeInTheDocument();
  });
});
