/**
 * Le plafond d'épargne retraite lu sur l'avis d'imposition SE VOIT : extrait
 * puis affiché nulle part, il ne servirait à rien.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import {
  PlafondEpargneRetraiteCard, plafondDuDernierAvis, proposerPlafondsDeLAvis,
} from "@/components/crm/PlafondEpargneRetraiteCard";
import * as api from "@/lib/api";
import type { PropositionExtraction } from "@/lib/api-types";

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function proposition(
  surcharges: Partial<PropositionExtraction> = {},
): PropositionExtraction {
  return {
    id: "prop1",
    piece_id: "avis2025",
    nom_fichier: "avis.pdf",
    champ: "plafond_epargne_retraite",
    champ_cible: false,
    valeur: "6240",
    statut: "proposee",
    cree_le: "2026-08-17T10:00:00Z",
    traite_le: null,
    ...surcharges,
  };
}

const AVIS_2024 = [
  proposition(),
  proposition({ id: "p2", champ: "plafond_epargne_retraite_declarant_2", valeur: "4125" }),
  proposition({ id: "p3", champ: "annee_revenus", valeur: "2024" }),
  proposition({ id: "p4", champ: "date_etablissement", valeur: "2025-07-25" }),
];
/* Le détail du tableau de l'avis, année par année
   (6 240 = 1 000 + 0 + 1 240 + 4 000 ; 4 125 = 4 125 de l'année). */
const DETAIL_1 = proposition({ id: "d1", champ: "plafond_epargne_retraite_par_annee", valeur: '{"2022": "1000", "2023": "0", "2024": "1240", "2025": "4000"}' });
const DETAIL_2 = proposition({ id: "d2", champ: "plafond_epargne_retraite_par_annee_declarant_2", valeur: '{"2025": "4125"}' });
const AVIS_2024_DETAILLE = [...AVIS_2024, DETAIL_1, DETAIL_2];

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("plafondDuDernierAvis", () => {
  it("retient le plafond et le date par les lignes de LA MÊME pièce", () => {
    expect(plafondDuDernierAvis(AVIS_2024)).toEqual({
      declarant1: "6240",
      declarant2: "4125",
      anneeRevenus: "2024",
      dateEtablissement: "2025-07-25",
      detail1: null,
      detail2: null,
    });
  });

  it("un avis plus ancien ne date jamais le plus récent", () => {
    /* Les propositions arrivent les plus récentes d'abord : le plafond
       retenu est celui de l'avis récent, et son millésime doit venir de
       CETTE pièce, pas de l'ancienne restée en dessous. */
    const lu = plafondDuDernierAvis([
      proposition({ piece_id: "recent", valeur: "6240" }),
      proposition({ id: "a1", piece_id: "recent", champ: "annee_revenus", valeur: "2024" }),
      proposition({ id: "v1", piece_id: "vieux", valeur: "5100" }),
      proposition({ id: "a2", piece_id: "vieux", champ: "annee_revenus", valeur: "2022" }),
    ]);
    expect(lu?.declarant1).toBe("6240");
    expect(lu?.anneeRevenus).toBe("2024");
  });

  it("une lecture REFUSÉE par le CGP ne ressort pas", () => {
    expect(plafondDuDernierAvis([proposition({ statut: "refusee" })])).toBeNull();
  });

  it("aucune proposition de plafond : rien à afficher", () => {
    expect(plafondDuDernierAvis([])).toBeNull();
    expect(
      plafondDuDernierAvis([proposition({ champ: "annee_revenus", valeur: "2024" })]),
    ).toBeNull();
  });
});

