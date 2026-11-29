/**
 * L'étiquette Revenus.
 *
 * - l'en-tête de colonne dit « Net imposable », terme de l'avis.
 * - un revenu s'ajoute par une petite fenêtre (détenteur, catégorie,
 *   montant net imposable, régime, frais réels) ; « Enregistrer » ne s'active
 *   qu'une fois la catégorie et le montant renseignés ; une ligne compacte par
 *   revenu, un clic la rouvre ; les loyers des biens restent en lecture seule.
 * - la colonne Régime est la même pour tous.
 * - chaque montant périodique dit son unité, total d'en-tête compris.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { BlocRevenus } from "@/components/crm/BlocRevenus";
import type { LigneRevenu, ReferentielBilan } from "@/lib/bilan-revenus";

const REFERENTIEL = {
  revenus: {
    categories: [
      { code: "traitements_salaires", libelle: "Traitements et salaires", regimes: [], sous_types: [], abattements: ["forfaitaire"], locative: false, recurrente: true },
      { code: "rcm_dividendes", libelle: "Dividendes", regimes: [], sous_types: [], abattements: ["micro"], locative: false, recurrente: true },
    ],
    titulaires: ["personne1", "personne2", "foyer"],
    periodicites: [{ code: "annuelle", libelle: "Annuelle", occurrences: 1 }],
  },
  parametres: {
    millesime: 2026,
    precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
    endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
    retraite: {},
    revenus: {
      traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
      micro_foncier: { abattement_pct: 30 },
    },
  },
  hypotheses: [],
} as unknown as ReferentielBilan;

const PERSONNES = [
  { cle: "personne1" as const, libelle: "Karen" },
  { cle: "personne2" as const, libelle: "Martin" },
];
const SALAIRE: LigneRevenu = { id: "r1", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "52000" };
const T2 = {
  type: "Investissement locatif", description: "T2 Tours", loyerAnnuel: "10080",
  regimeFiscalLoyers: "reel", chargesDeductibles: "5080", attribution: "Commun",
};

const texte = (noeud: Element | null | undefined) => (noeud?.textContent ?? "").replace(/[\u202f\xa0]/g, " ");

function rendre(lignes: LigneRevenu[], { biens = [] as unknown[], onChange = vi.fn(), lectureSeule = false } = {}) {
  render(
    <BlocRevenus
      lignes={lignes} biens={biens as never} personnes={PERSONNES}
      referentiel={REFERENTIEL} onChange={onChange} lectureSeule={lectureSeule}
    />,
  );
  return onChange;
}

const fenetre = () => screen.getByRole("dialog");
const enregistrer = () => within(fenetre()).getByRole("button", { name: "Enregistrer" });

async function choisirCategorie(nom: string) {
  fireEvent.keyDown(within(fenetre()).getByLabelText("Catégorie de revenu"), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name: nom }));
}

describe("ajouter un revenu par une petite fenêtre", () => {
  it("« Ajouter » ouvre la fenêtre sans rien écrire ; catégorie vide, « Enregistrer » éteint", () => {
    const onChange = rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    // Le titre des fenêtres d'actif, « Ajouter : … ».
    expect(within(fenetre()).getByRole("heading")).toHaveTextContent(/^Ajouter : Revenu$/);
    // Le menu vide n'affiche aucun texte de remplacement.
    expect(texte(within(fenetre()).getByLabelText("Catégorie de revenu"))).toBe("");
    expect(enregistrer()).toBeDisabled();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("« Enregistrer » s'active avec la catégorie ET le montant, et pose une seule ligne", async () => {
    const onChange = rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    fireEvent.change(within(fenetre()).getByLabelText("Montant net imposable"), { target: { value: "52000" } });
    expect(enregistrer()).toBeDisabled();
    await choisirCategorie("Traitements et salaires");
    expect(enregistrer()).toBeEnabled();
    fireEvent.click(within(fenetre()).getByRole("button", { name: "Martin" }));
    fireEvent.click(enregistrer());
    expect(onChange).toHaveBeenCalledTimes(1);
    const [lignes] = onChange.mock.calls[0];
    expect(lignes).toHaveLength(1);
    expect(lignes[0]).toMatchObject({ titulaire: "personne2", categorie: "traitements_salaires", montant_net: "52000" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("une catégorie choisie, montant effacé : « Enregistrer » s'éteint", async () => {
    rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    await choisirCategorie("Traitements et salaires");
    const montant = within(fenetre()).getByLabelText("Montant net imposable");
    fireEvent.change(montant, { target: { value: "100" } });
    expect(enregistrer()).toBeEnabled();
    fireEvent.change(montant, { target: { value: "" } });
    expect(enregistrer()).toBeDisabled();
  });

  it("« Annuler » ne laisse aucune ligne vide", async () => {
    const onChange = rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    await choisirCategorie("Traitements et salaires");
    fireEvent.click(within(fenetre()).getByRole("button", { name: "Annuler" }));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("frais réels : le montant des frais s'ouvre et s'enregistre", async () => {
    const onChange = rendre([SALAIRE]);
    fireEvent.click(screen.getByRole("button", { name: /Ouvrir le détail : Traitements et salaires/ }));
    expect(within(fenetre()).queryByLabelText("Montant des frais réels")).toBeNull();
    fireEvent.keyDown(within(fenetre()).getByLabelText("Régime"), { key: "ArrowDown" });
    expect(await screen.findByRole("option", { name: "Abattement 10 %" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: "Frais réels" }));
    fireEvent.change(within(fenetre()).getByLabelText("Montant des frais réels"), { target: { value: "3000" } });
    fireEvent.click(enregistrer());
    expect(onChange.mock.calls[0][0][0]).toMatchObject({ id: "r1", abattement: "frais_reels", frais_reels: "3000" });
  });

  it("un clic sur la ligne la rouvre ; la corrige sans en créer une autre", () => {
    const onChange = rendre([SALAIRE]);
    fireEvent.click(screen.getByRole("button", { name: /Ouvrir le détail : Traitements et salaires/ }));
    expect(within(fenetre()).getByLabelText("Montant net imposable")).toHaveProperty("value", expect.stringMatching(/^52\D?000$/));
    fireEvent.change(within(fenetre()).getByLabelText("Montant net imposable"), { target: { value: "54000" } });
    fireEvent.click(enregistrer());
    expect(onChange.mock.calls[0][0]).toEqual([{ ...SALAIRE, montant_net: "54000", montant_brut: "", montant_imposable: "", regime: null }]);
  });

  it("« Commun » pour un revenu de capitaux d'un foyer, jamais pour un salaire", async () => {
    rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    const detenteur = within(fenetre()).getByRole("group", { name: "Détenteur" });
    expect(within(detenteur).queryByRole("button", { name: "Commun" })).toBeNull();
    await choisirCategorie("Revenus mobiliers");
    expect(within(detenteur).getByRole("button", { name: "Commun" })).toBeInTheDocument();
    expect(within(detenteur).queryByRole("button", { name: "Foyer" })).toBeNull();
  });

  it("la corbeille de la ligne demande confirmation", async () => {
    const onChange = rendre([SALAIRE]);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer le revenu Traitements et salaires" }));
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("en lecture seule, la fenêtre s'ouvre pour lire et ne s'enregistre pas", () => {
    rendre([SALAIRE], { lectureSeule: true });
    fireEvent.click(screen.getByRole("button", { name: /Ouvrir le détail : Traitements et salaires/ }));
    expect(within(fenetre()).queryByRole("button", { name: "Enregistrer" })).toBeNull();
    expect(within(fenetre()).getByRole("button", { name: "Fermer" })).toBeInTheDocument();
  });
});

describe("la liste compacte", () => {
  it("l'en-tête dit « Net imposable » ; plus de « Net avant impôt et abattement »", () => {
    rendre([SALAIRE]);
    expect(screen.getByText("Net imposable")).toBeInTheDocument();
    expect(screen.queryByText(/Net avant impôt/)).toBeNull();
  });

  it("une ligne par revenu : détenteur, catégorie, montant à l'unité, régime", () => {
    rendre([SALAIRE, { id: "r2", titulaire: "personne2", categorie: "traitements_salaires", montant_net: "26800", abattement: "frais_reels", frais_reels: "2000" }]);
    const lignes = screen.getAllByTestId("ligne-revenu");
    expect(lignes).toHaveLength(2);
    expect(texte(within(lignes[0]).getByTestId("montant-du-revenu"))).toBe("52 000 €/an");
    expect(texte(within(lignes[0]).getByTestId("regime-du-revenu"))).toBe("Abattement 10 %");
    expect(texte(lignes[1])).toContain("Martin");
    // Les frais entre parenthèses, au format du micro.
    expect(texte(within(lignes[1]).getByTestId("regime-du-revenu"))).toBe("Frais réels (2 000 €/an)");
    // Plus aucune case dans la liste : la saisie est dans la fenêtre.
    expect(within(lignes[0]).queryByRole("textbox")).toBeNull();
  });

  it("le total d'en-tête dit « €/an »", () => {
    rendre([SALAIRE]);
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("52 000 €/an");
  });

  it("un loyer remonté au réel, le loyer brut en montant, les frais entre parenthèses dans le régime, en lecture seule", () => {
    rendre([SALAIRE], { biens: [T2] });
    const [salaire, loyer] = screen.getAllByTestId("ligne-revenu");
    expect(texte(loyer)).toContain("Commun");
    expect(texte(loyer)).toContain("Loyers · T2 Tours");
    /* Sous « Net imposable », le loyer brut, avant frais réels ; ni « net
       de charges » ni sous-ligne. */
    expect(texte(within(loyer).getByTestId("montant-du-revenu"))).toBe("10 080 €/an");
    expect(within(loyer).queryByTestId("net-du-loyer")).toBeNull();
    expect(within(loyer).queryByTestId("loyers-du-bien")).toBeNull();
    expect(texte(within(loyer).getByTestId("regime-du-revenu"))).toBe("Réel (frais 5 080 €/an)");
    // La même grille que les lignes saisies : la colonne Régime s'aligne.
    expect(loyer.querySelector("[data-grille-ligne]")?.className).toBe(salaire.querySelector("[data-grille-ligne]")?.className);
    // Lecture seule : ni ouverture, ni corbeille, ni case.
    expect(within(loyer).queryByRole("button", { name: /Ouvrir le détail/ })).toBeNull();
    expect(within(loyer).queryByRole("button", { name: /Supprimer/ })).toBeNull();
    expect(within(loyer).queryByRole("textbox")).toBeNull();
  });

  it("la colonne « Net imposable » somme au total affiché", () => {
    /* Foyer de référence : 45 000 + 38 000 + loyers au réel 15 000 (le loyer
       brut, ses 8 000 de frais ne jouent que sur l'imposable)
       = 98 000, la colonne et l'en-tête ensemble. */
    rendre(
      [{ ...SALAIRE, montant_net: "45000" }, { id: "r2", titulaire: "personne2", categorie: "traitements_salaires", montant_net: "38000" }],
      { biens: [{ ...T2, loyerAnnuel: "15000", chargesDeductibles: "8000" }] },
    );
    const montants = screen.getAllByTestId("montant-du-revenu")
      .map((m) => Number(texte(m.firstElementChild).replace(/[^\d]/g, "")));
    expect(montants).toEqual([45000, 38000, 15000]);
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("98 000 €/an");
  });

  it("un intitulé égal à la catégorie ne se répète pas", () => {
    rendre([{ ...SALAIRE, libelle: "Traitements et salaires" }]);
    expect(screen.getByText("Traitements et salaires")).toBeInTheDocument();
    expect(screen.queryByText(/Traitements et salaires · Traitements et salaires/)).toBeNull();
  });

  it("une ligne d'avant qui n'a que son brut : un tiret, et la fenêtre demande le net", () => {
    rendre([{ id: "r9", titulaire: "personne1", categorie: "traitements_salaires", montant_brut: "60000" }]);
    expect(texte(screen.getByTestId("montant-du-revenu"))).toBe("-");
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("-");
    fireEvent.click(screen.getByRole("button", { name: /Ouvrir le détail/ }));
    expect(texte(within(fenetre()).getByTestId("brut-d-avant"))).toBe("L'ancien brut (60 000 €) ne compte pas : saisissez le net imposable.");
    expect(enregistrer()).toBeDisabled();
  });
});

