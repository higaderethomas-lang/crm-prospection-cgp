/**
 * La carte des bénéficiaires effectifs, en tête de la fiche société.
 *
 * Champs placés en haut de fiche : nom, prénom, email, téléphone, date de
 * naissance, pays de naissance, % détenu. La création d'un bénéficiaire
 * effectif crée automatiquement une fiche prospect hors pipe, même logique
 * que le rattachement conjoint.
 *
 * Ce ne sont plus quatre champs texte dans le JSONB : chaque ligne est une
 * PERSONNE du CRM, et son nom ouvre sa fiche.
 *
 * Roster fictif fermé : Paul Lefort (dirigeant), Pascal Fournier, Gisèle
 * Weber.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  listerBeneficiaires: vi.fn(),
  creerBeneficiaire: vi.fn(),
  corrigerBeneficiaire: vi.fn(),
  detacherBeneficiaire: vi.fn(),
  designerSignataire: vi.fn(),
}));

import { fireEvent, waitFor, within } from "@testing-library/react";

import { BeneficiairesEffectifs } from "@/components/societe/BeneficiairesEffectifs";
import {
  corrigerBeneficiaire, creerBeneficiaire, detacherBeneficiaire,
  listerBeneficiaires, type BeneficiaireLie,
} from "@/lib/api-base-client";
import { nomComplet } from "@/lib/noms";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";

const FOURNIER: BeneficiaireLie = {
  id: "lien-1", civilite: null, personne_id: "pp-1", nom: "Fournier", prenom: "Pascal",
  email: "pascal.fournier@exemple.fr", telephone: "0601020304",
  date_naissance: "1958-04-12", statut: "prospect", nature: "physique",
  part_detenue: "45.00", est_signataire: false,
};
const WEBER: BeneficiaireLie = {
  id: "lien-2", civilite: null, personne_id: "pp-2", nom: "Weber", prenom: "Gisèle",
  email: null, telephone: null, date_naissance: null,
  statut: "prospect", nature: "physique",
  part_detenue: "30.00", est_signataire: true,
};
const LEFORT = { id: "dir-1", nom: "Lefort", prenom: "Paul" };
/** La ligne du dirigeant, telle qu'elle arrive dans la liste : c'est une
 *  liaison comme les autres, son `personne_id` est simplement celui du dirigeant. */
const LEFORT_BENEFICIAIRE: BeneficiaireLie = {
  id: "lien-3", civilite: null, personne_id: "dir-1", nom: "Lefort", prenom: "Paul",
  email: null, telephone: null, date_naissance: null,
  statut: "prospect", nature: "physique",
  part_detenue: null, est_signataire: false,
};

