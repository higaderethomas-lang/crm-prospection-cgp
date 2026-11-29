/**
 * La liste des manquants (clic sur l'indicateur de complétude du menu, ligne
 * du bilan de la conformité client) mène à chaque champ indispensable encore
 * vide. La liste reste celle de `completudeBilan` : une seule définition.
 *
 * Plus de surlignage permanent des indispensables vides : le bilan se remplit
 * devant le client.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/components/crm/ControleLcbft", () => ({ ControleLcbft: () => null }));
vi.mock("@/components/crm/MarqueConformiteClient", () => ({ MarqueConformiteClient: () => null }));

import { Field } from "@/components/commun/ChampsFiche";
import { CiblesBilanContext, CibleChamp, focaliserChamp } from "@/components/commun/ChampsManquants";
import { DetailCompletude } from "@/components/crm/BadgesPilotageCgp";
import { DossierReglementaireSection } from "@/components/crm/DossierReglementaireSection";
import { completudeBilan, type FaitsBilan } from "@/lib/completude-bilan";
import * as apiReglementaire from "@/lib/api-reglementaire";
import * as apiEnveloppes from "@/lib/api-enveloppes";
import * as apiLcbft from "@/lib/api-lcbft";
import { defaultPersonne, PersonneForm } from "@/pages/FicheClient";

afterEach(cleanup);

const FAITS_VIDES: FaitsBilan = {
  personne: {}, adresse: {}, situationMatrimoniale: "",
  nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0, nbSocietes: 0,
  tmi: "",
  impotRevenu: "", capaciteEpargne: false, nbObjectifs: 0, blocsSansObjet: [],
};
/** Un couple marié dont rien n'est saisi : les clés de la seconde personne et du régime. */
const FAITS_COUPLE_VIDE: FaitsBilan = { ...FAITS_VIDES, situationMatrimoniale: "Marié(e)", regimeMatrimonial: "", personne2: {} };
/** Un bilan complet : identité, adresse, blocs « Aucun », fiscalité, objectifs. */
const FAITS_COMPLETS: FaitsBilan = {
  ...FAITS_VIDES,
  personne: { civilite: "M.", nom: "Dumont", prenom: "Raoul", dateNaissance: "1949-08-08", lieuNaissance: "New York",
    telephone: "0600000000", email: "r@x.fr", statutPro: "Salarié", profession: "Gérant" },
  adresse: { adresse: "1 rue", codePostal: "75001", ville: "Paris" }, situationMatrimoniale: "Célibataire",
  tmi: "30%", impotRevenu: "9000", capaciteEpargne: true, nbObjectifs: 1,
  blocsSansObjet: ["immobilier", "placementsInvestis", "epargneRetraite", "societes"],
};

/** Les sources de l'application, hors tests. */
const sources = (dossier: string): string[] => readdirSync(dossier, { withFileTypes: true }).flatMap((entree) => {
  const chemin = join(dossier, entree.name);
  if (entree.isDirectory()) return entree.name === "test" ? [] : sources(chemin);
  return /\.(ts|tsx)$/.test(entree.name) ? [chemin] : [];
});