describe("PlafondEpargneRetraiteCard", () => {
  it("affiche les deux plafonds du couple et la source", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({
      elements: AVIS_2024,
    });
    renderAvecQuery(<PlafondEpargneRetraiteCard personneId="p1" />);

    expect(await screen.findByText(/6\s?240\s€/)).toBeInTheDocument();
    expect(screen.getByText(/4\s?125\s€/)).toBeInTheDocument();
    expect(screen.getByText("Déclarant 1")).toBeInTheDocument();
    expect(screen.getByText("Déclarant 2")).toBeInTheDocument();
    // La source passe en infobulle sur l'icône du titre.
    expect(
      screen.getByLabelText(/Avis 2024, établi le/),
    ).toBeInTheDocument();
  });

  it("célibataire : un seul montant, sans libellé de déclarant", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({
      elements: [proposition(), AVIS_2024[2]],
    });
    renderAvecQuery(<PlafondEpargneRetraiteCard personneId="p1" />);

    expect(await screen.findByText(/6\s?240\s€/)).toBeInTheDocument();
    expect(screen.queryByText("Déclarant 1")).not.toBeInTheDocument();
  });

  it("aucun avis analysé : état vide sobre, la carte reste et dit quoi faire", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(<PlafondEpargneRetraiteCard personneId="p1" />);

    await waitFor(() =>
      expect(api.listerPropositionsExtraction).toHaveBeenCalledWith("p1"),
    );
    expect(
      screen.getByText("Plafond d'épargne retraite disponible"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Aucun avis d'imposition analysé/),
    ).toBeInTheDocument();
  });
});

describe("le plafond de l'avis proposé année par année, par déclarant", () => {
  const plafondsVides = {};
  const aujourdhui = new Date("2026-03-01");

  it("le détail de l'avis, chaque montant dans la case de son année, PAR déclarant, jamais cumulé ; rien de nul", () => {
    expect(proposerPlafondsDeLAvis(plafondDuDernierAvis(AVIS_2024_DETAILLE)!)).toEqual({
      declarant1: { "2022": "1000", "2024": "1240", "2025": "4000" }, declarant2: { "2025": "4125" },
    });
  });

  it("célibataire : le détail du seul déclarant", () => {
    const seul = plafondDuDernierAvis([proposition(), AVIS_2024[2], DETAIL_1])!;
    expect(proposerPlafondsDeLAvis(seul)?.declarant2).toBeNull();
  });

  it("sans détail, le total (reliquats compris) ne se propose dans aucune case ; un détail illisible non plus", () => {
    expect(proposerPlafondsDeLAvis(plafondDuDernierAvis(AVIS_2024)!)).toBeNull();
    expect(plafondDuDernierAvis([proposition(), { ...DETAIL_1, valeur: "illisible" }])?.detail1).toBeNull();
  });

  it("ne cumule plus les deux plafonds du couple (enveloppe personnelle)", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: AVIS_2024 });
    renderAvecQuery(<PlafondEpargneRetraiteCard personneId="p1" />);
    await screen.findByText(/6\s?240\s€/);
    expect(screen.queryByText("Cumul du foyer")).not.toBeInTheDocument();
    expect(screen.queryByText(/10\s?365/)).not.toBeInTheDocument();
  });

  it("célibataire, case vide : propose en grisé, Valider l'écrit dans l'année", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({
      elements: [proposition(), AVIS_2024[2], { ...DETAIL_1, valeur: '{"2025": "6240"}' }],
    });
    const surPlafonds = vi.fn();
    renderAvecQuery(
      <PlafondEpargneRetraiteCard
        personneId="p1" plafonds={plafondsVides} surPlafonds={surPlafonds} aujourdhui={aujourdhui}
      />,
    );
    expect(await screen.findByTestId("valeur-proposee")).toHaveTextContent(/6\s?240/);
    fireEvent.click(screen.getByRole("button", { name: /Valider/ }));
    expect(surPlafonds).toHaveBeenCalledWith({ "2025": "6240" });
  });

  it("couple : une rangée d'années par déclarant, chacune propose SON plafond", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({
      elements: [...AVIS_2024, { ...DETAIL_1, valeur: '{"2025": "6240"}' }, DETAIL_2],
    });
    const sur1 = vi.fn();
    const sur2 = vi.fn();
    renderAvecQuery(
      <PlafondEpargneRetraiteCard
        personneId="p1" plafonds={plafondsVides} surPlafonds={sur1}
        plafonds2={plafondsVides} surPlafonds2={sur2} aujourdhui={aujourdhui}
      />,
    );
    const rangees = await screen.findAllByTestId("plafonds-par-annee");
    expect(rangees).toHaveLength(2);
    const propositions = screen.getAllByTestId("valeur-proposee");
    expect(propositions[0]).toHaveTextContent(/6\s?240/);
    expect(propositions[1]).toHaveTextContent(/4\s?125/);
    fireEvent.click(screen.getAllByRole("button", { name: /Valider/ })[1]);
    expect(sur2).toHaveBeenCalledWith({ "2025": "4125" });
    expect(sur1).not.toHaveBeenCalled();
  });

  it("une valeur saisie prime : plus de proposition", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({
      elements: [proposition(), AVIS_2024[2], { ...DETAIL_1, valeur: '{"2025": "6240"}' }],
    });
    renderAvecQuery(
      <PlafondEpargneRetraiteCard
        personneId="p1" plafonds={{ "2025": "9000" }} surPlafonds={vi.fn()} aujourdhui={aujourdhui}
      />,
    );
    await screen.findByText(/6\s?240\s€/);
    expect(screen.queryByTestId("valeur-proposee")).not.toBeInTheDocument();
  });

  it("année hors des quatre affichées : pas de proposition", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({
      elements: [...AVIS_2024, { ...DETAIL_1, valeur: '{"2016": "6240"}' }],
    });
    renderAvecQuery(
      <PlafondEpargneRetraiteCard
        personneId="p1" plafonds={plafondsVides} surPlafonds={vi.fn()} aujourdhui={aujourdhui}
      />,
    );
    await screen.findByText(/6\s?240\s€/);
    expect(screen.queryByTestId("valeur-proposee")).not.toBeInTheDocument();
  });
});

