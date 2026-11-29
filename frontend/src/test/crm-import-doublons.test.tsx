/**
 * Import et ajout de leads et de prospects :
 * - les doublons (fichier et fiches existantes) se montrent à
 *   l'aperçu et ne partent pas ; à la saisie, on prévient avant de créer ;
 * - les lignes écartées et les emails vidés se disent ;
 * - le plafond de 500 lignes se dit à l'aperçu ;
 * - le lead manuel part au conseiller connecté, avec un
 *   moyen de contact ;
 * - pas de civilité supposée, pas de saisie jetée par
 *   un clic à côté ;
 * - messages et libellés de l'import.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import type { CorrespondanceDoublon, ImporterLeadsReponse } from "@/lib/api-types";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";
import { AjouterLeadModal } from "@/components/crm/AjouterLeadModal";
import { AddProspectModal } from "@/components/crm/AddProspectModal";

const CONSEILLERS = [
  { id: "u-moi", nom: "Fabre", prenom: "Julien", cabinet_ids: [] },
  { id: "u-2", nom: "Morel", prenom: "Claire", cabinet_ids: [] },
];

const FICHE_DE_CLAIRE: CorrespondanceDoublon = {
  personne_id: "p-lemaire", nom: "Lemaire", prenom: "Daniel", statut: "lead",
  archive: false, conseiller_nom: "Claire MOREL", criteres: ["email", "telephone"],
};

function avecQuery(element: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "verifierDoublons").mockResolvedValue({ doublons: [] });
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u-moi", email: "julien@exemple.fr", nom: "Fabre", prenom: "Julien",
    role_global: null,
  });
  vi.spyOn(api, "referentielConseillers").mockResolvedValue({ elements: CONSEILLERS });
});

/* ── Import ─────────────────────────────────────────────────────────── */

function monterImport(
  onImport = vi.fn<(...a: unknown[]) => Promise<ImporterLeadsReponse>>()
    .mockResolvedValue({ import_lot_id: "lot", nb_importes: 1 }),
) {
  avecQuery(
    <ImportLeadsModal
      open
      onClose={vi.fn()}
      onImport={onImport}
      conseillers={CONSEILLERS}
      cabinets={[]}
    />,
  );
  return onImport;
}

async function apercu(lignes: string[]) {
  // Pas de placeholder : le menu se vise par son libellé.
  fireEvent.click(screen.getByRole("combobox", { name: "Conseiller (tout le lot)" }));
  fireEvent.click(await screen.findByRole("option", { name: "Julien FABRE" }));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: lignes.join("\n") } });
  fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
}

const boutonImporter = () => screen.getByRole("button", { name: /^Importer$/ });

describe("les doublons à l'import", () => {
  it("les montre à l'aperçu et ne les envoie pas", async () => {
    vi.mocked(api.verifierDoublons).mockResolvedValue({
      doublons: [
        { rang: 1, doublon_de_rang: 0, criteres_internes: ["telephone", "nom"], correspondances: [] },
        { rang: 2, doublon_de_rang: null, criteres_internes: [], correspondances: [FICHE_DE_CLAIRE] },
      ],
    });
    const onImport = monterImport();
    await apercu([
      "Nom;Prénom;Téléphone;Email",
      "Boucher;Jacky;06 11 11 11 11;",
      "Boucher;Jacky;06 11 11 11 11;",
      "Lemaire;Daniel;06 22 22 22 22;d.lemaire@exemple.fr",
      "Masson;Hector;06 33 33 33 33;",
    ]);

    expect(await screen.findByText(/2 doublons non importés/)).toBeInTheDocument();
    expect(screen.getByText(/Jacky BOUCHER : répète la ligne 1 \(même téléphone, mêmes nom et prénom\)/)).toBeInTheDocument();
    expect(screen.getByText(/Daniel LEMAIRE : déjà en base, Daniel LEMAIRE, lead de Claire MOREL/)).toBeInTheDocument();
    expect(screen.getByText("contacts à importer", { exact: false })).toHaveTextContent("2 contacts à importer");

    await waitFor(() => expect(boutonImporter()).toBeEnabled());
    fireEvent.click(boutonImporter());
    await waitFor(() => expect(onImport).toHaveBeenCalled());
    const lignes = onImport.mock.calls[0][1] as { nom: string }[];
    expect(lignes.map((l) => l.nom)).toEqual(["Boucher", "Masson"]);
  });

  it("envoie la date de naissance à la vérification quand la colonne existe", async () => {
    // Sans elle, deux homonymes nés à des dates différentes
    // sortiraient doublons à l'aperçu alors que l'import les sépare.
    monterImport();
    await apercu([
      "Nom;Prénom;Téléphone;Date de naissance",
      "Fama;Eugene;06 11 11 11 11;14/02/1939",
      "Fama;Eugene;06 11 11 11 12;",
    ]);

    await waitFor(() => expect(api.verifierDoublons).toHaveBeenCalled());
    const lignes = vi.mocked(api.verifierDoublons).mock.calls[0][0];
    expect(lignes.map((l) => l.date_naissance)).toEqual(["1939-02-14", undefined]);
  });
});