describe("chaque champ indispensable a une clé qui le désigne à l'écran", () => {
  it("tous les manquants d'un bilan vide portent une clé, unique", () => {
    for (const faits of [FAITS_VIDES, FAITS_COUPLE_VIDE]) {
      const { manquants } = completudeBilan(faits);
      // 15 sur une fiche seule (plus de bloc d'actifs exigé).
      expect(manquants.length).toBeGreaterThanOrEqual(15);
      const cles = manquants.map((m) => m.cle);
      expect(cles.every((c) => typeof c === "string" && c !== "")).toBe(true);
      expect(new Set(cles).size).toBe(cles.length);
    }
  });

  it("chaque clé est posée sur la fiche, et une seule définition des indispensables existe", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
    const manquants = [...completudeBilan(FAITS_VIDES).manquants, ...completudeBilan(FAITS_COUPLE_VIDE).manquants];
    for (const { cle } of manquants) {
      /* Les champs d'identité sont posés par `PersonneForm`, pour la première
         personne (« civilite ») comme pour la seconde (« civilite2 ») : `champ={champ("civilite")}`. */
      /* Plus aucun bloc d'actifs exigé. */
      const posee = fiche.includes(`champ="${cle}"`) || fiche.includes(`cle="${cle}"`)
        || fiche.includes(`champ={champ("${cle.replace(/2$/, "")}")}`);
      expect(posee, `clé ${cle} absente de la fiche`).toBe(true);
    }
  });

  it("la seconde personne porte ses clés à elle, et seulement les siennes", () => {
    render(
      <CiblesBilanContext.Provider value>
        <PersonneForm rang="p2" person={defaultPersonne} setPerson={() => {}} />
      </CiblesBilanContext.Provider>,
    );
    expect(document.querySelector('[data-champ-bilan="dateNaissance2"]')).toBeInTheDocument();
    expect(document.querySelector('[data-champ-bilan="civilite2"]')).toBeInTheDocument();
    // Le lieu de naissance n'est exigé que de la première personne : celui de la seconde n'est jamais désigné.
    expect(document.querySelector('[data-champ-bilan="lieuNaissance"]')).toBeNull();
    expect(document.querySelector('[data-champ-bilan="dateNaissance"]')).toBeNull();
  });
});

describe("plus de surlignage permanent des indispensables vides", () => {
  it("un champ, un bloc du patrimoine et un bloc vides ne se teintent ni ne se disent fautifs", () => {
    render(
      <CiblesBilanContext.Provider value>
        <Field label="Nom" champ="nom"><input aria-label="Nom" /></Field>
        <CibleChamp cle="bloc.immobilier"><button type="button">Ajouter un bien</button></CibleChamp>
        <CibleChamp cle="objectifs"><button type="button">Ajouter</button></CibleChamp>
      </CiblesBilanContext.Provider>,
    );
    for (const cle of ["nom", "bloc.immobilier", "objectifs"]) {
      const cible = document.querySelector(`[data-champ-bilan="${cle}"]`);
      expect(cible, cle).toBeInTheDocument();
      expect(cible).not.toHaveAttribute("data-manquant");
      expect(cible?.className ?? "").not.toMatch(/marque-warning|ring-|destructive/);
    }
    expect(screen.getByLabelText("Nom")).not.toHaveAttribute("aria-invalid");
    expect(screen.queryByText("À compléter.")).toBeNull();
  });

  it("aucune source de l'application ne pose plus de marque de champ manquant", () => {
    const racine = resolve(__dirname, "..");
    const fautifs = sources(racine).filter((chemin) => /data-manquant|manquant=oui|CLASSE_CHAMP_MANQUANT|À compléter : renseignez/.test(readFileSync(chemin, "utf8")));
    expect(fautifs.map((chemin) => chemin.slice(racine.length + 1))).toEqual([]);
  });

  it("hors de la fiche (aucun contexte), un champ n'est pas désigné", () => {
    render(<Field label="Nom" champ="nom"><input /></Field>);
    expect(document.querySelector("[data-champ-bilan]")).toBeNull();
  });
});

describe("le lien vers chaque champ manquant", () => {
  it("la liste des manquants est faite de liens qui désignent le champ", () => {
    const surChoisir = vi.fn();
    render(<DetailCompletude completude={completudeBilan(FAITS_VIDES)} surChoisir={surChoisir} />);
    fireEvent.click(screen.getByRole("button", { name: /Fiscalité : TMI/ }));
    expect(surChoisir).toHaveBeenCalledWith(expect.objectContaining({ section: "fiscalite", cle: "tmi" }));
  });

  /* La pastille de l'en-tête est retirée ; les liens vivent dans le
     détail ouvert par l'indicateur du menu de gauche, seul endroit de la complétude. */
  it("depuis l'indicateur du menu de gauche, seul endroit de la complétude", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
    const menu = fiche.slice(fiche.indexOf('data-testid="completude-menu"'));
    expect(menu.indexOf("<DetailCompletude")).toBeGreaterThan(0);
    expect(menu.slice(0, menu.indexOf("</Popover>"))).toContain("allerAuChampManquant(m)");
    expect(fiche).not.toMatch(/<BadgesPilotageCgp[^>]*completude=/);
  });

  it("focaliserChamp amène le champ à l'écran et y pose le curseur", () => {
    render(
      <CiblesBilanContext.Provider value>
        <Field label="Email" champ="email"><input aria-label="Email" /></Field>
      </CiblesBilanContext.Provider>,
    );
    const defile = vi.fn();
    Element.prototype.scrollIntoView = defile;
    expect(focaliserChamp("email")).toBe(true);
    expect(screen.getByLabelText("Email")).toHaveFocus();
    expect(defile).toHaveBeenCalled();
    expect(focaliserChamp("inexistant")).toBe(false);
  });

  it("dans un groupe (adresse, code postal, ville), va au premier champ vide", () => {
    render(
      <CiblesBilanContext.Provider value>
        <CibleChamp cle="adresse">
          <input aria-label="Adresse" defaultValue="1 rue" />
          <input aria-label="Code postal" defaultValue="" />
        </CibleChamp>
      </CiblesBilanContext.Provider>,
    );
    Element.prototype.scrollIntoView = vi.fn();
    focaliserChamp("adresse");
    expect(screen.getByLabelText("Code postal")).toHaveFocus();
  });
});