/* Un seul tableau, une
   ligne par déclarant (son prénom, ses années N à N-3, son cumul), puis une
   ligne de total du foyer : le disponible et le montant à risque au 31/12 en
   rouge. Mêmes informations, moins de hauteur. */
describe("les plafonds PER, une ligne par déclarant, une ligne de total du foyer", () => {
  const sansEspaces = (t: string | null) => (t ?? "").replace(/[\u202f\xa0]/g, " ");
  const couple = (extra: Record<string, unknown> = {}) => (
    <PlafondEpargneRetraiteCard
      personneId="p1" plafonds={{ "2026": "4000", "2023": "1000" }} surPlafonds={vi.fn()}
      plafonds2={{ "2025": "3000" }} surPlafonds2={vi.fn()} aujourdhui={new Date("2026-03-01")}
      nom1="Pierre" nom2="Gisèle" mutualisation {...extra}
    />
  );

  it("un seul tableau ; chaque déclarant sur une ligne, nommé par son prénom, ses années, son cumul, le plus ancien en rouge", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(couple());
    const table = await screen.findByRole("table");
    expect(screen.getAllByRole("table")).toHaveLength(1);
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent))
      .toEqual(["Déclarant", "2026", "2025", "2024", "2023", "Cumul"]);
    const lignes = screen.getAllByTestId("plafonds-par-annee");
    expect(lignes.map((l) => l.getAttribute("aria-label"))).toEqual(["Plafonds de Pierre", "Plafonds de Gisèle"]);
    expect(within(lignes[0]).getByRole("rowheader")).toHaveTextContent("Pierre");
    expect(within(lignes[0]).getByTestId("cumul-plafonds")).toHaveTextContent(/5\s?000/);
    expect(within(lignes[1]).getByTestId("cumul-plafonds")).toHaveTextContent(/3\s?000/);
    expect(within(lignes[0]).getByLabelText("Plafond 2023 Pierre")).toHaveClass("text-destructive");
    expect(within(lignes[1]).getByLabelText("Plafond 2023 Gisèle")).not.toHaveClass("text-destructive");
  });

  it("la ligne du foyer : le disponible des deux déclarants, le montant à risque au 31/12 en rouge", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(couple({ plafonds2: { "2025": "3000", "2023": "1 500" } }));
    const total = await screen.findByTestId("total-foyer-plafonds");
    expect(within(total).getByRole("rowheader")).toHaveTextContent("Total foyer");
    // 5 000 + 4 500 de disponible ; 1 000 + 1 500 perdus au 31/12 s'ils ne sont pas utilisés.
    expect(sansEspaces(within(total).getByTestId("cumul-foyer").textContent)).toBe("9 500 €");
    const risque = within(total).getByTestId("total-plafonds-a-risque");
    expect(sansEspaces(risque.textContent)).toBe("À risque au 31/12 : 2 500 €");
    expect(risque).toHaveClass("text-destructive");
  });

  it("deux foyers fiscaux (cohabitation) ne mutualisent pas, pas de total ; le montant à risque reste", async () => {
    /* CGI art. 163 quatervicies : la mutualisation des plafonds vaut pour un couple
       soumis à imposition commune. Jumelle : `test_bilan_imprime_comme_ecran.py`. */
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(couple({ mutualisation: false, plafonds2: { "2025": "3000", "2023": "1 500" } }));
    await screen.findByRole("table");
    expect(screen.queryByTestId("total-foyer-plafonds")).not.toBeInTheDocument();
    expect(screen.queryByText("Total foyer")).not.toBeInTheDocument();
    expect(screen.queryByTestId("cumul-foyer")).not.toBeInTheDocument();
    expect(sansEspaces(screen.getByTestId("total-plafonds-a-risque").textContent)).toBe("À risque au 31/12 : 2 500 €");
  });

  it("aucun plafond ancien, aucun montant à risque ; le disponible du foyer reste", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(couple({ plafonds: { "2026": "4000" } }));
    const total = await screen.findByTestId("total-foyer-plafonds");
    expect(sansEspaces(within(total).getByTestId("cumul-foyer").textContent)).toBe("7 000 €");
    expect(screen.queryByTestId("total-plafonds-a-risque")).not.toBeInTheDocument();
  });

  it("le déclarant 2 référent du foyer vient en premier, chaque ligne garde ses plafonds", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(couple({ plafonds: { "2026": "4000" }, secondEnPremier: true }));
    await screen.findByRole("table");
    const lignes = screen.getAllByTestId("plafonds-par-annee");
    expect(lignes.map((l) => l.getAttribute("aria-label"))).toEqual(["Plafonds de Gisèle", "Plafonds de Pierre"]);
    expect(within(lignes[0]).getByTestId("cumul-plafonds")).toHaveTextContent(/3\s?000/);
  });

  it("une personne seule : une ligne sans prénom ni total du foyer (il redirait son cumul), le montant à risque en dessous", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(
      <PlafondEpargneRetraiteCard personneId="p1" plafonds={{ "2026": "4000", "2023": "800" }} surPlafonds={vi.fn()} nom1="Pierre" aujourdhui={new Date("2026-03-01")} />,
    );
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["2026", "2025", "2024", "2023", "Cumul"]);
    expect(screen.queryByText("Pierre")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Plafond 2026")).toBeInTheDocument();
    expect(screen.queryByTestId("total-foyer-plafonds")).not.toBeInTheDocument();
    expect(sansEspaces(screen.getByTestId("total-plafonds-a-risque").textContent)).toBe("À risque au 31/12 : 800 €");
  });

  it("une personne seule sans plafond ancien : rien sous la ligne", async () => {
    vi.spyOn(api, "listerPropositionsExtraction").mockResolvedValue({ elements: [] });
    renderAvecQuery(
      <PlafondEpargneRetraiteCard personneId="p1" plafonds={{ "2026": "4000" }} surPlafonds={vi.fn()} aujourdhui={new Date("2026-03-01")} />,
    );
    await screen.findByTestId("cumul-plafonds");
    expect(screen.queryByTestId("total-plafonds-a-risque")).not.toBeInTheDocument();
  });
});