describe("ce que l'import écarte se dit", () => {
  it("lignes écartées nommées, emails vidés comptés", async () => {
    monterImport();
    await apercu([
      "Nom;Prénom;Téléphone;Email",
      "Garnier;Bastien;06 44 44 44 44;",
      ";Eugene;06 55 55 55 59;",
      "Thaler;Richard;;mauvais@",
      "Fama;Eugene;06 55 55 55 59;pas-un-mail",
    ]);
    expect(await screen.findByText(/2 lignes écartées/)).toBeInTheDocument();
    expect(screen.getByText("sans nom : Eugene, 06 55 55 55 59")).toBeInTheDocument();
    expect(screen.getByText("sans téléphone ni email valide : Thaler, Richard, mauvais@")).toBeInTheDocument();
    expect(screen.getByText(/1 email invalide/)).toBeInTheDocument();
  });

  it("le rapport du serveur se lit après l'import", async () => {
    monterImport(
      vi.fn<(...a: unknown[]) => Promise<ImporterLeadsReponse>>().mockResolvedValue({
        import_lot_id: "lot", nb_importes: 1, nb_emails_ignores: 2,
        doublons: [{ rang: 1, doublon_de_rang: null, criteres_internes: [], correspondances: [FICHE_DE_CLAIRE] }],
      }),
    );
    await apercu(["Nom;Téléphone", "Garnier;06 44 44 44 44", "Lemaire;06 22 22 22 22"]);
    await waitFor(() => expect(boutonImporter()).toBeEnabled());
    fireEvent.click(boutonImporter());
    expect(await screen.findByText("1 lead importé")).toBeInTheDocument();
    expect(screen.getByText(/2 emails invalides laissés vides/)).toBeInTheDocument();
    expect(screen.getByText(/1 doublon écarté à l'import/)).toBeInTheDocument();
  });
});

describe("le plafond de 500 lignes", () => {
  it("se dit à l'aperçu, et l'import ne part pas", async () => {
    monterImport();
    const lignes = Array.from({ length: 501 }, (_, i) => `Lead${i};06 ${String(10000000 + i)}`);
    await apercu(["Nom;Téléphone", ...lignes]);
    expect(await screen.findByText(/500 contacts au plus par import/)).toBeInTheDocument();
    expect(boutonImporter()).toBeDisabled();
    // Le lot n'est pas vérifié : la vérification a le même plafond.
    expect(api.verifierDoublons).not.toHaveBeenCalled();
  });
});

describe("messages et libellés", () => {
  it("un fichier vide dit qu'un email suffit", async () => {
    monterImport();
    const fichier = new File([""], "vide.csv", { type: "text/csv" });
    fireEvent.change(document.getElementById("lead-file-upload") as HTMLInputElement, {
      target: { files: [fichier] },
    });
    expect(
      await screen.findByText(/il faut au moins une colonne nom et un téléphone ou un email/),
    ).toBeInTheDocument();
  });

  it("un texte renommé en .xlsx est illisible", async () => {
    monterImport();
    const fichier = new File(["Nom;Téléphone\nGarnier;06 44 44 44 44"], "faux.xlsx");
    fireEvent.change(document.getElementById("lead-file-upload") as HTMLInputElement, {
      target: { files: [fichier] },
    });
    expect(await screen.findByText(/Fichier illisible/)).toBeInTheDocument();
  });

  it("un seul contact s'accorde au singulier", async () => {
    monterImport();
    await apercu(["Nom;Téléphone", "Garnier;06 44 44 44 44"]);
    expect(await screen.findByText("contact à importer", { exact: false }))
      .toHaveTextContent("1 contact à importer");
  });
});

/* ── Ajout manuel ───────────────────────────────────────────────────── */

describe("Ajouter un lead", () => {
  function monter(onCreate = vi.fn().mockResolvedValue(undefined)) {
    avecQuery(
      <AjouterLeadModal open onClose={vi.fn()} onCreate={onCreate} conseillers={CONSEILLERS} cabinets={[]} />,
    );
    return onCreate;
  }
  const champ = (id: string) => document.getElementById(id) as HTMLInputElement;

  it("sans téléphone ni email, rien ne part", async () => {
    const onCreate = monter();
    fireEvent.change(champ("lead-nom"), { target: { value: "Garnier" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(await screen.findByText("Un téléphone ou un email est obligatoire.")).toBeInTheDocument();
    expect(onCreate).not.toHaveBeenCalled();
  });

  it("part au conseiller connecté par défaut", async () => {
    const onCreate = monter();
    fireEvent.change(champ("lead-nom"), { target: { value: "Garnier" } });
    fireEvent.change(champ("lead-telephone"), { target: { value: "06 44 44 44 44" } });
    await waitFor(() => expect(screen.getByText("Julien FABRE")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ conseiller_id: "u-moi" })),
    );
  });

  it("sous un filtre conseiller, part au conseiller filtré", async () => {
    /* Le titulaire filtré sur Claire MOREL ne doit pas créer un lead à son
       propre nom, qui disparaîtrait aussitôt de la vue. */
    const onCreate = vi.fn().mockResolvedValue(undefined);
    avecQuery(
      <AjouterLeadModal
        open onClose={vi.fn()} onCreate={onCreate} conseillers={CONSEILLERS} cabinets={[]}
        conseillerParDefaut="u-2"
      />,
    );
    fireEvent.change(champ("lead-nom"), { target: { value: "Garnier" } });
    fireEvent.change(champ("lead-telephone"), { target: { value: "06 44 44 44 44" } });
    await waitFor(() => expect(screen.getByText("Claire MOREL")).toBeInTheDocument());
    // L'identité arrive après : elle ne reprend pas la main sur le filtre.
    await waitFor(() => expect(api.moi).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ conseiller_id: "u-2" })),
    );
  });

  it("plusieurs cabinets, le cabinet suit le conseiller filtré", async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined);
    avecQuery(
      <AjouterLeadModal
        open onClose={vi.fn()} onCreate={onCreate}
        conseillers={[CONSEILLERS[0], { ...CONSEILLERS[1], cabinet_ids: ["cab-2"] }]}
        cabinets={[
          { id: "cab-1", nom: "Fabre Patrimoine", reseau_id: null },
          { id: "cab-2", nom: "Delcourt et Associés", reseau_id: null },
        ] as never}
        conseillerParDefaut="u-2"
      />,
    );
    fireEvent.change(champ("lead-nom"), { target: { value: "Garnier" } });
    fireEvent.change(champ("lead-telephone"), { target: { value: "06 44 44 44 44" } });
    await waitFor(() => expect(screen.getByText("Claire MOREL")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(
        expect.objectContaining({ conseiller_id: "u-2", cabinet_id: "cab-2" }),
      ),
    );
  });

  it("un doublon avertit, « Ajouter quand même » crée", async () => {
    vi.mocked(api.verifierDoublons).mockResolvedValue({
      doublons: [{ rang: 0, doublon_de_rang: null, criteres_internes: [], correspondances: [FICHE_DE_CLAIRE] }],
    });
    const onCreate = monter();
    fireEvent.change(champ("lead-nom"), { target: { value: "Lemaire" } });
    fireEvent.change(champ("lead-telephone"), { target: { value: "06 22 22 22 22" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));

    const alerte = await screen.findByRole("alert");
    expect(alerte).toHaveTextContent("Daniel LEMAIRE, lead de Claire MOREL (même email, même téléphone)");
    expect(onCreate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Ajouter quand même" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledTimes(1));
    expect(api.verifierDoublons).toHaveBeenCalledTimes(1);
  });

  it("le refus tombe dès la correction, et ne survit pas à la réouverture", async () => {
    const refus = "Un téléphone ou un email est obligatoire.";
    const props = { onClose: vi.fn(), onCreate: vi.fn(), conseillers: CONSEILLERS, cabinets: [] };
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { rerender } = render(
      <QueryClientProvider client={client}><AjouterLeadModal open {...props} /></QueryClientProvider>,
    );
    fireEvent.change(champ("lead-nom"), { target: { value: "Garnier" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(await screen.findByText(refus)).toBeInTheDocument();

    fireEvent.change(champ("lead-telephone"), { target: { value: "06 10 00 00 99" } });
    expect(screen.queryByText(refus)).toBeNull();

    fireEvent.change(champ("lead-telephone"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(await screen.findByText(refus)).toBeInTheDocument();
    rerender(
      <QueryClientProvider client={client}><AjouterLeadModal open={false} {...props} /></QueryClientProvider>,
    );
    rerender(
      <QueryClientProvider client={client}><AjouterLeadModal open {...props} /></QueryClientProvider>,
    );
    expect(screen.queryByText(refus)).toBeNull();
  });
});

describe("Ajouter un prospect", () => {
  function monter(onClose = vi.fn()) {
    avecQuery(<AddProspectModal open onClose={onClose} cabinets={[]} />);
    return onClose;
  }

  it("aucune civilité supposée", async () => {
    const creer = vi.spyOn(api, "creerProspect").mockResolvedValue({ id: "p1" } as never);
    monter();
    fireEvent.change(document.getElementById("prospect-prenom") as HTMLElement, { target: { value: "Nadine" } });
    fireEvent.change(document.getElementById("prospect-nom") as HTMLElement, { target: { value: "Zimmer" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() => expect(creer).toHaveBeenCalled());
    expect(creer.mock.calls[0][0]).not.toHaveProperty("civilite", expect.anything());
  });

  it("le lead du même nom avertit avant de créer", async () => {
    const creer = vi.spyOn(api, "creerProspect").mockResolvedValue({ id: "p1" } as never);
    vi.mocked(api.verifierDoublons).mockResolvedValue({
      doublons: [{
        rang: 0, doublon_de_rang: null, criteres_internes: [],
        correspondances: [{ ...FICHE_DE_CLAIRE, nom: "Zimmer", prenom: "Nadine", criteres: ["nom"] }],
      }],
    });
    monter();
    fireEvent.change(document.getElementById("prospect-prenom") as HTMLElement, { target: { value: "Nadine" } });
    fireEvent.change(document.getElementById("prospect-nom") as HTMLElement, { target: { value: "Zimmer" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("mêmes nom et prénom");
    expect(creer).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter quand même" }));
    await waitFor(() => expect(creer).toHaveBeenCalledTimes(1));
  });

  it("un clic à côté ne jette pas une saisie en cours", async () => {
    const onClose = monter();
    fireEvent.change(document.getElementById("prospect-prenom") as HTMLElement, { target: { value: "Nadine" } });
    // Radix n'écoute le clic extérieur qu'un tour de boucle après l'ouverture.
    await new Promise((r) => setTimeout(r, 20));
    fireEvent.pointerDown(document.body);
    expect(onClose).not.toHaveBeenCalled();
    expect(within(screen.getByRole("dialog")).getByDisplayValue("Nadine")).toBeInTheDocument();
  });
});