/* Le pourcentage du bilan et ses manquants se lisent dans
   la phrase d'état de la ligne du bilan, lus dans la même liste ; chaque
   manquant mène à son champ. */
describe("la complétude du bilan, sur sa ligne de la conformité client", () => {
  function afficher(faits: FaitsBilan, surChoisir = vi.fn()) {
    vi.spyOn(apiEnveloppes, "listerEnveloppes").mockResolvedValue({ elements: [] });
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    vi.spyOn(apiLcbft, "lireEtatLcbft").mockResolvedValue({ client: null, historique: [], requis: false } as never);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <DossierReglementaireSection
          personneId="p1" nomPersonne="Raoul Dumont" allerAuBilan={() => {}}
          completude={completudeBilan(faits)} surChoisirManquant={surChoisir}
        />
      </QueryClientProvider>,
    );
    return surChoisir;
  }

  it("bilan complet : « Complet », aucun lien", async () => {
    afficher(FAITS_COMPLETS);
    const ligne = await screen.findByTestId("ligne-bilan_patrimonial");
    await waitFor(() => expect(ligne).toHaveTextContent("Complet · pas encore généré"));
    expect(screen.queryByTestId("manquant-bilan")).toBeNull();
  });

  it("bilan incomplet : le pourcentage, et chaque manquant mène à son champ", async () => {
    const completude = completudeBilan({ ...FAITS_COMPLETS, tmi: "", nbObjectifs: 0 });
    const surChoisir = afficher({ ...FAITS_COMPLETS, tmi: "", nbObjectifs: 0 });
    const ligne = await screen.findByTestId("ligne-bilan_patrimonial");
    await waitFor(() => expect(ligne).toHaveTextContent(`Complété à ${completude.global} % · manquent :`));
    expect(within(ligne).getAllByTestId("manquant-bilan")).toHaveLength(2);
    fireEvent.click(within(ligne).getByRole("button", { name: "au moins un objectif" }));
    expect(surChoisir).toHaveBeenCalledWith(expect.objectContaining({ section: "objectifs", cle: "objectifs" }));
    // « Compléter » mène au premier champ qui manque.
    surChoisir.mockClear();
    fireEvent.click(within(ligne).getByRole("button", { name: "Compléter Bilan patrimonial" }));
    expect(surChoisir).toHaveBeenCalledWith(completude.manquants[0]);
  });

  it("au-delà de trois manquants, la phrase se replie derrière « et n autres »", async () => {
    const completude = completudeBilan(FAITS_VIDES);
    afficher(FAITS_VIDES);
    const ligne = await screen.findByTestId("ligne-bilan_patrimonial");
    await waitFor(() => expect(within(ligne).getAllByTestId("manquant-bilan")).toHaveLength(3));
    fireEvent.click(within(ligne).getByRole("button", { name: `et ${completude.manquants.length - 3} autres` }));
    expect(within(ligne).getAllByTestId("manquant-bilan")).toHaveLength(completude.manquants.length);
  });

  it("la fiche la branche sur la même liste et le même chemin vers le champ", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
    expect(fiche).toContain("completude,");
    expect(fiche).toContain("surChoisirManquant={allerAuChampManquant}");
  });
});