describe("la fenêtre part de la ligne stockée", () => {
  it("un revenu foncier rouvert puis enregistré sans changement garde son régime stocké", () => {
    const FONCIER: LigneRevenu = { id: "f1", titulaire: "foyer", categorie: "fonciers", montant_net: "20000" };
    const onChange = rendre([FONCIER]);
    fireEvent.click(screen.getByRole("button", { name: /Ouvrir le détail : Revenus fonciers/ }));
    fireEvent.click(enregistrer());
    expect(onChange.mock.calls[0][0]).toEqual([FONCIER]);
  });

  it("un droit d'auteur au forfait dit l'abattement de 10 %, comme le calcul et l'imprimé", () => {
    rendre([{ id: "d1", titulaire: "personne1", categorie: "droits_auteur", montant_net: "30000", abattement: "forfaitaire" }]);
    expect(texte(screen.getByTestId("regime-du-revenu"))).toBe("Abattement 10 %");
  });
});

/* La fenêtre du revenu au
   gabarit des fenêtres d'actif. */
describe("la fenêtre du revenu au gabarit des actifs", () => {
  it("même largeur que les fenêtres d'actif, libellés à 12 px gris, « Détenteur » compris", () => {
    rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(fenetre().className).toMatch(/(^|\s)sm:max-w-3xl(\s|$)/);
    expect(fenetre().className).not.toMatch(/sm:max-w-2xl/);
    const detenteur = within(fenetre()).getByText("Détenteur");
    expect(detenteur.className).toMatch(/(^|\s)text-xs(\s|$)/);
    expect(detenteur.className).toMatch(/text-muted-foreground/);
    expect(detenteur.className).not.toMatch(/text-sm/);
  });

  it("l'aide ne dit que ce qui manque, et part quand tout est saisi", async () => {
    rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(enregistrer()).toHaveAccessibleDescription("Catégorie et montant à saisir");
    await choisirCategorie("Traitements et salaires");
    expect(enregistrer()).toHaveAccessibleDescription("Montant à saisir");
    // La catégorie choisie, l'ajout reste un ajout.
    expect(within(fenetre()).getByRole("heading")).toHaveTextContent(/^Ajouter : Revenu$/);
    fireEvent.change(within(fenetre()).getByLabelText("Montant net imposable"), { target: { value: "52000" } });
    expect(enregistrer()).toBeEnabled();
    expect(within(fenetre()).queryByText(/à saisir$/)).toBeNull();
  });

  it("le pied (Annuler, Enregistrer) reste hors du corps qui défile", () => {
    rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    const corps = within(fenetre()).getByTestId("corps-fenetre");
    expect(corps.className).toMatch(/(^|\s)overflow-y-auto(\s|$)/);
    expect(fenetre().className).toMatch(/(^|\s)overflow-hidden(\s|$)/);
    expect(corps.contains(enregistrer())).toBe(false);
    expect(corps.contains(within(fenetre()).getByRole("button", { name: "Annuler" }))).toBe(false);
  });
});