function monter(lignes: BeneficiaireLie[] = [FOURNIER, WEBER], ecrit?: boolean) {
  vi.mocked(listerBeneficiaires).mockResolvedValue(lignes);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (ecrit !== undefined) {
    client.setQueryData(cleMoi(), {
      id: "u-raoul", email: "raoul@test.local", nom: "DUMONT", prenom: "Raoul",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  }
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <BeneficiairesEffectifs
          societeId="soc-1" provenance="?retour=pipe"
          dirigeant={LEFORT} signataireId="pp-2"
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** LE BOUTON DIT « Ajouter » TOUT COURT : il est sur la ligne du titre
 *  « Bénéficiaires effectifs » (relevé à l'écran), qu'il répétait mot pour
 *  mot. Il se cherchait à ce
 *  complément, qui vit désormais au TITRE de la modale qu'il ouvre.
 *  `name` en chaîne compare le nom accessible ENTIER (pas de `exact` sur
 *  `ByRole`) : « Ajouter » ne ramasse ni « Annuler », ni « Créer », ni
 *  « Rattacher ». */
const ouvrirModale = () => screen.findByRole("button", { name: "Ajouter" });

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.clearAllMocks());

describe("La carte des bénéficiaires effectifs", () => {
  it("nomme chaque bénéficiaire et sa part", async () => {
    monter();
    expect(
      await screen.findByRole("button", { name: nomComplet("Pascal", "Fournier") }),
    ).toBeTruthy();
    expect(screen.getByText("45 %")).toBeTruthy();
    expect(screen.getByText("30 %")).toBeTruthy();
  });

  it("marque le signataire, et lui seul", async () => {
    monter();
    await screen.findByRole("button", { name: nomComplet("Pascal", "Fournier") });
    const marques = screen.getAllByText("Signataire");
    expect(marques).toHaveLength(1);
  });

  it("marque la ligne du dirigeant, et lui seul", async () => {
    /** Le dirigeant est déjà
     *  bénéficiaire effectif, un conseiller doit voir pourquoi cette ligne
     *  est là sans confondre avec le signataire. */
    monter([FOURNIER, LEFORT_BENEFICIAIRE, WEBER]);
    await screen.findByRole("button", { name: nomComplet("Paul", "Lefort") });
    const marques = screen.getAllByText("Dirigeant");
    expect(marques).toHaveLength(1);
  });

  it("affiche la somme des parts", async () => {
    monter();
    expect(await screen.findByText(/75 % du capital/)).toBeTruthy();
  });

  it("sans part saisie, la détention directe de l'audit couvre le dirigeant", async () => {
    monter([{ ...LEFORT_BENEFICIAIRE, part_auditee: "100" }]);
    expect(await screen.findByText(/100 % du capital/)).toBeTruthy();
    // La correction part de la SAISIE, vide : l'audit ne s'y recopie pas.
    fireEvent.click(screen.getByRole("button", {
      name: `Corriger la part de ${nomComplet("Paul", "Lefort")}`,
    }));
    expect(screen.getByLabelText("Part détenue (%)")).toHaveValue("");
  });

  it("alerte quand la somme dépasse 100 %, sans bloquer", async () => {
    /** Non bloquant : une détention indirecte peut légitimement dépasser.
     *  Un total faux se voit à la saisie, pas au contrôle. */
    monter([{ ...FOURNIER, part_detenue: "80.00" }, { ...WEBER, part_detenue: "45.00" }]);
    expect(await screen.findByText(/dépasse 100 %/)).toBeTruthy();
  });

  it("dit l'absence plutôt que de laisser une carte vide", async () => {
    monter([]);
    expect(await screen.findByText(/Aucun bénéficiaire effectif/)).toBeTruthy();
  });

  it("la modale porte les SEPT champs du feuillet", async () => {
    monter();
    fireEvent.click(await ouvrirModale());
    for (const libelle of [
      "Nom", "Prénom", "Email", "Téléphone",
      "Date de naissance", "Lieu ou pays de naissance", "% détenu",
    ]) {
      expect(screen.getByLabelText(libelle)).toBeTruthy();
    }
  });

  it("créer envoie les sept champs et rafraîchit la liste", async () => {
    vi.mocked(creerBeneficiaire).mockResolvedValue({
      personne_id: "pp-3", beneficiaire_id: "lien-3",
    } as never);
    monter();
    fireEvent.click(await ouvrirModale());
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Fournier" } });
    fireEvent.change(screen.getByLabelText("Prénom"), { target: { value: "Pascal" } });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "pascal.fournier@exemple.fr" },
    });
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "0601020304" } });
    fireEvent.change(screen.getByLabelText("Date de naissance"), {
      target: { value: "1958-04-12" },
    });
    fireEvent.change(screen.getByLabelText("Lieu ou pays de naissance"), {
      target: { value: "Portugal" },
    });
    fireEvent.change(screen.getByLabelText("% détenu"), { target: { value: "12.5" } });
    fireEvent.click(screen.getByRole("button", { name: /^Créer/ }));

    await waitFor(() => expect(vi.mocked(creerBeneficiaire)).toHaveBeenCalled());
    const [societeId, corps] = vi.mocked(creerBeneficiaire).mock.calls[0];
    expect(societeId).toBe("soc-1");
    expect(corps.nom).toBe("Fournier");
    expect(corps.prenom).toBe("Pascal");
    expect(corps.email).toBe("pascal.fournier@exemple.fr");
    expect(corps.telephone).toBe("0601020304");
    expect(corps.date_naissance).toBe("1958-04-12");
    expect(corps.pays_naissance).toBe("Portugal");
    expect(corps.part_detenue).toBe("12.5");
  });

  it("le bouton Créer reste gris tant que le nom manque", async () => {
    /** Le nom est la seule colonne NOT NULL. Un bouton qui rendrait 422 se
     *  lirait comme une panne. */
    monter();
    fireEvent.click(await ouvrirModale());
    expect(screen.getByRole("button", { name: /^Créer/ })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Fournier" } });
    expect(screen.getByRole("button", { name: /^Créer/ })).not.toBeDisabled();
  });

  it("Annuler vide la saisie, la modale rouvre blanche", async () => {
    /** Le composant reste monté entre deux ouvertures, seul `ouverte`
     *  bascule : sans remise à blanc, rouvrir rend les champs de l'abandon
     *  précédent. Sur un bouton qui CRÉE UNE PERSONNE, écraser le nom sans
     *  voir le prénom resté là fabrique un bénéficiaire hybride, avec la
     *  part détenue du premier. Donnée de conformité, pas de confort. */
    monter();
    fireEvent.click(await ouvrirModale());
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Fournier" } });
    fireEvent.change(screen.getByLabelText("Prénom"), { target: { value: "Pascal" } });
    fireEvent.change(screen.getByLabelText("% détenu"), { target: { value: "45" } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));

    fireEvent.click(await ouvrirModale());
    expect(screen.getByLabelText("Nom")).toHaveValue("");
    expect(screen.getByLabelText("Prénom")).toHaveValue("");
    expect(screen.getByLabelText("% détenu")).toHaveValue("");
  });

  it("corriger la part envoie la nouvelle valeur sur la LIAISON", async () => {
    /** La part se corrige depuis l'écran (`PATCH /beneficiaires/{id}`, part
     *  seule). */
    vi.mocked(corrigerBeneficiaire).mockResolvedValue({
      ...FOURNIER, part_detenue: "60",
    } as never);
    monter();
    fireEvent.click(await screen.findByRole("button", {
      name: `Corriger la part de ${nomComplet("Pascal", "Fournier")}`,
    }));
    fireEvent.change(screen.getByLabelText("Part détenue (%)"), {
      target: { value: "60" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() =>
      expect(vi.mocked(corrigerBeneficiaire)).toHaveBeenCalledWith("lien-1", "60"),
    );
  });

  it("vider la part l'efface (null), ne l'envoie pas à zéro", async () => {
    /** `-` et `0 %` ne disent pas la même chose : une part inconnue n'est
     *  pas une part nulle. */
    vi.mocked(corrigerBeneficiaire).mockResolvedValue({
      ...FOURNIER, part_detenue: null,
    } as never);
    monter();
    fireEvent.click(await screen.findByRole("button", {
      name: `Corriger la part de ${nomComplet("Pascal", "Fournier")}`,
    }));
    fireEvent.change(screen.getByLabelText("Part détenue (%)"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() =>
      expect(vi.mocked(corrigerBeneficiaire)).toHaveBeenCalledWith("lien-1", null),
    );
  });

  it("détacher demande CONFIRMATION, puis détache la liaison seule", async () => {
    vi.mocked(detacherBeneficiaire).mockResolvedValue(undefined as never);
    monter();
    fireEvent.click(await screen.findByRole("button", {
      name: `Détacher ${nomComplet("Pascal", "Fournier")}`,
    }));

    // La fenêtre de confirmation des actifs, plus la boîte du navigateur.
    const fenetre = await screen.findByRole("alertdialog");
    expect(vi.mocked(detacherBeneficiaire)).not.toHaveBeenCalled();
    expect(fenetre).toHaveTextContent("Sa fiche et son dossier restent");
    fireEvent.click(within(fenetre).getByRole("button", { name: "Détacher" }));
    await waitFor(() =>
      expect(vi.mocked(detacherBeneficiaire)).toHaveBeenCalledWith("lien-1"),
    );
  });

  it("refuser la confirmation ne détache rien", async () => {
    monter();
    fireEvent.click(await screen.findByRole("button", {
      name: `Détacher ${nomComplet("Pascal", "Fournier")}`,
    }));
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Annuler" }));

    expect(vi.mocked(detacherBeneficiaire)).not.toHaveBeenCalled();
  });

  it("la corbeille du DIRIGEANT est désactivée, avec son pourquoi", async () => {
    /** Le serveur répondrait 409 `dirigeant_indetachable` à coup sûr : un
     *  bouton qui mène toujours à un refus est un faux bouton. Le pourquoi
     *  reste lisible au survol. */
    monter([FOURNIER, LEFORT_BENEFICIAIRE]);
    await screen.findByRole("button", { name: nomComplet("Paul", "Lefort") });

    expect(screen.getByRole("button", {
      name: `Détacher ${nomComplet("Paul", "Lefort")}`,
    })).toBeDisabled();
    expect(screen.getByRole("button", {
      name: `Détacher ${nomComplet("Pascal", "Fournier")}`,
    })).not.toBeDisabled();
  });

  it("un refus de détachement s'écrit à l'endroit du geste", async () => {
    vi.mocked(detacherBeneficiaire).mockRejectedValue(new Error("panne"));
    monter();
    fireEvent.click(await screen.findByRole("button", {
      name: `Détacher ${nomComplet("Pascal", "Fournier")}`,
    }));
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Détacher" }));

    expect(
      await screen.findByText(/n'a pas pu être détaché/),
    ).toBeInTheDocument();
  });

  it("la modale n'a plus de phrase d'explication", async () => {
    /** Pas de description : le titre « Ajouter un bénéficiaire effectif » suffit. */
    monter();
    fireEvent.click(await ouvrirModale());
    expect(screen.queryByText(/fiche prospect, hors pipe/i)).toBeNull();
  });
});

/* Ajouter, corriger une part,
   détacher et désigner le signataire sont des écritures du dossier, que le
   serveur refuse au responsable conformité (403). La carte se lit, et chaque
   nom mène toujours à sa fiche. */
describe("La carte en lecture pour le responsable conformité", () => {
  it("ni Ajouter, ni part, ni détachement, ni signataire ; les noms mènent aux fiches", async () => {
    monter([FOURNIER, WEBER], false);
    const nom = await screen.findByRole("button", { name: nomComplet("Pascal", "Fournier") });
    expect(nom).not.toBeDisabled();
    expect(screen.queryByRole("button", { name: "Ajouter" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Corriger la part/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Détacher/ })).toBeNull();
    for (const choix of screen.queryAllByRole("combobox")) expect(choix).toBeDisabled();
  });
});
