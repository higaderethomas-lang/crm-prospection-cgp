/**
 * La saisie des revenus. Une ligne compacte par revenu et la saisie dans une
 * fenêtre (`revenus-fenetre.test.tsx`).
 *
 * Ce que ces tests tiennent : la catégorie commande les champs suivants, seuls
 * les loyers des biens remontent, en lecture seule (ils se corrigent sur le
 * bien), l'étiquette s'ouvre vierge.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { BlocRevenus } from "@/components/crm/BlocRevenus";
import { BlocRetraite, LigneRetraite } from "@/components/crm/BlocRetraite";
import { CLASSES_LIGNE_RESUME, STYLE_ENTETE } from "@/components/crm/LigneResume";
import { dansLOrdreDesPersonnes } from "@/lib/ordre-foyer";
import { PALETTE_GRAPHES } from "@/lib/graphes";
import { lignesDuBilan, type LigneRevenu, type ReferentielBilan } from "@/lib/bilan-revenus";
import { euros } from "@/lib/formats";

const REFERENTIEL = {
  revenus: {
    categories: [
      { code: "traitements_salaires", libelle: "Traitements et salaires", regimes: [],
        sous_types: [], abattements: ["forfaitaire"], locative: false, recurrente: true },
      { code: "bnc", libelle: "Bénéfices non commerciaux (BNC)",
        regimes: [{ code: "micro_bnc", libelle: "Micro-BNC" },
                  { code: "declaration_controlee", libelle: "Déclaration contrôlée" }],
        sous_types: [], abattements: ["micro"], locative: false, recurrente: true },
      { code: "rcm_dividendes", libelle: "Dividendes",
        regimes: [{ code: "pfu", libelle: "Prélèvement forfaitaire unique" }],
        sous_types: [], abattements: ["micro"], locative: false, recurrente: true },
      { code: "remuneration_gerance", libelle: "Rémunération de gérance (article 62)",
        regimes: [], sous_types: [], abattements: ["forfaitaire"], locative: false, recurrente: true },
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
      traitements_salaires: { abattement_pct: 10, plancher_euros: 504, plafond_euros: 14426 },
      micro_bnc: { abattement_pct: 34, plancher_euros: 305 },
      micro_foncier: { abattement_pct: 30 },
      micro_bic_service: { abattement_pct: 50 },
    },
  },
  hypotheses: [],
} as unknown as ReferentielBilan;

const PERSONNES = [
  { cle: "personne1" as const, libelle: "Paul LEFORT" },
  { cle: "personne2" as const, libelle: "Marie LEFORT" },
];

function rendre(lignes: LigneRevenu[], onChange = vi.fn(), personnes = PERSONNES) {
  render(
    <BlocRevenus
      lignes={lignes}
      biens={[]}
      personnes={personnes}
      referentiel={REFERENTIEL}
      onChange={onChange}
    />,
  );
  return onChange;
}

const SALAIRE: LigneRevenu = {
  id: "l1", titulaire: "personne1", categorie: "traitements_salaires",
  libelle: "Salaire", montant_brut: "60 000",
};
/** Le même, net saisi : seul un net saisi compte. */
const SALAIRE_NET: LigneRevenu = { ...SALAIRE, montant_brut: "", montant_net: "45000" };

const fenetre = () => screen.getByRole("dialog");
const ouvrir = (titre: string) => fireEvent.click(screen.getByRole("button", { name: `Ouvrir le détail : ${titre}` }));
const enregistrer = () => fireEvent.click(within(fenetre()).getByRole("button", { name: "Enregistrer" }));
/** Le titre de la ligne : la catégorie, puis l'intitulé d'avant. */
const TITRE = "Traitements et salaires · Salaire";