/* Le régime foncier forfaitaire s'appelle partout « Micro-foncier (30 %) »,
   comme la ligne d'un loyer et l'imprimé, jamais « Abattement 30 % ». */
describe("« Micro-foncier (30 %) », pas « Abattement 30 % »", () => {
  const AVEC_FONCIERS = {
    ...REFERENTIEL,
    revenus: {
      ...REFERENTIEL.revenus,
      categories: [
        ...REFERENTIEL.revenus.categories,
        { code: "fonciers", libelle: "Revenus fonciers", regimes: [], sous_types: [], abattements: ["micro"], locative: true, recurrente: true },
      ],
    },
  } as unknown as ReferentielBilan;
  const FONCIER: LigneRevenu = { id: "f1", titulaire: "foyer", categorie: "fonciers", regime: "micro_foncier", montant_net: "7000" };

  it("la colonne Régime et le menu de la fenêtre", async () => {
    render(
      <BlocRevenus
        lignes={[FONCIER]} biens={[] as never} personnes={PERSONNES}
        referentiel={AVEC_FONCIERS} onChange={vi.fn()}
      />,
    );
    expect(texte(screen.getByTestId("regime-du-revenu"))).toBe("Micro-foncier (30 %)");
    fireEvent.click(screen.getByRole("button", { name: /^Ouvrir le détail : Revenus fonciers/ }));
    fireEvent.keyDown(within(fenetre()).getByLabelText("Régime"), { key: "ArrowDown" });
    expect(await screen.findByRole("option", { name: "Micro-foncier (30 %)" })).toBeInTheDocument();
    expect(screen.queryByText(/Abattement 30/)).toBeNull();
  });

  it("au-delà du seuil du foyer (loyers nus de 20 000 €), la fenêtre dit le régime de la colonne", async () => {
    const LOCATIF = { type: "Investissement locatif", description: "T3 Lyon", loyerAnnuel: "20000", regimeLocatif: "fonciers", attribution: "Commun" };
    render(
      <BlocRevenus
        lignes={[FONCIER]} biens={[LOCATIF] as never} personnes={PERSONNES}
        referentiel={AVEC_FONCIERS} onChange={vi.fn()}
      />,
    );
    const colonne = texte(screen.getAllByTestId("regime-du-revenu").find((c) => !/Régime à choisir/.test(c.textContent ?? "")));
    fireEvent.click(screen.getByRole("button", { name: /^Ouvrir le détail : Revenus fonciers/ }));
    fireEvent.keyDown(within(fenetre()).getByLabelText("Régime"), { key: "ArrowDown" });
    const options = (await screen.findAllByRole("option")).map((o) => texte(o));
    expect(options[0]).toBe(colonne);
    expect(options[0]).not.toMatch(/^Micro-foncier/);
  });
});