describe("Une seule donnée par revenu", () => {
  it("sans aucun revenu, pas de total à côté du titre", () => {
    rendre([]);
    expect(screen.getByText(/^Aucun revenu\./)).toBeInTheDocument();
    expect(screen.queryByText(euros(0))).toBeNull();
  });

  it("une seule case de montant : le net imposable, sans brut", () => {
    rendre([SALAIRE]);
    ouvrir(TITRE);
    expect(within(fenetre()).getByLabelText("Catégorie de revenu")).toBeInTheDocument();
    expect(within(fenetre()).queryByLabelText(/Brut/)).toBeNull();
    expect(within(fenetre()).getByLabelText("Montant net imposable")).toBeInTheDocument();
    expect(within(fenetre()).getByLabelText("Régime")).toBeInTheDocument();
    expect(screen.queryByText(/Capacité d'épargne/)).toBeNull();
  });

  it("une ligne d'avant qui n'a que son brut : un tiret, compté nulle part", () => {
    rendre([SALAIRE]);
    const montant = screen.getByTestId("montant-du-revenu");
    expect(montant).toHaveTextContent(/^-$/);
    expect(montant.firstElementChild?.getAttribute("title")).toMatch(/^Net à saisir : l'ancien brut \(60\s000\s€\) ne compte pas$/);
    // 46 800 € estimés avant, en grisé et dans l'en-tête.
    expect(screen.getByTestId("revenus-net-foyer")).toHaveTextContent(/^-$/);
    expect(document.body.textContent).not.toMatch(/46\D?800/);
    ouvrir(TITRE);
    expect((within(fenetre()).getByLabelText("Montant net imposable") as HTMLInputElement).value).toBe("");
  });

  it("saisir le net efface l'ancien brut, qui ne pèse plus sur l'abattement", () => {
    const onChange = rendre([SALAIRE]);
    ouvrir(TITRE);
    fireEvent.change(within(fenetre()).getByLabelText("Montant net imposable"), { target: { value: "47000" } });
    enregistrer();
    expect(onChange.mock.calls[0][0][0]).toMatchObject({ montant_brut: "", montant_net: "47000", montant_imposable: "" });
  });

  it("l'abattement s'applique par défaut ; « Frais réels » ouvre le montant des frais", () => {
    const onChange = rendre([{ ...SALAIRE_NET, abattement: "frais_reels", frais_reels: "3000" }]);
    ouvrir(TITRE);
    expect(within(fenetre()).getByLabelText("Montant des frais réels")).toHaveProperty("value", expect.stringMatching(/^3\D?000$/));
    cleanup();
    rendre([SALAIRE_NET]);
    ouvrir(TITRE);
    expect(within(fenetre()).queryByLabelText("Montant des frais réels")).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("une ligne d'avant sans brut garde son net", () => {
    rendre([SALAIRE_NET]);
    expect(screen.getByTestId("montant-du-revenu").textContent?.replace(/[\u202f\xa0]/g, " ")).toBe("45 000 €/an");
    ouvrir(TITRE);
    expect(within(fenetre()).getByLabelText("Montant net imposable")).toHaveProperty(
      "value", expect.stringMatching(/^45\D?000$/),
    );
  });

  it("le détenteur se choisit dans la fenêtre", () => {
    const onChange = rendre([SALAIRE_NET]);
    ouvrir(TITRE);
    fireEvent.click(within(within(fenetre()).getByRole("group", { name: "Détenteur" })).getByRole("button", { name: "Marie LEFORT" }));
    enregistrer();
    expect(onChange.mock.calls[0][0][0].titulaire).toBe("personne2");
  });

  it("« Autre » demande de préciser", () => {
    rendre([{ ...SALAIRE_NET, libelle: "", categorie: "divers" }]);
    ouvrir("Autre");
    expect(within(fenetre()).getByLabelText("Précision")).toBeInTheDocument();
  });

  it("propose les dix catégories, et garde celle d'une ligne d'avant", async () => {
    rendre([{ ...SALAIRE, categorie: "remuneration_gerance" }]);
    ouvrir("Rémunération de gérance (article 62) · Salaire");
    fireEvent.keyDown(within(fenetre()).getByLabelText("Catégorie de revenu"), { key: "ArrowDown" });
    expect(await screen.findByRole("option", { name: "Revenus mobiliers" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Allocations" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Rémunération de gérance (article 62)" })).toBeInTheDocument();
  });
});

describe("vierge, le CGP ajoute chaque revenu", () => {
  it("« Ajouter » ouvre un revenu neuf au montant vide, rien n'est écrit avant « Enregistrer »", () => {
    const onChange = rendre([]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect((within(fenetre()).getByLabelText("Montant net imposable") as HTMLInputElement).value).toBe("");
    expect(within(within(fenetre()).getByRole("group", { name: "Détenteur" })).getByRole("button", { name: "Paul LEFORT" }))
      .toHaveAttribute("aria-pressed", "true");
    expect(onChange).not.toHaveBeenCalled();
  });

  it("le détenteur reste visible sur une fiche seule", () => {
    rendre([SALAIRE_NET], vi.fn(), [PERSONNES[0]]);
    expect(screen.getByTestId("ligne-revenu")).toHaveTextContent("Paul LEFORT");
  });

  it("sur un foyer, Monsieur, Madame et Commun s'offrent à un revenu foncier", () => {
    rendre([{ ...SALAIRE_NET, categorie: "fonciers", libelle: "Loyers" }]);
    ouvrir("Revenus fonciers · Loyers");
    const groupe = within(fenetre()).getByRole("group", { name: "Détenteur" });
    for (const nom of ["Paul LEFORT", "Marie LEFORT", "Commun"]) {
      expect(within(groupe).getByRole("button", { name: nom })).toBeInTheDocument();
    }
  });
});

describe("seuls les loyers remontent, avec un lien vers le bien", () => {
  const BIEN = { type: "Investissement locatif", description: "T2 Tours", loyerAnnuel: "9 000", attribution: "foyer" };

  it("le pictogramme de lien amène au bien d'origine", () => {
    const surAllerALaSource = vi.fn();
    render(
      <BlocRevenus
        lignes={[]} biens={[BIEN] as never} personnes={PERSONNES}
        referentiel={REFERENTIEL} onChange={vi.fn()} surAllerALaSource={surAllerALaSource}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Aller au bien d'origine de Loyers - T2 Tours" }));
    expect(surAllerALaSource).toHaveBeenCalledWith("bien:0:loyer");
  });

  it("une ligne d'avant qui reprenait une société n'a plus de flèche de retour, elle se supprime", async () => {
    const onChange = rendre([{ ...SALAIRE, remplace: "societe:s1:remuneration" }]);
    expect(screen.queryByRole("button", { name: /Annuler la reprise/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: `Supprimer le revenu ${TITRE}` }));
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    expect(onChange).toHaveBeenCalledWith([]);
  });
});

describe("La répartition", () => {
  /* Camembert par catégorie, barres par personne. */
  it("un anneau par catégorie, des barres par personne derrière un fin trait vertical", () => {
    rendre([SALAIRE_NET, { ...SALAIRE_NET, id: "l2", categorie: "bnc", titulaire: "personne2", libelle: "Cabinet" }]);
    expect(screen.getByRole("img", { name: "Répartition par catégorie" })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "Répartition par personne" })).toBeNull();
    const barres = screen.getByTestId("repartition-par-personne");
    expect(barres.parentElement?.className).toContain("lg:border-l");
    /* Le volet part du haut, comme l'anneau (il
       était centré) : les deux titres sur la même ligne, le trait sur toute la
       hauteur. */
    expect(barres.parentElement?.className).toContain("self-stretch");
    expect(barres.parentElement?.className).not.toContain("self-center");
    const titreAnneau = screen.getByText("Répartition par catégorie");
    expect(titreAnneau.parentElement?.firstElementChild).toBe(titreAnneau);
    expect(barres.firstElementChild).toHaveTextContent("Répartition par personne");
  });

  /* Le cas chiffré : 33 333,33 + 33 333,33 + 33 333,34 = 100 000 €/an. Chaque
     ligne arrondie seule ferait 99 999 sous un total de 100 000 : le plus fort
     reste donne l'euro au commun. % : 33 + 33 + 34 = 100. */
  it("la somme des barres est le total de l'en-tête, à l'euro ; Monsieur, Madame, Commun", () => {
    rendre([
      { ...SALAIRE_NET, id: "a", montant_net: "33333,33" },
      { ...SALAIRE_NET, id: "b", titulaire: "personne2", montant_net: "33333,33" },
      { ...SALAIRE_NET, id: "c", titulaire: "foyer", categorie: "rcm_dividendes", libelle: "Dividendes", montant_net: "33333,34" },
    ]);
    const sans = (t: string | null) => (t ?? "").replace(/[\u202f\xa0]/g, " ");
    expect(sans(screen.getByTestId("revenus-net-foyer").textContent)).toBe("100 000 €/an");
    const lignes = within(screen.getByTestId("repartition-par-personne")).getAllByTestId("ligne-barre").map((l) => sans(l.textContent));
    expect(lignes).toEqual(["Paul LEFORT33 %33 333 €/an", "Marie LEFORT33 %33 333 €/an", "Commun34 %33 334 €/an"]);
  });

  it("un couple sans revenu commun : la ligne Commun reste, à 0 €", () => {
    rendre([SALAIRE_NET, { ...SALAIRE_NET, id: "l2", titulaire: "personne2", montant_net: "15000" }]);
    const sans = (t: string | null) => (t ?? "").replace(/[\u202f\xa0]/g, " ");
    expect(within(screen.getByTestId("repartition-par-personne")).getAllByTestId("ligne-barre").map((l) => sans(l.textContent)))
      .toEqual(["Paul LEFORT75 %45 000 €/an", "Marie LEFORT25 %15 000 €/an", "Commun0 %0 €/an"]);
  });

  it("un couple sans aucun revenu : ni anneau ni barres à 0 €", () => {
    rendre([]);
    expect(screen.queryByTestId("repartition-par-personne")).toBeNull();
  });

  it("une personne seule : pas de barres (une ligne ne répartit rien)", () => {
    rendre([SALAIRE_NET, { ...SALAIRE_NET, id: "l2", categorie: "bnc", libelle: "Cabinet" }], vi.fn(), [PERSONNES[0]]);
    expect(screen.queryByTestId("repartition-par-personne")).toBeNull();
    expect(screen.getByRole("img", { name: "Répartition par catégorie" })).toBeInTheDocument();
  });
});

describe("âge de départ et pension, une ligne par personne", () => {
  const monter = (
    valeurs: Record<string, { age: string; pension: string }>,
    surModifier = vi.fn(),
    lignes: LigneRevenu[] = [],
  ) => {
    // La retraite, un bloc à elle sous celui des revenus.
    render(
      <>
        <BlocRevenus lignes={lignes} biens={[]} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()} />
        <BlocRetraite>
          {PERSONNES.filter((p) => p.cle in valeurs).map((p) => (
            <LigneRetraite
              key={p.cle} libelle={p.libelle}
              ageDepart={valeurs[p.cle].age} pension={valeurs[p.cle].pension}
              surModifier={(patch) => surModifier(p.cle, patch)}
            />
          ))}
        </BlocRetraite>
      </>,
    );
    return surModifier;
  };

  it("les deux personnes en même temps, chacune avec ses deux champs, sans pastille à sélectionner", () => {
    monter({ personne1: { age: "64", pension: "24000" }, personne2: { age: "", pension: "" } });
    const bloc = screen.getByTestId("retraites");
    // « Retraite » est le titre de la carte, au-dessus du bloc.
    expect(bloc.closest(".marque-card")).toHaveTextContent(/^Retraite/);
    expect(bloc).not.toHaveTextContent("Info Retraite");
    expect(bloc).toHaveTextContent("Paul LEFORT");
    expect(bloc).toHaveTextContent("Marie LEFORT");
    expect(screen.getByLabelText("Âge de départ à la retraite de Paul LEFORT")).toHaveValue("64");
    // Groupée par milliers (espace insécable), comme toute case de montant ; 24 000 €/an
    // stockés se lisent 2 000 €/mois.
    expect((screen.getByLabelText("Pension de retraite estimée de Paul LEFORT") as HTMLInputElement).value.replace(/\s/g, ""))
      .toBe("2000");
    expect(screen.getByLabelText("Âge de départ à la retraite de Marie LEFORT")).toHaveValue("");
    expect(screen.getByLabelText("Pension de retraite estimée de Marie LEFORT")).toHaveValue("");
    // Plus de pastilles de personne : rien à cliquer pour passer de l'un à l'autre.
    expect(bloc.querySelectorAll("button")).toHaveLength(0);
  });

  it("une ligne par personne : l'âge et la pension sur la même ligne", () => {
    monter({ personne1: { age: "", pension: "" }, personne2: { age: "", pension: "" } });
    const lignes = screen.getAllByTestId("retraite-de-la-personne");
    expect(lignes).toHaveLength(2);
    expect(lignes[0]).toContainElement(screen.getByLabelText("Âge de départ à la retraite de Paul LEFORT"));
    expect(lignes[0]).toContainElement(screen.getByLabelText("Pension de retraite estimée de Paul LEFORT"));
    expect(lignes[1]).toContainElement(screen.getByLabelText("Pension de retraite estimée de Marie LEFORT"));
  });

  it("la saisie s'écrit sur la personne de la ligne, l'âge en chiffres seulement", () => {
    const surModifier = monter({ personne1: { age: "", pension: "" }, personne2: { age: "", pension: "" } });
    // 2 500 €/mois saisis, 30 000 €/an stockés.
    fireEvent.change(screen.getByLabelText("Pension de retraite estimée de Marie LEFORT"), { target: { value: "2500" } });
    expect(surModifier).toHaveBeenLastCalledWith("personne2", { pensionRetraiteEstimee: "30000" });
    fireEvent.change(screen.getByLabelText("Âge de départ à la retraite de Marie LEFORT"), { target: { value: "6a4 ans" } });
    expect(surModifier).toHaveBeenLastCalledWith("personne2", { ageDepartRetraite: "64" });
  });

  it("une fiche seule n'a qu'une ligne", () => {
    monter({ personne1: { age: "", pension: "" } });
    expect(screen.getAllByTestId("retraite-de-la-personne")).toHaveLength(1);
    expect(screen.queryByLabelText("Pension de retraite estimée de Marie LEFORT")).toBeNull();
  });

  it("sous les deux répartitions, et hors du total des revenus", () => {
    const lignes = [SALAIRE_NET, { ...SALAIRE_NET, id: "l2", categorie: "bnc", titulaire: "personne2" as const, libelle: "Cabinet" }];
    render(<BlocRevenus lignes={lignes} biens={[]} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()} />);
    const totalSansPension = screen.getByTestId("revenus-net-foyer").textContent;
    cleanup();
    monter({ personne1: { age: "64", pension: "28000" }, personne2: { age: "62", pension: "31000" } }, vi.fn(), lignes);
    const pension = screen.getByLabelText("Pension de retraite estimée de Paul LEFORT");
    for (const repartition of [screen.getByRole("img", { name: "Répartition par catégorie" }), screen.getByTestId("repartition-par-personne")]) {
      expect(repartition.compareDocumentPosition(pension) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(screen.getByTestId("revenus-net-foyer").textContent).toBe(totalSansPension);
  });

  it("la fiche ne les saisit plus dans l'état civil ; le conjoint d'un foyer écrit sur SA ligne", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
    expect(fiche).not.toContain('setPerson("pensionRetraiteEstimee"');
    expect(fiche).not.toContain('setPerson("ageDepartRetraite"');
    expect(fiche).not.toContain("Âge de départ à la retraite envisagé");
    // En foyer, l'autre membre passe par la route étroite de sa ligne (`RetraiteMembre`) ;
    // hors foyer, le volet conjoint de la fiche (`personne2`).
    expect(fiche).toContain("<RetraiteMembre");
    expect(fiche).toMatch(/set\("personne2", \{ \.\.\.data\.personne2, \.\.\.patch \}\)/);
  });
});

describe("les loyers d'un bien remontent, avec leur source, en lecture seule", () => {
  const BIEN = { type: "Investissement locatif", description: "T2 Tours", loyerAnnuel: "9 000", attribution: "foyer" };
  const monter = () => {
    render(
      <BlocRevenus
        lignes={[]} biens={[BIEN] as never} personnes={PERSONNES}
        referentiel={REFERENTIEL} onChange={vi.fn()}
      />,
    );
  };

  it("nomme la source à côté de l'icône de lien, en un seul titre", () => {
    monter();
    expect(screen.getByLabelText("repris")).toBeInTheDocument();
    // La maquette : « Loyers · T2 Tours », sans répéter « Loyers - ».
    expect(screen.getByText("Loyers · T2 Tours")).toBeInTheDocument();
    expect(screen.queryByText(/Loyers - T2 Tours/)).toBeNull();
  });

  it("le loyer se lit, il ne se corrige plus ici : aucune case, aucune fenêtre", () => {
    monter();
    const ligne = screen.getByTestId("ligne-revenu");
    expect(within(ligne).queryByRole("textbox")).toBeNull();
    expect(within(ligne).queryByRole("button", { name: /Ouvrir le détail/ })).toBeNull();
    expect(within(ligne).getByTestId("montant-du-revenu").textContent?.replace(/[\u202f\xa0]/g, " ")).toBe("9 000 €/an");
  });
});

describe("un loyer au réel se lit à son brut, ses frais entre parenthèses", () => {
  const sansEspaces = (t: string | null) => (t ?? "").replace(/[\u202f\xa0]/g, " ");
  it("15 000 de loyers, 8 000 de charges : la ligne dit 15 000, l'en-tête aussi, le régime les 8 000 de frais", () => {
    render(
      <BlocRevenus
        lignes={[]} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()}
        biens={[{ type: "Investissement locatif", description: "T2", loyerAnnuel: "15000", regimeFiscalLoyers: "reel", chargesDeductibles: "8000", attribution: "foyer" }] as never}
      />,
    );
    expect(sansEspaces(screen.getByTestId("montant-du-revenu").textContent)).toBe("15 000 €/an");
    expect(sansEspaces(screen.getByTestId("regime-du-revenu").textContent)).toBe("Réel (frais 8 000 €/an)");
    expect(screen.queryByTestId("net-du-loyer")).toBeNull();
    expect(screen.queryByTestId("loyers-du-bien")).toBeNull();
    expect(sansEspaces(screen.getByTestId("revenus-net-foyer").textContent)).toBe("15 000 €/an");
  });

  it("au micro, rien à ajouter : le net avant abattement est le loyer saisi", () => {
    render(
      <BlocRevenus
        lignes={[]} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()}
        biens={[{ type: "Investissement locatif", description: "T2", loyerAnnuel: "15000", regimeFiscalLoyers: "micro", attribution: "foyer" }] as never}
      />,
    );
    expect(screen.queryByTestId("net-du-loyer")).toBeNull();
  });
});

describe("la colonne « Régime » d'un loyer remonté dit le régime du bien, en lecture", () => {
  const monter = (bien: Record<string, unknown>) => {
    render(
      <BlocRevenus
        lignes={[]} biens={[bien] as never} personnes={PERSONNES}
        referentiel={REFERENTIEL} onChange={vi.fn()}
      />,
    );
    return screen.getByTestId("regime-du-revenu");
  };
  const BIEN = { type: "Investissement locatif", description: "T2 Tours", loyerAnnuel: "9 000", attribution: "foyer" };

  it.each([
    [{ regimeFiscalLoyers: "micro" }, "Micro-foncier (30 %)"],
    [{ regimeFiscalLoyers: "micro", regimeLocatif: "bic" }, "Micro-BIC (50 %)"],
    [{ regimeFiscalLoyers: "reel" }, "Réel"],
    [{ regimeFiscalLoyers: "reel", regimeLocatif: "bic" }, "Réel"],
  ])("tel que le bien le porte (%j)", (choix, attendu) => {
    expect(monter({ ...BIEN, ...choix })).toHaveTextContent(attendu);
  });

  /* « À choisir », et le régime que le calcul retient
     (9 000 € de loyers fonciers du foyer, sous 15 000 € : le micro-foncier). */
  it("sans régime sur le bien, le dit, et dit le régime retenu, comme Fiscalité", () => {
    expect(monter(BIEN)).toHaveTextContent("Régime à choisir · micro-foncier retenu (30 %)");
    cleanup();
    expect(monter({ ...BIEN, regimeFiscalLoyers: "" })).toHaveTextContent("Régime à choisir · micro-foncier retenu (30 %)");
  });
});

describe("un bien à deux détenteurs répartit ses loyers selon les quotes-parts", () => {
  const BIEN = {
    type: "Investissement locatif", description: "T2 Tours", loyerAnnuel: "10 000", attribution: "foyer",
    repartition: [{ titulaire: "personne1", part: 70 }, { titulaire: "personne2", part: 30 }],
  };

  it("deux lignes de loyer, une par détenteur, qui somment le loyer du bien", () => {
    const lignes = lignesDuBilan([], [BIEN] as never);
    const loyers = lignes.filter((l) => l.origine === "bien_locatif");
    expect(loyers.map((l) => [l.titulaire, l.montant_brut, l.source])).toEqual([
      ["personne1", "7000", "bien:0:loyer:personne1"], ["personne2", "3000", "bien:0:loyer:personne2"],
    ]);
  });

  it.each([
    [[{ titulaire: "personne1", part: 100 }]],
    [[{ titulaire: "personne1", part: 60 }, { titulaire: "personne2", part: 30 }]],
    [[{ titulaire: "personne1", part: 50 }, { titulaire: "personne1", part: 50 }]],
    [[{ titulaire: "personne1", part: 50 }, { titulaire: "foyer", part: 50 }]],
    [[{ titulaire: "personne1", part: 50 }, { titulaire: "personne2", part: 0 }]],
  ])("une répartition non exploitable laisse une ligne unique (%j)", (repartition) => {
    const loyers = lignesDuBilan([], [{ ...BIEN, repartition }] as never).filter((l) => l.origine === "bien_locatif");
    expect(loyers.map((l) => l.source)).toEqual(["bien:0:loyer"]);
    expect(loyers[0].montant_brut).toBe("10000");
  });

  it("les charges au réel se partagent comme les loyers", () => {
    const bien = { ...BIEN, regimeFiscalLoyers: "reel", chargesDeductibles: "2 000" };
    const loyers = lignesDuBilan([], [bien] as never).filter((l) => l.origine === "bien_locatif");
    expect(loyers.map((l) => l.frais_reels)).toEqual(["1400", "600"]);
  });
});

describe("les colonnes, sur la ligne de résumé partagée", () => {
  /* Choisir d'abord la personne vit dans la fenêtre, où le détenteur
     vient en premier ; la ligne suit celle des actifs et des crédits :
     la catégorie en gras, le détenteur en petit dessous. */
  it("catégorie en gras et détenteur dessous, net imposable, régime ; le régime dit les frais réels", () => {
    rendre([{ ...SALAIRE_NET, abattement: "frais_reels", frais_reels: "3000" }]);
    const zone = screen.getByRole("button", { name: `Ouvrir le détail : ${TITRE}` });
    const [nom, montant, regime] = [...zone.children].map((c) => c.textContent?.replace(/[\u202f\xa0]/g, " "));
    expect(nom).toBe(`${TITRE}Paul LEFORT`);
    expect(screen.getByText(TITRE)).toHaveClass("font-semibold");
    expect(screen.getByTestId("sous-titre-ligne")).toHaveTextContent(/^Paul LEFORT$/);
    // Les frais entre parenthèses, au format du micro.
    expect([montant, regime]).toEqual(["45 000 €/an", "Frais réels (3 000 €/an)"]);
  });

  it("l'en-tête nomme les deux colonnes, sur la même grille, sans colonne de revenu après abattement", () => {
    rendre([SALAIRE_NET]);
    const entete = screen.getByTestId("entete-revenus");
    expect(entete.textContent).toBe("Net imposableRégime");
    const grilleEntete = entete.querySelector("[data-grille-entete]") as HTMLElement;
    const grille = screen.getByTestId("ligne-revenu").querySelector("[data-grille-ligne]") as HTMLElement;
    expect(grilleEntete.className).toContain(grille.className);
    expect(grille.className).toBe(CLASSES_LIGNE_RESUME.revenus.grille);
    // Un seul style d'en-tête de colonnes, 12 px, casse de phrase.
    expect(grilleEntete.className).toContain(STYLE_ENTETE);
    expect(screen.queryByText(/après abattement/i)).toBeNull();
  });
});

describe("le détenteur d'un revenu : la référente en tête", () => {
  /* Marie est la référente : elle vient en premier. */
  const REFERENTE_EN_TETE = [PERSONNES[1], PERSONNES[0]];
  const detenteurs = () => within(within(fenetre()).getByRole("group", { name: "Détenteur" }))
    .getAllByRole("button").map((b) => b.textContent);

  it("salaires et pensions toujours individuels : pas de « Commun »", () => {
    rendre([SALAIRE_NET, { ...SALAIRE_NET, id: "l2", categorie: "pensions_retraites", libelle: "Pension" }]);
    ouvrir(TITRE);
    expect(detenteurs()).toEqual(["Paul LEFORT", "Marie LEFORT"]);
    fireEvent.click(within(fenetre()).getByRole("button", { name: "Annuler" }));
    ouvrir("Pensions / rentes · Pension");
    expect(detenteurs()).toEqual(["Paul LEFORT", "Marie LEFORT"]);
  });

  it("revenus de capitaux : « Commun » proposé", () => {
    rendre([{ ...SALAIRE_NET, categorie: "rcm_dividendes", libelle: "Dividendes" }]);
    ouvrir("Revenus mobiliers · Dividendes");
    expect(detenteurs()).toEqual(["Paul LEFORT", "Marie LEFORT", "Commun"]);
  });

  it("un salaire d'avant commun s'affiche tel quel, « Commun » choisi", () => {
    rendre([{ ...SALAIRE_NET, titulaire: "foyer" }]);
    expect(screen.getByTestId("ligne-revenu")).toHaveTextContent("Commun");
    ouvrir(TITRE);
    expect(within(fenetre()).getByRole("button", { name: "Commun" })).toHaveAttribute("aria-pressed", "true");
  });

  it("passé en salaire, un revenu foncier commun va au référent", async () => {
    const onChange = rendre([{ ...SALAIRE_NET, categorie: "fonciers", titulaire: "foyer" }], vi.fn(), REFERENTE_EN_TETE);
    ouvrir("Revenus fonciers · Salaire");
    fireEvent.keyDown(within(fenetre()).getByLabelText("Catégorie de revenu"), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Traitements et salaires" }));
    enregistrer();
    expect(onChange.mock.calls[0][0][0]).toMatchObject({ categorie: "traitements_salaires", titulaire: "personne2" });
  });

  it("« Ajouter » sur la vue du foyer propose le référent", () => {
    rendre([], vi.fn(), REFERENTE_EN_TETE);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(within(fenetre()).getByRole("button", { name: "Marie LEFORT" })).toHaveAttribute("aria-pressed", "true");
  });

  it("« Ajouter » sur la fiche d'une personne propose cette personne", () => {
    render(
      <BlocRevenus
        lignes={[]} biens={[]} personnes={REFERENTE_EN_TETE} personneOuverte="personne1"
        referentiel={REFERENTIEL} onChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(within(fenetre()).getByRole("button", { name: "Paul LEFORT" })).toHaveAttribute("aria-pressed", "true");
  });

  it("les détenteurs et la répartition par personne suivent le référent, pas les montants", () => {
    rendre([
      { ...SALAIRE, montant_net: "90000", montant_brut: "" },
      { ...SALAIRE, id: "l2", titulaire: "personne2", montant_net: "30000", montant_brut: "", libelle: "Salaire Marie" },
    ], vi.fn(), REFERENTE_EN_TETE);
    ouvrir(TITRE);
    expect(detenteurs()).toEqual(["Marie LEFORT", "Paul LEFORT"]);
    const parts = dansLOrdreDesPersonnes(
      [{ code: "personne1", valeur: 90000 }, { code: "foyer", valeur: 5000 }, { code: "personne2", valeur: 30000 }],
      REFERENTE_EN_TETE, PALETTE_GRAPHES,
    );
    expect(parts.map((p) => p.code)).toEqual(["personne2", "personne1", "foyer"]);
    // La couleur suit la personne : sans revenu, Marie garde la sienne et Paul la sienne.
    const sansMarie = dansLOrdreDesPersonnes([{ code: "personne1", valeur: 1 }], REFERENTE_EN_TETE, PALETTE_GRAPHES);
    expect(sansMarie[0].couleur).toBe(parts[1].couleur);
    expect(parts[0].couleur).not.toBe(parts[1].couleur);
  });
});

/* `regimeParDefaut` connaissait le seuil
   de la vente (188 700 €) mais aucun écran ne posait `sous_type`. */
describe("la nature d'un BIC, vente de marchandises ou services", () => {
  const BIC: LigneRevenu = { id: "b1", titulaire: "personne1", categorie: "bic", montant_net: "100000", regime: "reel" };

  it("« Vente de marchandises » pose le sous-type et rend le micro-BIC à 100 000 € (réel avant)", () => {
    const onChange = rendre([BIC]);
    ouvrir("BIC");
    expect(within(fenetre()).getByRole("button", { name: "Services" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(fenetre()).getByRole("button", { name: "Vente de marchandises" }));
    enregistrer();
    expect(onChange).toHaveBeenCalledWith([{ ...BIC, sous_type: "vente", regime: "micro_bic" }]);
  });

  it("revenir aux services rend le réel au-dessus de 77 700 €", () => {
    const onChange = rendre([{ ...BIC, sous_type: "vente", regime: "micro_bic" }]);
    ouvrir("BIC");
    expect(within(fenetre()).getByRole("button", { name: "Vente de marchandises" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(fenetre()).getByRole("button", { name: "Services" }));
    enregistrer();
    expect(onChange).toHaveBeenCalledWith([{ ...BIC, sous_type: "service", regime: "reel" }]);
  });

  it("un BIC d'avant en meublé de tourisme classé garde son sous-type : pas de choix", () => {
    rendre([{ ...BIC, sous_type: "tourisme_classe" }]);
    ouvrir("BIC");
    expect(within(fenetre()).queryByRole("group", { name: /Nature du BIC/ })).toBeNull();
  });

  it("une autre catégorie n'a pas ce choix", () => {
    rendre([SALAIRE_NET]);
    ouvrir(TITRE);
    expect(within(fenetre()).queryByRole("group", { name: /Nature du BIC/ })).toBeNull();
  });
});
